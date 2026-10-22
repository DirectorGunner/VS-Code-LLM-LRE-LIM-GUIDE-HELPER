"""The members the ArtifactCache parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from _thread import LockType
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any, Callable, ClassVar, Mapping


class ArtifactCacheShared:
    _CLEANUP_LOCK: ClassVar[LockType]
    _IO_LOCK: ClassVar[RLock]
    _clock: Callable[[], datetime]
    _logger: Callable[[str], None] | Callable[[Any], None]
    cache_root: Path

    def _assert_cache_root(self, *, create: bool) -> None: ...
    def _assert_leaf(self, path: Path, root: Path) -> None: ...
    def _atomic_bytes(self, target: Path, content: bytes, scope_id: Any, root: Path) -> None: ...
    @staticmethod
    def _digest(value: Any) -> str: ...
    @staticmethod
    def _is_reparse(path: Path) -> bool: ...
    def _paths(self, kind: str, digest: str) -> tuple[Path, Path]: ...
    @staticmethod
    def _read_bytes(path: Path, code: str) -> bytes: ...
    def _read_sidecar(self, path: Path, root: Path) -> dict[str, Any] | None: ...
    def _write_sidecar(self, path: Path, value: Mapping[str, Any], scope_id: Any, root: Path) -> None: ...
    def kind_root(self, kind: str, *, create: bool=...) -> Path: ...
