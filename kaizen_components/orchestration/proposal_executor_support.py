"""Shared declarations for provider-neutral workspace proposal application."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Callable

from .apply_evidence import MAX_MISMATCHES, MAX_PATH_CHARS
from .workspace_path_authority import WorkspacePathAuthority, WorkspacePathError


DENIED_APPROVAL_BODY_INVALID = "DENIED_APPROVAL_BODY_INVALID"
DENIED_APPROVAL_SNAPSHOT_INVALID = "DENIED_APPROVAL_SNAPSHOT_INVALID"
DENIED_APPROVAL_STALE_RERUN_REQUIRED = "DENIED_APPROVAL_STALE_RERUN_REQUIRED"
DENIED_WORKSPACE_RECOVERY_REQUIRED = "DENIED_WORKSPACE_RECOVERY_REQUIRED"
DENIED_WORKSPACE_PROPOSAL_ALREADY_APPLIED = "DENIED_WORKSPACE_PROPOSAL_ALREADY_APPLIED"
DENIED_WORKSPACE_RECOVERY_PERSIST_FAILED = "DENIED_WORKSPACE_RECOVERY_PERSIST_FAILED"
DENIED_TOOL_UNSUPPORTED = "DENIED_TOOL_UNSUPPORTED"
_RECOVERY_CALLBACK_UNSET = object()
_MAX_FILE_BYTES = 8 * 1024 * 1024
_MAX_STAGED_TOTAL_BYTES = 64 * 1024 * 1024
_MAX_CHANGES = 64


class ProposalExecutionError(ValueError):
    """A safe failure while preparing an authoritative proposal."""

    def __init__(
        self,
        code: str,
        *,
        mismatches: Sequence[Mapping[str, Any]] = (),
        required_action: str = "stop this turn and rebuild the approval preview",
    ) -> None:
        super().__init__(code)
        self.code = code
        self.mismatches = tuple(dict(item) for item in mismatches)
        self.required_action = required_action


@dataclass(frozen=True)
class _FileState:
    exists: bool
    sha256: str | None
    size: int | None
    regular: bool
    identity: tuple[int, int] | None = None


@dataclass(frozen=True)
class _Baseline:
    kind: str
    path: str
    old_path: str | None
    target: _FileState
    source: _FileState | None
    final_sha256: str | None


@dataclass(frozen=True)
class _StagedFile:
    temporary: Path
    target: Path
    sha256: str
    size: int
    promote: bool


@dataclass(frozen=True)
class PreparedWorkspaceProposal:
    """One immutable base capture that may be applied at most once."""

    _executor: Any
    _proposal_sha256: str
    _baselines: tuple[_Baseline, ...]
    _apply_lock: Any = field(default_factory=Lock, init=False, repr=False, compare=False)
    _applied: bool = field(default=False, init=False, repr=False, compare=False)

    @property
    def baselines(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self._executor._baseline_metadata(item) for item in self._baselines)

    def apply(
        self,
        approved: Mapping[str, Any],
        *,
        recovery_callback: Callable[[Mapping[str, Any] | None], bool] | None | object = _RECOVERY_CALLBACK_UNSET,
    ) -> Mapping[str, Any]:
        with self._apply_lock:
            if self._applied:
                return self._executor._denied(
                    DENIED_WORKSPACE_PROPOSAL_ALREADY_APPLIED,
                    False,
                    ({"path": "", "reason": "prepared_proposal_already_applied"},),
                )
            object.__setattr__(self, "_applied", True)
        return self._executor._apply(
            approved,
            self._proposal_sha256,
            self._baselines,
            recovery_callback=recovery_callback,
        )
