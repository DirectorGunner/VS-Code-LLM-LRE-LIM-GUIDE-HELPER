"""Read-only control snapshotting, shard snapshot routing, and backup manifest v2 (plan task 2.1).

K3 is the operation an operator is sent to when everything else is refused: ``ensure_schema``
denies a behind schema and a drifted manifest, and its own ``required_action`` points at a backup.
Running the backup through that gate is a deadlock. Skipping the gate is still not enough, because
``schema_lifecycle.connect`` writes ``PRAGMA journal_mode=WAL`` and checkpoints the write-ahead log
on close: merely opening the database read-write rewrites the very bytes a rescue exists to
preserve, and deletes the ``-wal`` that holds the newest committed frames.

Every read here therefore opens ``file:<path>?mode=ro``. That one choice supplies four properties
at once: no DDL, no restamp, no migration, and no creation of an absent file -- ``mode=ro`` refuses
a missing database instead of standing up an empty replacement, which is exactly the fault
``ensure_schema`` documents.

There is exactly one bounded exception, and it exists because ``mode=ro`` alone reintroduces the
same deadlock one level down. A hot rollback journal beside the database must be rolled back before
anything may read it, a rollback is a write, and so a read-only connection fails outright: the
operation the engine sends the operator to cannot run, and a restore that skips it silently loses
its rollback source. ``recover_hot_journal`` is that exception. It deletes nothing -- it opens a
read-write connection with ``timeout=0`` and reads one header pragma, and SQLite performs its own
rollback under its own EXCLUSIVE lock. If any other process holds the database, the open is refused
in milliseconds and the journal is left byte for byte where it was.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from ..db_retry import ATTEMPTS, is_retryable, retry_delay
from ..db_schema import MIGRATION_ID, SCHEMA_VERSION, schema_manifest
from ..denials import KaizenDenied
from ..hashing import file_sha256, utc_text_hash
from ..paths import repo_relative

MANIFEST_VERSION = 2
MANIFEST_NAME = "backup-manifest.json"

_ENGINE_ROOT = Path(__file__).resolve().parents[2]
_COMMIT_HEX = re.compile(r"^[0-9a-f]{40,64}$")
# A source that opens but is not a readable database. Distinguished from a permission or path fault
# so the first is preserved for forensics and the second is reported as the operator error it is.
_MALFORMED_TOKENS = ("not a database", "malformed", "file is encrypted")
# The one fault a hot rollback journal produces on a mode=ro connection, and the only signal that
# separates it from an ordinary lock, path, or IO fault: SQLite must roll the journal back before it
# can read a single page, and a read-only connection may not write.
_HOT_JOURNAL_TOKEN = "attempt to write a readonly database"
JOURNAL_SUFFIX = "-journal"
# What a hot journal beside the source cost, and what was done about it. Carried into the manifest
# and into the restore's rescue record so a recovered database is never mistaken for a clean one.
_JOURNAL_ACTIONS = {
    "held": (
        "a rollback journal beside this database must be rolled back before anything can read it, "
        "and another process is holding the database open; stop every process that has it open, "
        "then rerun"
    ),
    "unrecovered": (
        "a rollback journal beside this database could not be rolled back; copy the database and "
        "its -journal aside together, as a pair, before anything else opens them"
    ),
}


def _readonly_uri(source: Path) -> str:
    """``file:`` URI with ``mode=ro``. ``as_uri`` percent-encodes, so ``?`` and ``#`` in a path stay
    part of the path rather than turning into query separators."""
    return f"{Path(source).absolute().as_uri()}?mode=ro"


def open_readonly(source: Path) -> sqlite3.Connection:
    """Open an existing database read-only. Creates nothing, writes nothing, migrates nothing."""
    return sqlite3.connect(_readonly_uri(source), timeout=5.0, isolation_level=None, uri=True)


def _is_malformed(error: BaseException) -> bool:
    message = str(error).lower()
    return any(token in message for token in _MALFORMED_TOKENS)


def _vacuum_into(source: Path, target: Path) -> None:
    """Emit a standalone consistent copy of ``source`` at ``target`` from a read-only connection.

    Live sidecars are deliberately not copied: ``VACUUM INTO`` folds committed WAL frames into the
    output, whereas independently copying a ``-wal`` can tear under a writer.
    """
    # SQLite requires a string literal here rather than a bound parameter. The target is internally
    # derived; SQL-literal quoting still doubles apostrophes for path correctness.
    literal = str(target).replace("'", "''")
    for attempt in range(1, ATTEMPTS + 1):
        conn = None
        try:
            conn = open_readonly(source)
            conn.execute(f"VACUUM INTO '{literal}'")
            return
        except sqlite3.Error as error:
            if not is_retryable(error) or attempt == ATTEMPTS:
                raise
        finally:
            if conn is not None:
                conn.close()
        # A partial output would make the next attempt fail with "output file already exists".
        target.unlink(missing_ok=True)
        time.sleep(retry_delay(attempt - 1))


def recover_hot_journal(source: Path) -> str:
    """Let SQLite roll a hot rollback journal back, or change nothing at all. Deletes no file.

    Returns ``absent`` (there is no journal), ``recovered`` (SQLite rolled it back and removed it),
    ``held`` (another process has the database, so nothing was attempted) or ``unrecovered`` (the
    open succeeded but the journal is still there).

    Three properties make this safe to do to a database this process does not own.

    *The rollback is SQLite's, not this module's.* Nothing here unlinks a journal. A rollback journal
    can hold the only copy of the pages a half-written transaction overwrote, so deleting one is
    destroying a database's last route back to a consistent state. Replaying it is the opposite
    operation, and it is the one every ordinary open of this file would perform anyway.

    *The lock is the proof of absence.* ``timeout=0`` means a database any other process holds
    refuses instantly rather than waiting, and SQLite additionally declines to treat a journal as
    hot while another connection holds a RESERVED lock. ``db_recovery.process_absence`` proves the
    two owners this workspace publishes -- the supervisor and a funnel -- are absent; the file lock
    proves the same of a holder nobody published, which is the case that would otherwise be missed.

    *One header pragma, and no more.* ``PRAGMA user_version`` forces the pager to take its shared
    lock and read page one, which is what triggers the playback. No DDL, no ``journal_mode``, no
    restamp: this connection changes nothing the rollback itself does not change.

    One consequence is worth stating rather than discovering. Closing the last connection to a
    WAL-mode database checkpoints and removes its ``-wal``, so a source that reaches this function
    carrying uncommitted-to-main frames comes out of it with those frames folded in. That is
    lossless -- measured -- and it is the same fold ``staging.quiesce`` performs a moment later on
    the restore path; but it does mean the hot-journal branch is the one path on which a backup
    changes its source, and the ``journal_recovery`` field exists so that is never a silent fact.
    """
    source = Path(source)
    journal = source.with_name(source.name + JOURNAL_SUFFIX)
    if not journal.is_file():
        return "absent"
    try:
        conn = sqlite3.connect(str(source), timeout=0.0, isolation_level=None)
        try:
            conn.execute("PRAGMA user_version").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return "held"
    return "recovered" if not journal.exists() else "unrecovered"


def _snapshot_once(source: Path, target: Path) -> str:
    """One snapshot attempt: ``readable`` from ``VACUUM INTO``, or ``malformed`` preserved verbatim.

    Anything that is neither is re-raised as the ``sqlite3.Error`` it was, so the caller owns every
    denial this operation can emit and can decide whether a retry is worth attempting first.
    """
    try:
        _vacuum_into(source, target)
        return "readable"
    except sqlite3.Error as error:
        if not _is_malformed(error):
            raise
        target.unlink(missing_ok=True)
        shutil.copy2(source, target)
        return "malformed"


def _snapshot_failed(source: Path, error: BaseException, journal_recovery: str) -> KaizenDenied:
    """The read-fault refusal, told in terms of the journal when a journal is what caused it."""
    return KaizenDenied(
        "DENIED_DB_SNAPSHOT_FAILED",
        {
            "db_path": str(source),
            "reason": str(error)[:300],
            "journal_recovery": journal_recovery,
            "required_action": _JOURNAL_ACTIONS.get(
                journal_recovery, "resolve the read fault on the source database and rerun K3"),
        },
        exit_code=2,
    )


def snapshot_control_db(source: Path, target: Path) -> dict[str, Any]:
    """Snapshot ``source`` to ``target``; classify what was found, and say what it cost.

    ``source`` is not written on any path but one, and ``journal_recovery`` is how the caller tells
    which path it took: ``none`` on every ordinary snapshot, ``recovered`` on the single branch
    below where a hot journal had to be rolled back before anything could be read.

    ``readable`` takes the consistent ``VACUUM INTO`` copy. ``malformed`` preserves the source bytes
    verbatim instead: a rescue tool that discards a corrupt database has destroyed the only evidence
    a later forensic restore could work from, and ``VACUUM INTO`` cannot succeed on one anyway. An
    absent source is a refusal, not a classification -- a database missing where one was expected is
    a fault to report, never a thing to replace.

    The one retry is the hot-journal branch, and it is deliberately reached only *after* the
    read-only path has already failed with the single fault a hot journal produces. A journal that
    is merely present is not a reason to open anything read-write: a zero-length or persistent
    journal is not hot, and ``mode=ro`` reads straight past it. So the guarded write happens exactly
    where the alternative is a refusal, and nowhere else.
    """
    if not source.exists():
        raise KaizenDenied(
            "DENIED_DB_ABSENT",
            {
                "db_path": str(source),
                "required_action": (
                    "there is nothing to back up at this path; confirm the workspace root and "
                    "volume before creating a database here with K1"
                ),
            },
            exit_code=2,
        )
    journal_recovery = "none"
    try:
        classification = _snapshot_once(source, target)
    except sqlite3.Error as error:
        if _HOT_JOURNAL_TOKEN not in str(error).lower():
            raise _snapshot_failed(source, error, journal_recovery) from error
        journal_recovery = recover_hot_journal(source)
        if journal_recovery != "recovered":
            raise _snapshot_failed(source, error, journal_recovery) from error
        target.unlink(missing_ok=True)
        try:
            classification = _snapshot_once(source, target)
        except sqlite3.Error as after_recovery:
            raise _snapshot_failed(source, after_recovery, journal_recovery) from after_recovery
    return {
        "entry": file_entry(target, role="control"),
        "classification": classification,
        "journal_recovery": journal_recovery,
    }


def file_entry(path: Path, **extra: Any) -> dict[str, Any]:
    """The manifest's per-file record: rooted relative path, content hash, size, then role facts."""
    return {
        "path": repo_relative(path),
        "sha256": file_sha256(path),
        "bytes": path.stat().st_size,
        **extra,
    }


def snapshot_schema_status(snapshot: Path) -> dict[str, Any]:
    """The schema stamp read OUT OF THE SNAPSHOT, tolerant of a database that cannot be read.

    Reading the snapshot rather than the source keeps the live database opened exactly once, and
    records the schema state the backup actually contains -- which is what a later restore has to
    classify against. ``schema_status()`` cannot be used: it runs through ``connect()``.
    """
    expected = {
        "expected_schema_version": SCHEMA_VERSION,
        "expected_migration_id": MIGRATION_ID,
        "expected_manifest_hash": utc_text_hash(schema_manifest()),
    }
    try:
        conn = open_readonly(snapshot)
        try:
            row = conn.execute(
                "SELECT schema_version, migration_id, applied_at, tool_version, manifest_hash "
                "FROM schema_version WHERE id = ?",
                ("current",),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as error:
        return {"readable": False, "reason": str(error)[:300], **expected}
    if row is None:
        return {"readable": False, "reason": "schema_version row missing", **expected}
    try:
        version_matches = int(row[0]) == SCHEMA_VERSION
    except (TypeError, ValueError):
        version_matches = False
    return {
        "readable": True,
        "schema_version": row[0],
        "migration_id": row[1],
        "applied_at": row[2],
        "tool_version": row[3],
        "manifest_hash": row[4],
        **expected,
        "manifest_match": row[4] == expected["expected_manifest_hash"],
        "schema_ok": version_matches and row[1] == MIGRATION_ID,
    }


def snapshot_corpora(snapshot: Path) -> tuple[list[dict[str, Any]], str | None]:
    """Corpus rows read from the snapshot, plus a reason when the registry cannot be read.

    ``vector_registry.list_corpora`` cannot be used: it goes through ``db.fetch_all``, whose first
    statement is ``ensure_schema()``. That is the second of the three write-gate reaches on the K3
    path, and it is inside the shard loop rather than at its head.
    """
    try:
        conn = open_readonly(snapshot)
        try:
            rows = conn.execute(
                "SELECT corpus_id, shard_path FROM vector_corpora ORDER BY corpus_id"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as error:
        return [], str(error)[:300]
    return [{"corpus_id": row[0], "shard_path": row[1]} for row in rows], None


def read_only_table_counts(source: Path,
                           tables: Sequence[Any]) -> tuple[dict[str, int], dict[str, str]]:
    """``COUNT(*)`` per declared table over ONE ``mode=ro`` connection, plus what could not be counted.

    ``db.table_count`` cannot be used: it goes through ``db.fetch_one``, whose first statement is
    ``ensure_schema()``. That is the same write-gate reach ``snapshot_corpora`` exists to avoid, and
    like that one it sits inside a loop rather than at its head, so closing only the head leaves it
    raising on exactly the databases the operation exists to describe.

    A table this database does not have is a FACT about a behind or damaged one, not a reason to
    abandon the manifest describing it. It is therefore named with its fault beside the counts that
    did succeed -- never dropped, and never reported as a zero, which would be a claim about rows
    nobody read. Table names come from the engine's own ``schema_manifest()['tables']`` and are
    interpolated as trusted identifiers, exactly as ``db.table_count`` interpolates them.
    """
    counts: dict[str, int] = {}
    uncounted: dict[str, str] = {}
    conn = None
    try:
        conn = open_readonly(source)
        for table in tables:
            name = str(table)
            try:
                counts[name] = int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            except sqlite3.Error as error:
                uncounted[name] = str(error)[:200]
    except sqlite3.Error as error:
        for table in tables:
            uncounted.setdefault(str(table), str(error)[:200])
    finally:
        if conn is not None:
            conn.close()
    return counts, uncounted


def snapshot_shards(corpora: list[dict[str, Any]], out_dir: Path) -> tuple[list[dict], list[dict]]:
    """Copy each shard through the safest branch that is available, and omit rather than guess.

    Three branches, tried in order, with the OS lock as the only authority:

    1. a funnel answers ``vector/snapshot`` -- the one process allowed to open the shard (ARC-054)
       writes a consistent copy of it and the file is moved into the backup;
    2. no funnel answers and the per-corpus lifetime lock can be taken -- the shard is byte-copied
       while that lock is HELD, so a funnel starting mid-copy loses the lock and exits instead;
    3. neither -- the shard is omitted and marked ``rebuild_required`` (shard content is derived
       data, ARC-051).

    What is gone is the old ``funnel_is_live()`` ping followed by ``shutil.copy2``. That was unsound
    in both directions: a funnel could start inside the gap and the copy would tear, and a live
    funnel made a perfectly copyable shard skip. Worse, ``funnel_is_live`` reports False on a
    ``KaizenDenied``, so ungating this path without replacing it would make a genuinely live funnel
    read as not-live on exactly the drifted database this task exists to serve.
    """
    from .. import vector_store
    # The private name is deliberate: this must be the SAME primitive the funnel itself loses to
    # (vector_funnel.run_funnel claims it before opening the shard), because a second implementation
    # could drift from it and the whole guarantee is that the two cannot disagree.
    from ..vector_funnel import _claim_lifetime_lock
    from ..vector_registry import funnel_runtime_dir, shard_file

    files: list[dict[str, Any]] = []
    omitted: list[dict[str, Any]] = []
    for corpus in corpora:
        corpus_id = str(corpus["corpus_id"])
        source = shard_file(corpus)
        if not source.exists():
            continue
        target = out_dir / source.name
        entry, reason = _snapshot_via_funnel(vector_store, corpus_id, source, target)
        if entry is None:
            entry, reason = _copy_under_lifetime_lock(
                _claim_lifetime_lock, funnel_runtime_dir(corpus_id), source, target, reason
            )
        if entry is None:
            omitted.append({
                "corpus_id": corpus_id,
                "shard_path": repo_relative(source),
                "rebuild_required": True,
                "reason": reason,
            })
            continue
        entry["corpus_id"] = corpus_id
        files.append(entry)
    return files, omitted


def _snapshot_via_funnel(vector_store: Any, corpus_id: str, source: Path,
                         target: Path) -> tuple[dict[str, Any] | None, str]:
    """Branch 1. Any failure returns to the caller for the lock branch rather than raising.

    Broad by intent: a funnel that is absent, unreachable, mid-shutdown, busy, or refusing is the
    same fact for this decision -- "no consistent copy came from the owner" -- and every one of them
    must fall through to a branch that is safe rather than abort the whole backup.
    """
    name = f"{source.name}.snapshot-{secrets.token_hex(4)}"
    staged = source.parent / name
    try:
        reply = vector_store.snapshot_shard(corpus_id, name, shard_path=source)
        staged = source.parent / str(reply.get("name") or name)
        os.replace(staged, target)
    except Exception as error:  # noqa: BLE001 -- see docstring; the fallback branch is the safe one
        _discard(staged)
        return None, f"no funnel snapshot: {type(error).__name__}: {str(error)[:160]}"
    return file_entry(target, role="shard", snapshot="funnel"), ""


def _copy_under_lifetime_lock(claim: Any, runtime_dir: Path, source: Path, target: Path,
                              reason: str) -> tuple[dict[str, Any] | None, str]:
    """Branch 2/3. The lock is the verdict: unobtainable means a funnel owns or may own the shard."""
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return None, f"{reason}; funnel runtime dir unavailable: {str(error)[:160]}"
    authority, lock = claim(runtime_dir)
    if lock is None:
        return None, f"{reason}; funnel lifetime lock is held, so the shard may be opened at any moment"
    try:
        shutil.copy2(source, target)
    except OSError as error:
        _discard(target)
        return None, f"{reason}; shard copy failed: {str(error)[:160]}"
    finally:
        lock.close()
        authority.close()
    return file_entry(target, role="shard", snapshot="locked-copy"), ""


def _discard(path: Path) -> None:
    """Remove a staging artefact, and any sidecar it left, that never became part of the backup."""
    for candidate in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            candidate.unlink(missing_ok=True)
        except OSError:
            pass


def source_commit() -> str | None:
    """The engine tree's HEAD commit, read straight from ``.git``; ``None`` for a gitless tree.

    ``git rev-parse`` is unavailable here by contract: ``tests/test_import_guard.py`` bans
    ``subprocess`` anywhere under ``kaizen_components/`` outside its allowlist, ``database_lifecycle``
    is not on it, and the guard walks the whole AST so a lazy import inside a function is still a
    violation. The ENGINE tree rather than ``REPO_ROOT`` is the right source: this field records
    which code produced the snapshot, which is why it sits beside ``tool_version``.
    """
    git_dir = _git_dir()
    if git_dir is None:
        return None
    try:
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not head.startswith("ref:"):
        return head if _COMMIT_HEX.match(head) else None
    ref = head.split(":", 1)[1].strip()
    try:
        loose = git_dir / ref
        if loose.is_file():
            value = loose.read_text(encoding="utf-8").strip()
            return value if _COMMIT_HEX.match(value) else None
        for line in (git_dir / "packed-refs").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1] == ref and _COMMIT_HEX.match(parts[0]):
                return parts[0]
    except (OSError, ValueError):
        return None
    return None


def _git_dir() -> Path | None:
    """The engine's git directory, following the ``gitdir:`` pointer a worktree leaves behind."""
    candidate = _ENGINE_ROOT / ".git"
    if candidate.is_dir():
        return candidate
    try:
        pointer = candidate.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not pointer.startswith("gitdir:"):
        return None
    target = Path(pointer.split(":", 1)[1].strip())
    if not target.is_absolute():
        target = _ENGINE_ROOT / target
    return target if target.is_dir() else None


def new_backup_dir(root: Path) -> Path:
    """Claim a fresh, empty backup directory under ``root``.

    The UTC-second stamp is not unique on its own. Two backups inside one second landed in the same
    directory, where ``VACUUM INTO`` refused with "output file already exists" and the operator saw
    ``DENIED_DB_READ_RETRY_EXHAUSTED`` -- a retry code for a collision that no retry could clear.
    ``mkdir`` without ``exist_ok`` is the claim, so two racing processes cannot both take one stamp.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root.mkdir(parents=True, exist_ok=True)
    for suffix in range(0, 1000):
        candidate = root / (stamp if suffix == 0 else f"{stamp}-{suffix}")
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue
    raise KaizenDenied(
        "DENIED_DB_BACKUP_DIR_UNAVAILABLE",
        {
            "backup_root": repo_relative(root),
            "stamp": stamp,
            "required_action": "prune existing backups for this timestamp and rerun K3",
        },
        exit_code=2,
    )


def write_manifest(out_dir: Path, manifest: dict[str, Any]) -> tuple[str, str]:
    """Write manifest v2 and its detached hash; return the rooted manifest path and that hash.

    The hash is detached rather than embedded because a manifest cannot contain its own digest. It
    follows the ARC-057 rule that a manifest whose hash does not recompute must be refused, which is
    what the K4 restore path will check before trusting a single path inside this file.
    """
    manifest_path = out_dir / MANIFEST_NAME
    raw = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    manifest_path.with_name(MANIFEST_NAME + ".sha256").write_text(digest + "\n", encoding="utf-8")
    return repo_relative(manifest_path), digest
