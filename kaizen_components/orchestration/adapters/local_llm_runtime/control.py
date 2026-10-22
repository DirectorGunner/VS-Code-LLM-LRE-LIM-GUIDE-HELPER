"""Bounded LocalLLMAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from kaizen_components.language_text import word
from ....paths import shown_error
from ..local_llm_support import (
    DECISION_APPROVED,
    DECISION_DENIED,
    DENIED_NO_ACTIVE_TURN,
    DENIED_SESSION_NOT_IDLE,
    BrokerApprovalResult,
    LocalLLMAdapterError,
    Mapping,
    _openai_tool_definitions,
    neutralize_at_refs,
    policy,
    resolve_broker_result,
    threading,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, MutationGuard
    from kaizen_components.orchestration.adapters.local_llm_shared import LocalLLMAdapterShared
else:
    LocalLLMAdapterShared = object


class LocalLLMAdapterControlPart(LocalLLMAdapterShared):

    def _resolve_non_allow(
        self,
        decision: policy.Decision,
        *,
        correlation_hint: Any = None,
        approval_request: Mapping[str, Any] | None = None,
    ) -> BrokerApprovalResult:
        """Resolve ASK through the daemon broker when installed, else the legacy approval/resolver path."""
        request = {
            "decision_hint": decision.result,
            "reason": decision.reason,
            "correlation_id": decision.correlation_hash,
            "item": correlation_hint,
        }
        if approval_request is not None:
            request.update(dict(approval_request))
        if decision.result == policy.ASK and self._approval_broker_cb is not None:
            return resolve_broker_result(self._approval_broker_cb, request)
        self._emit("approval", "open", correlation_id=decision.correlation_hash,
                   summary="tool requires approval (ask)",
                   payload={"decision_hint": decision.result, "reason": decision.reason,
                            "item": correlation_hint})
        if self.session_id:
            try:
                self.policy_engine.record_ask(decision, self.session_id)
            except Exception as error:  # noqa: BLE001 (ask persistence must not break the reply path)
                self._log(f"record_ask failed: {shown_error(error)}")
        if self._approval_cb is None:
            return BrokerApprovalResult(DECISION_DENIED)  # fail-closed: no human surface -> deny
        resolved_decision = DECISION_DENIED
        done = threading.Event()

        def _run() -> None:
            nonlocal resolved_decision
            try:
                candidate = self._approval_cb(request)
                resolved_decision = DECISION_APPROVED if candidate == DECISION_APPROVED else DECISION_DENIED
            except Exception as error:  # noqa: BLE001 (resolver bug fails closed)
                self._log(f"on_approval resolver error: {shown_error(error)}")
            finally:
                done.set()

        # The resolver is daemonized because an arbitrary UI callback cannot be force-stopped. On
        # timeout its only possible late mutation is this function's local decision value.
        threading.Thread(target=_run, name="local-llm-approval-resolver", daemon=True).start()
        if not done.wait(self._approval_timeout):
            self._log("approval resolver timed out -> deny (fail-closed)")
            return BrokerApprovalResult(DECISION_DENIED)
        return BrokerApprovalResult(resolved_decision)

    # --- steer / interrupt ---------------------------------------------------------------------

    def steer(self, text: str, msg: str | None = None) -> dict[str, Any]:
        """inject-next-iteration steer: thread-safely queue ``msg`` for consumption at the top of the
        next loop iteration (an in-flight chat/tool call completes first). No active turn => refuse
        DENIED_NO_ACTIVE_TURN (there is nothing to steer)."""
        # ``steer(turn, msg)`` is the temporary legacy shim; the common contract calls ``steer(text)``
        # and targets the adapter's real active vendor turn internally.
        instruction = neutralize_at_refs(msg if msg is not None else text)
        with self._span_lock:
            active = self._active_turn
        if active is None:
            raise LocalLLMAdapterError(
                DENIED_NO_ACTIVE_TURN,
                required_action=word('runtime.orchestration.adapters.required_action.local_llm_turn_flight'),
            )
        with self._steer_lock:
            self._steer_queue.append(instruction)
        return {"status": "OK", "queued": True, "turn_id": active}

    def _drain_steer_into(self, messages: list[dict[str, Any]]) -> None:
        """Drain queued steer text under lock and append each item as a user message."""
        with self._steer_lock:
            queued = list(self._steer_queue)
            self._steer_queue.clear()
        for msg in queued:
            messages.append({"role": "user", "content": msg})

    def interrupt(self, turn: str | None = None) -> dict[str, Any]:
        """Set the interrupt flag and return immediately. A STREAMING model call aborts at its next
        transport frame (the per-line checkpoint raises and the backend closes the socket, EXT-204
        mid-generation stop, reasoning-only frames included) or at the bounded silent-transport poll;
        a non-streaming chat/tool call completes first and the loop honors the flag at the next
        iteration top. Idempotent when no turn is active, and PER-TURN: start_turn clears the flag,
        so an interrupt never cancels a later turn (kill() is the permanent stop), EXCEPT an
        interrupt accepted inside an open reservation gate (no active turn yet), which is recorded
        pending and inherited by the reserved turn it targeted (the interrupt acceptance/clear race)."""
        with self._span_lock:
            active = self._active_turn
            self._interrupt.set()
            if active is None and self._interrupt_gate_open:
                self._interrupt_pending = True
        termination_proven = self._cancel_gateway_tools(2.0)
        return {
            "status": "OK" if termination_proven else "ERROR",
            "interrupted": True,
            "turn_id": active or turn,
            "termination_proven": termination_proven,
        }

    def open_interrupt_gate(self) -> None:
        """Supervisor seam: a turn was just reserved for this run. Until start_turn launches,
        an accepted interrupt binds to that imminent turn instead of being hygiene-cleared."""
        with self._span_lock:
            self._interrupt_gate_open = True

    def settle_interrupt_gate(self) -> bool:
        """Supervisor seam: the reserved turn rolled back before launch. Settle an accepted
        pre-launch interrupt truthfully: there is no turn left to cancel and it must not leak into a
        later turn. Returns whether a pending interrupt was settled; a killed adapter keeps its
        permanent flag and an active turn keeps its own live interrupt."""
        with self._span_lock:
            pending = self._interrupt_pending
            self._interrupt_pending = False
            self._interrupt_gate_open = False
            if self._active_turn is None and not self._killed:
                self._interrupt.clear()
            return pending

    # --- subagent (Kaizen-simulated child run) -------------------------------------------------

    def spawn_subagent(self, prompt: str, *, max_turns: int | None = None) -> dict[str, Any]:
        """Kaizen-simulated subagent: a CHILD LocalLLMAdapter that SHARES the policy engine, chat
        provider, tools, recorder, and logger, plus this adapter's session binding + epoch (the
        subagent INHERITS the decider, the same engine gates it, so a child git-push intent is denied
        by the same invariant). Emits ``subagent open`` then runs one child turn and emits ``close_ok``/
        ``close_fail`` on the child's status. Returns the child result + subagent_id."""
        subagent_id = self._id_factory("subagent")
        self._emit("subagent", "open", correlation_id=subagent_id,
                   summary="kaizen-simulated subagent started",
                   payload={"parent_engine": self._engine, "subagent_id": subagent_id})
        from ..local_llm import LocalLLMAdapter

        child = LocalLLMAdapter(
            self.policy_engine,
            chat_provider=self._chat_provider,
            tools=None if self._gateway_mode else self._tools,
            recorder=self._recorder,
            logger=self._log,
            clock=self._clock,
            id_factory=self._id_factory,
            engine_name=self._engine,
            model=self._model,
            max_turns=max_turns if max_turns is not None else self._max_turns,
            approval_timeout=self._approval_timeout,
            workspace_root=self._workspace_root,
            tool_spawner=self._tool_spawner,
            gateway_factory=self._gateway_factory,
            apply_recovery_callback_factory=self._apply_recovery_callback_factory,
            workspace_path_authority=self._workspace_path_authority,
            backend_flags=self._backend_flags,
            reasoning_effort=self._reasoning_effort,
        )
        child.bind_session(self.session_id)
        child.current_epoch = self.current_epoch
        if self._approval_cb is not None:
            child.on_approval(self._approval_cb)
        child.set_approval_broker(self._approval_broker_cb)
        child.set_mutation_guard(self._mutation_guard)
        if child._gateway_mode:
            child._gateway = child._make_gateway(None)
        try:
            child.start_session(cwd=self.session_cwd)
            result = child.start_turn(prompt)
        except BaseException:
            teardown = child.kill()
            if teardown.get("termination_proven") is not True:
                raise LocalLLMAdapterError(
                    "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    required_action=word('runtime.orchestration.adapters.required_action.stop_unproven_simulated_subagent'),
                ) from None
            raise
        try:
            teardown = child.close()
        except LocalLLMAdapterError:
            teardown = child.kill()
        if teardown.get("termination_proven") is not True:
            result = {
                "status": "FAILED",
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                "fatal": True,
                "required_action": word('runtime.orchestration.adapters.required_action.stop_unproven_simulated_subagent'),
            }
        marker = "close_ok" if result.get("status") == "OK" else "close_fail"
        self._emit("subagent", marker, correlation_id=subagent_id,
                   summary=f"kaizen-simulated subagent {result.get('status')}",
                   payload={"subagent_id": subagent_id, "status": result.get("status")})
        return {**result, "subagent_id": subagent_id}

    # --- teardown ------------------------------------------------------------------------------

    def close(self) -> Mapping[str, Any]:
        """Cleanly close an idle logical conversation. Idempotent and distinct from ``kill``."""

        with self._span_lock:
            if self._active_turn is not None:
                raise LocalLLMAdapterError(
                    DENIED_SESSION_NOT_IDLE,
                    required_action=word('runtime.orchestration.adapters.required_action.interrupt_kill_active_turn'),
                )
            if self._closed:
                return {"status": "OK", "closed": True, "already_closed": True, "termination_proven": True}
            # Claim the logical close while holding the same lock used by competing close/start checks.
            # A failed physical teardown remains closed and can be retried only through kill().
            self._closed = True
        self.clear_next_turn_artifacts()
        termination_proven = self._cancel_gateway_tools(5.0)
        if termination_proven:
            termination_proven = self._close_gateway()
        return {
            "status": "OK" if termination_proven else "ERROR",
            "closed": True,
            "already_closed": False,
            "termination_proven": termination_proven,
        }

    def kill(self) -> dict[str, Any]:
        """Terminal teardown (every-exit-path-terminal). Set the killed + interrupt flags, then
        close any open turn ``close_canceled`` under the span lock, idempotent with the loop thread's
        own later close (whichever wins emits, the other no-ops). No session-close event (codex parity:
        a session has no terminal marker). Idempotent. Unlike interrupt() (per-turn), kill() is
        PERMANENT: subsequent start_turn calls refuse DENIED_KILLED (there is no process to reap, so the
        killed flag is what "the child is gone" means here)."""
        with self._span_lock:
            self._killed = True
        self.clear_next_turn_artifacts()
        self._interrupt.set()
        termination_proven = self._cancel_gateway_tools(5.0)
        if termination_proven:
            termination_proven = self._close_gateway()
        with self._span_lock:
            active_turn = self._active_turn
        if active_turn is not None:
            self._close_turn(active_turn, "close_canceled", status="killed")
        return {
            "status": "OK" if termination_proven else "ERROR",
            "killed": True,
            "termination_proven": termination_proven,
        }

    def _cancel_gateway_tools(self, timeout: float) -> bool:
        """Return whether all gateway-process termination is proven within ``timeout``."""
        gateway = self._gateway
        cancel = getattr(gateway, "cancel_active_processes", None)
        if not callable(cancel):
            # No gateway or a non-gateway adapter cannot own gateway child processes.
            return gateway is None or not self._gateway_mode
        try:
            outcome = cancel(timeout)
        except Exception:
            return False
        return isinstance(outcome, Mapping) and outcome.get("termination_proven") is True

    def _close_gateway(self) -> bool:
        """Return true when no close hook exists or the gateway proves a successful close."""
        close = getattr(self._gateway, "close", None)
        if not callable(close):
            return True
        try:
            return close() is True
        except Exception:
            return False

    # --- internals -----------------------------------------------------------------------------

    def _resolve_provider(self) -> Callable[..., dict[str, Any]]:
        """Return the chat provider, building the default LAZILY on first use (so importing this module
        never imports backends). A cached injected/default provider is reused across turns."""
        if self._chat_provider is None:
            from .. import local_llm as public_api

            self._chat_provider = public_api.default_chat_provider(self._model)
        return self._chat_provider

    @staticmethod
    def _chat_opts(overrides: Mapping[str, Any] | None) -> dict[str, Any]:
        """Sanctioned pass-through generation options for the provider (e.g. max_tokens/temperature).
        Only an explicit ``options`` mapping in overrides is forwarded; nothing model-authored reaches
        here (overrides come from the CALLER, never the model)."""
        if overrides and isinstance(overrides.get("options"), Mapping):
            return dict(overrides["options"])
        return {}

    def _provider_options(self, overrides: Mapping[str, Any] | None) -> dict[str, Any]:
        """Build provider options from caller generation settings plus frozen model backend flags."""

        options = self._chat_opts(overrides)
        # Capability-sensitive fields are adapter-owned; an override cannot turn on unsupported model
        # behavior or replace the exact governed tool schemas.
        for reserved in ("tools", "tool_choice", "reasoning_effort"):
            options.pop(reserved, None)
        if self._backend_flags["thinking"] and self._reasoning_effort is not None:
            options["reasoning_effort"] = self._reasoning_effort
        if self._native_tools_enabled:
            options["tools"] = _openai_tool_definitions()
            options["tool_choice"] = "auto"
        return options

    def on_approval(self, cb: Callable[[dict[str, Any]], str]) -> None:
        """Register the human-decision resolver for ``ask`` outcomes (codex.on_approval parity).
        ``cb(request)`` returns DECISION_APPROVED / DECISION_DENIED (tests resolve it programmatically).
        The ask reply blocks on it, bounded by approval_timeout; a timeout fails closed to denied."""
        self._approval_cb = cb

    def on_delta(self, cb: Callable[[dict[str, Any]], None]) -> None:
        """Register an ephemeral normalized text-delta sink for providers that prove streaming."""

        self._delta_cb = cb

    def _emit_delta(self, turn_id: str, fragment: Any) -> None:
        """Emit a nonempty text delta best-effort without allowing sink errors to fail the turn."""
        if self._delta_cb is None or not isinstance(fragment, str) or not fragment:
            return
        try:
            self._delta_cb({"turn_id": turn_id, "text": fragment})
        except Exception as error:  # noqa: BLE001 (an ephemeral UI sink never fails the model turn)
            # Keep delta-sink diagnostics metadata-only; exception messages can contain streamed text.
            self._log(f"delta sink error: {type(error).__name__}")

    def set_mutation_guard(self, callback: MutationGuard | None) -> None:
        """Install the final policy-approved action gate used by the daemon writer lease."""

        self._mutation_guard = callback

    def set_approval_broker(self, callback: ApprovalBrokerCallback | None) -> None:
        """Install the daemon-owned synchronous approval authority for ASK decisions."""

        self._approval_broker_cb = callback

    # --- recorder ------------------------------------------------------------------------------

    def _emit(self, event_kind: str, marker: str, *, summary: str,
              correlation_id: str | None = None, payload: dict[str, Any] | None = None,
              code: str | None = None, persistence_required: bool = False) -> None:
        """Emit one normalized recorder event {event_kind, marker, correlation_id, summary, payload}
        (codex._emit parity). The supervisor funnels these to the run, event, and finalize writes;
        tests capture them in a list.
        NEVER writes the DB here and NEVER prints to stdout (logging goes to the injected logger); a
        recorder-sink bug is logged. A critical partial/uncertain apply close is the sole exception: its
        failure propagates so the turn enters recovery instead of claiming unrecorded durable truth."""
        event: dict[str, Any] = {
            "event_kind": event_kind,
            "marker": marker,
            "correlation_id": correlation_id,
            "summary": summary,
            "payload": payload or {},
        }
        if code:
            event["code"] = code
        if persistence_required:
            event["persistence_required"] = True
        try:
            self._recorder(event)
        except Exception as error:  # noqa: BLE001 (a recorder sink bug must not break the adapter)
            self._log(f"recorder sink error: {shown_error(error)}")
            if persistence_required:
                raise RuntimeError("critical recorder failure") from None
