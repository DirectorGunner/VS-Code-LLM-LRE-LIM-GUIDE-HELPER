"""SupervisorContinuationHistoryPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    Mapping,
    SessionProtocolError,
    TURN_IDLE,
    _CLAUDE_DEFAULT_MAX_TURNS,
    _CLAUDE_MAX_TURNS_CEILING,
    _DurableContinuationHistory,
    json,
    threading,
    validate_durable_context_refs,
    validate_image_refs,
)


class SupervisorContinuationHistoryPart:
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
        *,
        force_legacy: bool = False,
    ) -> _DurableContinuationHistory:
        """Load only provider-authoritative Claude history; retain legacy chat projection for other engines."""
        from ... import db

        if engine == "claude" and not force_legacy:
            rows = db.fetch_all(
                "SELECT m.id,m.agent_run_id,m.direction,m.boundary_kind,m.payload,e.body,("
                "SELECT p.body FROM agent_events p WHERE p.agent_run_id = m.agent_run_id "
                "AND p.event_kind = 'profile' AND p.marker = 'point' ORDER BY p.sequence_no LIMIT 1) "
                "FROM model_io_entries m JOIN agent_events e ON e.id = m.created_event_id "
                "JOIN agent_runs r ON r.id = m.agent_run_id "
                "WHERE m.session_id = ? AND r.is_test = 0 AND m.delivery_state = 'committed' AND ("
                "(m.direction = 'outbound' AND m.boundary_kind = 'user_message') OR "
                "(m.direction = 'inbound' AND m.boundary_kind = 'sdk_message')) "
                "ORDER BY r.created_at,r.id,e.sequence_no",
                (session_id,),
            )
            messages: list[dict[str, Any]] = []
            payload_ids: list[str] = []
            revision_ids: list[str] = []
            revisions_by_payload: list[str | None] = []
            seen_user_runs: set[str] = set()
            invalid = 0
            for model_io_id, agent_run_id, direction, boundary_kind, payload, event_body, profile_body in rows:
                if not isinstance(payload, (bytes, bytearray, memoryview)):
                    invalid += 1
                    continue
                try:
                    envelope = json.loads(bytes(payload).decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    invalid += 1
                    continue
                if not isinstance(envelope, Mapping):
                    invalid += 1
                    continue
                if direction == "outbound" and boundary_kind == "user_message":
                    prompt = envelope.get("prompt")
                    if not isinstance(prompt, str):
                        invalid += 1
                        continue
                    first_user_in_run = str(agent_run_id) not in seen_user_runs
                    seen_user_runs.add(str(agent_run_id))
                    try:
                        profile = json.loads(profile_body) if isinstance(profile_body, str) else {}
                    except ValueError:
                        profile = {}
                    if first_user_in_run and isinstance(profile, Mapping) and profile.get("resume_fidelity") == "reduced":
                        prompt = self._unwrap_resumed_claude_prompt(prompt)
                        if prompt is None:
                            invalid += 1
                            continue
                    messages.append({"role": "user", "text": prompt})
                    payload_ids.append(str(model_io_id))
                    try:
                        creation = json.loads(event_body) if isinstance(event_body, str) else {}
                    except ValueError:
                        creation = {}
                    source_revision_id = creation.get("source_revision_id") if isinstance(creation, Mapping) else None
                    if source_revision_id is not None:
                        if not isinstance(source_revision_id, str) or not source_revision_id:
                            invalid += 1
                            messages.pop()
                            payload_ids.pop()
                            continue
                        revision_ids.append(source_revision_id)
                    revisions_by_payload.append(source_revision_id)
                elif direction == "inbound" and boundary_kind == "sdk_message" and envelope.get("type") == "result":
                    result = envelope.get("result")
                    if not isinstance(result, str):
                        invalid += 1
                        continue
                    messages.append({"role": "assistant", "text": result})
                    payload_ids.append(str(model_io_id))
                    revisions_by_payload.append(None)
            return _DurableContinuationHistory(
                tuple(messages), invalid, (), tuple(payload_ids), tuple(revision_ids), tuple(revisions_by_payload),
            )

        rows = db.fetch_all(
            "SELECT e.body FROM agent_events e JOIN agent_runs r ON e.agent_run_id = r.id "
            "WHERE r.session_id = ? AND r.is_test = 0 AND e.event_kind = 'chat_message' "
            "ORDER BY r.created_at, r.id, e.sequence_no",
            (session_id,),
        )
        messages: list[dict[str, Any]] = []
        invalid = 0
        unavailable: dict[tuple[str, str, int, str], dict[str, Any]] = {}
        availability_cache: dict[tuple[str, str, str, int], str] = {}

        def artifact_availability(kind: str, reference: str, digest: str, byte_count: int) -> str:
            key = (kind, reference, digest, byte_count)
            if key not in availability_cache:
                availability_cache[key] = self._artifact_cache.availability(
                    kind, reference, expected_sha256=digest, expected_bytes=byte_count,
                )
            return availability_cache[key]

        for (body,) in rows:
            try:
                message = json.loads(body) if body else {}
                if not isinstance(message, Mapping):
                    raise ValueError("chat body is not an object")
                role = message.get("role")
                text = message.get("text")
                source = message.get("source")
                if role not in ("user", "assistant") or not isinstance(text, str) or source not in ("driven", "observed"):
                    raise ValueError("chat body is incomplete")
                attachments = validate_image_refs(message.get("attachments"))
                context_refs = validate_durable_context_refs(message.get("context_refs"))
            except (ValueError, SessionProtocolError):
                invalid += 1
                continue
            clean: dict[str, Any] = {"role": role, "text": text}
            if attachments:
                clean_attachments: list[dict[str, Any]] = []
                for item in attachments:
                    availability = artifact_availability(
                        "images", str(item["artifact_ref"]), str(item["sha256"]), int(item["bytes"]),
                    )
                    clean_attachments.append({**item, "availability": availability})
                    if availability != "available":
                        metadata = {
                            "kind": "image", "sha256": item["sha256"], "bytes": item["bytes"],
                            "availability": availability,
                        }
                        if item.get("name"):
                            metadata["name"] = item["name"]
                        unavailable[("image", item["sha256"], item["bytes"], availability)] = metadata
                clean["attachments"] = clean_attachments
            if context_refs:
                clean_context: list[dict[str, Any]] = []
                for item in context_refs:
                    reference = item.get("snapshot_ref") or f"sha256:{item['sha256']}"
                    availability = artifact_availability(
                        "context", str(reference), str(item["sha256"]), int(item["bytes"]),
                    )
                    clean_context.append({**item, "availability": availability})
                    if availability != "available":
                        metadata = {
                            "kind": item["kind"], "sha256": item["sha256"], "bytes": item["bytes"],
                            "availability": availability,
                        }
                        unavailable[(item["kind"], item["sha256"], item["bytes"], availability)] = metadata
                clean["context_refs"] = clean_context
            messages.append(clean)
        expired = tuple(unavailable[key] for key in sorted(unavailable))
        return _DurableContinuationHistory(tuple(messages), invalid, expired)

    @staticmethod
    def _retained_context_ids(
        history: _DurableContinuationHistory,
        retained_message_count: int,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Return only payload/revision IDs for the exact newest message suffix placed in context."""

        if retained_message_count <= 0:
            return (), ()
        payload_ids = history.ordered_payload_ids[-retained_message_count:]
        associations = history.revision_ids_by_payload[-retained_message_count:]
        return payload_ids, tuple(revision_id for revision_id in associations if revision_id is not None)

    @staticmethod
    def _profile_event_max_turns(profile_body: Any, engine: str) -> int | None:
        """Read durable max_turns; cap legacy Claude values at the current ceiling."""

        if not isinstance(profile_body, Mapping):
            return None
        effective = profile_body.get("effective")
        value = effective.get("max_turns") if isinstance(effective, Mapping) else None
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            return None
        return min(value, _CLAUDE_MAX_TURNS_CEILING) if engine == "claude" else value

    def _durable_max_turns(self, agent_run_id: str, engine: str) -> int | None:
        """Recover max_turns from T6 profile/point; legacy Claude legs use the documented default."""

        from ... import db

        row = db.fetch_one(
            "SELECT body FROM agent_events WHERE agent_run_id = ? AND event_kind = 'profile' "
            "AND marker = 'point' AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY sequence_no DESC LIMIT 1",
            (agent_run_id,),
        )
        try:
            body = json.loads(row[0]) if row and isinstance(row[0], str) else None
        except ValueError:
            body = None
        selected = self._profile_event_max_turns(body, engine)
        return selected if selected is not None \
            else _CLAUDE_DEFAULT_MAX_TURNS if engine == "claude" else None

    @staticmethod
    def _durable_effective_profile(agent_run_id: str) -> dict[str, Any] | None:
        """Read the latest effective profile from one run's mandatory profile/point event."""

        from ... import db

        row = db.fetch_one(
            "SELECT body FROM agent_events WHERE agent_run_id = ? AND event_kind = 'profile' "
            "AND marker = 'point' AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY sequence_no DESC LIMIT 1",
            (agent_run_id,),
        )
        try:
            body = json.loads(row[0]) if row and isinstance(row[0], str) else None
        except ValueError:
            return None
        effective = body.get("effective") if isinstance(body, Mapping) else None
        return dict(effective) if isinstance(effective, Mapping) else None

    def _resume_lock_for_run(self, agent_run_id: str) -> threading.RLock | None:
        """Return the stable admission lock for the run's C1 conversation."""

        from ... import db

        row = db.fetch_one(
            "SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0",
            (agent_run_id,),
        )
        if row is None or not row[0]:
            return None
        session_id = str(row[0])
        with self._resume_locks_guard:
            return self._resume_locks.setdefault(session_id, threading.RLock())

    def _validate_continuation_predecessor(
        self,
        session_id: str,
        agent_run_id: str,
    ) -> dict[str, Any] | None:
        """Require one latest terminal driven leg before profile-switch successor work or records."""

        from ... import db

        row = db.fetch_one(
            "SELECT s.controller FROM agent_runs r JOIN agent_sessions s ON s.id = r.session_id "
            "WHERE r.id = ? AND r.session_id = ? AND r.is_test = 0 AND s.is_test = 0",
            (agent_run_id, session_id),
        )
        if row is None or row[0] != "kaizen":
            return {
                "status": "DENIED", "code": "DENIED_SESSION_IDENTITY_MISMATCH",
                "required_action": "refresh conversation history and select its latest driven run",
            }
        latest = db.fetch_one(
            "SELECT id FROM agent_runs WHERE session_id = ? AND is_test = 0 "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (session_id,),
        )
        if latest is None or str(latest[0]) != agent_run_id:
            return {
                "status": "DENIED", "code": "DENIED_CONTINUATION_NOT_LATEST",
                "required_action": "refresh conversation history and continue only its latest run",
            }
        reduced = self._safe_reduce(agent_run_id)
        if reduced is None:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_IDENTITY_MISMATCH",
                "required_action": "refresh conversation history and select its latest driven run",
            }
        with self._driven_lock:
            live = next((item for item in self._driven.values() if item.session_id == session_id), None)
            if live is not None and (
                live.agent_run_id != agent_run_id or live.turn_state != TURN_IDLE
            ):
                return {
                    "status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                    "required_action": "finish or close the current turn before changing its provider profile",
                }
        if not reduced.get("terminal") and live is None:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                "required_action": "wait for daemon recovery before changing this conversation profile",
            }
        return None

