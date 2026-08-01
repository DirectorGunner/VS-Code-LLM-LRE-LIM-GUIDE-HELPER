"""Rooted confinement of a caller-supplied backup directory (plan task 2.2).

A restore reads a directory the operator names and then overwrites the control database with what
it finds there, so the name is the first and cheapest place an attack or a typo can be stopped. Two
rules do the work. The candidate must resolve strictly beneath the backup root both lexically and
after every link is followed, which is what turns ``..`` traversal and an absolute path pointing
somewhere else into a refusal rather than a restore. And no component from the root down may be a
reparse point, because a junction can be re-aimed between the moment a plan is confirmed and the
moment it is applied -- the plan would still hash the same while naming different bytes.

The resolved form is returned *canonical* (``os.path.realpath``), so every spelling of one
directory -- trailing separator, ``.`` and ``..`` segments that stay inside, a Windows short name,
a different case -- collapses to a single value and therefore to a single ``plan_sha256``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from ..denials import KaizenDenied

# A database's companion files. A restore verifies the exact bytes a manifest hashed, and none of
# these are covered by that hash, so one lying beside a snapshot can silently change what SQLite
# would open. Mirrors ``code_vectors/legacy_reset.py:24``.
SIDECAR_SUFFIXES = ("-journal", "-shm", "-wal")


def _deny(code: str, **fields: object) -> KaizenDenied:
    return KaizenDenied(code, dict(fields), exit_code=2)


def _contains(parent: Path, child: Path) -> bool:
    """Case-insensitive-on-Windows containment, equality included."""
    parent_key = os.path.normcase(str(parent))
    child_key = os.path.normcase(str(child))
    return child_key == parent_key or child_key.startswith(parent_key.rstrip("\\/") + os.sep)


def _is_reparse(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        return bool(os.path.islink(path) or path.is_junction())
    except OSError:
        return False


def _refuse_reparse_chain(root: Path, candidate: Path) -> None:
    """Refuse a link or junction at any component between ``root`` and ``candidate``."""
    relative = os.path.relpath(candidate, root)
    if relative == os.curdir:
        return
    probe = root
    for part in Path(relative).parts:
        probe = probe / part
        if _is_reparse(probe):
            raise _deny(
                "DENIED_RESTORE_PATH_REPARSE",
                path=str(probe),
                required_action=(
                    "name the real backup directory; a link can be re-aimed between plan and apply"
                ),
            )


def rooted(root: Path, path: Path) -> str:
    """Root-relative POSIX rendering for the plan, falling back to the canonical absolute path.

    Deliberately not ``paths.repo_relative``: that resolves against the process-global ``REPO_ROOT``
    bound from the environment at import, and every planning entry point here takes its roots as
    arguments so a test can plan over a throwaway tree without touching the live plane.
    """
    real_root = Path(os.path.realpath(root))
    real = Path(os.path.realpath(path))
    try:
        return real.relative_to(real_root).as_posix()
    except ValueError:
        return str(real)


def resolve_backup_dir(backups_root: Path, raw: object) -> Path:
    """Resolve ``raw`` to one canonical directory strictly beneath ``backups_root``, or refuse."""
    text = "" if raw is None else str(raw).strip()
    if not text:
        raise _deny(
            "DENIED_RESTORE_PATH_REQUIRED",
            backups_root=str(backups_root),
            required_action="name the backup directory to restore from",
        )
    root = Path(os.path.abspath(backups_root))
    candidate = Path(text)
    lexical = Path(os.path.abspath(candidate if candidate.is_absolute() else root / candidate))
    if not _contains(root, lexical):
        raise _deny(
            "DENIED_RESTORE_PATH_ESCAPE",
            path=str(lexical),
            backups_root=str(root),
            required_action="restore only from a directory inside the workspace backup root",
        )
    if not root.is_dir():
        raise _deny(
            "DENIED_RESTORE_BACKUP_NOT_FOUND",
            path=str(lexical),
            reason="this workspace has no backup root; take a K3 backup first",
            required_action="run K3 and restore from the directory it reports",
        )
    _refuse_reparse_chain(root, lexical)
    real_root = Path(os.path.realpath(root))
    real = Path(os.path.realpath(lexical))
    if not _contains(real_root, real) or os.path.normcase(str(real)) == os.path.normcase(str(real_root)):
        raise _deny(
            "DENIED_RESTORE_PATH_ESCAPE",
            path=str(real),
            backups_root=str(real_root),
            required_action="name one backup directory inside the backup root, not the root itself",
        )
    if not real.is_dir():
        raise _deny(
            "DENIED_RESTORE_BACKUP_NOT_FOUND",
            path=str(real),
            required_action="list the backup root and name a directory that exists",
        )
    return real


def stale_sidecars(backup_dir: Path, database_names: Iterable[str]) -> list[str]:
    """Names of unhashed companion files sitting beside a backed-up database, sorted."""
    found: list[str] = []
    for name in sorted(set(database_names)):
        for suffix in SIDECAR_SUFFIXES:
            candidate = backup_dir / (name + suffix)
            if candidate.exists():
                found.append(candidate.name)
    return sorted(found)


__all__ = ["SIDECAR_SUFFIXES", "resolve_backup_dir", "rooted", "stale_sidecars"]
