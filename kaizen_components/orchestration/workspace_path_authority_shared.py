"""The members the WorkspacePathAuthority parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Iterator

from kaizen_components.orchestration.workspace_path_support import FileIdentity, StableRead, _WindowsApi


class WorkspacePathAuthorityShared:
    _lock: RLock
    _windows: _WindowsApi | None

    def _atomic_replace_posix(
        self,
        staged_parts: tuple[str, ...],
        target_parts: tuple[str, ...],
        digest: str,
        size: int,
        expected: FileIdentity | None,
        expected_read: StableRead | None,
        maximum: int,
    ) -> FileIdentity: ...
    def _atomic_replace_windows(
        self,
        staged_parts: tuple[str, ...],
        target_parts: tuple[str, ...],
        digest: str,
        size: int,
        expected: FileIdentity | None,
        expected_read: StableRead | None,
        maximum: int,
    ) -> FileIdentity: ...
    def _ensure_open(self) -> None: ...
    def _posix_identity_at(self, parent: int, name: str) -> FileIdentity | None: ...
    @contextmanager
    def _posix_parent(self, parts: tuple[str, ...]) -> Iterator[tuple[int, str]]: ...
    @staticmethod
    def _require_expected(current: FileIdentity | None, expected: FileIdentity | None) -> None: ...
    def _unlink_posix(self, parts: tuple[str, ...], digest: str, size: int, maximum: int) -> bool: ...
    def _unlink_windows(self, parts: tuple[str, ...], digest: str, size: int, maximum: int) -> bool: ...
    def _windows_identity_at(self, target: Path) -> FileIdentity | None: ...
    @contextmanager
    def _windows_parent(self, parts: tuple[str, ...]) -> Iterator[tuple[int, Path, str]]: ...
    def create_exact_exclusive(
        self,
        relative: str | os.PathLike[str],
        data: bytes,
        *,
        max_bytes: int,
    ) -> StableRead: ...
