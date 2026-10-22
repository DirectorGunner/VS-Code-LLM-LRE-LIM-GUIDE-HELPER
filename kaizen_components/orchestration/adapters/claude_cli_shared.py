"""The members the ClaudeCliAdapter parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any, Callable, Mapping

from kaizen_components.orchestration import children
from kaizen_components.orchestration.adapters.claude_adapter_errors import ClaudeCliAdapterError
from kaizen_components.orchestration.children import OwnedChild


class ClaudeCliAdapterShared:
    _active_turn: str | None
    _child: children.OwnedChild | None
    _closed: bool
    _gap_turns: set[str]
    _logger: Callable[[str], None] | Callable[[Any], None]
    _profile: dict[str, Any]
    _spawner: Callable[..., OwnedChild]
    _state_lock: RLock
    _terminal_turns: set[str]
    _vendor_session_id: str
    _workspace_root: Path | None

    def _argv(self) -> list[str]: ...
    def _capture_frame(self, frame: Mapping[str, Any], raw: bytes, turn_id: str) -> None: ...
    def _child_env(self) -> dict[str, str]: ...
    def _delta(self, turn_id: str, text: str) -> None: ...
    def _drain_stderr(self, child: children.OwnedChild, turn_id: str, errors: list[ClaudeCliAdapterError]) -> None: ...
    def _record_capture(
        self,
        capture_kind: str,
        raw: bytes,
        *,
        turn_id: str,
        display_text: str | None=...,
        source_event_id: str | None=...,
        source_timestamp: str | None=...,
        summary: str | None=...,
        metadata: Mapping[str, Any] | None=...,
    ) -> None: ...
    def _record_gap(self, turn_id: str, reason: str, *, after_terminal: bool=...) -> None: ...
    def _record_limit_bytes_and_gap(
        self,
        stream: str,
        raw: bytes,
        turn_id: str,
        reason: str,
        *,
        after_terminal: bool=...,
    ) -> None: ...
    @property
    def active_turn_id(self) -> str | None: ...
