"""The members the WorkspaceProposalExecutor parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from kaizen_components.orchestration.proposal_executor_support import _Baseline, _FileState, _StagedFile
from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority


class WorkspaceProposalExecutorShared:
    _authority: WorkspacePathAuthority
    workspace_root: Path

    def _base_mismatches(
        self,
        changes: Sequence[Mapping[str, Any]],
        baselines: Sequence[_Baseline],
    ) -> list[dict[str, Any]]: ...
    def _bounded_prepare_state(
        self,
        path: Path,
        *,
        read_total: int,
        staged_total: int,
        staged_multiplier: int,
    ) -> tuple[_FileState, int, int]: ...
    def _cleanup_staged(self, item: _StagedFile) -> bool: ...
    @staticmethod
    def _denied(code: str, partial_apply: bool, mismatches: Sequence[Mapping[str, Any]]) -> dict[str, Any]: ...
    def _path(self, raw: Any, *, allow_missing: bool) -> Path: ...
    def _persist_recovery(
        self,
        state: Mapping[str, Any] | None,
        callback: Callable[[Mapping[str, Any] | None], bool] | None | object,
    ) -> bool: ...
    @staticmethod
    def _planned_stage_bytes(change: Mapping[str, Any], baseline: _Baseline) -> int: ...
    def _promote_staged(self, item: _StagedFile) -> None: ...
    @staticmethod
    def _proposal_sha256(proposal: Mapping[str, Any]) -> str: ...
    def _read_regular(self, path: Path) -> bytes: ...
    def _recovery_denied(
        self,
        partial_apply: bool,
        rows: Sequence[Mapping[str, Any]],
        *,
        outcome_uncertain: bool=...,
    ) -> dict[str, Any]: ...
    def _recovery_state(
        self,
        phase: str,
        staged: Sequence[_StagedFile],
        baselines: Sequence[_Baseline],
    ) -> dict[str, Any]: ...
    def _relative(self, path: Path) -> str: ...
    def _safe_final_mismatches(
        self,
        changes: Sequence[Mapping[str, Any]],
        baselines: Sequence[_Baseline],
    ) -> list[dict[str, Any]]: ...
    def _staged_path(self, target: Path, index: int) -> Path: ...
    def _state(self, path: Path) -> _FileState: ...
    @staticmethod
    def _state_mismatch(path: str, expected: _FileState, actual: _FileState, *, reason: str=...) -> dict[str, Any]: ...
    @staticmethod
    def _text_sha256(value: str) -> str: ...
    def _unlink_baseline(self, path: Path, baseline: _FileState) -> None: ...
    def _validated_proposal(self, proposal: Mapping[str, Any]) -> dict[str, Any]: ...
    def _write_staged(self, item: _StagedFile, content: bytes) -> None: ...
