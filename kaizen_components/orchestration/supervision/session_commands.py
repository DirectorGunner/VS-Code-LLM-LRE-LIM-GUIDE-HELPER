"""SupervisorSessionCommandsPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word

from .turn_launch import RECEIPT_CONFLICT_CODES
from . import vendor_runtime

from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    Path,
    TURN_TERMINAL,
    _LOOPBACK_RESPONSE_BUDGET,
    _SESSION_ID_MAX_BYTES,
    build_session_list,
    normalize_engine,
    session_receipts,
    threading,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorSessionCommandsPart(SupervisorShared):
    def _not_live_session_denial(self, agent_run_id: str) -> dict[str, Any]:
        # Liveness truth is the in-process registry; a run identity not
        # registered here has no live conversation on this daemon.
        return {"status": "DENIED", "code": "DENIED_AGENT_RUN_NOT_DRIVEN",
                "agent_run_id": agent_run_id,
                "required_action": word('daemon.session_remedy.not_live')}

    def _handle_session_turn(self, args: dict[str, Any]) -> dict[str, Any]:
        # Bracket the deterministic driven-turn steps under scope turn:<agent_run_id> so the
        # composer status strip shows every backend action for the selected model as it happens. The
        # scope carries the caller-supplied run id (bounded/sanitized upstream by loopback framing);
        # an invalid id is denied below but its envelope-validation step still records truthfully.
        run_scope = f"turn:{args.get('agent_run_id')}"
        envelope_started = self._stage_start(run_scope, "envelope")
        denial = self.validate_turn_request(args)
        if denial is not None:
            self._stage_finish(run_scope, "envelope", envelope_started, denial.get("code"))
            return denial
        self._stage_finish(run_scope, "envelope", envelope_started, "OK")
        agent_run_id = str(args["agent_run_id"])
        run_scope = f"turn:{agent_run_id}"
        # Replay pre-check: a settled receipt short-circuits before anything is reserved,
        # materialized, or staged. This is an optimisation for the observable case (a client that lost
        # the response and resubmitted), never the guarantee, exactly-once is enforced inside the
        # claim transaction that commits with the user chat_message.
        client_request_id = args.get("client_request_id")
        requested_session_id = args.get("session_id")
        if client_request_id and isinstance(requested_session_id, str) and requested_session_id:
            replay = session_receipts.replay_outcome(
                str(client_request_id),
                session_receipts.turn_request_sha256(requested_session_id, str(args["prompt"])),
            )
            if replay is not None:
                if replay.get("status") == "DENIED":
                    return replay
                return {"status": "OK", "replayed": True,
                        "session_id": replay["session_id"], "turn_id": replay["turn_id"],
                        "model_execution_id": replay["model_execution_id"],
                        "client_request_id": client_request_id,
                        "receipt_state": replay["state"],
                        **({"code": replay["response_code"]} if replay.get("response_code") else {})}
        session = self._get_driven(agent_run_id)
        if session is None:
            # Conversation continuation: a run this daemon does not hold live may be the latest leg of
            # a restart-orphaned conversation, rehydrate it as a NEW linked run under the same session.
            resume_lock = self._resume_lock_for_run(agent_run_id)
            if resume_lock is None:
                return self._not_live_session_denial(agent_run_id)
            # The second caller waits through the first caller's latest-check, new run creation, and live
            # registration. Its own re-check then sees an older leg and cannot fork the conversation.
            with resume_lock:
                resumed = self._resume_driven_conversation(
                    agent_run_id, str(args["prompt"]), request_args=args,
                )
            if resumed is not None:
                return resumed
            return self._not_live_session_denial(agent_run_id)
        if (args.get("attachments") or args.get("context_refs")) and session.policy_snapshot is None:
            return {"status": "DENIED", "code": "DENIED_CONTEXT_POLICY",
                    "required_action": word('daemon.session_remedy.snapshot_required')}
        reservation, request_claim, reservation_denial = self._reserve_driven_turn(session)
        if reservation_denial is not None:
            return reservation_denial
        assert reservation is not None
        context_started = self._stage_start(run_scope, "context")
        try:
            materialized, artifact_denial = self._materialize_request_artifacts(
                engine=session.engine, snapshot=session.policy_snapshot,
                scope_id=session.session_id, args=args,
                image_enabled=session.image_attachments, context_enabled=session.governed_context,
            )
        except Exception:  # noqa: BLE001 (pre-launch artifact faults restore the reserved turn)
            self._stage_finish(run_scope, "context", context_started, "DENIED_CONTEXT_INVALID")
            return self._cancel_reserved_turn(session, reservation, request_claim, {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": word('daemon.session_remedy.context_retry'),
            })
        if artifact_denial is not None:
            self._stage_finish(run_scope, "context", context_started, artifact_denial.get("code"))
            return self._cancel_reserved_turn(session, reservation, request_claim, artifact_denial)
        if materialized is None:
            self._stage_finish(run_scope, "context", context_started, "DENIED_CONTEXT_INVALID")
            return self._cancel_reserved_turn(session, reservation, request_claim, {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": word('daemon.session_remedy.context_retry'),
            })
        self._stage_finish(run_scope, "context", context_started, "OK")
        try:
            launched = self._launch_driven_turn(
                session, str(args["prompt"]), materialized=materialized,
                turn_reserved=True, reservation=reservation, request_claim=request_claim,
                client_request_id=client_request_id,
            )
            launched_code = str(launched.get("code") or "")
            if launched_code in RECEIPT_CONFLICT_CODES:
                # A racer owns this receipt. Settling it here would terminalize THEIR claim, which is
                # the one live effect, settle only a receipt this request actually claimed.
                return launched
            session_receipts.settle(
                client_request_id,
                state="accepted" if launched.get("status") == "OK" else "terminal",
                session_id=session.session_id,
                turn_id=launched.get("turn_id"),
                model_execution_id=launched.get("model_execution_id"),
                response_code="OK" if launched.get("status") == "OK" else (launched_code or "DENIED_TURN"),
            )
            return launched
        except Exception as error:  # noqa: BLE001 (an accepted turn cannot leave a dangling run)
            session_receipts.settle(
                client_request_id, state="terminal", session_id=session.session_id,
                response_code="ERROR_SESSION_TURN",
            )
            self.log(f"driven turn launch failed ({agent_run_id}): {type(error).__name__}")
            session.mark_terminal()
            self._clear_adapter_attachments(session.adapter)
            termination_proven = self._kill_adapter_proven(session.adapter)
            if session.thread is not None and session.thread is not threading.current_thread():
                session.thread.join(timeout=2.0)
                termination_proven = termination_proven and not session.thread.is_alive()
            recovery_required = self._writer_lease.recovery_required
            terminal_code = "DENIED_WORKSPACE_RECOVERY_REQUIRED" if recovery_required \
                else "ERROR_SESSION_TURN"
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": terminal_code, "fatal": True,
            }, termination_proven=termination_proven)
            if not termination_proven or recovery_required or self._writer_lease.recovery_required:
                return {
                    **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                    "killed": termination_proven, "turn_state": TURN_TERMINAL,
                }
            return {"status": "ERROR", "code": "ERROR_SESSION_TURN", "agent_run_id": agent_run_id,
                    "turn_state": TURN_TERMINAL,
                    "required_action": word('daemon.session_remedy.turn_failed')}

    def _handle_session_close(self, args: dict[str, Any]) -> dict[str, Any]:
        denial = self.validate_close_request(args)
        if denial is not None:
            return denial
        agent_run_id = str(args["agent_run_id"])
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._not_live_session_denial(agent_run_id)
        refusal = session.begin_close()
        if refusal is not None:
            return {"status": "DENIED", "code": refusal, "agent_run_id": agent_run_id,
                    "turn_state": session.turn_state,
                    "required_action": word('daemon.session_remedy.close_busy', interrupt=word('daemon.session.interrupt'), kill=word('daemon.session.kill'))}
        closed: Any = None
        try:
            closed = session.adapter.close()
        except Exception as error:  # noqa: BLE001 (kill below is the final proof attempt)
            self.log(f"driven close failed ({agent_run_id}): {type(error).__name__}")
        close_acknowledged = (
            isinstance(closed, Mapping) and closed.get("status") == "OK" and closed.get("closed") is True
        )
        termination_proven = self._close_adapter_proven(session, closed)
        killed = False
        if not termination_proven:
            killed = self._kill_adapter_proven(session.adapter)
            termination_proven = killed
        if session.thread is not None and session.thread is not threading.current_thread():
            session.thread.join(timeout=2.0)
            termination_proven = termination_proven and not session.thread.is_alive()
        if not termination_proven:
            self._writer_lease.require_recovery("session close could not prove adapter termination")
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": "DENIED_WORKSPACE_RECOVERY_REQUIRED", "fatal": True,
            }, termination_proven=False)
            return {
                **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                "closed": False, "killed": False, "terminal": True, "turn_state": TURN_TERMINAL,
            }
        if not close_acknowledged:
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": "ERROR_SESSION_CLOSE", "fatal": True,
            }, termination_proven=True)
            return {"status": "ERROR", "code": "ERROR_SESSION_CLOSE", "agent_run_id": agent_run_id,
                    "closed": False, "killed": killed, "terminal": True, "turn_state": TURN_TERMINAL,
                    "required_action": word('daemon.session_remedy.close_failed')}
        with session.lock:
            result = session.result.as_dict() if session.result is not None else {"status": "OK"}
        self._finalize_driven(agent_run_id, "success", result, termination_proven=True)
        return {"status": "OK", "agent_run_id": agent_run_id, "closed": True, "killed": killed,
                "terminal": True, "turn_state": TURN_TERMINAL}

    def _handle_session_govern(self, args: dict[str, Any]) -> dict[str, Any]:
        """Route one governed SAVMI action (start|status|close) to the deterministic record layer.

        The engine, not the model, writes the task scope record, the per-turn task ledger rows, and the
        verification go/no-go. Free chat carries no binding and is untouched by every branch here.
        """
        from ..governed_mode import govern_close, govern_start, govern_status

        action = args.get("action") if isinstance(args, Mapping) else None
        if action == "start":
            return govern_start(args, get_driven=self._get_driven)
        if action == "status":
            return govern_status(args, get_driven=self._get_driven)
        if action == "close":
            return govern_close(args, get_driven=self._get_driven)
        return {"status": "DENIED", "code": "DENIED_GOVERNED_FIELDS",
                "required_action": word('runtime.orchestration.supervision.required_action.provide_action_start_status')}

    def _handle_session_rating(self, args: dict[str, Any]) -> dict[str, Any]:
        """Atomically set or clear one durable thread's owner review."""

        if not isinstance(args, Mapping) or set(args) != {"session_id", "rating"}:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_RATING_FIELDS_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.provide_exactly_session_id_rating'),
            }
        session_id = args.get("session_id")
        try:
            session_id_bytes = len(session_id.encode("utf-8")) if isinstance(session_id, str) else 0
        except UnicodeEncodeError:
            session_id_bytes = _SESSION_ID_MAX_BYTES + 1
        if not isinstance(session_id, str) or not session_id.strip() \
                or session_id_bytes > _SESSION_ID_MAX_BYTES:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_RATING_SESSION_INVALID",
                "required_action": word('runtime.orchestration.supervision.required_action.session_id_non_empty', max_bytes=_SESSION_ID_MAX_BYTES),
            }
        rating = args.get("rating")
        if rating is not None and rating not in ("poor", "acceptable", "excellent"):
            return {
                "status": "DENIED", "code": "DENIED_SESSION_RATING_INVALID",
                "required_action": word('runtime.orchestration.supervision.required_action.rating_poor_acceptable_excellent'),
            }

        from ... import db

        def mutate(conn: Any, _attempt: int) -> dict[str, Any]:
            if conn.execute(
                "SELECT 1 FROM kaizen_agent_sessions WHERE id = ?", (session_id,)
            ).fetchone() is None:
                raise KaizenDenied(
                    "DENIED_SESSION_NOT_FOUND",
                    {"session_id": session_id, "required_action": word('runtime.orchestration.supervision.required_action.select_existing_durable_thread')},
                    exit_code=1,
                )
            rating_updated_at = db.now() if rating is not None else None
            conn.execute(
                "UPDATE kaizen_agent_sessions SET user_rating = ?, user_rating_updated_at = ? "
                "WHERE id = ?",
                (rating, rating_updated_at, session_id),
            )
            return {
                "status": "OK", "session_id": session_id, "rating": rating,
                "rating_updated_at": rating_updated_at,
            }

        try:
            return db.write_tx(mutate)
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 (database uncertainty must fail closed)
            self.log(f"session rating persistence failed: {type(error).__name__}")
            return {
                "status": "ERROR", "code": "ERROR_SESSION_RATING_PERSISTENCE",
                "required_action": word('runtime.orchestration.supervision.required_action.restore_database_health_retrying_rating'),
            }

    def _handle_session_prune(self, args: dict[str, Any]) -> dict[str, Any]:
        """Delete one terminal conversation's proven durable ownership closure in one transaction."""

        if not isinstance(args, Mapping) or set(args) != {"session_id"}:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_PRUNE_FIELDS_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.provide_exactly_session_id'),
            }
        session_id = args.get("session_id")
        try:
            session_id_bytes = len(session_id.encode("utf-8")) if isinstance(session_id, str) else 0
        except UnicodeEncodeError:
            session_id_bytes = _SESSION_ID_MAX_BYTES + 1
        if not isinstance(session_id, str) or not session_id or session_id != session_id.strip() \
                or session_id_bytes > _SESSION_ID_MAX_BYTES:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_PRUNE_SESSION_INVALID",
                "required_action": word('runtime.orchestration.supervision.required_action.session_id_trimmed_non', max_bytes=_SESSION_ID_MAX_BYTES),
            }

        with self._resume_locks_guard:
            resume_lock = self._resume_locks.setdefault(session_id, threading.RLock())
        remove_lock = False
        try:
            with resume_lock:
                result = self._handle_session_prune_admitted(session_id)
                remove_lock = result.get("status") == "OK"
                return result
        finally:
            if remove_lock:
                with self._resume_locks_guard:
                    if self._resume_locks.get(session_id) is resume_lock:
                        self._resume_locks.pop(session_id, None)

    def _handle_session_prune_admitted(self, session_id: str) -> dict[str, Any]:
        """Prune after serializing against continuation admission for the exact conversation."""

        with self._driven_lock:
            live_run_ids = sorted(
                run_id for run_id, session in self._driven.items()
                if session.session_id == session_id
            )
        if live_run_ids:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_PRUNE_ACTIVE",
                "session_id": session_id, "agent_run_ids": live_run_ids,
                "required_action": word('runtime.orchestration.supervision.required_action.close_live_conversation_pruning'),
            }

        from ... import db
        from ...session_attachment_operations import prune_session_attachments_conn

        # The closure is the typed session records plus the attachment links pruned
        # above the loop.
        delete_steps: tuple[tuple[str, str, tuple[Any, ...]], ...] = (
            ("user_instructions", "session_id = ?", (session_id,)),
            ("approval_requests", "session_id = ?", (session_id,)),
            # Receipts are part of the conversation's ownership closure: a receipt outliving
            # its pruned session would replay durable identifiers that no longer resolve. Only the
            # session-plane rows of the unified receipt table are deletable (storage trigger).
            ("operation_receipt",
             "session_id = ? AND operation IN ('session/start','session/turn')",
             (session_id,)),
            ("kaizen_agent_sessions", "id = ?", (session_id,)),
        )

        def mutate(conn: Any, _attempt: int) -> dict[str, Any]:
            session = conn.execute(
                "SELECT 1 FROM kaizen_agent_sessions WHERE id = ?", (session_id,),
            ).fetchone()
            if session is None:
                raise KaizenDenied(
                    "DENIED_SESSION_NOT_FOUND",
                    {"session_id": session_id, "required_action": word('runtime.orchestration.supervision.required_action.select_existing_durable_thread')},
                    exit_code=1,
                )
            # Run liveness has exactly one authority, the in-memory driven
            # registry checked before admission.
            # Session attachments are provenance links, never ownership. Remove them before the session
            # envelope while preserving every durable goal, plan, task, execution, and GLLD revision.
            deleted: dict[str, int] = prune_session_attachments_conn(conn, session_id)
            for table, predicate, params in delete_steps:
                row = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {predicate}", params).fetchone()
                deleted[table] = int(row[0] if row else 0)
            if deleted["kaizen_agent_sessions"] != 1:
                raise RuntimeError("session prune ownership changed during transaction")
            for table, predicate, params in delete_steps:
                conn.execute(f"DELETE FROM {table} WHERE {predicate}", params)
                remaining = conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {predicate}", params,
                ).fetchone()
                if remaining is None or int(remaining[0]) != 0:
                    raise RuntimeError("session prune left owned rows")
            return {"status": "OK", "session_id": session_id, "deleted": deleted}

        try:
            result = db.write_tx(mutate)
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 (any uncertainty rolls back the complete closure)
            self.log(f"session prune persistence failed: {type(error).__name__}")
            return {
                "status": "ERROR", "code": "ERROR_SESSION_PRUNE_PERSISTENCE",
                "required_action": word('runtime.orchestration.supervision.required_action.restore_database_health_retrying'),
            }
        return result

    def _handle_session_list(self, args: dict[str, Any]) -> dict[str, Any]:
        """List conversations with batched runs/events/snippets and bounded incremental encoding.

        Delegates the row-shape projection to :func:`history_service.build_session_list` (the single source
        the zero-process CLI session read also uses) so the loopback and CLI JSON row shapes stay byte-identical;
        this method only supplies live driven state and the supervisor-owned helpers/constants.
        """
        from ... import db

        with self._driven_lock:
            # Contract: live state keys by SESSION id, with the in-process
            # run id supplied separately so live conversations stay addressable.
            live_turn_states = {
                session.session_id: session.turn_state for session in self._driven.values()
            }
            live_session_ids = {session.session_id for session in self._driven.values()}
            live_run_id_by_session = {
                session.session_id: run_id for run_id, session in self._driven.items()
            }
        return build_session_list(
            db,
            args,
            live_turn_states=live_turn_states,
            live_session_ids=live_session_ids,
            validate_list_request=self.validate_list_request,
            profile_event_max_turns=self._profile_event_max_turns,
            normalize_engine=normalize_engine,
            response_budget=_LOOPBACK_RESPONSE_BUDGET,
            live_run_id_by_session=live_run_id_by_session,
        )

    def _handle_harness_status(self, args: dict[str, Any]) -> dict[str, Any]:
        """Harness status reused verbatim over loopback (reuse-only: a pure read that never
        ensures or spawns anything; the CLI `manage harness status` read stays the byte-identical
        fallback)."""
        from kaizen_components.denials import KaizenDenied
        from kaizen_components.manage.harness_status import harness_status

        try:
            return harness_status(tuple(args.get("expand") or ()))
        except KaizenDenied as denied:
            return denied.payload()

    def _handle_session_timeline(self, args: dict[str, Any]) -> dict[str, Any]:
        """Serve one session plus its direct and derived provenance links over loopback. Read-only."""
        from types import SimpleNamespace

        from kaizen_components.denials import KaizenDenied
        from kaizen_components.session_record_store.records_and_timeline import session_timeline

        try:
            return session_timeline(SimpleNamespace(session_id=args.get("session_id")))
        except KaizenDenied as denied:
            return denied.payload()

    @staticmethod
    def _response_bytes(payload: Mapping[str, Any]) -> int:
        """Match loopback's ensure-ASCII JSON-Lines encoding, including its trailing newline."""

        return len((json_text(payload) + "\n").encode("utf-8"))

    def _session_has_live_leg(self, session_id: str) -> bool:
        with self._driven_lock:
            return any(live.session_id == session_id for live in self._driven.values())

    def _vendor_runtime_base(self) -> Path:
        """The one directory every vendor runtime root lives directly inside."""

        return (self.repo_root / "runtime" / "orchestration" / "runtime" / "vendor-driving").resolve()

    def _new_vendor_runtime(self, engine: str) -> tuple[Path, dict[str, str]]:
        """Create one workspace-only vendor home/temp root for preflight and real children."""

        return vendor_runtime.new_vendor_runtime(self._vendor_runtime_base(), engine)

    @staticmethod
    def _retire_empty_runtime_base(base: Path) -> None:
        """Remove an empty shared vendor parent while preserving every concurrent child."""

        vendor_runtime.retire_empty_runtime_base(base)

    def _cleanup_vendor_runtime(self, adapter: Any) -> None:
        vendor_runtime.cleanup_vendor_runtime(
            self._vendor_runtime_base(), adapter, self._retire_empty_runtime_base,
        )

    def _vendor_runtime_key(self, adapter: Any) -> str | None:
        """The BOUNDED leaf name of one adapter's vendor runtime, never its absolute path.

        A request record carries no absolute path and ``assert_redacted`` would not catch a
        ``D:\\dev`` one, so the intent stores this leaf and reconstructs the base at recovery time.
        A root that is not a direct child of the base is reported as no key at all rather than as a
        name that would later resolve somewhere else.
        """

        return vendor_runtime.vendor_runtime_key(self._vendor_runtime_base(), adapter)

    def _discard_vendor_runtime_key(self, key: Any) -> bool:
        """Remove one vendor runtime directory named by its leaf key, containment re-proven here.

        The key crossed a process boundary in a database row, so nothing about it is trusted: it must
        be a bounded token with no separator, and the directory it resolves to must still sit directly
        under this workspace's vendor-driving base before anything is removed.
        """

        return vendor_runtime.discard_vendor_runtime_key(
            self._vendor_runtime_base(), key, self._retire_empty_runtime_base,
        )

