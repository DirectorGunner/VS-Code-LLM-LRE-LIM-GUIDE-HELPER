"""Bounded CodexAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, NoReturn, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..codex_support import (
    APPROVAL_METHODS,
    CODEX_PROTOCOL_ERROR,
    DECISION_APPROVED,
    DENIED_PROVIDER_IO_PERSISTENCE,
    DENIED_SANDBOX_REQUIRED,
    DENIED_SIDE_CHANNEL_POLICY,
    DENIED_THREAD_LEASED,
    DENIED_UNSANDBOXED_SIDE_CHANNEL,
    LEGACY_APPROVAL_METHODS,
    MCP_ELICITATION_METHOD,
    SHELL_COMMAND_METHOD,
    USER_INPUT_METHODS,
    CodexAdapterError,
    Mapping,
    _DANGER_SANDBOX_TYPES,
    _SAFE_SANDBOX_TYPES,
    _bounded_capture_text,
    _sandbox_type,
    check_mutation_guard,
    hashlib,
    os,
    policy,
    uuid,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, MutationGuard
    from kaizen_components.orchestration.adapters.codex_shared import CodexAdapterShared
else:
    CodexAdapterShared = object


class CodexAdapterExecutionPart(CodexAdapterShared):

    def _close_turn_canceled(self, turn: str, *, reason: str) -> None:
        # Synthesize open child-item closes, then close the turn close_canceled (idempotent).
        """(confirmed) synthesizes open child-item closes then closes the turn as close_canceled; idempotent; reason is the terminal status label."""
        self._synthesize_item_closes(reason)
        self._close_turn(turn, "close_canceled", status=reason)

    # --- resume (single-controller lease) ------------------------------------------------------

    def resume(self, thread_id: str) -> dict[str, Any]:
        """Resume a persisted thread under the single-controller lease. The app-server has NO thread
        lock (P-B 2c), so this detect-and-refuses when a DIFFERENT live controller holds the lease
        (DENIED_THREAD_LEASED); a dead owner is reclaimed and taken over. Then thread/resume on the
        live channel binds the thread."""
        self._require_orchestrate("thread/resume")
        rpc = self._open_rpc()
        owner, reclaimed = self._lease.acquire(thread_id, os.getpid(), self._nonce)
        if owner is not None:
            raise CodexAdapterError(
                DENIED_THREAD_LEASED,
                thread_id=thread_id,
                owner_pid=owner.get("pid"),
                required_action=word('runtime.orchestration.adapters.required_action.another_live_controller_owns_thread'),
            )
        claimed_here = self._leased_thread != thread_id
        try:
            result = rpc.request("thread/resume", {"threadId": thread_id})
            thread = result.get("thread") if isinstance(result, Mapping) else None
            if not isinstance(thread, Mapping):
                raise CodexAdapterError(
                    CODEX_PROTOCOL_ERROR,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_thread_resume'),
                )
        except Exception:
            if claimed_here:
                self._lease.release(thread_id, self._nonce)
            raise
        self._leased_thread = thread_id
        self.thread_id = thread_id
        self.vendor_session_root_id = thread.get("sessionId") or self.vendor_session_root_id or thread_id
        self._emit(
            "session", "open",
            correlation_id=thread_id,
            summary="codex thread resumed under lease",
            payload={"vendor_thread_id": thread_id, "vendor_session_root_id": self.vendor_session_root_id,
                     "reclaimed": reclaimed},
        )
        return {"status": "OK", "thread_id": thread_id, "reclaimed": reclaimed}

    # --- side channels (deny / wrap matrix) ----------------------------------------------------

    def exec_wrapped(self, command: list[str], *, sandbox_policy: Mapping[str, Any] | None = None,
                     cwd: str | None = None) -> dict[str, Any]:
        """The ONLY exposed form of ``command/exec`` (threadless, synchronous, no vendor approval).
        (a) requires an EXPLICIT restrictive ``sandbox_policy`` (omitted => DENIED_SANDBOX_REQUIRED;
        danger-full-access => DENIED_SANDBOX_REQUIRED), never the user default; (b) routes through
        :meth:`policy.PolicyEngine.decide` as a pseudo-run BEFORE sending, deny/ask handled exactly like
        an approval (a policy deny is refused before any RPC leaves the process). Background/process-
        spawn helpers are NOT exposed."""
        self._require_orchestrate("command/exec")
        stype_ = _sandbox_type(sandbox_policy)
        if sandbox_policy is None or stype_ is None or stype_ in _DANGER_SANDBOX_TYPES:
            raise CodexAdapterError(
                DENIED_SANDBOX_REQUIRED,
                sandbox_policy=dict(sandbox_policy) if sandbox_policy else None,
                required_action=word('runtime.orchestration.adapters.required_action.pass_explicit_restrictive_sandboxpolicy'),
            )
        if stype_ not in _SAFE_SANDBOX_TYPES:
            raise CodexAdapterError(
                DENIED_SANDBOX_REQUIRED,
                sandbox_type=stype_,
                required_action=word('runtime.orchestration.adapters.required_action.sandboxpolicy_type_read_workspace'),
            )
        # Pseudo-run through the chokepoint BEFORE any RPC. deny/ask never reach the wire.
        action = policy.RequestedAction(
            actor=policy.Actor(self._engine, self.session_id or "codex", self.current_epoch, self.thread_id),
            verb="exec",
            command=" ".join(command),
            raw={"cwd": cwd, "sandbox_policy": dict(sandbox_policy), "side_channel": "command/exec"},
        )
        decision = self.policy_engine.decide(action, self.current_epoch)
        if decision.result != policy.ALLOW:
            resolved = self._resolve_non_allow(decision, correlation_hint=" ".join(command))
            if resolved != DECISION_APPROVED:
                if self._approval_broker_cb is None or decision.result != policy.ASK:
                    self._emit(
                        "approval", "declined",
                        correlation_id=decision.correlation_hash,
                        summary="command/exec pseudo-run denied by policy",
                        payload={"result": decision.result, "invariant_id": decision.invariant_id,
                                 "rule_id": decision.rule_id, "command": command},
                        code=decision.invariant_id or decision.rule_id,
                    )
                raise CodexAdapterError(
                    DENIED_SIDE_CHANNEL_POLICY,
                    result=decision.result,
                    invariant_id=decision.invariant_id,
                    rule_id=decision.rule_id,
                    required_action=word('runtime.orchestration.adapters.required_action.command_exec_refused_policy'),
                )
        denial = check_mutation_guard(self._mutation_guard, action)
        if denial is not None:
            self._emit_mutation_guard_denial(
                action, decision, {"request_type": "commandExec", "item_id": None}, denial,
            )
            fields: dict[str, Any] = {
                "retryable": bool(denial.get("retryable", False)),
                "required_action": str(denial.get("required_action") or "reconcile workspace writer state"),
            }
            if isinstance(denial.get("holder"), Mapping):
                fields["holder"] = dict(denial["holder"])
            raise CodexAdapterError(str(denial["code"]), **fields)
        params: dict[str, Any] = {"command": command, "sandboxPolicy": dict(sandbox_policy)}
        if cwd:
            params["cwd"] = cwd
        result = self._open_rpc().request("command/exec", params)
        return {"status": "OK", **result}

    def shell_command(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        """``thread/shellCommand`` runs FULLY UNSANDBOXED with NO approval (P-B 2d) -> NEVER exposed.
        This surface exists only to refuse it; no code path sends SHELL_COMMAND_METHOD."""
        raise CodexAdapterError(
            DENIED_UNSANDBOXED_SIDE_CHANNEL,
            method=SHELL_COMMAND_METHOD,
            required_action=word('runtime.orchestration.adapters.required_action.thread_shellcommand_unsandboxed_full'),
        )

    # --- callbacks -----------------------------------------------------------------------------

    def on_event(self, cb: Callable[[dict[str, Any]], None]) -> None:
        """Register a raw-event sink (item/*/delta streaming lands here; span open/close
        still funnels to the recorder)."""
        self._event_cb = cb

    def on_approval(self, cb: Callable[[dict[str, Any]], str]) -> None:
        """Register the human-decision resolver for ``ask`` outcomes. ``cb(request)`` returns one of
        DECISION_APPROVED / DECISION_DENIED (tests resolve it programmatically). The approval reply
        blocks on it; a timeout fails closed to denied."""
        self._approval_cb = cb

    def set_mutation_guard(self, callback: MutationGuard | None) -> None:
        """Install the final policy-approved action gate used by the daemon writer lease."""

        self._mutation_guard = callback

    def set_approval_broker(self, callback: ApprovalBrokerCallback | None) -> None:
        """Install the daemon-owned synchronous approval authority for ASK decisions."""

        self._approval_broker_cb = callback

    # --- exact provider-visible capture ---------------------------------------------------------

    @staticmethod
    def _wire_text(value: Any) -> str | None:
        """Extract only provider-displayed text; never stringify arbitrary protocol objects."""

        if isinstance(value, str):
            return value or None
        if isinstance(value, list):
            parts = [CodexAdapterExecutionPart._wire_text(item) for item in value]
            joined = "".join(part for part in parts if part)
            return joined or None
        if not isinstance(value, Mapping):
            return None
        for key in ("delta", "text", "summary", "output", "message", "result"):
            text = CodexAdapterExecutionPart._wire_text(value.get(key))
            if text:
                return text
        for key in ("content", "item", "items", "turn", "input"):
            text = CodexAdapterExecutionPart._wire_text(value.get(key))
            if text:
                return text
        return None

    @staticmethod
    def _wire_source(message: Mapping[str, Any]) -> str | None:
        params = message.get("params")
        item = params.get("item") if isinstance(params, Mapping) else None
        turn = params.get("turn") if isinstance(params, Mapping) else None
        for value in (
            item.get("id") if isinstance(item, Mapping) else None,
            turn.get("id") if isinstance(turn, Mapping) else None,
            params.get("itemId") if isinstance(params, Mapping) else None,
            params.get("turnId") if isinstance(params, Mapping) else None,
            message.get("id"),
        ):
            if isinstance(value, (str, int)) and str(value):
                return str(value)
        return None

    def _capture_provider(
        self,
        capture_kind: str,
        raw: bytes,
        *,
        display_text: str | None = None,
        source_event_id: str | None = None,
        turn_id: str | None = None,
        source_timestamp: str | None = None,
    ) -> None:
        with self._capture_lock:
            self._capture_sequence += 1
            sequence = self._capture_sequence
            root_id = (
                _bounded_capture_text(self.vendor_session_root_id, 512)
                or _bounded_capture_text(self.thread_id, 512)
                or self._capture_root_id
            )
            turn_safe = _bounded_capture_text(turn_id, 512)
            correlation = (
                turn_safe
                or _bounded_capture_text(self.active_turn_id, 512)
                or _bounded_capture_text(self.thread_id, 512)
                or root_id
            )
            capture: dict[str, Any] = {
                "type": "provider-event-v1",
                "ingress_event_id": "pio-ingress-" + uuid.uuid4().hex,
                "provider": "codex",
                "transport_id": self.transport_id,
                "vendor_session_root_id": root_id,
                "source_sequence": sequence,
                "capture_kind": capture_kind,
                "visibility": "capture_gap" if capture_kind == "gap" else "displayed_to_user",
                "payload": raw,
            }
            if turn_safe is not None:
                capture["vendor_turn_id"] = turn_safe
            display_safe = _bounded_capture_text(display_text, 1024 * 1024, allow_nul=True)
            if display_safe is not None:
                capture["display_text"] = display_safe
            source_safe = _bounded_capture_text(source_event_id, None)
            if source_safe is not None:
                occurrence = f"{source_safe}:occurrence:{sequence}"
                if len(occurrence.encode("utf-8")) > 512:
                    occurrence = f"sha256:{hashlib.sha256(source_safe.encode('utf-8')).hexdigest()}:{sequence}"
                capture["source_event_id"] = occurrence
            timestamp_safe = _bounded_capture_text(source_timestamp, 512)
            if timestamp_safe is not None:
                capture["source_timestamp"] = timestamp_safe
            event = {
                "event_kind": "provider_activity",
                "marker": "point",
                "correlation_id": correlation,
                "summary": f"Codex {capture_kind}",
                "payload": {
                    "capture_kind": capture_kind,
                    "source_sequence": sequence,
                    "transport_id": self.transport_id,
                },
                "provider_capture": capture,
                "persistence_required": True,
            }
            try:
                self._recorder(event)
            except Exception as error:
                self._capture_failure = DENIED_PROVIDER_IO_PERSISTENCE
                self._log(f"codex provider capture failed ({type(error).__name__})")
                raise CodexAdapterError(
                    DENIED_PROVIDER_IO_PERSISTENCE,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_turso_provider_capture'),
                ) from error
            if capture_kind == "assistant_delta" and display_text and turn_id:
                with self._turn_condition:
                    self._turn_partial_text[turn_id] = self._turn_partial_text.get(turn_id, "") + display_text

    def _capture_gap(self, reason: str) -> None:
        body = json_text({"type": "capture_gap", "reason": reason}, separators=(",", ":")).encode("utf-8")
        self._capture_provider(
            "gap",
            body,
            display_text="Capture gap: provider-visible content may be missing",
            turn_id=self.active_turn_id,
        )

    def _capture_wire(
        self,
        direction: str,
        raw: bytes,
        message: Mapping[str, Any] | None,
        context_method: str | None,
    ) -> None:
        if direction == "inbound_limit_prefix":
            self._capture_provider(
                "error",
                raw,
                display_text="Codex app-server output exceeded the line bound; exact prefix retained",
                turn_id=self.active_turn_id,
            )
            return
        if message is None:
            self._capture_provider(
                "error",
                raw,
                display_text="Malformed Codex app-server JSON",
                turn_id=self.active_turn_id,
            )
            raise CodexAdapterError(
                CODEX_PROTOCOL_ERROR,
                required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_codex_app'),
            )
        method = message.get("method")
        params = given if isinstance(given := message.get("params"), Mapping) else {}
        item = given if isinstance(given := params.get("item"), Mapping) else {}
        turn = given if isinstance(given := params.get("turn"), Mapping) else {}
        turn_id_value = params.get("turnId") or turn.get("id") or self.active_turn_id
        turn_id = str(turn_id_value) if turn_id_value is not None else None
        source = self._wire_source(message)
        timestamp_value = params.get("timestamp") or message.get("timestamp")
        timestamp = str(timestamp_value) if isinstance(timestamp_value, str) else None
        try:
            display = self._wire_text(params)
        except RecursionError:
            display = None

        if direction == "outbound":
            if context_method is not None:
                kind = "approval_result" if "approval" in context_method.casefold() \
                    or context_method in USER_INPUT_METHODS or context_method == MCP_ELICITATION_METHOD else "status"
            elif method in ("turn/start", "turn/steer"):
                kind = "user_prompt"
            elif method == "thread/start":
                kind = "session_start"
            elif method == "turn/interrupt":
                kind = "status"
            else:
                return
            self._capture_provider(
                kind,
                raw,
                display_text=display,
                source_event_id=source,
                turn_id=turn_id,
                source_timestamp=timestamp,
            )
            return

        if isinstance(method, str):
            lowered = method.casefold()
            item_type = str(item.get("type") or "").casefold()
            if method in APPROVAL_METHODS or method in LEGACY_APPROVAL_METHODS \
                    or method in USER_INPUT_METHODS or method == MCP_ELICITATION_METHOD:
                kind = "approval_request"
            elif "reasoning" in lowered or item_type in ("reasoning", "reasoningmessage"):
                kind = "visible_reasoning_summary"
            elif item_type in ("commandexecution", "filechange", "tool", "mcp_tool_call") \
                    or any(token in lowered for token in ("commandexecution", "filechange", "tool/")):
                if "started" in lowered:
                    kind = "action_start"
                elif "completed" in lowered:
                    kind = "action_result"
                else:
                    kind = "action_progress"
            elif item_type == "agentmessage" or "agentmessage" in lowered:
                if "delta" in lowered:
                    kind = "assistant_delta"
                elif item.get("phase") == "final_answer":
                    kind = "assistant_final"
                else:
                    kind = "assistant_message"
            elif method == "turn/completed" and display:
                kind = "assistant_final"
            elif "error" in lowered:
                kind = "error"
            else:
                kind = "status"
            self._capture_provider(
                kind,
                raw,
                display_text=display,
                source_event_id=source,
                turn_id=turn_id,
                source_timestamp=timestamp,
            )
            return
        result = message.get("error") if "error" in message else message.get("result")
        try:
            display = self._wire_text(result)
        except RecursionError:
            display = None
        self._capture_provider(
            "error" if "error" in message else "status",
            raw,
            display_text=display,
            source_event_id=source,
            turn_id=turn_id,
            source_timestamp=timestamp,
        )

    # --- notification + server-request handling ------------------------------------------------

