"""The members the WorkspaceWriterLease parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority
from kaizen_components.orchestration.writer_lease_support import OwnershipRegistry, WriterClaim


class WorkspaceWriterLeaseShared:
    _clock: Callable[[], str]
    _nonce: str
    _pid: int
    _recovery_reason: str
    _recovery_required: bool
    _registry: OwnershipRegistry
    _workspace_authority: WorkspacePathAuthority
    _workspace_root: Path

    @contextmanager
    def _authority_locked(self) -> Iterator[Any]: ...
    @staticmethod
    def _busy_denial(holder: WriterClaim) -> dict[str, Any]: ...
    def _durable_recovery_refusal(self, holder: WriterClaim, reason: str) -> bool: ...
    def _marker(self, holder: WriterClaim) -> dict[str, Any]: ...
    @staticmethod
    def _path_identity(value: str) -> str: ...
    def _reconcile_apply_recovery(self, claim_id: str, state: Mapping[str, Any]) -> bool: ...
    def _recovery_file_state(self, raw_path: str, *, max_bytes: int=...) -> dict[str, Any]: ...
    def _set_recovery(self, reason: str) -> None: ...
    def _target_recovery_mode(self, state: Mapping[str, Any]) -> tuple[bool, bool]: ...
    @staticmethod
    def _valid_cleanup_path(value: Any) -> str | None: ...
    @classmethod
    def _validated_apply_recovery(cls, value: Any, *, owner_pid: int | None=...) -> dict[str, Any]: ...
    def recovery_denial(self) -> dict[str, Any]: ...
    def require_recovery(self, reason: str, *, cleanup_paths: tuple[str, ...]=...) -> bool: ...
