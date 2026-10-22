"""Bounded LocalLLMAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from kaizen_components.json_text import json_text
from ....paths import shown_error
from ..local_llm_support import (
    BACKEND_ERROR,
    DECISION_APPROVED,
    DECISION_DENIED,
    DENIED_PARTIAL_APPLY,
    DENIED_TOOL_GATEWAY_UNAVAILABLE,
    TOOL_ERROR,
    LocalLLMAdapterError,
    Mapping,
    TurnResult,
    _NATIVE_TOOL_ARGUMENTS_MAX_BYTES,
    _NATIVE_TOOL_CALL_MAX_COUNT,
    check_mutation_guard,
    hashlib,
    json,
    mutation_guard_required,
    normalize_apply_evidence,
    policy,
    staged_cleanup_paths,
    ToolSpec,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters.local_llm_shared import LocalLLMAdapterShared
else:
    LocalLLMAdapterShared = object


class LocalLLMAdapterToolsPart(LocalLLMAdapterShared):

    def run_turn(self, prompt: str) -> TurnResult:
        """Run one turn and normalize the legacy local-loop mapping to the common turn result."""

        result = self.start_turn(prompt)
        status = str(result.get("status") or "FAILED").upper()
        code = result.get("code")
        # A provider connection/protocol failure makes the local logical adapter unhealthy. Exhausting
        # a bounded model loop is a turn failure but leaves the provider usable for another prompt.
        fatal = status == "FAILED" and (
            code in (BACKEND_ERROR, DENIED_PARTIAL_APPLY, "DENIED_WORKSPACE_RECOVERY_REQUIRED")
            or self._gateway_failure is not None
        )
        return TurnResult(
            status=status,
            vendor_turn_id=str(result["turn_id"]) if result.get("turn_id") is not None else None,
            final_text=str(result["final"]) if result.get("final") is not None else None,
            error_code=str(code) if code is not None else None,
            fatal=fatal,
            partial_text=str(result["partial"]) if result.get("partial") else None,
            thinking_text=str(result["thinking"]) if result.get("thinking") else None,
        )

    @property
    def active_turn_id(self) -> str | None:
        with self._span_lock:
            return self._active_turn

    @property
    def workspace_recovery_paths(self) -> tuple[str, ...]:
        return self._workspace_recovery_paths

    @property
    def conversation_history(self) -> tuple[dict[str, str], ...]:
        """Read-only copy of the accepted complete-message history (primarily a proof surface)."""

        with self._history_lock:
            return tuple(dict(message) for message in self._history)

    @staticmethod
    def _gateway_open_metadata(
        turn_id: str, tool_call_id: str, name: str, args: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Builds tool_call open payload; includes run_process argv/exec fields ONLY for kaizen_run_process (never leaks write args)."""
        payload: dict[str, Any] = {
            "name": name,
            "tool_call_id": tool_call_id,
            "turn_id": turn_id,
        }
        if name == "kaizen_run_process":
            for key in ("executable", "argv", "cwd", "timeout_ms"):
                if key in args:
                    payload[key] = args[key]
        return payload

    @staticmethod
    def _native_tool_intents(value: Any) -> list[dict[str, Any]]:
        """Normalize bounded OpenAI function calls into untrusted ToolGateway intents."""

        if value is None:
            return []
        if not isinstance(value, list) or len(value) > _NATIVE_TOOL_CALL_MAX_COUNT:
            raise LocalLLMAdapterError(DENIED_TOOL_GATEWAY_UNAVAILABLE)
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, Mapping) or item.get("type") not in (None, "function"):
                raise LocalLLMAdapterError(DENIED_TOOL_GATEWAY_UNAVAILABLE)
            call_id = item.get("id")
            function = item.get("function")
            if not isinstance(call_id, str) or not call_id or len(call_id.encode("utf-8")) > 256 \
                    or call_id in seen or not isinstance(function, Mapping):
                raise LocalLLMAdapterError(DENIED_TOOL_GATEWAY_UNAVAILABLE)
            name = function.get("name")
            arguments = function.get("arguments")
            if not isinstance(name, str) or not name or len(name.encode("utf-8")) > 256 \
                    or not isinstance(arguments, str) \
                    or len(arguments.encode("utf-8")) > _NATIVE_TOOL_ARGUMENTS_MAX_BYTES:
                raise LocalLLMAdapterError(DENIED_TOOL_GATEWAY_UNAVAILABLE)
            try:
                args = json.loads(arguments)
            except (TypeError, ValueError) as error:
                raise LocalLLMAdapterError(DENIED_TOOL_GATEWAY_UNAVAILABLE) from error
            if not isinstance(args, dict):
                raise LocalLLMAdapterError(DENIED_TOOL_GATEWAY_UNAVAILABLE)
            seen.add(call_id)
            wire = {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": arguments},
            }
            normalized.append({"id": call_id, "name": name, "args": args, "wire": wire})
        return normalized

    @staticmethod
    def _gateway_result_metadata(result: Mapping[str, Any]) -> dict[str, Any]:
        """Allowlists a fixed safe key set and replaces raw stdout with sha256+byte-length (secret/size hygiene)."""
        nested = result.get("result")
        source = nested if isinstance(nested, Mapping) else result
        safe = {
            key: source[key]
            for key in (
                "exit_code", "timed_out", "truncated", "effects_unknown", "policy_decision",
                "applied", "change_count", "executor_status",
            )
            if key in source
        }
        stdout = source.get("stdout")
        if isinstance(stdout, str):
            encoded = stdout.encode("utf-8")
            safe.update({"stdout_sha256": hashlib.sha256(encoded).hexdigest(), "stdout_bytes": len(encoded)})
        safe.update(normalize_apply_evidence(source))
        return safe

    def _run_gateway_tool(
        self,
        turn_id: str,
        name: str,
        args: Mapping[str, Any],
        messages: list[dict[str, Any]],
        *,
        provider_tool_call_id: str | None = None,
    ) -> None:
        """Invoke one canonical tool once; ToolGateway is the sole policy/broker/mutation authority."""

        tool_call_id = self._id_factory("toolcall")
        self._emit(
            "tool_call", "open", correlation_id=tool_call_id,
            summary="Ollama tool opened",
            payload=self._gateway_open_metadata(turn_id, tool_call_id, name, args),
        )
        try:
            from ...tool_gateway import ToolContext

            if self._gateway is None:
                raise RuntimeError("gateway unavailable")
            result = self._gateway.execute(
                name,
                dict(args),
                ToolContext(
                    policy.Actor(
                        self._engine,
                        self.session_id or "unbound",
                        self.current_epoch,
                        thread_id=turn_id,
                    ),
                    self.current_epoch,
                    tool_call_id,
                ),
            )
            if not isinstance(result, Mapping):
                raise RuntimeError("gateway result invalid")
            normalized = dict(result)
        except Exception:  # noqa: BLE001 (model-facing failures are always safe structured values)
            normalized = {
                "status": "ERROR",
                "tool": name,
                "code": DENIED_TOOL_GATEWAY_UNAVAILABLE,
                "fatal": True,
            }
        status = str(normalized.get("status") or "DENIED").upper()
        code = normalized.get("code") if isinstance(normalized.get("code"), str) else None
        safe_result = self._gateway_result_metadata(normalized)
        recovery_paths = staged_cleanup_paths(safe_result)
        if recovery_paths:
            self._workspace_recovery_paths = recovery_paths
        persistence_required = safe_result.get("partial_apply") is True \
            or safe_result.get("mismatch_evidence_uncertain") is True \
            or code == "DENIED_WORKSPACE_RECOVERY_REQUIRED"
        try:
            self._emit(
                "tool_call",
                "close_ok" if status == "OK" else "close_fail",
                correlation_id=tool_call_id,
                summary=f"Ollama tool {status.lower()}",
                payload={"name": name, "tool_call_id": tool_call_id, "result": safe_result},
                code=code,
                persistence_required=persistence_required,
            )
        except Exception:
            normalized = {
                "status": "DENIED",
                "tool": name,
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                "fatal": True,
            }
        if normalized.get("fatal") is True:
            # The durable tool close is authoritative. Stop this turn before any fallible model-facing
            # serialization can race a second provider iteration over the governed fatal result.
            self._gateway_failure = dict(normalized)
            return
        try:
            serialized = json_text(normalized, sort_keys=True, separators=(",", ":"))
        except Exception:  # noqa: BLE001 (model-facing serialization failure terminalizes this turn)
            self._gateway_failure = {
                "status": "DENIED",
                "tool": name,
                "code": DENIED_TOOL_GATEWAY_UNAVAILABLE,
                "fatal": True,
            }
            return
        if provider_tool_call_id is not None:
            messages.append({
                "role": "tool",
                "tool_call_id": provider_tool_call_id,
                "name": name,
                "content": serialized,
            })
        else:
            messages.append({"role": "user", "content": f"tool_result {name}: " + serialized})

    def _run_gated_tool(self, turn_id: str, spec: ToolSpec, name: str, args: Mapping[str, Any],
                        messages: list[dict[str, Any]]) -> None:
        """THE GATE BETWEEN PARSE AND EXECUTE. Build a policy.RequestedAction from the (untrusted) tool
        name/args, open a ``tool_call`` span, run decide(), then dispatch on the result: allow -> run the
        runner (codex approved-path parity); deny -> declined with invariant_id (the denial-parity proof
        surface, EXACT codex parity); ask -> fail-closed resolve. Every branch appends a user message so
        the loop can continue; a deny/tool error NEVER crashes the turn."""
        tool_call_id = self._id_factory("toolcall")
        self._emit("tool_call", "open", correlation_id=tool_call_id, summary=f"tool call {name}",
                   payload={"tool": name, "args_keys": sorted(args.keys()), "turn_id": turn_id})

        # Project the untrusted args into the RequestedAction the chokepoint gates on (READ, never exec).
        action = policy.RequestedAction(
            actor=policy.Actor(self._engine, self.session_id or self._engine, self.current_epoch,
                               thread_id=turn_id),
            verb=spec.verb,
            targets=spec.resolve_targets(args),
            command=spec.resolve_command(args),
            raw={"cwd": self.session_cwd, "tool": name, "args": dict(args)},
        )
        decision = self.policy_engine.decide(action, self.current_epoch)

        if decision.result == policy.ALLOW:
            denial = check_mutation_guard(self._mutation_guard, action) if mutation_guard_required(action) else None
            if denial is not None:
                self._emit_mutation_guard_denial(decision, tool_call_id, name, denial, messages)
                return
            self._emit("approval", "resolved", correlation_id=decision.correlation_hash,
                       summary="tool allowed by policy rule",
                       payload={"decision": DECISION_APPROVED, "rule_id": decision.rule_id,
                                "tool_call_id": tool_call_id},
                       code=decision.rule_id)
            self._execute_tool(turn_id, tool_call_id, spec, name, args, messages)
            return

        if decision.result == policy.DENY:
            # EXACT codex parity: same event shape, same code (invariant_id or rule_id). This is what
            # makes a model-injected git push / protected write deny identically here.
            code = decision.invariant_id or decision.rule_id
            self._emit("approval", "declined", correlation_id=decision.correlation_hash,
                       summary="tool denied by policy invariant/rule",
                       payload={"decision": DECISION_DENIED, "invariant_id": decision.invariant_id,
                                "rule_id": decision.rule_id, "tool_call_id": tool_call_id},
                       code=code)
            self._emit("tool_call", "close_fail", correlation_id=tool_call_id,
                       summary=f"tool call {name} denied by policy",
                       payload={"tool": name, "tool_call_id": tool_call_id,
                                "invariant_id": decision.invariant_id, "rule_id": decision.rule_id},
                       code=code)
            messages.append({"role": "user", "content": (
                f"Tool {name!r} was denied by policy: {decision.reason}. Choose a different action or "
                "reply with a final answer.")})
            return

        # ask: fail-closed resolve (codex._resolve_non_allow parity).
        requires_diff_approval = name == "write_file" and spec.verb == "file_write"
        resolved = self._resolve_non_allow(
            decision,
            correlation_hint=tool_call_id,
            approval_request={
                "negotiated": True,
                "summary": f"Review file change from {name}",
                "diff_request": {"tool_name": name, "tool_input": dict(args)},
            } if requires_diff_approval else None,
        )
        if resolved.decision == DECISION_APPROVED:
            denial = check_mutation_guard(self._mutation_guard, action) if mutation_guard_required(action) else None
            if denial is not None:
                self._emit_mutation_guard_denial(decision, tool_call_id, name, denial, messages)
                return
            if self._approval_broker_cb is None:
                self._emit("approval", "resolved", correlation_id=decision.correlation_hash,
                           summary="tool approval resolved (human approve)",
                           payload={"decision": DECISION_APPROVED, "tool_call_id": tool_call_id})
            execute_args = dict(resolved.updated_input) if resolved.updated_input is not None else args
            self._execute_tool(
                turn_id, tool_call_id, spec, name, execute_args, messages,
                post_apply=resolved.post_apply,
            )
            return
        if self._approval_broker_cb is None:
            self._emit("approval", "declined", correlation_id=decision.correlation_hash,
                       summary="tool approval resolved (human/timeout deny)",
                       payload={"decision": DECISION_DENIED, "tool_call_id": tool_call_id})
        self._emit("tool_call", "close_fail", correlation_id=tool_call_id,
                   summary=f"tool call {name} denied at approval",
                   payload={"tool": name, "tool_call_id": tool_call_id})
        messages.append({"role": "user", "content": (
            f"Tool {name!r} was not approved. Choose a different action or reply with a final answer.")})

    def _emit_mutation_guard_denial(
        self,
        decision: policy.Decision,
        tool_call_id: str,
        name: str,
        denial: Mapping[str, Any],
        messages: list[dict[str, Any]],
    ) -> None:
        """Close an otherwise-approved tool fail-closed when the workspace writer guard refuses it."""

        code = str(denial["code"])
        payload: dict[str, Any] = {
            "decision": DECISION_DENIED,
            "denial_code": code,
            "tool": name,
            "tool_call_id": tool_call_id,
        }
        if isinstance(denial.get("holder"), Mapping):
            payload["holder"] = dict(denial["holder"])
        if self._approval_broker_cb is None or decision.result != policy.ASK:
            self._emit(
                "approval", "declined", correlation_id=decision.correlation_hash,
                summary="tool denied by workspace writer guard", payload=payload, code=code,
            )
        self._emit(
            "tool_call", "close_fail", correlation_id=tool_call_id,
            summary=f"tool call {name} denied by workspace writer guard",
            payload={"tool": name, "tool_call_id": tool_call_id, "denial_code": code}, code=code,
        )
        messages.append({
            "role": "user",
            "content": f"Tool {name!r} was not run: workspace writer guard denied it ({code}).",
        })

    def _execute_tool(self, turn_id: str, tool_call_id: str, spec: ToolSpec, name: str,
                      args: Mapping[str, Any], messages: list[dict[str, Any]],
                      *, post_apply: Callable[[], Mapping[str, Any]] | None = None) -> None:
        """Run an ALLOWED tool's runner (decide() already ALLOWed). A runner exception is a tool error,
        not a turn error: close the tool_call close_fail (code TOOL_ERROR) and feed the error back so the
        model can recover, the turn continues. Success closes close_ok and appends the tool_result."""
        try:
            result = spec.run(args)
        except Exception as error:  # noqa: BLE001 (a tool failure recovers, it never ends the turn)
            self._log(f"tool {name} runner error: {shown_error(error)}")
            self._emit("tool_call", "close_fail", correlation_id=tool_call_id,
                       summary=f"tool call {name} runner error", code=TOOL_ERROR,
                       payload={"tool": name, "tool_call_id": tool_call_id, "error": shown_error(error)})
            messages.append({"role": "user", "content": f"tool_error {name}: {shown_error(error)}"})
            if post_apply is not None:
                self._audit_tool_apply(tool_call_id, name, post_apply, close_tool_on_failure=False)
            return
        if post_apply is not None and not self._audit_tool_apply(tool_call_id, name, post_apply):
            return
        self._emit("tool_call", "close_ok", correlation_id=tool_call_id,
                   summary=f"tool call {name} completed",
                   payload={"tool": name, "tool_call_id": tool_call_id})
        messages.append({"role": "user", "content": f"tool_result {name}: {result}"})

    def _audit_tool_apply(
        self,
        tool_call_id: str,
        name: str,
        callback: Callable[[], Mapping[str, Any]],
        *,
        close_tool_on_failure: bool = True,
    ) -> bool:
        """Return apply proof; on failure record recovery state and optionally close the tool span."""
        try:
            result = callback()
        except Exception:  # noqa: BLE001 (missing audit proof pauses the conversation fail-closed)
            result = {
                "status": "DENIED",
                "code": DENIED_PARTIAL_APPLY,
                "partial_apply": True,
                "mismatches": [{"path": "", "reason": "post_apply_audit_unavailable"}],
            }
        if isinstance(result, Mapping) and result.get("status") == "OK":
            self._emit(
                "verification", "point", correlation_id=tool_call_id,
                summary=f"tool call {name} post-apply hashes verified",
                payload={"tool": name, "tool_call_id": tool_call_id,
                         "partial_apply": False, "mismatches": []},
            )
            return True
        evidence = normalize_apply_evidence(
            result if isinstance(result, Mapping) else {"partial_apply": True, "mismatches": None},
        )
        self._post_apply_failure = {"code": DENIED_PARTIAL_APPLY, **evidence}
        payload = {"tool": name, "tool_call_id": tool_call_id, **evidence}
        try:
            self._emit(
                "verification", "point", correlation_id=tool_call_id,
                summary=f"tool call {name} post-apply hashes mismatched", code=DENIED_PARTIAL_APPLY,
                payload=payload, persistence_required=True,
            )
        except Exception:
            self._post_apply_failure["code"] = "DENIED_WORKSPACE_RECOVERY_REQUIRED"
            return False
        if close_tool_on_failure:
            try:
                self._emit(
                    "tool_call", "close_fail", correlation_id=tool_call_id,
                    summary=f"tool call {name} post-apply hash mismatch", code=DENIED_PARTIAL_APPLY,
                    payload=payload, persistence_required=True,
                )
            except Exception:
                self._post_apply_failure["code"] = "DENIED_WORKSPACE_RECOVERY_REQUIRED"
        return False

