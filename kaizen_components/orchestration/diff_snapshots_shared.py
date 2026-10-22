"""The members the DiffSnapshotManager parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any, Mapping, Sequence

from kaizen_components.orchestration.artifact_cache import ArtifactCache
from kaizen_components.orchestration.diff_snapshot_support import PreparedDiff, _PendingDiff
from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority


class DiffSnapshotManagerShared:
    _artifact_cache: ArtifactCache
    _lock: RLock
    _pending: dict[str, _PendingDiff]
    _workspace_path_authority: WorkspacePathAuthority | None
    workspace_root: Path

    @staticmethod
    def _audit_state(authority: WorkspacePathAuthority, value: Any) -> tuple[str, str | None, int | None]: ...
    @staticmethod
    def _body_artifact_refs(body: Mapping[str, Any]) -> list[str]: ...
    def _read_file(self, path: Path, *, error_code: str=...) -> bytes: ...
    def _workspace_path(self, value: Any) -> tuple[str, Path]: ...
    def audit(self, approval_id: str) -> dict[str, Any]: ...
    def discard(self, approval_id: str) -> None: ...
    def prepare_changes(
        self,
        engine: str,
        changes: Sequence[Mapping[str, Any]],
        *,
        revision: int=...,
        updated_input: Mapping[str, Any] | None=...,
        scope_id: str=...,
    ) -> PreparedDiff: ...
    def read_artifact(self, side: Mapping[str, Any]) -> bytes: ...
