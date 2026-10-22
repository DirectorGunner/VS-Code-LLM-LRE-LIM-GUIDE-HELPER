"""SupervisorSessionRequestsPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word

from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    SessionArtifactError,
    SessionProtocolError,
    _Namespace,
    assert_redacted,
    canonical_title,
    json,
    policy,
    session_receipts,
    validate_context_refs,
    validate_image_refs,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession
    from kaizen_components.orchestration.session_artifacts import MaterializedTurn
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorSessionRequestsPart(SupervisorShared):
    @staticmethod
    def _is_profile_continuation_snapshot(value: Any) -> bool:
        """Return true only for a per-run snapshot explicitly minted by profile-switch continuation."""

        try:
            payload = json.loads(value) if isinstance(value, str) and value else {}
        except (TypeError, ValueError):
            return False
        return isinstance(payload, Mapping) and payload.get("profile_continuation") is True

    def _build_session_snapshot(self, engine: str, permission_mode: str) -> policy.PolicySnapshot:
        """Cut the immutable per-session PolicySnapshot. Designated roots come from the mode
        profile's ``designated_write_roots`` (data-root-relative, root-validated at set time) resolved
        against the data root, whose control database holds the profile; rules load from the DB.
        build_policy_snapshot always merges the shipped protected floor and materializes canonical
        forms plus the profile_hash."""
        from ...paths import DATA_ROOT
        from ...session_record_store.mode_profiles import get_mode_profile

        mode_profile = get_mode_profile(permission_mode)
        rel_roots = mode_profile.get("designated_write_roots") or []
        designated = [str((DATA_ROOT / r)) for r in rel_roots]
        rules = policy.load_rules()
        return policy.build_policy_snapshot(
            engine=engine, permission_mode=permission_mode,
            workspace_root=str(self.workspace_root), designated_write_roots=designated, rules=rules,
        )

    def _emit_profile_event(self, agent_run_id: str, requested: dict[str, Any],
                            effective: dict[str, Any], profile_hash: str,
                            *, resume_metadata: Mapping[str, Any] | None = None) -> bool:
        """The profile facts are durable on the kaizen_agent_sessions row (requested_*,
        permission_mode, profile_hash, policy_snapshot) written by session/start.
        Log the point for operators and
        report the durable provenance as present."""
        del requested, resume_metadata
        self.log(
            f"profile point {agent_run_id}: {effective.get('permission_mode')} "
            f"({profile_hash[:12]}) v{policy.PERMISSION_MODE_VERSION}"
        )
        return True

    # --- session request-shape validators (colocated; reused for turn/close/list) ---------------------

    @staticmethod
    def _validate_artifact_refs(args: Mapping[str, Any]) -> dict[str, Any] | None:
        """Validates attachments/context_refs via SessionProtocol validators; None => valid, else structured DENIED (code/field from SessionProtocolError)."""
        try:
            attachments = validate_image_refs(args.get("attachments"))
            context_refs = validate_context_refs(args.get("context_refs"))
        except SessionProtocolError as error:
            return {
                "status": "DENIED", "code": error.code, "field": error.field,
                "required_action": word('daemon.request.references_invalid'),
            }
        return None

    def _materialize_request_artifacts(
        self,
        *,
        engine: str,
        snapshot: policy.PolicySnapshot,
        scope_id: str,
        args: Mapping[str, Any],
        image_enabled: bool,
        context_enabled: bool,
    ) -> tuple[MaterializedTurn | None, dict[str, Any] | None]:
        """Delegates to _session_artifacts.materialize; returns (MaterializedTurn | None, denial | None); an unproven rollback flips the writer lease to recovery-required and returns recovery_denial."""
        try:
            return self._session_artifacts.materialize(
                engine=engine, snapshot=snapshot, scope_id=scope_id,
                attachments=args.get("attachments"), context_refs=args.get("context_refs"),
                image_supported=image_enabled, context_supported=context_enabled,
            ), None
        except SessionArtifactError as error:
            if error.rollback_unproven:
                self._writer_lease.require_recovery("context artifact rollback was unproven")
                return None, self._writer_lease.recovery_denial()
            return None, error.payload()

    @staticmethod
    def _safe_session_title(prompt: str, hint: Any) -> tuple[str | None, dict[str, Any] | None]:
        """Derives canonical title from prompt (dropped if redaction denies); a non-canonical or mismatched hint => DENIED_TITLE_INVALID; returns (title | None, denial | None)."""
        title = canonical_title(prompt)
        if title is not None:
            try:
                assert_redacted({"title": title})
            except KaizenDenied:
                title = None
        if hint is not None and (
            not isinstance(hint, str) or canonical_title(hint) != hint or hint != title
        ):
            return None, {
                "status": "DENIED", "code": "DENIED_TITLE_INVALID", "field": "title",
                "required_action": word('daemon.request.title_invalid'),
            }
        return title, None

    def validate_turn_request(self, args: dict[str, Any]) -> dict[str, Any] | None:
        """session/turn shape: {agent_run_id (str), prompt (non-empty str)}. None ⇒ valid. The op
        handler is ``_handle_session_turn``."""
        if not isinstance(args.get("agent_run_id"), str) or not args["agent_run_id"]:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": word('daemon.request.turn_run_required')}
        prompt = args.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return {"status": "DENIED", "code": "DENIED_PROMPT_INVALID",
                    "required_action": word('daemon.request.turn_prompt_required')}
        request_id_denial = self._validate_client_request_id(args.get("client_request_id"))
        if request_id_denial is not None:
            return request_id_denial
        return self._validate_artifact_refs(args)

    @staticmethod
    def _validate_client_request_id(value: Any) -> dict[str, Any] | None:
        """Accept one bounded ASCII correlation id or an omitted value before any durable write."""

        if value is None:
            return None
        valid = isinstance(value, str) and 1 <= len(value) <= 128 and all(
            char.isascii() and (char.isalnum() or char in "._:-") for char in value
        )
        if valid:
            return None
        return {"status": "DENIED", "code": "DENIED_CLIENT_REQUEST_ID_INVALID",
                "required_action": word('daemon.request.client_request_id_invalid')}

    def validate_close_request(self, args: dict[str, Any]) -> dict[str, Any] | None:
        """session/close shape: {agent_run_id (str)}. None ⇒ valid."""
        if not isinstance(args.get("agent_run_id"), str) or not args["agent_run_id"]:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": word('daemon.request.close_run_required')}
        return None

    def validate_list_request(self, args: dict[str, Any]) -> dict[str, Any] | None:
        """session/list shape: {controller? in kaizen_controlled|externally_controlled, limit? int 1..1000}. None ⇒ valid."""
        controller = args.get("controller")
        if controller is not None and controller not in ("kaizen_controlled", "externally_controlled"):
            return {"status": "DENIED", "code": "DENIED_LIST_CONTROLLER_INVALID", "controller": controller,
                    "required_action": word('daemon.request.list_controller_invalid', kaizen=word('daemon.choice.controller.kaizen_controlled'), external=word('daemon.choice.controller.externally_controlled'))}
        limit = args.get("limit")
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 1000):
            return {"status": "DENIED", "code": "DENIED_LIST_LIMIT_INVALID",
                    "required_action": word('daemon.request.list_limit_invalid')}
        return self._validate_client_request_id(args.get("client_request_id"))

    # --- open/running/idle/terminal lifecycle -------------------------------------------------

    _CHAT_PLACEHOLDERS = {
        "DENIED_CHAT_MESSAGE_REDACTED": "[message omitted: redaction policy]",
        "DENIED_CHAT_MESSAGE_OVERSIZE": "[message omitted: exceeds 1 MiB limit]",
    }

    def _current_turn_chat_message(self, session_id: str, role: str, body: str) -> None:
        """Write one typed message under the session's most recent turn."""

        from ... import db, session_message_records

        message_payload = json.loads(body)
        text = str(message_payload["text"])

        def effect(conn: Any, _attempt: int) -> None:
            row = conn.execute(
                "SELECT id FROM session_turn WHERE session_id = ? "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
            if row is None:
                raise KaizenDenied(
                    "DENIED_SESSION_TURN_REQUIRED",
                    {"session_id": session_id,
                     "required_action": word('runtime.orchestration.supervision.required_action.open_turn_recording_messages')},
                    exit_code=2,
                )
            message = session_message_records.create_session_message_conn(
                conn, session_id=session_id, turn_id=str(row[0]), role=role,
            )
            for offset in range(0, len(text), 16_384):
                session_message_records.append_session_message_text_conn(
                    conn, message["id"], text[offset:offset + 16_384],
                )
            session_message_records.finalize_session_message_conn(
                conn, message["id"], terminal_state="complete",
            )

        db.write_tx(effect)

    def _claimed_chat_event(self, agent_run_id: str, *, session_id: str, receipt: Mapping[str, Any],
                            summary: str, correlation_id: str | None, code: str | None,
                            source_event_id: str | None, body: str) -> None:
        """Commit one chat event and its receipt claim in ONE control transaction.

        The turn's initial authoritative record effect IS this event, so the claim has to ride the same
        transaction: a claim that committed without the event would let a retry read an acceptance the
        transcript never received, and an event without a claim is the duplicate-turn defect itself. A
        rolled-back claim leaves no row, so the placeholder retry below is a clean first attempt.
        """

        def effect(conn: Any) -> tuple[str, str | None, str | None]:
            from ... import session_message_records, session_turn_records

            message = json.loads(body)
            text = str(message["text"])
            turn = session_turn_records.create_session_turn_conn(
                conn,
                session_id=session_id,
                client_request_id=str(receipt["client_request_id"]),
                request_sha256=str(receipt["request_sha256"]),
            )
            user_message = session_message_records.create_session_message_conn(
                conn, session_id=session_id, turn_id=turn["id"], role="user",
            )
            for offset in range(0, len(text), 16_384):
                session_message_records.append_session_message_text_conn(
                    conn, user_message["id"], text[offset:offset + 16_384],
                )
            session_message_records.finalize_session_message_conn(
                conn, user_message["id"], terminal_state="complete",
            )
            return session_id, str(turn["id"]), None

        outcome = session_receipts.claim(
            operation="session/turn",
            client_request_id=str(receipt["client_request_id"]),
            request_sha256=str(receipt["request_sha256"]),
            effect=effect,
        )
        if outcome.get("disposition") == "replay":
            # A racer settled this exact request between the caller's pre-check and this transaction.
            # The event did not run; refuse with the durable identifiers so the caller adopts the
            # existing effect instead of producing a second one.
            raise KaizenDenied(
                "DENIED_CLIENT_REQUEST_REPLAYED",
                {"client_request_id": outcome["client_request_id"], "state": outcome["state"],
                 "session_id": outcome["session_id"], "turn_id": outcome["turn_id"],
                 "model_execution_id": outcome["model_execution_id"],
                 "required_action": word('runtime.orchestration.supervision.required_action.request_already_produced_durable')},
                exit_code=2,
            )

    def _record_chat_message(self, agent_run_id: str, role: str, text: str,
                             *, turn_id: str | None = None, source: str = "driven",
                             source_event_id: str | None = None,
                             correlation_id: str | None = None,
                             attachments: tuple[dict[str, Any], ...] = (),
                             context_refs: tuple[dict[str, Any], ...] = (),
                             receipt: Mapping[str, Any] | None = None,
                             session_id: str | None = None) -> str:
        """Persist one complete message, substituting an explicit safe placeholder on denial.

        Every message lands on the typed conversation plane. The first user
        message of a turn rides its receipt claim in one transaction
        (``_claimed_chat_event``); every other message joins the session's current turn
        directly. Returns the text actually persisted so a later terminal body cannot
        reintroduce rejected content.
        """

        body: dict[str, Any] = {"role": role, "text": text, "source": source}
        if turn_id:
            body["turn_id"] = turn_id
        if attachments:
            body["attachments"] = [dict(item) for item in attachments]
        if context_refs:
            body["context_refs"] = [dict(item) for item in context_refs]
        event_correlation = correlation_id or turn_id
        del source_event_id

        def emit(summary: str, encoded: str, code: str | None = None) -> None:
            if receipt is not None and session_id is not None:
                self._claimed_chat_event(
                    agent_run_id, session_id=session_id, receipt=receipt, summary=summary,
                    correlation_id=event_correlation, code=code,
                    source_event_id=None, body=encoded,
                )
                return
            resolved_session = session_id
            if resolved_session is None:
                live = self._get_driven(agent_run_id)
                resolved_session = getattr(live, "session_id", None)
            if resolved_session is None:
                raise KaizenDenied(
                    "DENIED_SESSION_NOT_FOUND",
                    {"agent_run_id": agent_run_id,
                     "required_action": word('runtime.orchestration.supervision.required_action.record_messages_live_explicitly')},
                    exit_code=2,
                )
            self._current_turn_chat_message(resolved_session, role, encoded)

        try:
            emit(f"{source} {role} message", json_text(body))
            return text
        except KaizenDenied as denied:
            placeholder = self._CHAT_PLACEHOLDERS.get(denied.code)
            if placeholder is None:
                raise
            body["text"] = placeholder
            emit(f"{source} {role} message omitted", json_text(body), denied.code)
            return placeholder

    @staticmethod
    def _clear_adapter_attachments(adapter: Any) -> bool:
        """Return True when clear/set hooks prove the one-turn attachment envelope empty or no hooks exist; return False only when a hook raises."""

        clearer = getattr(adapter, "clear_next_turn_artifacts", None)
        setter = getattr(adapter, "set_next_turn_artifacts", None)
        try:
            if callable(clearer):
                clearer()
                return True
            if callable(setter):
                setter([])
                return True
        except Exception:
            return False
        return True

    def _stage_adapter_attachments(
        self,
        adapter: Any,
        attachments: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Stage one attachment envelope or fail closed and clear it.

        Adapter staging refs must be content-addressed and reclaimed by its clear/session teardown contract,
        including refs created before a later item fails.
        """

        if not self._clear_adapter_attachments(adapter):
            return {"status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.restart_provider_runtime_retrying')}
        if not attachments:
            return None
        stager = getattr(adapter, "stage_attachment", None)
        setter = getattr(adapter, "set_next_turn_artifacts", None)
        if not callable(stager) or not callable(setter):
            return {"status": "DENIED", "code": "DENIED_ATTACHMENT_UNSUPPORTED",
                    "required_action": word('runtime.orchestration.supervision.required_action.refresh_capabilities_use_engine')}
        staged: list[dict[str, Any]] = []
        try:
            for item in attachments:
                content = self._artifact_cache.read(
                    "images", str(item["artifact_ref"]),
                    expected_sha256=str(item["sha256"]), expected_bytes=int(item["bytes"]),
                )
                worker_ref = stager(content, media_type=str(item["media_type"]))
                staged.append({"worker_ref": worker_ref})
            setter(staged)
            return None
        except Exception as error:  # noqa: BLE001 (cache/worker staging fails closed before provider call)
            if not self._clear_adapter_attachments(adapter):
                return {"status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                        "required_action": word('runtime.orchestration.supervision.required_action.restart_provider_runtime_retrying')}
            code = getattr(error, "code", "DENIED_ATTACHMENT_INVALID")
            return {"status": "DENIED", "code": str(code),
                    "required_action": word('runtime.orchestration.supervision.required_action.remove_invalid_image_retry')}

    @staticmethod
    def _turn_denial(session: DrivenSession, denial: str) -> dict[str, Any]:
        action = word('runtime.orchestration.supervision.required_action.wait_active_turn_become') if denial == "DENIED_TURN_IN_PROGRESS" \
            else word('runtime.orchestration.supervision.required_action.start_new_conversation')
        return {"status": "DENIED", "code": denial, "agent_run_id": session.agent_run_id,
                "turn_state": session.turn_state, "required_action": action}

    @staticmethod
    def _open_interrupt_gate(adapter: Any) -> None:
        """A session/interrupt is accepted from reservation time; adapters exposing the gate bind
        such an interrupt to the reserved turn so their per-turn hygiene clear cannot erase it."""
        gate = getattr(adapter, "open_interrupt_gate", None)
        if callable(gate):
            try:
                gate()
            except Exception:  # noqa: BLE001 (gate bookkeeping must not fail the turn path)
                pass

