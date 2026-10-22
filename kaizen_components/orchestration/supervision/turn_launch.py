"""SupervisorTurnLaunchPart implementation fragment."""

from __future__ import annotations

from typing import Any, Mapping, TYPE_CHECKING

from kaizen_components.language_text import word
from ..session_receipts import turn_request_sha256
from ..supervisor_core import (
    KaizenDenied,
    MaterializedTurn,
    TURN_TERMINAL,
    _SOURCE_WRITER_MODES,
    compose_governed_prompt,
    run_driven_turn,
    threading,
    time,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession, TurnReservation
    from kaizen_components.orchestration.writer_lease_support import WriterClaim
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


#: A receipt refusal reaching the launch path means a racer owns this request's one durable effect.
#: The conversation itself is healthy, so these two codes roll the turn back to idle rather than
#: terminalizing the run the winner is about to answer on.
RECEIPT_CONFLICT_CODES = ("DENIED_CLIENT_REQUEST_IN_PROGRESS", "DENIED_CLIENT_REQUEST_REPLAYED")


class SupervisorTurnLaunchPart(SupervisorShared):
    def _settle_prelaunch_interrupt(self, session: DrivenSession) -> None:
        """The reserved turn rolled back before launch; settle an accepted interrupt truthfully
        so it neither lingers set nor cancels a later unrelated turn."""
        settle = getattr(session.adapter, "settle_interrupt_gate", None)
        if not callable(settle):
            return
        try:
            if settle():
                self.log(
                    f"pre-launch interrupt settled with its rolled-back turn ({session.agent_run_id})",
                )
        except Exception:  # noqa: BLE001 (settling is bookkeeping; the denial still returns)
            pass

    def _reserve_driven_turn(
        self,
        session: DrivenSession,
        *,
        owned_claim: WriterClaim | None = None,
    ) -> tuple[TurnReservation | None, WriterClaim | None, dict[str, Any] | None]:
        """Return (reservation, request-owned writer claim, denial): reserve state first, bind only this request's claim, and refuse an idle source session that retained a prior writer token."""

        reservation, state_denial = session.reserve_turn()
        if state_denial is not None:
            return None, None, self._turn_denial(session, state_denial)
        assert reservation is not None
        # Interrupts are accepted the moment the state is running; open the pre-launch gate so an
        # interrupt landing anywhere in the reservation-to-start_turn span survives (or settles).
        self._open_interrupt_gate(session.adapter)

        if session.permission_mode not in _SOURCE_WRITER_MODES:
            return reservation, None, None

        token = session.writer_claim_token
        if owned_claim is None:
            # An idle source-capable session must never carry a prior request's token. Refuse instead of
            # verifying/borrowing it; this is the claim-borrow race's fail-closed boundary.
            if token is not None:
                session.rollback_turn(reservation)
                self._settle_prelaunch_interrupt(session)
                self._writer_lease.require_recovery("idle driven session retained another request's claim")
                return None, None, self._writer_lease.recovery_denial()
            request_claim, writer_denial = self._acquire_writer_claim(
                session.permission_mode, session_id=session.session_id,
                agent_run_id=session.agent_run_id,
            )
            if writer_denial is not None:
                session.rollback_turn(reservation)
                self._settle_prelaunch_interrupt(session)
                return None, None, writer_denial
            if request_claim is None:  # defensive: acquire returns exactly one of claim/denial
                session.rollback_turn(reservation)
                self._settle_prelaunch_interrupt(session)
                return None, None, self._writer_lease.recovery_denial()
            session.set_writer_claim(request_claim.claim_id)
        elif token != owned_claim.claim_id:
            session.rollback_turn(reservation)
            self._settle_prelaunch_interrupt(session)
            self._writer_lease.require_recovery("preowned writer claim was not bound to its request session")
            return None, None, self._writer_lease.recovery_denial()
        else:
            request_claim = owned_claim

        writer_denial = self._writer_lease.verify(
            request_claim.claim_id, agent_run_id=session.agent_run_id,
        )
        if writer_denial is not None:
            return reservation, request_claim, self._cancel_reserved_turn(
                session, reservation, request_claim, writer_denial,
            )
        child_denial = self._track_current_adapter_child(session)
        if child_denial is not None:
            return reservation, request_claim, self._cancel_reserved_turn(
                session, reservation, request_claim, child_denial,
            )
        return reservation, request_claim, None

    def _cancel_reserved_turn(
        self,
        session: DrivenSession,
        reservation: TurnReservation,
        request_claim: WriterClaim | None,
        denial: Mapping[str, Any],
        *,
        workflow_relaunch_latch_id: str | None = None,
        workflow_relaunch_uncertain: bool = False,
    ) -> dict[str, Any]:
        """Undo a prelaunch request exactly; uncertainty terminalizes and retains recovery."""

        from ..adapters import TurnResult

        attachments_cleared = self._clear_adapter_attachments(session.adapter)
        relaunch_cleared = not workflow_relaunch_uncertain and (
            workflow_relaunch_latch_id is None or self._cancel_workflow_relaunch(session, workflow_relaunch_latch_id)
        )
        claim_released = True
        claim_cleared = True
        if request_claim is not None:
            claim_released = self._release_claim(request_claim.claim_id)
            if claim_released:
                claim_cleared = session.clear_writer_claim(request_claim.claim_id)
        rolled_back = claim_released and claim_cleared and attachments_cleared and relaunch_cleared \
            and session.rollback_turn(reservation)
        if not rolled_back:
            termination_proven = self._kill_adapter_proven(session.adapter)
            session.mark_terminal()
            self._finalize_driven(
                session.agent_run_id, "failed",
                TurnResult("FAILED", error_code="DENIED_WORKSPACE_RECOVERY_REQUIRED", fatal=True).as_dict(),
                termination_proven=termination_proven,
            )
            return {**self._writer_lease.recovery_denial(), "agent_run_id": session.agent_run_id,
                    "turn_state": TURN_TERMINAL}
        # An interrupt accepted while this turn was reserved has nothing left to cancel; settle it
        # truthfully with the rollback so it cannot cancel a later turn.
        self._settle_prelaunch_interrupt(session)
        return dict(denial)

    def _launch_driven_turn(
        self,
        session: DrivenSession,
        prompt: str,
        adapter_prompt: str | None = None,
        *,
        materialized: MaterializedTurn | None = None,
        adapter_prompt_is_final: bool = False,
        turn_reserved: bool = False,
        reservation: TurnReservation | None = None,
        request_claim: WriterClaim | None = None,
        owned_claim: WriterClaim | None = None,
        attachments_prepared: bool = False,
        workflow_relaunch_latch_id: str | None = None,
        client_request_id: str | None = None,
        receipt_claimed: bool = False,
    ) -> dict[str, Any]:
        """Persist the raw user prompt and launch its adapter worker; either consume the supplied pre-reserved reservation/claims/prepared attachments or reserve/stage them here, while adapter_prompt is the model-only continuation text."""

        # The same turn:<agent_run_id> scope the _handle_session_turn entry uses, so the
        # composer status strip sees one continuous per-run step trail from envelope through backend.
        run_scope = f"turn:{session.agent_run_id}"
        if not turn_reserved:
            reservation, request_claim, reservation_denial = self._reserve_driven_turn(
                session, owned_claim=owned_claim,
            )
            if reservation_denial is not None:
                return reservation_denial
        if reservation is None:
            return self._writer_lease.recovery_denial()
        # The accepted prompt is durable before the worker can call the model. The adapter receives the
        # original text; only persistence substitutes a placeholder when the redaction gate requires it.
        turn_artifacts = materialized or MaterializedTurn()
        if not attachments_prepared:
            worker_started = self._stage_start(run_scope, "worker-open")
            attachment_denial = self._stage_adapter_attachments(session.adapter, turn_artifacts.attachments)
            if attachment_denial is not None:
                self._stage_finish(run_scope, "worker-open", worker_started, attachment_denial.get("code"))
                return self._cancel_reserved_turn(
                    session,
                    reservation,
                    request_claim,
                    attachment_denial,
                    workflow_relaunch_latch_id=workflow_relaunch_latch_id,
                )
            self._stage_finish(run_scope, "worker-open", worker_started, "OK")
        if not session.commit_turn(reservation):
            return self._cancel_reserved_turn(
                session,
                reservation,
                request_claim,
                {
                    "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.restart_daemon_retrying_turn'),
                },
                workflow_relaunch_latch_id=workflow_relaunch_latch_id,
            )
        if turn_artifacts.attachments:
            try:
                self._artifact_cache.add_image_reference(
                    [item["artifact_ref"] for item in turn_artifacts.attachments], session.session_id,
                )
            except Exception as error:  # noqa: BLE001 (committed turn must terminalize truthfully)
                self._clear_adapter_attachments(session.adapter)
                if bool(getattr(error, "rollback_unproven", False)):
                    self._writer_lease.require_recovery("image retention metadata rollback was unproven")
                raise
        # A turn's initial authoritative record effect is this user chat_message, so its
        # receipt claim commits in the SAME transaction, before the worker below can submit anything
        # to the vendor. ``receipt_claimed`` is set by session/start and by the resume path, which
        # already claimed the request alongside their session/run; claiming again would refuse their own turn.
        try:
            self._record_chat_message(
                session.agent_run_id, "user", prompt,
                correlation_id=client_request_id,
                attachments=turn_artifacts.attachments, context_refs=turn_artifacts.context_refs,
                session_id=session.session_id,
                receipt=None if receipt_claimed or not client_request_id else {
                    "client_request_id": client_request_id,
                    "request_sha256": turn_request_sha256(session.session_id, prompt),
                },
            )
        except KaizenDenied as denied:
            if denied.code not in RECEIPT_CONFLICT_CODES:
                raise
            # The claim lost to a racer, so the chat_message rolled back with it and this turn produced
            # nothing. The conversation itself is healthy (the winner owns the effect) so return it
            # to idle rather than terminalizing a run that is about to answer someone.
            from ..adapters import TurnResult

            if request_claim is not None and self._release_claim(request_claim.claim_id):
                session.clear_writer_claim(request_claim.claim_id)
            self._clear_adapter_attachments(session.adapter)
            session.finish_turn(TurnResult("CANCELED", error_code=denied.code, fatal=False))
            return {**denied.payload(), "agent_run_id": session.agent_run_id,
                    "turn_state": session.turn_state}
        compose_started = self._stage_start(run_scope, "prompt-compose")
        model_prompt = (
            adapter_prompt
            if adapter_prompt is not None and adapter_prompt_is_final
            else compose_governed_prompt(
                adapter_prompt if adapter_prompt is not None else prompt,
                turn_artifacts.runtime_context,
            )
        )
        self._stage_finish(run_scope, "prompt-compose", compose_started, "OK")

        def record_assistant(result: Any) -> Any:
            """Records the assistant chat_message with redaction-safe placeholder substitution + first-writer-wins vendor-root persistence; returns a TurnResult carrying the safe (possibly substituted) text."""
            from ..adapters import TurnResult

            stream_turn_id = session.complete_delta_turn()
            safe_text = self._record_chat_message(
                session.agent_run_id,
                "assistant",
                str(result.final_text),
                turn_id=result.vendor_turn_id,
                correlation_id=stream_turn_id or result.vendor_turn_id,
            )
            # Durable vendor resume key (continuation across daemon restarts): first-writer-wins on the
            # session row; bookkeeping only, never fails the turn.
            vendor_root = getattr(session.adapter, "vendor_session_id", None)
            if vendor_root:
                try:
                    from ...session_record_store.records_and_timeline import set_vendor_session_root

                    set_vendor_session_root(session.session_id, str(vendor_root))
                except Exception as error:  # noqa: BLE001 (bookkeeping must not affect the turn)
                    self.log(f"vendor-root persistence failed ({session.session_id}): {type(error).__name__}")
            return TurnResult(
                status=result.status,
                vendor_turn_id=result.vendor_turn_id,
                final_text=safe_text,
                error_code=result.error_code,
                fatal=result.fatal,
                thinking_text=getattr(result, "thinking_text", None),
            )

        def record_partial(result: Any) -> None:
            """Persist an interrupted/failed turn's accumulated partial reply durably."""
            stream_turn_id = session.complete_delta_turn()
            self._record_chat_message(
                session.agent_run_id,
                "assistant",
                str(result.partial_text),
                turn_id=result.vendor_turn_id,
                correlation_id=stream_turn_id or result.vendor_turn_id,
            )

        def turn_finally(driven: DrivenSession, result: Any, termination_proven: bool) -> bool:
            """Clear one consumed relaunch correlation before releasing the ordinary turn lease."""

            if getattr(result, "status", None) == "OK":
                self._record_completed_workflow_relaunch_proof(driven)
            driven.clear_workflow_relaunch()
            # A governed turn links to its task ledger (one task ledger row per turn, engine-written).
            from ..governed_mode import record_turn_ledger

            record_turn_ledger(
                driven.session_id, driven.agent_run_id,
                getattr(result, "vendor_turn_id", None),
                str(getattr(result, "status", "UNKNOWN")), self.log,
            )
            return self._writer_turn_finally(driven, result, termination_proven)

        # Bracket the worker's actual model generation so the strip advances off backend-dispatch
        # the instant the backend is handed the prompt, and lands a terminal generation label when output
        # is complete. The timer is captured on start and consumed on finish; both run on the worker thread.
        generation_timer: dict[str, float] = {}

        def generation_start() -> None:
            generation_timer["started"] = self._stage_start(run_scope, "generation")

        def generation_finish(code: str) -> None:
            started = generation_timer.pop("started", None)
            if started is None:
                started = time.perf_counter()
            self._stage_finish(run_scope, "generation", started, code)

        thread = threading.Thread(
            target=run_driven_turn,
            args=(session, session.adapter, model_prompt),
            kwargs={
                "finalize": lambda conclusion, result, termination_proven,
                rid=session.agent_run_id: self._finalize_driven(
                    rid, conclusion, result, termination_proven=termination_proven
                ),
                "record_assistant": record_assistant,
                "record_partial": record_partial,
                "turn_finally": turn_finally,
                "generation": (generation_start, generation_finish),
                "logger": self.log,
            },
            name=f"driven-turn-{session.agent_run_id}",
            daemon=True,
        )
        session.thread = thread
        # Backend request dispatch: starting the worker thread is the synchronous hand-off to the model
        # backend; the turn thread streams events and the finalization stage lands from _finalize_driven.
        dispatch_started = self._stage_start(run_scope, "backend-dispatch")
        try:
            thread.start()
        except Exception:
            self._stage_finish(run_scope, "backend-dispatch", dispatch_started, "ERROR_SESSION_TURN")
            session.mark_terminal()
            raise
        self._stage_finish(run_scope, "backend-dispatch", dispatch_started, "OK")
        with session.lock:
            turn_state = session.state
            turn_result = session.result
        if turn_state == TURN_TERMINAL:
            return {
                "status": "ERROR",
                "code": str(getattr(turn_result, "error_code", None) or "ERROR_SESSION_TURN"),
                "agent_run_id": session.agent_run_id,
                "turn_state": turn_state,
                **({"client_request_id": client_request_id} if client_request_id else {}),
            }
        return {"status": "OK", "agent_run_id": session.agent_run_id, "turn_state": turn_state,
                **({"client_request_id": client_request_id} if client_request_id else {})}

    _ORPHAN_FINALIZE_SUMMARY = "orphan-sweep force-finalize: owning daemon dead"

