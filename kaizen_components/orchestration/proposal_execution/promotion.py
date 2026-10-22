"""Bounded WorkspaceProposalExecutor class fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING
from pathlib import Path

from .recovery_and_validation import ProposalExecutorRecoveryAndValidation
from ..proposal_executor_support import (
    Mapping,
    WorkspacePathError,
    _Baseline,
    _FileState,
    _MAX_FILE_BYTES,
    _StagedFile,
    hashlib,
    json,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.proposal_executor_shared import WorkspaceProposalExecutorShared
else:
    WorkspaceProposalExecutorShared = object


class ProposalExecutorPromotion(WorkspaceProposalExecutorShared):

    def _promote_staged(self, item: _StagedFile) -> None:
        try:
            self._authority.replace_from_exact(
                self._relative(item.temporary), self._relative(item.target),
                staged_sha256=item.sha256,
                staged_size=item.size,
                expected_target=None,
                max_bytes=_MAX_FILE_BYTES,
            )
        except WorkspacePathError as error:
            raise OSError("proposal no-clobber promotion failed") from error

    def _unlink_baseline(self, path: Path, baseline: _FileState) -> None:
        if not baseline.regular or baseline.sha256 is None or baseline.size is None:
            raise OSError("proposal removal proof is unavailable")
        try:
            removed = self._authority.unlink_exact(
                self._relative(path), sha256=baseline.sha256,
                size=baseline.size, max_bytes=_MAX_FILE_BYTES,
            )
        except WorkspacePathError as error:
            raise OSError("proposal exact removal failed") from error
        if not removed:
            raise OSError("proposal exact removal target disappeared")

    @staticmethod
    def _text_sha256(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    @staticmethod
    def _proposal_sha256(proposal: Mapping[str, Any]) -> str:
        encoded = json.dumps(
            proposal, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _state_mismatch(
        path: str,
        expected: _FileState,
        actual: _FileState,
        *,
        reason: str = "base_changed",
    ) -> dict[str, Any]:
        if actual.exists and (not actual.regular or actual.sha256 is None):
            return ProposalExecutorRecoveryAndValidation._unreadable_mismatch(path)
        if expected.exists and (not expected.regular or expected.sha256 is None):
            return {"path": path, "reason": reason}
        return {
            "path": path,
            "reason": reason,
            "expected_exists": expected.exists,
            "actual_exists": actual.exists,
            "expected_sha256": expected.sha256 if expected.exists else None,
            "actual_sha256": actual.sha256 if actual.exists else None,
        }

    @staticmethod
    def _baseline_metadata(baseline: _Baseline) -> dict[str, Any]:
        value: dict[str, Any] = {
            "kind": baseline.kind,
            "path": baseline.path,
            "target_exists": baseline.target.regular,
            "target_sha256": baseline.target.sha256,
            "target_bytes": baseline.target.size,
            "final_sha256": baseline.final_sha256,
        }
        if baseline.old_path is not None and baseline.source is not None:
            value.update({
                "old_path": baseline.old_path,
                "source_exists": baseline.source.regular,
                "source_sha256": baseline.source.sha256,
                "source_bytes": baseline.source.size,
            })
        return value
