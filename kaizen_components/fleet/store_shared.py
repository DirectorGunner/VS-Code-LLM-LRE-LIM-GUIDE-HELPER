"""The members the FleetStore parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from sqlite3 import Connection
from threading import RLock
from typing import Any


class FleetStoreShared:
    _conn: Connection | None
    _lock: RLock
    _logger: Any
    _readonly: bool
    hub_attached: bool

    def _read_all(self, sql: str, params: tuple[Any, ...]=...) -> list[tuple[Any, ...]]: ...
    def _write(self, operation: Any) -> Any: ...
    def append_coord_event(
        self,
        event_kind: str,
        marker: str,
        *,
        summary: str,
        scope_key: str | None=...,
        epoch: int | None=...,
        payload: dict | None=...,
        project_id: str | None=...,
        source_event_id: str | None=...,
    ) -> dict[str, Any]: ...
    @property
    def node_id(self) -> str: ...
    @property
    def project(self) -> dict[str, str]: ...
