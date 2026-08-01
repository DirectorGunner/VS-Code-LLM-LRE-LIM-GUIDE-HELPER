"""Atomic ownership registry and the daemon's single workspace-writer lease."""

from __future__ import annotations

from .writer_lease_lifecycle.acquire_and_release import WriterLeaseAcquireAndRelease
from .writer_lease_lifecycle.authority_and_recovery import WriterLeaseAuthorityAndRecovery
from .writer_lease_lifecycle.orphan_reconcile import WriterLeaseOrphanReconcile
from .writer_lease_support import (
    OwnershipRegistry,
    OwnershipStateError,
    WRITER_MARKER_KEY,
    WriterClaim,
)


class WorkspaceWriterLease(
    WriterLeaseAuthorityAndRecovery,
    WriterLeaseAcquireAndRelease,
    WriterLeaseOrphanReconcile,
):
    """One claim-token lease for the supervisor's canonical workspace."""


__all__ = [
    "OwnershipRegistry",
    "OwnershipStateError",
    "WRITER_MARKER_KEY",
    "WorkspaceWriterLease",
    "WriterClaim",
]
