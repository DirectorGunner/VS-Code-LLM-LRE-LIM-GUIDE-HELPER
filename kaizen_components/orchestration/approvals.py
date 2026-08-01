"""Public ApprovalBroker facade with ordinary static mixin inheritance."""

from __future__ import annotations

from .approval_lifecycle.open_refresh import ApprovalBrokerOpenRefreshPart
from .approval_lifecycle.resolve_reconcile import ApprovalBrokerResolveReconcilePart
from .approvals_support import (
    DEFAULT_TIMEOUT_SECONDS,
    DENIED_APPROVAL_CONFLICT,
    DENIED_BODY_INVALID,
    DENIED_SNAPSHOT_INVALID,
    DENIED_STALE,
    DENIED_TIMEOUT,
    MAX_FILE_CHANGES,
    MAX_SNAPSHOT_SET_BYTES,
    MAX_TEXT_SIDE_BYTES,
    ApprovalValidationError,
    PreReleaseValidator,
    WaiterRelease,
    canonical_snapshot_set_sha256,
    validate_approval_open_body,
)


class ApprovalBroker(ApprovalBrokerOpenRefreshPart, ApprovalBrokerResolveReconcilePart):
    """One daemon's durable approval authority plus a post-commit waiter-release seam."""


__all__ = [
    "ApprovalBroker",
    "ApprovalValidationError",
    "DEFAULT_TIMEOUT_SECONDS",
    "DENIED_APPROVAL_CONFLICT",
    "DENIED_BODY_INVALID",
    "DENIED_SNAPSHOT_INVALID",
    "DENIED_STALE",
    "DENIED_TIMEOUT",
    "MAX_FILE_CHANGES",
    "MAX_SNAPSHOT_SET_BYTES",
    "MAX_TEXT_SIDE_BYTES",
    "PreReleaseValidator",
    "WaiterRelease",
    "canonical_snapshot_set_sha256",
    "validate_approval_open_body",
]

