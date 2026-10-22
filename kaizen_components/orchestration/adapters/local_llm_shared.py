"""The members the LocalLLMAdapter parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from _thread import LockType
from collections import deque
from pathlib import Path
from threading import Event, RLock
from typing import Any, Callable, Mapping

from kaizen_components.orchestration import policy
from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, BrokerApprovalResult, MutationGuard
from kaizen_components.orchestration.adapters.local_llm_support import ToolSpec
from kaizen_components.orchestration.adapters.local_model_io import LocalModelIOBinder
from kaizen_components.orchestration.children import OwnedChild
from kaizen_components.orchestration.policy_support import PolicyEngine


class LocalLLMAdapterShared:
    _active_turn: str | None
    _apply_recovery_callback_factory: Callable[[], Callable[[Mapping[str, Any] | None], bool] | None] | None
    _approval_broker_cb: ApprovalBrokerCallback | None
    _approval_timeout: float
    _backend_flags: dict[str, bool]
    _clock: Callable[[], float]
    _closed: bool
    _delta_cb: Callable[[dict[str, Any]], None] | None
    _engine: str
    _gateway: Any
    _gateway_factory: Callable[..., Any] | None
    _gateway_failure: dict[str, Any] | None
    _gateway_mode: bool
    _history: list[dict[str, str]]
    _history_lock: RLock
    _id_factory: Callable[[str], str] | Callable[[Any], str]
    _interrupt: Event
    _killed: bool
    _log: Callable[[str], None] | Callable[[Any], None]
    _max_turns: int
    _model: str | None
    _model_io: LocalModelIOBinder | None
    _mutation_guard: MutationGuard | None
    _native_tools_enabled: bool
    _post_apply_failure: dict[str, Any] | None
    _provider_target_id: str | None
    _reasoning_effort: str | None
    _recorder: Callable[[dict[str, Any]], None] | Callable[[Any], None]
    _span_lock: RLock
    _steer_lock: LockType
    _steer_queue: deque[str]
    _tool_spawner: Callable[..., OwnedChild]
    _tools: dict[str, ToolSpec]
    _transport_id: str | None
    _turn_closed: set[str]
    _turn_opened: set[str]
    _workspace_path_authority: None
    _workspace_root: Path | None
    current_epoch: int
    policy_engine: PolicyEngine
    session_cwd: str | None
    session_id: str | None

    def _close_turn(
        self,
        turn_id: str,
        marker: str,
        *,
        status: str | None,
        code: str | None=...,
        payload_extra: dict[str, Any] | None=...,
    ) -> None: ...
    def _consume_next_turn_artifacts(self) -> list[dict[str, Any]]: ...
    def _drain_steer_into(self, messages: list[dict[str, Any]]) -> None: ...
    def _emit(
        self,
        event_kind: str,
        marker: str,
        *,
        summary: str,
        correlation_id: str | None=...,
        payload: dict[str, Any] | None=...,
        code: str | None=...,
        persistence_required: bool=...,
    ) -> None: ...
    def _emit_delta(self, turn_id: str, fragment: Any) -> None: ...
    def _make_gateway(self, snapshot: Any) -> Any: ...
    @staticmethod
    def _native_tool_intents(value: Any) -> list[dict[str, Any]]: ...
    def _provider_options(self, overrides: Mapping[str, Any] | None) -> dict[str, Any]: ...
    def _resolve_non_allow(
        self,
        decision: policy.Decision,
        *,
        correlation_hint: Any=...,
        approval_request: Mapping[str, Any] | None=...,
    ) -> BrokerApprovalResult: ...
    def _resolve_provider(self) -> Callable[..., dict[str, Any]]: ...
    def _run_gated_tool(
        self,
        turn_id: str,
        spec: ToolSpec,
        name: str,
        args: Mapping[str, Any],
        messages: list[dict[str, Any]],
    ) -> None: ...
    def _run_gateway_tool(
        self,
        turn_id: str,
        name: str,
        args: Mapping[str, Any],
        messages: list[dict[str, Any]],
        *,
        provider_tool_call_id: str | None=...,
    ) -> None: ...
    def _system_prompt(self) -> str: ...
    def bind_session(self, session_id: str | None) -> None: ...
    def clear_next_turn_artifacts(self) -> None: ...
    def start_session(self, cwd: str | None=..., profile: Mapping[str, Any] | None=...) -> dict[str, Any]: ...
    def start_turn(self, prompt: str, overrides: Mapping[str, Any] | None=...) -> dict[str, Any]: ...
