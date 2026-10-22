"""Bounded ClaudeCliAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, Mapping, TYPE_CHECKING

from ..claude_cli_support import ClaudeCliAdapterError

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, MutationGuard
    from kaizen_components.orchestration.adapters.claude_cli_shared import ClaudeCliAdapterShared
else:
    ClaudeCliAdapterShared = object


class ClaudeCliAdapterControlPart(ClaudeCliAdapterShared):

    def steer(self, text: str) -> Mapping[str, Any]:
        del text
        return {"status": "DENIED", "code": "DENIED_STEER_UNSUPPORTED"}

    def interrupt(self) -> Mapping[str, Any]:
        with self._state_lock:
            child = self._child
            turn_id = self._active_turn
            if turn_id is None:
                return {"status": "DENIED", "code": "DENIED_NO_ACTIVE_TURN"}
            self._cancel_requested = True
        capture_failure = None
        try:
            self._record_gap(turn_id, "turn_interrupted_before_terminal")
        except ClaudeCliAdapterError as error:
            capture_failure = error.code
        proven = True
        if child is not None and child.poll() is None:
            try:
                child.kill_tree()
                proven = child.poll() is not None
            except Exception as error:
                self._logger(f"Claude CLI interrupt failed ({type(error).__name__})")
                proven = False
        return {
            "status": "OK" if proven and capture_failure is None else "ERROR",
            "interrupted": proven,
            "turn_id": turn_id,
            "termination_proven": proven,
            **(
                {"code": capture_failure}
                if capture_failure is not None
                else {}
                if proven
                else {"code": "DENIED_WORKSPACE_RECOVERY_REQUIRED"}
            ),
        }

    def close(self) -> Mapping[str, Any]:
        if self.active_turn_id is not None:
            return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE", "termination_proven": True}
        with self._state_lock:
            self._closed = True
        return {"status": "OK", "closed": True, "termination_proven": True}

    def kill(self) -> Mapping[str, Any]:
        with self._state_lock:
            self._closed = True
            self._cancel_requested = True
            child = self._child
            turn_id = self._active_turn
        capture_failure = None
        if turn_id is not None:
            try:
                self._record_gap(turn_id, "turn_killed_before_terminal")
            except ClaudeCliAdapterError as error:
                capture_failure = error.code
        proven = True
        if child is not None and child.poll() is None:
            try:
                child.kill_tree()
                proven = child.poll() is not None
            except Exception as error:
                self._logger(f"Claude CLI kill failed ({type(error).__name__})")
                proven = False
        return {
            "status": "OK" if proven and capture_failure is None else "ERROR",
            "killed": True,
            "termination_proven": proven,
            **(
                {"code": capture_failure}
                if capture_failure is not None
                else {}
                if proven
                else {"code": "DENIED_WORKSPACE_RECOVERY_REQUIRED"}
            ),
        }

    def on_approval(self, callback: Callable[[dict[str, Any]], str]) -> None:
        self._approval_cb = callback

    def on_delta(self, callback: Callable[[dict[str, Any]], None]) -> None:
        self._delta_cb = callback

    def set_mutation_guard(self, callback: MutationGuard | None) -> None:
        self._mutation_guard = callback

    def set_approval_broker(self, callback: ApprovalBrokerCallback | None) -> None:
        self._approval_broker_cb = callback

    def set_audit_gate(self, callback: ApprovalBrokerCallback | None) -> None:
        self._audit_gate = callback

    def on_workflow(
        self,
        callback: Callable[[dict[str, Any]], Mapping[str, Any] | None],
    ) -> None:
        self._workflow_cb = callback

    def set_workflow_authorizer(
        self,
        callback: Callable[[dict[str, Any]], Mapping[str, Any]] | None,
    ) -> None:
        self._workflow_authorizer = callback


__all__ = [
    "ClaudeCliAdapterControlPart",
]
