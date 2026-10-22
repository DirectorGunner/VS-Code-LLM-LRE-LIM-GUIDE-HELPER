"""Rooted confinement of a caller-supplied backup directory.

A restore reads a directory the operator names and then overwrites the control database with what
it finds there, so the name is the first and cheapest place an attack or a typo can be stopped. Two
rules do the work. The candidate must resolve strictly beneath the backup root both lexically and
after every link is followed, which is what turns ``..`` traversal and an absolute path pointing
somewhere else into a refusal rather than a restore. And no component from the root down may be a
reparse point, because a junction can be re-aimed between the moment a plan is confirmed and the
moment it is applied, the plan would still hash the same while naming different bytes.

The resolved form is returned *canonical* (``os.path.realpath``), so every spelling of one
directory: trailing separator, ``.`` and ``..`` segments that stay inside, a Windows short name,
a different case, collapses to a single value and therefore to a single ``plan_sha256``.
"""

from __future__ import annotations

from kaizen_components.language_text import word, command

import os
from pathlib import Path
from typing import Iterable

from ..denials import KaizenDenied
from ..paths import named_join, relative_posix, shown_path

# A database's companion files. A restore verifies the exact bytes a manifest hashed, and none of
# these are covered by that hash, so one lying beside a snapshot can silently change what SQLite
# would open.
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
                path=relative_posix(root, probe),
                required_action=(
                    word('core.manage.restore.backup_root.reparse')
                ),
            )


def rooted(root: Path, path: Path) -> str:
    """Root-relative POSIX rendering for the plan, with leading parent segments outside the root.

    Deliberately not ``paths.stored_path``: that resolves against the process-global
    ``TOOL_ROOT`` bound from the environment at import, and every planning entry point here takes
    its roots as arguments so a test can plan over a throwaway tree without touching the live plane.
    """
    return relative_posix(Path(os.path.realpath(root)), Path(os.path.realpath(path)))


def resolve_backup_dir(backups_root: Path, raw: object) -> Path:
    """Resolve ``raw`` to one canonical directory strictly beneath ``backups_root``, or refuse."""
    text = "" if raw is None else str(raw).strip()
    if not text:
        raise _deny(
            "DENIED_RESTORE_PATH_REQUIRED",
            backups_root=shown_path(backups_root),
            required_action=word('core.manage.restore.backup_root.required'),
        )
    root = Path(os.path.abspath(backups_root))
    candidate = Path(text)
    if candidate.is_absolute():
        lexical = Path(os.path.abspath(candidate))
    else:
        # The backup answer names its directory in the stored form, db/backups/<name> below the tool root or
        # $DATA_ROOT/db/backups/<name>, and a bare <name> is the directory below the backups root.
        _variable, joined = named_join(text)
        joined = Path(os.path.abspath(joined))
        lexical = joined if _contains(root, joined) else Path(os.path.abspath(root / candidate))
    if not _contains(root, lexical):
        raise _deny(
            "DENIED_RESTORE_PATH_ESCAPE",
            path=relative_posix(root, lexical),
            backups_root=shown_path(root),
            required_action=word('core.manage.restore.backup_root.escape'),
        )
    if not root.is_dir():
        raise _deny(
            "DENIED_RESTORE_BACKUP_NOT_FOUND",
            path=relative_posix(root, lexical),
            reason=word('core.manage.restore.backup_root.root_absent'),
            required_action=word('core.manage.restore.backup_root.backup_first', command_backup=command('manage', 'database', 'backup')),
        )
    _refuse_reparse_chain(root, lexical)
    real_root = Path(os.path.realpath(root))
    real = Path(os.path.realpath(lexical))
    if not _contains(real_root, real) or os.path.normcase(str(real)) == os.path.normcase(str(real_root)):
        raise _deny(
            "DENIED_RESTORE_PATH_ESCAPE",
            path=relative_posix(real_root, real),
            backups_root=shown_path(real_root),
            required_action=word('core.manage.restore.backup_root.root_itself'),
        )
    if not real.is_dir():
        raise _deny(
            "DENIED_RESTORE_BACKUP_NOT_FOUND",
            path=relative_posix(real_root, real),
            required_action=word('core.manage.restore.backup_root.missing'),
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
