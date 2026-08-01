"""Manifest, content-hash, integrity, and schema verification for a restore plan (plan task 2.2).

Nothing here trusts a recorded fact when the artefact itself can be asked. The manifest is admitted
only after its detached hash recomputes (the ARC-057 rule the backup writer already follows), every
listed file is re-hashed rather than believed, and the schema stamp is read out of the backed-up
control database rather than lifted from the manifest's ``schema`` block -- a disagreement between
the two is itself evidence.

Every database is opened ``file:...?mode=ro&immutable=1``. ``immutable=1`` is not merely a speed
choice: a plain ``mode=ro`` open of a WAL-mode database *creates* ``-wal`` and ``-shm`` beside it
(measured), which would make planning a mutation and make a second plan refuse the sidecar the
first one left. It is also the semantically correct question -- the plan verifies exactly the bytes
the manifest hashed, and a write-ahead log beside a snapshot is not among them.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from ..db_schema import MIGRATION_ID, SCHEMA_VERSION, schema_manifest
from ..denials import KaizenDenied
from ..hashing import file_sha256, utc_text_hash

# Restated rather than imported from ``database_lifecycle.backup_snapshot``: importing that package
# runs ``database_lifecycle/__init__`` -> ``queries_and_integrity`` -> ``db_support``, whose module
# scope calls ``ensure_runtime_dirs()`` and so creates directories in the LIVE data plane and
# rebinds process-global TEMP. A test guards the two literals against drift by reading the writer as
# text instead of importing it.
MANIFEST_NAME = "backup-manifest.json"
SUPPORTED_MANIFEST_VERSION = 2


def _deny(code: str, **fields: Any) -> KaizenDenied:
    return KaizenDenied(code, dict(fields), exit_code=2)


def open_immutable(path: Path) -> sqlite3.Connection:
    """Open a database for reading without creating, locking, or replaying anything."""
    return sqlite3.connect(
        f"{Path(path).absolute().as_uri()}?mode=ro&immutable=1",
        timeout=5.0,
        isolation_level=None,
        uri=True,
    )


def load_manifest(backup_dir: Path) -> tuple[dict[str, Any], str]:
    """Admit the backup manifest only if it is present, hash-verified, parseable, and version 2."""
    manifest_path = backup_dir / MANIFEST_NAME
    detached_path = manifest_path.with_name(MANIFEST_NAME + ".sha256")
    if not manifest_path.is_file():
        raise _deny(
            "DENIED_RESTORE_MANIFEST_MISSING",
            backup_dir=str(backup_dir),
            expected=MANIFEST_NAME,
            required_action="restore only from a directory a K3 backup produced",
        )
    if not detached_path.is_file():
        raise _deny(
            "DENIED_RESTORE_MANIFEST_UNHASHED",
            backup_dir=str(backup_dir),
            expected=detached_path.name,
            required_action=(
                "a manifest with no detached hash cannot be trusted; use a backup taken by the "
                "current engine"
            ),
        )
    raw = manifest_path.read_bytes()
    actual = file_sha256(manifest_path)
    recorded = detached_path.read_text(encoding="utf-8").strip().lower()
    if actual != recorded:
        raise _deny(
            "DENIED_RESTORE_MANIFEST_TAMPERED",
            backup_dir=str(backup_dir),
            recorded_sha256=recorded,
            actual_sha256=actual,
            required_action=(
                "the manifest does not match its own hash; preserve this backup as evidence and "
                "restore from another one"
            ),
        )
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise _deny(
            "DENIED_RESTORE_MANIFEST_MALFORMED",
            backup_dir=str(backup_dir),
            reason=str(error)[:200],
            required_action="restore from a backup whose manifest parses",
        ) from error
    if not isinstance(manifest, dict) or manifest.get("version") != SUPPORTED_MANIFEST_VERSION:
        raise _deny(
            "DENIED_RESTORE_MANIFEST_VERSION",
            backup_dir=str(backup_dir),
            found=manifest.get("version") if isinstance(manifest, dict) else None,
            supported=SUPPORTED_MANIFEST_VERSION,
            required_action=(
                "this engine restores manifest v2 only; a v1 backup records absolute paths and no "
                "detached hash, so it cannot be verified"
            ),
        )
    return manifest, actual


def integrity_of(path: Path) -> str:
    """``ok`` or the first reported fault; never raises, so one bad file cannot stop the plan."""
    if not path.is_file():
        return "missing"
    try:
        conn = open_immutable(path)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as error:
        return str(error)[:200]
    return str(row[0]).lower() if row else "no integrity_check result"


def verify_entry(backup_dir: Path, entry: dict[str, Any]) -> dict[str, Any]:
    """Re-hash and integrity-check one manifest file entry; report, never raise."""
    name = Path(str(entry.get("path", ""))).name
    path = backup_dir / name
    result: dict[str, Any] = {
        "name": name,
        "expected_sha256": entry.get("sha256"),
        "actual_sha256": None,
        "bytes": None,
        "integrity": "missing",
        "verified": False,
    }
    if not name or not path.is_file():
        result["reason"] = "the manifest names a file that is not in the backup"
        return result
    result["actual_sha256"] = file_sha256(path)
    result["bytes"] = path.stat().st_size
    result["integrity"] = integrity_of(path)
    if result["actual_sha256"] != entry.get("sha256"):
        result["reason"] = "content hash does not match the manifest"
    elif result["integrity"] != "ok":
        result["reason"] = "SQLite integrity_check did not return ok"
    else:
        result["verified"] = True
    return result


def read_schema_stamp(path: Path) -> dict[str, Any] | None:
    """The ``schema_version`` row of a backed-up control database, or ``None`` when unreadable."""
    try:
        conn = open_immutable(path)
        try:
            row = conn.execute(
                "SELECT schema_version, migration_id, manifest_hash FROM schema_version "
                "WHERE id = ?",
                ("current",),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return {"schema_version": row[0], "migration_id": row[1], "manifest_hash": row[2]}


def classify_schema(stamp: dict[str, Any] | None) -> dict[str, Any]:
    """Classify a backup's control schema against this engine. A newer one is refused outright.

    ``older_compatible`` is deliberately not a blocker: an older database restores byte for byte and
    any forward migration is a separately gated act. ``drifted`` is likewise not a blocker -- a
    manifest hash that no longer recomputes is reconciled by the next ordinary ``K1`` after the
    restore, and refusing the rescue over it would recreate the very deadlock task 2.1 removed.
    """
    expected = utc_text_hash(schema_manifest())
    result: dict[str, Any] = {
        "classification": "unreadable",
        "schema_version": None,
        "migration_id": None,
        "stored_manifest_hash": None,
        "expected_manifest_hash": expected,
        "manifest_match": False,
    }
    if stamp is None:
        result["reason"] = "the backup has no readable schema_version row"
        return result
    try:
        version = int(stamp["schema_version"])
    except (KeyError, TypeError, ValueError):
        result["reason"] = "the backup's schema_version is not an integer"
        return result
    result["schema_version"] = version
    result["migration_id"] = stamp.get("migration_id")
    result["stored_manifest_hash"] = stamp.get("manifest_hash")
    result["manifest_match"] = stamp.get("manifest_hash") == expected
    if version > SCHEMA_VERSION:
        raise _deny(
            "DENIED_RESTORE_SCHEMA_NEWER",
            backup_schema_version=version,
            engine_schema_version=SCHEMA_VERSION,
            required_action=(
                "this backup was written by a newer engine; upgrade the engine before restoring, "
                "and never downgrade a database by restoring it into an older one"
            ),
        )
    if version < SCHEMA_VERSION:
        result["classification"] = "older_compatible"
    elif stamp.get("migration_id") != MIGRATION_ID:
        result["classification"] = "incompatible_migration"
        result["reason"] = f"engine migration is {MIGRATION_ID}"
    elif not result["manifest_match"]:
        result["classification"] = "drifted"
    else:
        result["classification"] = "current"
    return result


def validate_database(path: Path, *, expected_sha256: str | None = None,
                      control: bool = False) -> dict[str, Any]:
    """Reopen a database read-only and answer one question: is this usable right now? (task 2.3)

    Deliberately not ``schema_status`` or ``integrity_scan``. Both bind to the process-global
    ``DB_PATH``, and ``integrity_scan`` additionally calls ``ensure_schema``, which denies a behind
    schema and a drifted manifest -- the exact states a restore exists to repair. Validating a
    restore through the engine's write gate would recreate one step further along the deadlock task
    2.1 removed: the restore would succeed, the check would refuse it, and the rollback would throw
    away a good database.

    Three questions instead, in the order that makes the first failure the informative one. Are
    these the bytes that were verified? Does SQLite consider the file sound? And, for a control
    database, is the schema one this engine can actually open?
    """
    path = Path(path)
    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
        "sha256": None,
        "sha256_match": None,
        "integrity": "missing",
        "valid": False,
    }
    if not result["exists"]:
        result["reason"] = "no database is at the path the restore installed it to"
        return result
    result["sha256"] = file_sha256(path)
    if expected_sha256 is not None:
        result["sha256_match"] = result["sha256"] == expected_sha256
    result["integrity"] = integrity_of(path)
    if result["sha256_match"] is False:
        result["reason"] = "the installed bytes are not the bytes that were verified"
        return result
    if result["integrity"] != "ok":
        result["reason"] = "SQLite integrity_check did not return ok"
        return result
    if control:
        try:
            schema = classify_schema(read_schema_stamp(path))
        except KaizenDenied as denial:
            result["schema"] = {"classification": "newer_than_engine"}
            result["reason"] = denial.code
            return result
        result["schema"] = schema
        if schema["classification"] in ("unreadable", "incompatible_migration"):
            result["reason"] = f"the restored control schema is {schema['classification']}"
            return result
    result["valid"] = True
    return result


def read_corpora(path: Path) -> list[dict[str, Any]]:
    """Corpus rows registered by a backed-up control database; empty when it cannot be read."""
    try:
        conn = open_immutable(path)
        try:
            rows = conn.execute(
                "SELECT corpus_id, shard_path FROM vector_corpora ORDER BY corpus_id"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []
    return [{"corpus_id": str(row[0]), "shard_path": str(row[1])} for row in rows]


__all__ = [
    "MANIFEST_NAME",
    "SUPPORTED_MANIFEST_VERSION",
    "classify_schema",
    "integrity_of",
    "load_manifest",
    "open_immutable",
    "read_corpora",
    "read_schema_stamp",
    "validate_database",
    "verify_entry",
]
