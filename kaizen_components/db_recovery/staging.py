"""Same-volume staging, exact sidecar cleanup, and the one-attempt cutover (plan task 2.3).

This is the only module on the restore path that removes anything, which is deliberate: the failure
ladder above it has to be able to promise that a terminal rollback failure deletes no evidence, and
that promise is only checkable if every deletion in the feature lives in one file.

Three choices here are load-bearing rather than stylistic.

*Staging is a sibling of the TARGET, never of the source.* The backup may sit on any volume; the
staged copy is written into the directory the target already lives in, so "same volume" is a
structural property of the layout rather than a precondition someone has to remember to check, and
the rename that follows can never become a cross-device copy.

*The cutover is two ``os.rename`` calls, not one ``os.replace``.* Windows refuses to rename onto an
existing name, and pyturso never releases a closed connection's file handle, so an in-place replace
of a live database file stays denied for the process's lifetime. Renaming the original away first
frees the name; renaming the replacement in then completes it; and on failure renaming the original
back is the whole of the recovery. ``vector_funnel._swap`` (``vector_funnel.py:385-399``) already
solves the identical problem this way, and the recovery drills' rename boundaries are named for
exactly these two steps.

*The log is folded in before it is deleted.* ``PRAGMA wal_checkpoint(TRUNCATE)`` moves every
committed frame into the main file, so removing the sidecars afterwards provably loses nothing. When
the checkpoint cannot run -- a malformed or locked database -- the sidecars are moved aside as
evidence instead of being deleted, because a log that could not be folded may still hold the only
copy of something.
"""

from __future__ import annotations

import os
import secrets
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from .backup_root import SIDECAR_SUFFIXES

_COPY_CHUNK = 1024 * 1024


def _deny(code: str, **fields: Any) -> KaizenDenied:
    return KaizenDenied(code, dict(fields), exit_code=2)


def sibling(target: Path, kind: str) -> Path:
    """A collision-proof artefact name beside ``target``.

    The pid plus eight random bytes mirrors the quarantine naming at
    ``claude_runtime_installation/validation.py:102``, and it exists for the same reason: a second
    attempt must never overwrite the first attempt's evidence.
    """
    return target.with_name(f"{target.name}.{kind}-{os.getpid()}-{secrets.token_hex(8)}")


def flush_directory(directory: Path) -> None:
    """Force the directory entry itself to the device, where the platform allows it.

    POSIX needs this: a file's bytes can be durable while the name that reaches them is not. Windows
    exposes no directory handle to ``fsync`` -- ``os.open`` on a directory fails -- and orders
    metadata itself, so there is nothing to do and nothing lost by doing nothing.
    """
    if os.name == "nt":
        return
    handle = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def copy_flushed(source: Path, destination: Path) -> Path:
    """Copy ``source`` to ``destination`` and force the bytes to the device before returning."""
    with open(source, "rb") as reader, open(destination, "wb") as writer:
        shutil.copyfileobj(reader, writer, _COPY_CHUNK)
        writer.flush()
        os.fsync(writer.fileno())
    flush_directory(Path(destination).parent)
    return Path(destination)


def stage_sibling(source: Path, target: Path, *, kind: str = "staged") -> Path:
    """Stage ``source`` as a flushed, same-volume sibling of ``target``; refuse before writing."""
    directory = Path(target).parent
    if not directory.is_dir():
        raise _deny(
            "DENIED_RESTORE_TARGET_DIR_MISSING",
            directory=str(directory),
            target=str(target),
            required_action="create the workspace data directory, or restore into the right root",
        )
    if os.path.lexists(target) and (os.path.islink(target) or Path(target).is_junction()):
        raise _deny(
            "DENIED_RESTORE_TARGET_REPARSE",
            target=str(target),
            required_action=(
                "the target is a link and could be re-aimed between plan and apply; restore onto "
                "the real database path"
            ),
        )
    return copy_flushed(Path(source), sibling(Path(target), kind))


def quiesce(database: Path) -> str:
    """Fold a write-ahead log into its main database. ``ok``, ``absent``, or the fault seen."""
    if not Path(database).is_file():
        return "absent"
    try:
        conn = sqlite3.connect(str(database), isolation_level=None, timeout=10.0)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as error:
        return str(error)[:200]
    return "ok"


def clear_exact_sidecars(database: Path, *, preserve_into: Path) -> dict[str, Any]:
    """Clear the sidecars of exactly one database -- and of no other file in the directory.

    The name set is closed and derived from the one database being replaced: ``<name>-wal``,
    ``<name>-shm``, ``<name>-journal``. No glob, no directory sweep. A neighbouring database's log
    in the same directory is not this operation's business and is not touched.

    Deletion happens only after the log has been folded in and is provably empty. Otherwise the
    sidecars are moved into the rescue directory under a ``retired-`` prefix -- a prefix chosen so
    the moved files cannot pair with the rescue snapshot beside them and be replayed into it.
    """
    database = Path(database)
    checkpoint = quiesce(database)
    removed: list[str] = []
    preserved: list[str] = []
    for suffix in SIDECAR_SUFFIXES:
        sidecar = database.with_name(database.name + suffix)
        if not sidecar.exists():
            continue
        if checkpoint == "ok":
            sidecar.unlink()
            removed.append(sidecar.name)
            continue
        preserve_into.mkdir(parents=True, exist_ok=True)
        kept = preserve_into / f"retired-{sidecar.name}"
        os.replace(sidecar, kept)
        preserved.append(kept.name)
    return {"checkpoint": checkpoint, "removed": sorted(removed), "preserved": sorted(preserved)}


def swap_into_place(staged: Path, target: Path) -> dict[str, Any]:
    """Cut ``staged`` over ``target`` in two renames, attempted EXACTLY ONCE.

    There is no retry here and there must never be one. ``db_retry.is_retryable``
    (``db_retry.py:16-28``) treats any message containing the word ``locked`` as transient, so a
    swap run inside ``with_retry`` would loop on precisely the failure that means a handle is still
    open -- and a half-applied swap is not a transient fault to wait out. The caller reports the
    failure and stops.
    """
    staged, target = Path(staged), Path(target)
    retired = sibling(target, "retired") if target.exists() else None
    if retired is not None:
        os.rename(target, retired)
    try:
        os.rename(staged, target)
    except OSError as error:
        if retired is None:
            raise _deny(
                "DENIED_RESTORE_SWAP_FAILED",
                target=str(target), staged=str(staged), reason=str(error)[:300],
                rolled_back=False, attempts=1,
                required_action=(
                    "close every process holding this database and rerun K4 --action plan; a "
                    "failed swap is never retried automatically"
                ),
            ) from error
        try:
            os.rename(retired, target)
        except OSError as unwind:
            raise _deny(
                "DENIED_RESTORE_SWAP_UNWIND_FAILED",
                target=str(target), staged=str(staged), retired=str(retired),
                reason=str(error)[:300], unwind_reason=str(unwind)[:300], attempts=1,
                required_action=(
                    "the original is intact under the retired name; move it back by hand once "
                    "nothing holds the target, and delete nothing until you have"
                ),
            ) from unwind
        raise _deny(
            "DENIED_RESTORE_SWAP_FAILED",
            target=str(target), staged=str(staged), reason=str(error)[:300],
            rolled_back=True, attempts=1,
            required_action=(
                "close every process holding this database and rerun K4 --action plan; a failed "
                "swap is never retried automatically"
            ),
        ) from error
    return {"retired": str(retired) if retired is not None else None}


def quarantine(path: Path, *, kind: str = "partial-corrupt") -> Path | None:
    """Move a defective artefact aside instead of deleting it; ``None`` when there is none.

    Uses ``os.replace`` rather than ``os.rename`` on purpose: the recovery drills count renames to
    locate the cutover boundaries, and a quarantine is not a cutover step. Keeping the two verbs
    distinct is what makes those ordinals mean what they say.
    """
    path = Path(path)
    if not path.exists():
        return None
    aside = sibling(path, kind)
    os.replace(path, aside)
    return aside


def discard_retired(retired: str | os.PathLike[str] | None) -> bool:
    """Remove the retired original after a validated success; best effort, never fatal.

    Only ever called on the success path. Its content is already preserved in the rescue snapshot,
    which folded the log in and is retained, so this removes a duplicate rather than evidence. On
    Windows a stale handle can leave the file delete-pending; that is reported, not retried.
    """
    if retired is None:
        return False
    path = Path(retired)
    if not path.exists():
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True


__all__ = [
    "clear_exact_sidecars",
    "copy_flushed",
    "discard_retired",
    "flush_directory",
    "quarantine",
    "quiesce",
    "sibling",
    "stage_sibling",
    "swap_into_place",
]
