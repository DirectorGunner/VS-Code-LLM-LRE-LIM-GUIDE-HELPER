"""Provider-neutral, whole-request workspace proposal application."""

from __future__ import annotations

from .proposal_execution.prepare import ProposalExecutorPrepare
from .proposal_execution.promotion import ProposalExecutorPromotion
from .proposal_execution.recovery_and_validation import ProposalExecutorRecoveryAndValidation
from .proposal_executor_support import (
    DENIED_APPROVAL_BODY_INVALID,
    DENIED_APPROVAL_SNAPSHOT_INVALID,
    DENIED_APPROVAL_STALE_RERUN_REQUIRED,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKSPACE_PROPOSAL_ALREADY_APPLIED,
    DENIED_WORKSPACE_RECOVERY_PERSIST_FAILED,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    PreparedWorkspaceProposal,
    ProposalExecutionError,
    WorkspacePathAuthority,
    WorkspacePathError,
)


class WorkspaceProposalExecutor(
    ProposalExecutorPrepare,
    ProposalExecutorRecoveryAndValidation,
    ProposalExecutorPromotion,
):
    """Prepare and apply normalized workspace create, modify, delete, and rename requests."""


__all__ = [
    "DENIED_APPROVAL_BODY_INVALID",
    "DENIED_APPROVAL_SNAPSHOT_INVALID",
    "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
    "DENIED_TOOL_UNSUPPORTED",
    "DENIED_WORKSPACE_PROPOSAL_ALREADY_APPLIED",
    "DENIED_WORKSPACE_RECOVERY_PERSIST_FAILED",
    "DENIED_WORKSPACE_RECOVERY_REQUIRED",
    "PreparedWorkspaceProposal",
    "ProposalExecutionError",
    "WorkspaceProposalExecutor",
    "WorkspacePathAuthority",
    "WorkspacePathError",
]
