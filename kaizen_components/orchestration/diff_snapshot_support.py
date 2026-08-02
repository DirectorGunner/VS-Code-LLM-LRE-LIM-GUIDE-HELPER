"""Shared declarations for immutable approval-time diff snapshots."""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import stat
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .artifact_cache import ArtifactCache, ArtifactCacheError
from .approvals import (
    DEFAULT_TIMEOUT_SECONDS,
    DENIED_SNAPSHOT_INVALID,
    DENIED_STALE,
    MAX_FILE_CHANGES,
    MAX_SNAPSHOT_SET_BYTES,
    MAX_TEXT_SIDE_BYTES,
    canonical_snapshot_set_sha256,
    validate_approval_open_body,
)
from .workspace_path_authority import WorkspacePathAuthority, WorkspacePathError


DENIED_PARTIAL_APPLY = DENIED_STALE
_CACHE_RELATIVE = Path("AI") / "runtime" / "orchestration" / "ui-cache" / "diffs" / "sha256"
_APPLY_EXTENTS = frozenset(("none", "complete", "partial", "uncertain"))
_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class DiffSnapshotError(ValueError):
    """Snapshot construction or verification failed with a locked approval denial code."""

    def __init__(self, code: str, reason: str = "") -> None:
        super().__init__(reason or code)
        self.code = code if code in (DENIED_SNAPSHOT_INVALID, DENIED_STALE) else DENIED_SNAPSHOT_INVALID


@dataclass(frozen=True)
class PreparedDiff:
    body: dict[str, Any]
    engine: str
    updated_input: dict[str, Any] | None
    scope_id: str = "unscoped"


@dataclass
class _PendingDiff:
    current: PreparedDiff
    agent_run_id: str
    artifact_refs: set[str]


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _expires() -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=DEFAULT_TIMEOUT_SECONDS)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
