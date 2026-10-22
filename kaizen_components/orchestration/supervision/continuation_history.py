"""SupervisorContinuationHistoryPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    Mapping,
    TURN_IDLE,
    _CLAUDE_DEFAULT_MAX_TURNS,
    _CLAUDE_MAX_TURNS_CEILING,
    _DurableContinuationHistory,
    threading,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorContinuationHistoryPart(SupervisorShared):
    @staticmethod
    def _unwrap_resumed_claude_prompt(prompt: str) -> str | None:
        """Recover the provider-exact current request only from a provenance-marked resume wrapper."""

        governed_open = "KAIZEN_GOVERNED_CONTEXT_V1\n"
        governed_close = "\nEND_KAIZEN_GOVERNED_CONTEXT\n\nUSER_REQUEST\n"
        durable_open = "KAIZEN_DURABLE_HISTORY_V1\n"
        durable_close = "]\nEND_KAIZEN_DURABLE_HISTORY\n\nCURRENT_USER_REQUEST\n"
        value = prompt
        if value.startswith(governed_open):
            _, separator, value = value.partition(governed_close)
            if not separator:
                return None
        if not value.startswith(durable_open):
            return None
        _, separator, current = value.partition(durable_close)
        return current if separator else None

    def _driven_continuation_history(
        self,
        session_id: str,
        engine: str,
    ) -> _DurableContinuationHistory:
        """Load the durable transcript from the typed conversation plane.

        session_turn -> session_message -> session_message_text_segment is the sole
        durable history for every engine. The resumed-Claude wrapper unwrap applies to
        the first user message of a reduced-fidelity leg."""
        from ... import db

        rows = db.fetch_all(
            "SELECT m.id, m.role, ("
            "SELECT COALESCE(GROUP_CONCAT(s.text, ''), '') "
            "FROM session_message_text_segment s "
            "WHERE s.message_id = m.id ORDER BY s.segment_number) "
            "FROM session_message m JOIN session_turn t ON t.id = m.turn_id "
            "WHERE m.session_id = ? AND m.message_state != 'aborted' "
            "ORDER BY t.turn_number, m.message_number",
            (session_id,),
        )
        messages: list[dict[str, Any]] = []
        payload_ids: list[str] = []
        invalid = 0
        for message_id, role, text in rows:
            if role not in ("user", "assistant") or not isinstance(text, str):
                invalid += 1
                continue
            candidate = text
            if engine == "claude" and role == "user":
                unwrapped = self._unwrap_resumed_claude_prompt(candidate)
                if unwrapped is not None:
                    candidate = unwrapped
            messages.append({"role": role, "text": candidate})
            payload_ids.append(str(message_id))
        return _DurableContinuationHistory(
            tuple(messages), invalid, (), tuple(payload_ids), (), tuple(None for _ in payload_ids),
        )

    @staticmethod
    def _profile_event_max_turns(profile_body: Any, engine: str) -> int | None:
        """Read durable max_turns; cap a Claude value at the ceiling."""

        if not isinstance(profile_body, Mapping):
            return None
        effective = profile_body.get("effective")
        value = effective.get("max_turns") if isinstance(effective, Mapping) else None
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            return None
        return min(value, _CLAUDE_MAX_TURNS_CEILING) if engine == "claude" else value

    def _durable_max_turns(self, agent_run_id: str, engine: str) -> int | None:
        """No durable profile stream carries this; use the documented default."""

        del agent_run_id
        return _CLAUDE_DEFAULT_MAX_TURNS if engine == "claude" else None

    @staticmethod
    def _durable_effective_profile(agent_run_id: str) -> dict[str, Any] | None:
        """The durable envelope is the kaizen_agent_sessions row, which resume reads
        directly. None keeps every caller on
        its documented exact-unavailable fallback."""

        del agent_run_id
        return None

    def _resume_lock_for_run(self, agent_run_id: str) -> threading.RLock | None:
        """Return the stable admission lock for the conversation. The identifier is the
        durable session id when the run is not live."""

        session_id = agent_run_id
        live = self._get_driven(agent_run_id)
        if live is not None:
            session_id = live.session_id
        with self._resume_locks_guard:
            return self._resume_locks.setdefault(str(session_id), threading.RLock())

    def _validate_continuation_predecessor(
        self,
        session_id: str,
        agent_run_id: str,
    ) -> dict[str, Any] | None:
        """Require one idle or terminal driven conversation before profile-switch work."""

        from ... import db

        row = db.fetch_one(
            "SELECT controller FROM kaizen_agent_sessions WHERE id = ?",
            (session_id,),
        )
        if row is None or row[0] != "kaizen_controlled":
            return {
                "status": "DENIED", "code": "DENIED_SESSION_IDENTITY_MISMATCH",
                "required_action": word('runtime.orchestration.supervision.required_action.refresh_conversation_history_select'),
            }
        with self._driven_lock:
            live = next((item for item in self._driven.values() if item.session_id == session_id), None)
            if live is not None and (
                live.agent_run_id != agent_run_id or live.turn_state != TURN_IDLE
            ):
                return {
                    "status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                    "required_action": word('runtime.orchestration.supervision.required_action.finish_close_current_turn'),
                }
        return None

