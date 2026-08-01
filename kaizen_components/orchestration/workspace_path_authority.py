"""Public WorkspacePathAuthority facade with static mixins."""

from __future__ import annotations

from .workspace_path_io.atomic_unlink import WorkspacePathAuthorityAtomicUnlinkPart
from .workspace_path_io.binding_reads import WorkspacePathAuthorityBindingReadsPart
from .workspace_path_io.create_replace import WorkspacePathAuthorityCreateReplacePart
from .workspace_path_support import (
    MAX_AUTHORITY_BYTES,
    MAX_RELATIVE_BYTES,
    MAX_RELATIVE_PARTS,
    FileIdentity,
    StableRead,
    WorkspacePathError,
    WorkspaceProcessLock,
    os,
)


class WorkspacePathAuthority(
    WorkspacePathAuthorityBindingReadsPart,
    WorkspacePathAuthorityCreateReplacePart,
    WorkspacePathAuthorityAtomicUnlinkPart,
):
    """Handle-anchored authority for one lexical workspace root."""


__all__ = [
    "FileIdentity",
    "MAX_AUTHORITY_BYTES",
    "MAX_RELATIVE_BYTES",
    "MAX_RELATIVE_PARTS",
    "StableRead",
    "WorkspacePathAuthority",
    "WorkspacePathError",
    "WorkspaceProcessLock",
]
