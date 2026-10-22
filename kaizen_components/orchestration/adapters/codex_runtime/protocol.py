"""Bounded CodexAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from ....paths import shown_error
from ..codex_support import (
    APPROVAL_METHOD,
    AUTH_REFRESH_METHOD,
    CODEX_PROTOCOL_ERROR,
    DECISION_APPROVED,
    DECISION_DENIED,
    FILE_CHANGE_APPROVAL_METHOD,
    LEGACY_APPROVAL_METHODS,
    LEGACY_EXEC_APPROVAL_METHOD,
    LEGACY_PATCH_APPROVAL_METHOD,
    MCP_ELICITATION_METHOD,
    PERMISSIONS_APPROVAL_METHOD,
    USER_INPUT_METHODS,
    WIRE_ACCEPT,
    WIRE_DECLINE,
    CodexAdapterError,
    Mapping,
    check_mutation_guard,
    mutation_guard_required,
    policy,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters.codex_shared import CodexAdapterShared
else:
    CodexAdapterShared = object


class CodexAdapterProtocolPart(CodexAdapterShared):

    def _handle_disconnect(self) -> None:
        """(confirmed) marks the RPC channel disconnected (unless intentionally closing) and wakes any turn waiter so run_turn returns CODEX_CHILD_EXITED."""
        if not self._closing and self.active_turn_id is not None and self._capture_failure is None:
            try:
                self._capture_gap("app_server_disconnected_before_turn_terminal")
            except CodexAdapterError:
                pass
        with self._turn_condition:
            self._disconnected = not self._closing
            self._turn_condition.notify_all()

    def _handle_notification(self, method: str, params: dict[str, Any]) -> None:
        # Deltas + non-span notifications go to on_event only. Span-shaped
        # notifications drive the recorder.
        """(confirmed) dispatches vendor notifications (turn/item started/completed) to span open/close + final-text rendezvous; on_event sink receives all raw notifications first."""
        if self._event_cb is not None:
            try:
                self._event_cb({"method": method, "params": params})
            except Exception as error:  # noqa: BLE001 (an event-sink bug must not affect the reader)
                self._log(f"on_event sink error: {shown_error(error)}")

        if method == "turn/started":
            turn = params.get("turn") or {}
            turn_id = turn.get("id")
            if turn_id:
                # The reader may see turn/started before start_turn's result returns; open idempotently.
                self._open_turn(turn_id)
        elif method == "item/started":
            item = params.get("item") or {}
            item_id = item.get("id")
            if item_id and isinstance(item, Mapping):
                with self._span_lock:
                    self._item_details[str(item_id)] = dict(item)
            if item_id and item.get("type") == "commandExecution":
                with self._span_lock:
                    new = item_id not in self._open_items
                    self._open_items.add(item_id)
                if new:
                    self._emit("subagent", "open", correlation_id=item_id,
                               summary="codex command item started",
                               payload={"item_id": item_id, "item_type": item.get("type")})
        elif method == "item/completed":
            item = params.get("item") or {}
            item_id = item.get("id")
            turn_id = params.get("turnId")
            if item_id and isinstance(item, Mapping):
                with self._span_lock:
                    self._item_details[str(item_id)] = dict(item)
            if item.get("type") == "agentMessage" and isinstance(turn_id, str) and isinstance(item.get("text"), str):
                # A completed final_answer wins over commentary. A later final item naturally replaces
                # an earlier one; the terminal rendezvous consumes the last authoritative message.
                with self._turn_condition:
                    if item.get("phase") == "final_answer" or turn_id not in self._turn_final_text:
                        self._turn_final_text[turn_id] = item["text"]
            if item_id:
                with self._span_lock:
                    was_open = item_id in self._open_items
                    self._open_items.discard(item_id)
                if was_open:
                    status = item.get("status")
                    marker = "close_fail" if status in ("declined", "failed", "aborted") else "close_ok"
                    # received_decision/command_run echo the vendor's view of the approval reply:
                    # the wire-vocabulary regression guard (tests assert accept/decline arrived).
                    self._emit("subagent", marker, correlation_id=item_id,
                               summary="codex command item completed",
                               payload={"item_id": item_id, "status": status,
                                        "received_decision": item.get("receivedDecision"),
                                        "command_run": item.get("commandRun")})
        elif method == "turn/completed":
            turn = params.get("turn") or {}
            turn_id = turn.get("id") or self._active_turn
            status = turn.get("status")
            if turn_id:
                with self._turn_condition:
                    for item in turn.get("items", []) if isinstance(turn.get("items"), list) else []:
                        if (isinstance(item, Mapping) and item.get("type") == "agentMessage"
                                and isinstance(item.get("text"), str)):
                            if item.get("phase") == "final_answer" or turn_id not in self._turn_final_text:
                                self._turn_final_text[str(turn_id)] = str(item["text"])
                if status == "interrupted":
                    self._close_turn_canceled(turn_id, reason="interrupted")
                else:
                    self._close_turn(turn_id, "close_ok" if status == "completed" else "close_fail",
                                     status=status)
                with self._turn_condition:
                    self._turn_terminal[str(turn_id)] = dict(turn) if isinstance(turn, Mapping) else {}
                    self._turn_condition.notify_all()

    @staticmethod
    def _malformed_approval_reply(method: str) -> dict[str, Any]:
        if method in (APPROVAL_METHOD, FILE_CHANGE_APPROVAL_METHOD):
            return {"decision": WIRE_DECLINE}
        if method == PERMISSIONS_APPROVAL_METHOD:
            return {"permissions": {}, "scope": "turn"}
        if method in USER_INPUT_METHODS:
            return {"answers": {}}
        if method == MCP_ELICITATION_METHOD:
            return {"action": "decline"}
        if method in LEGACY_APPROVAL_METHODS:
            return {"decision": "denied"}
        return {"error": {"code": -32601, "message": "unhandled server request"}}

    def _approval_shape_valid(self, method: str, params: Mapping[str, Any]) -> bool:
        """Validate only protocol fields needed for a safe, attributable policy decision."""
        def nonempty(name: str) -> bool:
            return isinstance(params.get(name), str) and bool(str(params[name]).strip())

        if method == APPROVAL_METHOD:
            command = params.get("command")
            return (nonempty("threadId") and nonempty("turnId") and nonempty("itemId")
                    and ((isinstance(command, str) and bool(command.strip()))
                         or (isinstance(command, list) and bool(command)
                             and all(isinstance(part, str) for part in command))))
        if method == FILE_CHANGE_APPROVAL_METHOD:
            return (nonempty("threadId") and nonempty("turnId") and nonempty("itemId")
                    and bool(self._file_targets(params)))
        if method == PERMISSIONS_APPROVAL_METHOD:
            return (nonempty("threadId") and nonempty("turnId") and nonempty("itemId")
                    and isinstance(params.get("permissions"), Mapping) and bool(params["permissions"]))
        if method in USER_INPUT_METHODS:
            questions = params.get("questions")
            return (nonempty("threadId") and nonempty("turnId") and isinstance(questions, list)
                    and bool(questions) and all(
                        isinstance(question, Mapping) and isinstance(question.get("id"), str)
                        and bool(str(question.get("id") or "").strip())
                        for question in questions
                    ))
        if method == MCP_ELICITATION_METHOD:
            return (nonempty("threadId") and nonempty("turnId")
                    and params.get("mode") in ("form", "openai/form")
                    and isinstance(params.get("requestedSchema"), Mapping))
        if method == LEGACY_EXEC_APPROVAL_METHOD:
            command = params.get("command")
            return (nonempty("callId") and nonempty("conversationId")
                    and ((isinstance(command, str) and bool(command.strip()))
                         or (isinstance(command, list) and bool(command))))
        if method == LEGACY_PATCH_APPROVAL_METHOD:
            return (nonempty("callId") and nonempty("conversationId")
                    and isinstance(params.get("fileChanges"), Mapping) and bool(params["fileChanges"]))
        return False

    def _handle_server_request(self, request_id: int | str, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """Answer every installed approval/interaction family through the immutable policy snapshot."""
        if method in (APPROVAL_METHOD, FILE_CHANGE_APPROVAL_METHOD, PERMISSIONS_APPROVAL_METHOD,
                      MCP_ELICITATION_METHOD, LEGACY_EXEC_APPROVAL_METHOD, LEGACY_PATCH_APPROVAL_METHOD) \
                or method in USER_INPUT_METHODS:
            if not self._approval_shape_valid(method, params):
                self._emit(
                    "transport", "point", summary="malformed codex approval request denied",
                    payload={"method": method}, code=CODEX_PROTOCOL_ERROR,
                )
                return self._malformed_approval_reply(method)
        if method == APPROVAL_METHOD:
            return self._answer_approval(params)
        if method == FILE_CHANGE_APPROVAL_METHOD:
            return self._answer_file_change(params, legacy=False)
        if method == PERMISSIONS_APPROVAL_METHOD:
            return self._answer_permissions(params)
        if method in USER_INPUT_METHODS:
            return self._answer_user_input(params)
        if method == MCP_ELICITATION_METHOD:
            return self._answer_mcp_elicitation(params)
        if method == LEGACY_EXEC_APPROVAL_METHOD:
            return self._answer_legacy_exec(params)
        if method == LEGACY_PATCH_APPROVAL_METHOD:
            return self._answer_file_change(params, legacy=True)
        if method == AUTH_REFRESH_METHOD:
            self._emit("auth", "point", summary="codex auth-refresh server request",
                       payload={"method": method})
            return {"error": {"code": -32000, "message": "auth refresh not serviced by adapter"}}
        self._log("codex: unknown server request denied safely")
        self._emit("transport", "point", summary="unknown codex server request denied safely",
                   payload={"method": method})
        return {"error": {"code": -32601, "message": f"unhandled server request: {method}"}}

    def _actor(self, params: Mapping[str, Any]) -> policy.Actor:
        thread_id = params.get("threadId") or params.get("conversationId") or self.thread_id
        return policy.Actor(self._engine, self.session_id or "codex", self.current_epoch,
                            str(thread_id) if thread_id else None)

    def _resolve_action(self, action: policy.RequestedAction, params: Mapping[str, Any], request_type: str) -> bool:
        decision = self.policy_engine.decide(action, self.current_epoch)
        item_id = params.get("itemId") or params.get("callId")
        base = {"request_type": request_type, "item_id": item_id}
        guardable = request_type not in ("requestUserInput", "mcpElicitation") \
            and mutation_guard_required(action)
        if decision.result == policy.ALLOW:
            denial = check_mutation_guard(self._mutation_guard, action) if guardable else None
            if denial is not None:
                self._emit_mutation_guard_denial(action, decision, base, denial)
                return False
            self._emit(
                "approval", "resolved", correlation_id=decision.correlation_hash,
                summary=f"{request_type} allowed by policy",
                payload={**base, "decision": DECISION_APPROVED, "rule_id": decision.rule_id},
                code=decision.rule_id,
            )
            return True
        if decision.result == policy.DENY:
            self._emit(
                "approval", "declined", correlation_id=decision.correlation_hash,
                summary=f"{request_type} denied by policy",
                payload={**base, "decision": DECISION_DENIED, "invariant_id": decision.invariant_id,
                         "rule_id": decision.rule_id},
                code=decision.invariant_id or decision.rule_id,
            )
            return False
        resolved = self._resolve_non_allow(decision, correlation_hint=item_id)
        approved = resolved == DECISION_APPROVED
        if approved:
            denial = check_mutation_guard(self._mutation_guard, action) if guardable else None
            if denial is not None:
                self._emit_mutation_guard_denial(action, decision, base, denial)
                return False
        if self._approval_broker_cb is None:
            self._emit(
                "approval", "resolved" if approved else "declined", correlation_id=decision.correlation_hash,
                summary=f"{request_type} resolved ({'approve' if approved else 'deny'})",
                payload={**base, "decision": DECISION_APPROVED if approved else DECISION_DENIED},
            )
        return approved

    def _emit_mutation_guard_denial(
        self,
        action: policy.RequestedAction,
        decision: policy.Decision,
        base: Mapping[str, Any],
        denial: Mapping[str, Any],
    ) -> None:
        """Record a final workspace denial before the adapter returns any vendor allow response."""

        code = str(denial["code"])
        payload: dict[str, Any] = {
            **dict(base),
            "decision": DECISION_DENIED,
            "denial_code": code,
            "verb": action.verb,
        }
        if isinstance(denial.get("holder"), Mapping):
            payload["holder"] = dict(denial["holder"])
        if self._approval_broker_cb is None or decision.result != policy.ASK:
            self._emit(
                "approval", "declined", correlation_id=decision.correlation_hash,
                summary=f"{base.get('request_type') or 'action'} denied by workspace writer guard",
                payload=payload, code=code,
            )
        item_id = base.get("item_id")
        self._emit(
            "tool_call", "close_fail",
            correlation_id=str(item_id or decision.correlation_hash),
            summary="codex action denied by workspace writer guard",
            payload={"item_id": item_id, "verb": action.verb, "denial_code": code}, code=code,
        )

    def _command_action(self, params: Mapping[str, Any]) -> policy.RequestedAction:
        """(confirmed) builds a RequestedAction (verb=net for networkApprovalContext, else exec) from an approval params mapping for the policy chokepoint."""
        command = params.get("command")
        if isinstance(command, list):
            command = " ".join(str(part) for part in command)
        network = params.get("networkApprovalContext")
        if isinstance(network, Mapping):
            target = "://".join(str(network.get(key) or "") for key in ("protocol", "host")).strip(":/")
            return policy.RequestedAction(
                actor=self._actor(params), verb="net", targets=(target,) if target else (),
                raw={"cwd": params.get("cwd"), "vendor": dict(params)},
            )
        return policy.RequestedAction(
            actor=self._actor(params), verb="exec", command=command if isinstance(command, str) else None,
            raw={"cwd": params.get("cwd"), "vendor": dict(params)},
        )

    def _answer_approval(self, params: dict[str, Any]) -> dict[str, Any]:
        approved = self._resolve_action(self._command_action(params), params, "commandExecution")
        return {"decision": WIRE_ACCEPT if approved else WIRE_DECLINE}

    def _answer_legacy_exec(self, params: dict[str, Any]) -> dict[str, Any]:
        approved = self._resolve_action(self._command_action(params), params, "legacyExecCommand")
        return {"decision": "approved" if approved else "denied"}

    def _file_targets(self, params: Mapping[str, Any]) -> tuple[str, ...]:
        """(added) dedupes file_write policy targets from grantRoot + fileChanges keys + the cached item's changes (path/movePath/move_path); order-preserving. Non-obvious and security-relevant (drives the file_write decision targets)."""
        targets: list[str] = []
        grant_root = params.get("grantRoot")
        if isinstance(grant_root, str):
            targets.append(grant_root)
        file_changes = params.get("fileChanges")
        if isinstance(file_changes, Mapping):
            targets.extend(str(path) for path in file_changes if isinstance(path, str))
        item_id = params.get("itemId")
        item = self._item_details.get(str(item_id), {}) if item_id else {}
        for change in item.get("changes", []) if isinstance(item.get("changes"), list) else []:
            if not isinstance(change, Mapping):
                continue
            for key in ("path", "movePath", "move_path"):
                value = change.get(key)
                if isinstance(value, str):
                    targets.append(value)
        return tuple(dict.fromkeys(targets))

    def _answer_file_change(self, params: dict[str, Any], *, legacy: bool) -> dict[str, Any]:
        cwd = params.get("cwd")
        if not cwd and self._policy_snapshot is not None:
            cwd = self._policy_snapshot.workspace_root
        action = policy.RequestedAction(
            actor=self._actor(params), verb="file_write", targets=self._file_targets(params),
            raw={"cwd": cwd, "vendor": dict(params)},
        )
        approved = self._resolve_action(action, params, "legacyPatch" if legacy else "fileChange")
        if legacy:
            return {"decision": "approved" if approved else "denied"}
        return {"decision": WIRE_ACCEPT if approved else WIRE_DECLINE}

    def _permission_actions(self, params: Mapping[str, Any]) -> list[policy.RequestedAction]:
        """(confirmed) fans a request-permissions payload into one RequestedAction per net/file_read/file_write grant; empty/unmodeled shape falls back to a single generic tool action."""
        requested = params.get("permissions")
        if not isinstance(requested, Mapping):
            return [policy.RequestedAction(actor=self._actor(params), verb="tool", raw={"vendor": dict(params)})]
        actions: list[policy.RequestedAction] = []
        network = requested.get("network")
        if isinstance(network, Mapping) and network.get("enabled"):
            actions.append(policy.RequestedAction(actor=self._actor(params), verb="net", raw={"vendor": dict(params)}))
        filesystem = requested.get("fileSystem")
        if isinstance(filesystem, Mapping):
            for verb, key in (("file_read", "read"), ("file_write", "write")):
                values = filesystem.get(key)
                if isinstance(values, list) and values:
                    actions.append(policy.RequestedAction(
                        actor=self._actor(params), verb=verb,
                        targets=tuple(str(value) for value in values), raw={"cwd": params.get("cwd")},
                    ))
            for entry in filesystem.get("entries", []) if isinstance(filesystem.get("entries"), list) else []:
                if not isinstance(entry, Mapping):
                    continue
                access = entry.get("access")
                path_spec = entry.get("path")
                target = path_spec.get("path") if isinstance(path_spec, Mapping) else None
                verb = "file_write" if access == "write" else "file_read"
                actions.append(policy.RequestedAction(
                    actor=self._actor(params), verb=verb,
                    targets=(str(target),) if target else (), raw={"cwd": params.get("cwd"), "vendor": dict(entry)},
                ))
        return actions or [policy.RequestedAction(actor=self._actor(params), verb="tool", raw={"vendor": dict(params)})]

    def _answer_permissions(self, params: dict[str, Any]) -> dict[str, Any]:
        approved = all(self._resolve_action(action, params, "permissions")
                       for action in self._permission_actions(params))
        requested = params.get("permissions")
        granted = dict(requested) if approved and isinstance(requested, Mapping) else {}
        return {"permissions": granted, "scope": "turn"}

