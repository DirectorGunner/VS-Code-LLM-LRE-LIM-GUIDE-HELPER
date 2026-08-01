"""Proof that nothing is holding the databases a restore would replace (plan task 2.2).

Two owners can be live when a restore is proposed: the supervisor daemon, which holds the control
database, and a per-corpus vector funnel, which is the only process allowed to open a shard
(ARC-054). Both are proven absent the way this repository already decides ownership -- a *published
identity plus a live pid*, never a pid alone, and for the funnel the lifetime lock as well, because
the lock is the one signal a starting process cannot race past.

Absence is deliberately fail-safe. Anything that cannot be read, opened, or explained counts as
live, because the cost of being wrong in that direction is a refused restore, and the cost of being
wrong in the other is overwriting a database out from under its owner.

Nothing here creates a file. ``acquire_process_lock`` creates the lock file when it is missing, so
the lock is probed only where one already exists: a runtime directory with no ``funnel.lock`` has
never had a funnel publish one, which is the same verdict by a cheaper route.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Restated rather than imported from ``vector_funnel``: that module pulls in the shard driver and
# the registry's process-global path anchors, and this one must stay importable in a test that owns
# its own tree. A drift test asserts both literals against the funnel's own source text.
IDENTITY_NAME = "funnel.json"
LOCKFILE_NAME = "funnel.lock"


def _pid_alive(pid: int) -> bool:
    """Liveness through the allowlisted orchestration plane, never a spawned process.

    ``tests/test_import_guard.py`` bans ``subprocess`` everywhere under ``kaizen_components``
    outside ``backends/``, ``orchestration/`` and ``fleet/``, and the guard walks the whole AST, so
    a lazy import would not help. ``code_vectors/legacy_reset.py:19`` reaches the same predicate the
    same way.
    """
    from ..orchestration.children import pid_alive

    return bool(pid_alive(pid))


def _published_pid(identity_file: Path) -> int | None:
    """The pid a running owner published for itself, or ``None`` when there is no usable claim."""
    if not identity_file.is_file():
        return None
    try:
        payload = json.loads(identity_file.read_text(encoding="utf-8"))
        return int(payload["pid"])
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _lock_is_free(runtime_dir: Path) -> bool:
    """True iff the per-corpus lifetime lock can be taken right now, then immediately released."""
    from ..orchestration.workspace_path_authority import WorkspacePathAuthority, WorkspacePathError

    try:
        authority = WorkspacePathAuthority(runtime_dir)
    except (OSError, WorkspacePathError):
        return False
    try:
        lock = authority.acquire_process_lock(LOCKFILE_NAME)
    except (OSError, WorkspacePathError):
        return False
    else:
        lock.close()
        return True
    finally:
        authority.close()


def engine_absence(pidfile: Path) -> dict[str, Any]:
    """Whether a supervisor daemon currently holds this workspace's pidfile.

    Mirrors ``fleet/store.py``'s ``daemon_is_live``: an unreadable or malformed pidfile is not a
    live daemon, and a recorded pid that no longer exists is not one either -- waiting on a recycled
    pid number turns a completed shutdown into a permanent refusal.
    """
    result: dict[str, Any] = {"live": False, "pid": None}
    pid = _published_pid(pidfile)
    if pid is None:
        return result
    if _pid_alive(pid):
        result["live"] = True
        result["pid"] = pid
        result["reason"] = "the supervisor pidfile names a live process"
    return result


def funnel_absence(corpus_id: str, runtime_dir: Path) -> dict[str, Any]:
    """Whether a vector funnel owns, or may at any moment own, this corpus's shard."""
    result: dict[str, Any] = {"corpus_id": corpus_id, "live": False, "pid": None}
    if not runtime_dir.is_dir():
        return result
    pid = _published_pid(runtime_dir / IDENTITY_NAME)
    if pid is not None and _pid_alive(pid):
        result["live"] = True
        result["pid"] = pid
        result["reason"] = "a published funnel identity names a live process"
        return result
    if (runtime_dir / LOCKFILE_NAME).is_file() and not _lock_is_free(runtime_dir):
        result["live"] = True
        result["reason"] = "the funnel lifetime lock is held, so the shard may be opened at any moment"
    return result


__all__ = ["IDENTITY_NAME", "LOCKFILE_NAME", "engine_absence", "funnel_absence"]
