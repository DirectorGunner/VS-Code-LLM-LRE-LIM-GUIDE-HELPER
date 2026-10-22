"""The members the CodexAdapter parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from pathlib import Path
from threading import Condition, RLock
from typing import Any, Callable, Mapping

from kaizen_components.orchestration import children, policy
from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, MutationGuard
from kaizen_components.orchestration.adapters.codex_lease_support import _LeaseRegistry
from kaizen_components.orchestration.adapters.codex_rpc_support import _JsonRpcClient
from kaizen_components.orchestration.policy_support import PolicyEngine


class CodexAdapterShared:
    _active_turn: str | None
    _approval_broker_cb: ApprovalBrokerCallback | None
    _approval_cb: Callable[[dict[str, Any]], str] | None
    _approval_timeout: float
    _boundary: dict[str, Any]
    _capture_failure: str | None
    _capture_lock: RLock
    _capture_root_id: str
    _child: children.OwnedChild | None
    _clock: Callable[[], float]
    _closing: bool
    _cmd: list[str]
    _disconnected: bool
    _engine: str
    _event_cb: Callable[[dict[str, Any]], None] | None
    _item_details: dict[str, dict[str, Any]]
    _lease: _LeaseRegistry
    _log: Callable[[str], None] | Callable[[Any], None]
    _mutation_guard: MutationGuard | None
    _nonce: Any
    _open_items: set[str]
    _policy_snapshot: policy.PolicySnapshot | None
    _recorder: Callable[[dict[str, Any]], None] | Callable[[Any], None]
    _rpc: _JsonRpcClient | None
    _runtime_readiness: dict[str, Any]
    _span_lock: RLock
    _turn_closed: set[str]
    _turn_condition: Condition
    _turn_final_text: dict[str, str]
    _turn_opened: set[str]
    _turn_partial_text: dict[str, str]
    _turn_terminal: dict[str, dict[str, Any]]
    _turn_timeout: float
    current_epoch: int
    observe_only: bool
    policy_engine: PolicyEngine
    server_version: tuple[int, int, int] | None
    session_id: str | None
    thread_id: str | None
    transport_id: str
    user_agent: str | None

    def _actor(self, params: Mapping[str, Any]) -> policy.Actor: ...
    def _answer_mcp_elicitation(self, params: dict[str, Any]) -> dict[str, Any]: ...
    def _answer_user_input(self, params: dict[str, Any]) -> dict[str, Any]: ...
    def _assert_schema_safety(self, capabilities: Mapping[str, Any]) -> None: ...
    def _capture_gap(self, reason: str) -> None: ...
    def _capture_wire(
        self,
        direction: str,
        raw: bytes,
        message: Mapping[str, Any] | None,
        context_method: str | None,
    ) -> None: ...
    def _close_turn(self, turn_id: str, marker: str, *, status: str | None) -> None: ...
    def _close_turn_canceled(self, turn: str, *, reason: str) -> None: ...
    def _emit(
        self,
        event_kind: str,
        marker: str,
        *,
        summary: str,
        correlation_id: str | None=...,
        payload: dict[str, Any] | None=...,
        code: str | None=...,
    ) -> None: ...
    def _emit_mutation_guard_denial(
        self,
        action: policy.RequestedAction,
        decision: policy.Decision,
        base: Mapping[str, Any],
        denial: Mapping[str, Any],
    ) -> None: ...
    def _handle_disconnect(self) -> None: ...
    def _handle_notification(self, method: str, params: dict[str, Any]) -> None: ...
    def _handle_server_request(self, request_id: int | str, method: str, params: dict[str, Any]) -> dict[str, Any]: ...
    def _open_rpc(self) -> _JsonRpcClient: ...
    def _open_turn(self, turn_id: str) -> None: ...
    def _probe_runtime_catalog(self) -> tuple[list[dict[str, Any]], dict[str, Any]]: ...
    def _require_orchestrate(self, verb: str) -> None: ...
    def _resolve_action(self, action: policy.RequestedAction, params: Mapping[str, Any], request_type: str) -> bool: ...
    def _resolve_non_allow(self, decision: policy.Decision, *, correlation_hint: Any=...) -> str: ...
    def _schema_runtime_dir(self) -> Path: ...
    def _stop_runtime(self) -> list[str]: ...
    def _synthesize_item_closes(self, reason: str) -> None: ...
    @property
    def active_turn_id(self) -> str | None: ...
    @property
    def effective_profile(self) -> dict[str, Any]: ...
    def kill(self) -> dict[str, Any]: ...
    def start_session(self, cwd: str | None=..., profile: Mapping[str, Any] | None=...) -> dict[str, Any]: ...
