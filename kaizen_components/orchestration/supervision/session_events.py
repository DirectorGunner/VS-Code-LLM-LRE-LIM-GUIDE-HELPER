"""SupervisorSessionEventsPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    DrivenSession,
    TURN_IDLE,
    TURN_RUNNING,
    TURN_TERMINAL,
    _SHUTDOWN_DRIVEN_JOIN_SECONDS,
    threading,
    time,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorSessionEventsPart(SupervisorShared):
    """The generic agent-event stream is retired; session/events is a typed
    denial at the router. This part keeps the live-session control surface only:
    steer, interrupt, kill, and driven teardown."""

    def _driven_turn_state(self, agent_run_id: str, terminal: bool | None = None) -> str:
        session = self._get_driven(agent_run_id)
        if session is not None:
            return session.turn_state
        if terminal is None:
            terminal, _ = self._driven_terminal(agent_run_id)
        return TURN_TERMINAL if terminal else TURN_IDLE

    def _driven_terminal(self, agent_run_id: str) -> tuple[bool, str | None]:
        """Terminal state from the live registry: a registered session answers from its
        own turn state; a deregistered run is terminal by construction (teardown only
        deregisters after finalization)."""
        session = self._get_driven(agent_run_id)
        if session is None:
            return True, None
        terminal = session.turn_state == TURN_TERMINAL
        return terminal, ("closed" if terminal else None)

    def _conversation_run_controller(self, agent_run_id: str) -> str | None:
        """Return the public conversation controller for a live run, else None. The
        durable classification authority is kaizen_agent_sessions.controller; a run identity
        not in the live registry has no addressable conversation surface here."""
        with self._driven_lock:
            if agent_run_id in self._driven:
                return "driven"
        return None

    def _get_driven(self, agent_run_id: str) -> Any:
        with self._driven_lock:
            return self._driven.get(agent_run_id)

    def _handle_session_steer(self, args: dict[str, Any]) -> dict[str, Any]:
        """Proxy a mid-turn steer to the driven adapter (inject-next-iteration). Unknown/finished run ->
        DENIED_AGENT_RUN_NOT_DRIVEN; no active turn -> the adapter's DENIED_NO_ACTIVE_TURN surfaces."""
        agent_run_id = args.get("agent_run_id")
        instruction = args.get("instruction")
        if not (agent_run_id and instruction):
            return {"status": "DENIED", "code": "DENIED_STEER_FIELDS_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.session_steer_needs_agent')}
        session = self._get_driven(str(agent_run_id))
        if session is None:
            return self._not_live_session_denial(str(agent_run_id))
        if session.turn_state != TURN_RUNNING:
            return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                    "agent_run_id": agent_run_id, "turn_state": session.turn_state,
                    "required_action": word('runtime.orchestration.supervision.required_action.steer_accepted_turn_running')}

        try:
            return dict(session.adapter.steer(str(instruction)))
        except Exception as error:  # adapter-specific structured refusal
            payload = getattr(error, "payload", None)
            if callable(payload) and isinstance(refusal := payload(), dict):
                return refusal
            return {"status": "ERROR", "code": "ERROR_SESSION_STEER",
                    "required_action": word('runtime.orchestration.supervision.required_action.adapter_rejected_steer_inspect')}

    def _handle_session_interrupt(self, args: dict[str, Any]) -> dict[str, Any]:
        """Proxy an interrupt to the driven adapter (honored at the next loop top; non-preemptive).
        Unknown/finished run -> DENIED_AGENT_RUN_NOT_DRIVEN."""
        agent_run_id = args.get("agent_run_id")
        if not agent_run_id:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.session_interrupt_needs_agent')}
        session = self._get_driven(str(agent_run_id))
        if session is None:
            return self._not_live_session_denial(str(agent_run_id))
        if session.turn_state != TURN_RUNNING:
            return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                    "agent_run_id": agent_run_id, "turn_state": session.turn_state,
                    "required_action": word('runtime.orchestration.supervision.required_action.interrupt_accepted_turn_running')}
        return dict(session.adapter.interrupt())

    def _handle_session_kill(self, args: dict[str, Any]) -> dict[str, Any]:
        """Permanently stop a driven run: deny every parked approval waiter (fail-closed), kill the
        adapter (closes any open turn close_canceled), then finalize canceled. Unknown/finished run ->
        DENIED_AGENT_RUN_NOT_DRIVEN. The turn thread's own finalize races this one; whoever wins writes
        the terminal marker (the finalize refuses the second), so kill reports killed truthfully either way."""
        agent_run_id = args.get("agent_run_id")
        if not agent_run_id:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.session_kill_needs_agent')}
        session = self._get_driven(str(agent_run_id))
        if session is None:
            return self._not_live_session_denial(str(agent_run_id))
        denied = session.deny_all_waiters()   # parked asks fail closed BEFORE the adapter dies
        session.mark_terminal()
        termination_proven = self._kill_adapter_proven(session.adapter)
        if session.thread is not None and session.thread is not threading.current_thread():
            session.thread.join(timeout=2.0)
            termination_proven = termination_proven and not session.thread.is_alive()
        if not termination_proven:
            self.log(f"driven kill termination unproven ({agent_run_id})")
        # Finalize canceled directly; a worker racing to finish sees terminal and never finalizes.
        self._finalize_driven(str(agent_run_id), "canceled", {
            "status": "CANCELED", "error_code": "SESSION_KILLED", "fatal": True,
        }, termination_proven=termination_proven)
        if not termination_proven:
            return {
                **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                "killed": False, "waiters_denied": denied, "terminal": True,
                "turn_state": TURN_TERMINAL,
            }
        return {"status": "OK", "agent_run_id": agent_run_id, "killed": True,
                "waiters_denied": denied, "terminal": True, "turn_state": TURN_TERMINAL}

    def _shutdown_driven(self) -> bool:
        """Teardown every live driven session BEFORE loopback stops: deny waiters (fail-closed), kill the
        adapter, join the turn thread briefly, then force-finalize any run left non-terminal. Unproved
        sessions retain their registry, runtime, policy gate, ownership, and writer claim for recovery.
        Idempotent; never raises past shutdown; return whether every owned termination was proven."""
        with self._driven_lock:
            sessions = list(self._driven.values())
        all_terminated = True
        terminations: list[tuple[DrivenSession, bool]] = []
        for session in sessions:
            session.mark_terminal()
            termination_proven = False
            try:
                session.deny_all_waiters()
                termination_proven = self._kill_adapter_proven(session.adapter)
            except Exception:  # noqa: BLE001 (teardown must not raise past shutdown)
                pass
            terminations.append((session, termination_proven))
        join_deadline = time.monotonic() + _SHUTDOWN_DRIVEN_JOIN_SECONDS
        for session, termination_proven in terminations:
            if session.thread is not None:
                session.thread.join(timeout=max(0.0, join_deadline - time.monotonic()))
                termination_proven = termination_proven and not session.thread.is_alive()
            all_terminated = all_terminated and termination_proven
            if not termination_proven:
                continue
            try:
                # Truthful shutdown finalization from the live session's own state
                # (no durable run ledger to consult). An idle session whose
                # last turn closed successfully finalizes success; a mid-turn or
                # unproven-termination run keeps the canceled path (recorded truth).
                with session.lock:
                    idle_clean = (
                        session.turn_state == TURN_IDLE
                        and session.result is not None
                        and str(session.result.as_dict().get("status", "")).upper() == "OK"
                    )
                    success_result = (
                        session.result.as_dict() if session.result is not None
                        else {"status": "OK"}
                    )
                if idle_clean:
                    self._finalize_driven(
                        session.agent_run_id, "success", success_result,
                        termination_proven=True,
                    )
                else:
                    self._finalize_driven(session.agent_run_id, "canceled", {
                        "status": "CANCELED", "error_code": "DAEMON_SHUTDOWN", "fatal": True,
                    }, termination_proven=True)
                if session.writer_claim_token is not None:
                    token = session.writer_claim_token
                    approvals_reconciled = self._reconcile_approval_orphans(
                        exclude_run_ids={session.agent_run_id},
                    )
                    if self._release_claim(
                        token, termination_proven=approvals_reconciled,
                    ):
                        session.clear_writer_claim(token)
                deregistered = self._deregister_driven(session.agent_run_id)
                if deregistered is not None:
                    deregistered.deny_all_waiters()
                    self._cleanup_vendor_runtime(session.adapter)
                    self._clear_ownership(session.agent_run_id)
            except Exception:  # noqa: BLE001 (teardown finalize is best-effort)
                all_terminated = False
        return all_terminated

