"""Atomic owned-run registry updates and the daemon's single workspace-writer lease.

The in-memory claim is authoritative while a supervisor is alive.  A reserved entry in the existing
``owned_runs.json`` file is recovery evidence only: it closes the pre-record crash window without a new
database table or a second runtime registry.  All file read/modify/replace operations share one process
lock because tests may construct more than one ``Supervisor`` in the same interpreter.
"""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Mapping

from .workspace_path_authority import WorkspacePathAuthority, WorkspacePathError

WRITER_MARKER_KEY = "__workspace_writer__"
MAX_APPLY_RECOVERY_BYTES = 4 * 1024 * 1024
MAX_OWNERSHIP_REGISTRY_BYTES = 8 * 1024 * 1024
MAX_STAGED_FILE_BYTES = 8 * 1024 * 1024
MAX_APPLY_STAGED_DESCRIPTORS = 128
MAX_APPLY_STAGED_TOTAL_BYTES = 64 * 1024 * 1024
_REGISTRY_LOCK = threading.RLock()
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")

class OwnershipStateError(RuntimeError):
    """The ownership registry cannot be trusted or updated safely."""

class OwnershipRegistry:
    """Locked, atomic facade over the legacy flat owned-run mapping."""

    def __init__(
        self,
        path: Path,
        *,
        workspace_root: str | Path,
        authority: WorkspacePathAuthority | None = None,
    ) -> None:
        """Containment invariant (registry path inside workspace root), authority-sharing/ownership semantics, OwnershipStateError cases."""
        root = Path(os.path.abspath(workspace_root))
        target = Path(os.path.abspath(path))
        try:
            relative = target.relative_to(root)
        except ValueError:
            raise OwnershipStateError("owned-run registry must be inside the workspace") from None
        if not relative.parts:
            raise OwnershipStateError("owned-run registry path is invalid")
        self.path = target
        self.workspace_root = root
        self.relative_path = relative
        if authority is not None and os.path.normcase(str(authority.workspace_root)) \
                != os.path.normcase(str(root)):
            raise OwnershipStateError("owned-run registry authority has a different workspace root")
        self._authority = authority or WorkspacePathAuthority(root)
        self._owns_authority = authority is None

    @property
    def authority(self) -> WorkspacePathAuthority:
        return self._authority

    def close(self) -> None:
        if self._owns_authority:
            self._authority.close()

    def load(self) -> dict[str, dict[str, Any]]:
        """Returns full decoded mapping incl. writer marker; {} when absent; raises on unreadable/invalid shape."""
        with self._authority.exclusive():
            with _REGISTRY_LOCK:
                try:
                    if self._authority.identity(self.relative_path.as_posix()) is None:
                        return {}
                    raw = self._authority.read(
                        self.relative_path.as_posix(), MAX_OWNERSHIP_REGISTRY_BYTES,
                    ).data
                except WorkspacePathError as error:
                    raise OwnershipStateError("owned-run registry is unreadable") from error
                return self._decode(raw)

    @staticmethod
    def _decode(raw: bytes) -> dict[str, dict[str, Any]]:
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise OwnershipStateError("owned-run registry is unreadable") from error
        if not isinstance(value, dict) or any(
            not isinstance(key, str) or not isinstance(item, dict) for key, item in value.items()
        ):
            raise OwnershipStateError("owned-run registry has an invalid shape")
        return {key: dict(item) for key, item in value.items()}

    def runs(self) -> dict[str, dict[str, Any]]:
        """Owned runs with writer-marker key stripped."""
        value = self.load()
        value.pop(WRITER_MARKER_KEY, None)
        return value

    def update(self, mutator: Callable[[dict[str, dict[str, Any]]], None]) -> dict[str, dict[str, Any]]:
        """Locked read-modify-atomic-replace under CAS expected; mutator contract; size bound; returns post-mutation snapshot."""
        with self._authority.exclusive():
            with _REGISTRY_LOCK:
                relative = self.relative_path.as_posix()
                try:
                    exists = self._authority.identity(relative) is not None
                    expected = self._authority.read(
                        relative, MAX_OWNERSHIP_REGISTRY_BYTES,
                    ) if exists else None
                    value = self._decode(expected.data) if expected is not None else {}
                    mutator(value)
                    encoded = json.dumps(
                        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                    ).encode("utf-8")
                    if len(encoded) > MAX_OWNERSHIP_REGISTRY_BYTES:
                        raise OwnershipStateError(
                            "owned-run registry exceeds its private recovery bound"
                        )
                    self._authority.atomic_replace(
                        relative, encoded, expected=expected,
                        max_bytes=MAX_OWNERSHIP_REGISTRY_BYTES,
                    )
                except WorkspacePathError as error:
                    raise OwnershipStateError("owned-run registry could not be updated safely") from error
                return {key: dict(item) for key, item in value.items()}

    def record_run(self, agent_run_id: str, *, pid: int, nonce: str) -> None:
        """Add or replace an owned-run registry entry keyed by agent run id."""
        self.update(lambda value: value.__setitem__(agent_run_id, {"pid": pid, "nonce": nonce}))

    def clear_run(self, agent_run_id: str) -> None:
        """Remove an owned-run registry entry when present."""
        def mutate(value: dict[str, dict[str, Any]]) -> None:
            value.pop(agent_run_id, None)

        self.update(mutate)

    def writer_marker(self) -> dict[str, Any] | None:
        """Return a copy of the durable singleton writer marker when present."""
        marker = self.load().get(WRITER_MARKER_KEY)
        return dict(marker) if marker is not None else None

    def put_writer_marker(self, marker: dict[str, Any]) -> None:
        """Atomically replace the durable singleton writer marker."""
        self.update(lambda value: value.__setitem__(WRITER_MARKER_KEY, dict(marker)))

    def clear_writer_marker(self, claim_id: str) -> bool:
        """Constant-time claim_id-gated removal; returns whether a matching marker was cleared."""
        removed = False

        def mutate(value: dict[str, dict[str, Any]]) -> None:
            nonlocal removed
            marker = value.get(WRITER_MARKER_KEY)
            if marker is not None and secrets.compare_digest(str(marker.get("claim_id") or ""), claim_id):
                value.pop(WRITER_MARKER_KEY, None)
                removed = True

        self.update(mutate)
        return removed

@dataclass(frozen=True)
class WriterClaim:
    """Immutable claim token; field meanings (spawn_pending, child_pids, session/run linkage)."""
    claim_id: str
    permission_mode: str
    acquired_at: str
    session_id: str | None = None
    agent_run_id: str | None = None
    spawn_pending: bool = False
    child_pids: tuple[int, ...] = ()

    def marker(self, *, pid: int, nonce: str) -> dict[str, Any]:
        """Project this claim into a durable marker including recovery fields."""
        return {
            "pid": pid,
            "nonce": nonce,
            "claim_id": self.claim_id,
            "permission_mode": self.permission_mode,
            "acquired_at": self.acquired_at,
            "session_id": self.session_id,
            "agent_run_id": self.agent_run_id,
            "spawn_pending": self.spawn_pending,
            "child_pids": list(self.child_pids),
            "recovery_required": False,
            "cleanup_paths": [],
            "apply_recovery": None,
        }

    def safe_holder(self) -> dict[str, Any]:
        """Return the redacted holder view exposed by busy denials."""
        return {
            "session_id": self.session_id,
            "agent_run_id": self.agent_run_id,
            "permission_mode": self.permission_mode,
            "acquired_at": self.acquired_at,
        }

