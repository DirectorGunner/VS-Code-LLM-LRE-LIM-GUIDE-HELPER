"""Immutable approval-time file snapshots and exact pre/post-apply verification."""

from __future__ import annotations

from .diff_snapshot_support import DENIED_PARTIAL_APPLY, DiffSnapshotError, PreparedDiff
from .diff_snapshot_lifecycle.audit import DiffSnapshotAudit
from .diff_snapshot_lifecycle.commit_and_discard import DiffSnapshotCommitAndDiscard
from .diff_snapshot_lifecycle.preparation import DiffSnapshotPreparation


class DiffSnapshotManager(
    DiffSnapshotPreparation,
    DiffSnapshotCommitAndDiscard,
    DiffSnapshotAudit,
):
    """One daemon's cache, materialization, and live approval state."""


__all__ = [
    "DENIED_PARTIAL_APPLY",
    "DiffSnapshotError",
    "DiffSnapshotManager",
    "PreparedDiff",
]
