"""Crash-consistent database backup and integrity-scan regressions.

K3's contract (plan task 2.1) is that a backup is the ONE operation that must work when everything
else is refused: it may not advance, stamp, migrate, or otherwise touch the database it is rescuing,
and it may not read a shard a funnel owns. The tests below therefore assert two things the old path
could not provide -- byte-level non-mutation of every schema state, and a shard snapshot whose
branch is decided by an OS lock rather than by a liveness ping.
"""

from __future__ import annotations

import hashlib
import json
import gc
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import sqlite3

from tests._harness import REPO_ROOT, IsolatedDBTest, kaizen, run
from tests.recovery_drill_cases.support import RecoveryDrillSupport
from tests.recovery_drill_cases.schema_and_source import SchemaAndSourceDrills
from tests.recovery_drill_cases.shards_and_process import ShardAndProcessDrills
from tests.recovery_drill_cases.interruption_and_rollback import InterruptionAndRollbackDrills
from kaizen_components.db_schema import SCHEMA_VERSION

# Commit-then-die: the process exits without closing, so SQLite never checkpoints and the -wal
# survives on disk. That is the exact state in which a read-WRITE open (PRAGMA journal_mode=WAL
# plus the checkpoint-on-close) rewrites the main database and deletes the log.
_LEAVE_WAL = (
    "import os, sqlite3, sys\n"
    "conn = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
    "conn.execute('PRAGMA journal_mode=WAL')\n"
    "conn.execute(\"INSERT OR REPLACE INTO db_settings(key,value,updated_at)"
    " VALUES ('wal_probe','present','2026-07-30T00:00:00+00:00')\")\n"
    "os._exit(0)\n"
)

# Hold the per-corpus funnel lifetime lock from another process -- the same lock and the same
# primitive vector_funnel._claim_lifetime_lock uses -- so K3 meets the "a funnel could start at any
# moment" state without a funnel daemon being involved at all.
_HOLD_FUNNEL_LOCK = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority\n"
    "authority = WorkspacePathAuthority(Path(sys.argv[1]))\n"
    "lock = authority.acquire_process_lock('funnel.lock')\n"
    "print('held', flush=True)\n"
    "sentinel = Path(sys.argv[2])\n"
    "while not sentinel.exists():\n"
    "    time.sleep(0.1)\n"
    "lock.close()\n"
    "authority.close()\n"
)

# Hold a read transaction on a control database from ANOTHER process, and say so before sleeping.
# A same-process connection would not do: POSIX advisory locks are per process, so an in-test holder
# would conflict on Windows and be invisible on Linux, and a fixture that only bites on one platform
# is not a fixture. This is what turns a hot rollback journal from "recoverable" into "held".
_HOLD_A_READ_TRANSACTION = (
    "import sqlite3, sys\n"
    "conn = sqlite3.connect(sys.argv[1], isolation_level=None, timeout=30.0)\n"
    "conn.execute('BEGIN')\n"
    "conn.execute('SELECT count(*) FROM db_settings').fetchone()\n"
    "sys.stdout.write('HELD\\n')\n"
    "sys.stdout.flush()\n"
    "try:\n"
    "    sys.stdin.buffer.read(1)\n"
    "finally:\n"
    "    conn.rollback()\n"
    "    conn.close()\n"
)

_STATUS_CLIENT = (
    "import json\n"
    "from kaizen_components import vector_store\n"
    "vector_store.append_test_row(\n"
    "    'evidence', run_id='20260730T000000000000Z', sequence_no=1,\n"
    "    record_kind='datum', datum_kind='backup_snapshot', datum_key='start',\n"
    "    producer='test_db_backup', payload_json={'purpose': 'start_fixture'},\n"
    ")\n"
    "print(json.dumps(vector_store.status('evidence')))\n"
)

_SHUTDOWN_CLIENT = (
    "from kaizen_components import vector_store\n"
    "print('stopped' if vector_store.shutdown('evidence') else 'no-funnel')\n"
)

_SHARD_INTEGRITY_CLIENT = (
    "import sys, turso\n"
    "conn = turso.connect(sys.argv[1])\n"
    "print(str(conn.execute('PRAGMA integrity_check').fetchone()[0]))\n"
)


def _start_read_transaction_holder(db_path: Path):
    """Start the holder, block until it reports the lock is taken, and return it with its stopper.

    The readiness line is read and compared WITHOUT touching ``stderr``. An ``assertEqual`` message
    argument is built eagerly, so reading the holder's stderr there would block until the holder
    exits -- releasing the very lock the fixture is setting up, and turning a held database into an
    unheld one at exactly the wrong moment.
    """
    holder = subprocess.Popen(
        [sys.executable, "-c", _HOLD_A_READ_TRANSACTION, str(db_path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    stopped = False

    def stop() -> None:
        nonlocal stopped
        if stopped:
            return
        stopped = True
        if holder.poll() is None:
            holder.stdin.write("\n")
            holder.stdin.flush()
        holder.stdin.close()
        returncode = holder.wait(timeout=10)
        holder.stdout.close()
        holder.stderr.close()
        if returncode != 0:
            raise AssertionError(f"read-transaction holder exited with {returncode}")

    ready = holder.stdout.readline().strip()
    if ready != "HELD":
        stop()
        raise AssertionError(f"holder never took the lock, got {ready!r}")
    return holder, stop


def _hold_a_read_transaction(case: unittest.TestCase, db_path: Path) -> subprocess.Popen:
    """A held control database for the length of one test."""
    holder, stop = _start_read_transaction_holder(db_path)
    case.addCleanup(stop)
    return holder


def _direct_sql(db_path: Path, *statements: str) -> None:
    """Execute raw SQL out of process so the Windows file handle is released deterministically."""
    script = (
        "import sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "for stmt in sys.argv[2:]:\n"
        "    conn.execute(stmt)\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), *statements],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"direct SQL failed: {proc.stderr or proc.stdout}")


_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def _plane_digests(db_path: Path) -> dict[str, str]:
    """SHA-256 of the durable control-plane files. ``-shm`` is excluded: it is volatile shared
    memory that any reader may legitimately recreate, so hashing it would prove nothing."""
    digests: dict[str, str] = {}
    for candidate in (db_path, db_path.with_name(db_path.name + "-wal")):
        if candidate.is_file():
            digests[candidate.name] = hashlib.sha256(candidate.read_bytes()).hexdigest()
    return digests


def _shard_entries(payload: dict) -> list[dict]:
    return [entry for entry in payload.get("files", []) if entry.get("role") == "shard"]


class _PlaneMixin:
    """A throwaway K1-initialized plane per fixture, so each schema state is proven independently."""

    def _plane(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix="kaizen-k3-"))
        self.addCleanup(shutil.rmtree, root)
        rc, payload = kaizen(root, "K1")
        self.assertEqual(rc, 0, f"K1 init failed: {payload}")
        return root

    def _assert_source_intact(self, label: str, db_path: Path,
                              before: dict[str, str], after: dict[str, str]) -> None:
        """No durable byte of the source changed.

        Stated precisely rather than as ``before == after``, because a read-only open of a WAL-mode
        database legitimately materializes an EMPTY ``-wal`` (measured: main file byte-identical,
        new sidecar zero-length) exactly as it materializes a ``-shm``. What must never happen is
        the read-WRITE behaviour this task removed: rewriting the main file, or checkpointing and
        deleting a ``-wal`` that held the newest committed frames.
        """
        wal = db_path.name + "-wal"
        self.assertEqual(before[db_path.name], after.get(db_path.name),
                         f"{label}: K3 rewrote the source database file")
        if wal in before:
            self.assertEqual(before[wal], after.get(wal),
                             f"{label}: K3 checkpointed or deleted the source -wal")
        elif wal in after:
            self.assertEqual(after[wal], _EMPTY_SHA256,
                             f"{label}: K3 wrote frames into a -wal the source did not have")

    def _k3_without_mutation(self, label: str, mutate) -> tuple[Path, dict]:
        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        mutate(db_path)
        before = _plane_digests(db_path)
        self.assertIn(db_path.name, before, f"{label}: fixture has no control database")
        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, f"{label}: K3 must succeed on this fixture; got {payload}")
        self._assert_source_intact(label, db_path, before, _plane_digests(db_path))
        return root, payload

    def _manifest(self, root: Path, payload: dict) -> dict:
        return json.loads((root / payload["manifest"]).read_text(encoding="utf-8"))


class DatabaseBackupCases(IsolatedDBTest):
    def test_vacuum_snapshot_is_standalone_readable_and_manifest_lists_only_snapshot(self) -> None:
        db_path = Path(self.k1_payload["schema"]["db_path"])
        live = sqlite3.connect(str(db_path))
        try:
            live.execute(
                "INSERT INTO db_settings(key,value,updated_at) VALUES (?,?,?)",
                ("backup_probe", "present", "2026-07-16T00:00:00+00:00"),
            )
            live.commit()
        finally:
            live.close()
        del live
        gc.collect()
        rc, result = self.kz("K3")
        self.assertEqual(rc, 0, result)

        backup = self.root / result["files"][0]["path"]
        manifest_path = self.root / result["manifest"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(len(result["files"]), 1)
        self.assertEqual(manifest["files"], result["files"])
        self.assertEqual(Path(manifest["files"][0]["path"]).name, db_path.name)
        self.assertNotIn("-wal", json.dumps(manifest))
        self.assertNotIn("-log", json.dumps(manifest))
        snapshot = sqlite3.connect(str(backup))
        try:
            self.assertEqual(snapshot.execute("SELECT value FROM db_settings WHERE key='backup_probe'").fetchone()[0], "present")
            self.assertIsNotNone(snapshot.execute("SELECT schema_version FROM schema_version WHERE id='current'").fetchone())
        finally:
            snapshot.close()


class BackupWithoutSchemaAdvancementCases(unittest.TestCase, _PlaneMixin):
    """K3 succeeds on every schema state and mutates none of them (plan 2.1; CLAUDE F-17, CODEX R-01).

    The write gate ``ensure_schema`` refuses a behind schema and a drifted manifest, and K3 is the
    operation the refusal itself tells the operator to run. Snapshotting therefore may not depend on
    it, nor on any opener that writes ``PRAGMA journal_mode`` or checkpoints on close.
    """

    def _snapshot_of(self, root: Path, payload: dict) -> Path:
        return root / payload["files"][0]["path"]

    def _assert_snapshot_is_a_usable_control_database(self, root: Path, payload: dict) -> None:
        snapshot = self._snapshot_of(root, payload)
        conn = sqlite3.connect(str(snapshot))
        try:
            self.assertIsNotNone(
                conn.execute("SELECT schema_version FROM schema_version WHERE id='current'").fetchone()
            )
        finally:
            conn.close()

    def test_current_schema_snapshots_without_mutation(self) -> None:
        root, payload = self._k3_without_mutation("current", lambda db: None)
        self._assert_snapshot_is_a_usable_control_database(root, payload)
        self.assertTrue(self._manifest(root, payload)["schema"]["schema_ok"])

    def test_behind_schema_snapshots_without_mutation(self) -> None:
        root, payload = self._k3_without_mutation(
            "behind",
            lambda db: _direct_sql(
                db, f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION - 1} WHERE id = 'current'"
            ),
        )
        self._assert_snapshot_is_a_usable_control_database(root, payload)
        schema = self._manifest(root, payload)["schema"]
        self.assertEqual(schema["schema_version"], SCHEMA_VERSION - 1)
        self.assertFalse(schema["schema_ok"])

    def test_newer_schema_snapshots_without_mutation(self) -> None:
        root, payload = self._k3_without_mutation(
            "newer",
            lambda db: _direct_sql(
                db, f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION + 1} WHERE id = 'current'"
            ),
        )
        self._assert_snapshot_is_a_usable_control_database(root, payload)
        schema = self._manifest(root, payload)["schema"]
        self.assertEqual(schema["schema_version"], SCHEMA_VERSION + 1)
        self.assertFalse(schema["schema_ok"])

    def test_drifted_manifest_snapshots_without_mutation(self) -> None:
        root, payload = self._k3_without_mutation(
            "drifted",
            lambda db: _direct_sql(
                db, "UPDATE schema_version SET manifest_hash = 'drifted-manifest-hash' WHERE id = 'current'"
            ),
        )
        self._assert_snapshot_is_a_usable_control_database(root, payload)
        schema = self._manifest(root, payload)["schema"]
        self.assertFalse(schema["manifest_match"])
        self.assertTrue(schema["schema_ok"], "a drifted manifest is not a version change")

    def test_malformed_source_is_preserved_byte_for_byte_and_classified(self) -> None:
        corrupt = b"this is not a database" * 512

        def scramble(db_path: Path) -> None:
            db_path.write_bytes(corrupt)

        root, payload = self._k3_without_mutation("malformed", scramble)
        manifest = self._manifest(root, payload)
        self.assertEqual(manifest["control"]["classification"], "malformed")
        self.assertFalse(manifest["schema"]["readable"])
        self.assertEqual(self._snapshot_of(root, payload).read_bytes(), corrupt,
                         "a malformed source must be preserved for forensic restore, not discarded")

    def test_uncheckpointed_wal_survives_k3_byte_identical(self) -> None:
        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        proc = subprocess.run([sys.executable, "-c", _LEAVE_WAL, str(db_path)],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        wal = db_path.with_name(db_path.name + "-wal")
        self.assertTrue(wal.is_file(), "fixture must leave an uncheckpointed -wal behind")
        before = _plane_digests(db_path)
        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, payload)
        after = _plane_digests(db_path)
        self._assert_source_intact("held-wal", db_path, before, after)
        self.assertIn(wal.name, after, "K3 deleted the source -wal")
        snapshot = sqlite3.connect(str(root / payload["files"][0]["path"]))
        try:
            row = snapshot.execute("SELECT value FROM db_settings WHERE key='wal_probe'").fetchone()
        finally:
            snapshot.close()
        self.assertEqual(row[0], "present",
                         "the snapshot must include committed WAL frames, not just the main file")

    def test_absent_control_database_is_still_refused(self) -> None:
        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        db_path.unlink()
        rc, payload = kaizen(root, "K3")
        self.assertNotEqual(rc, 0, payload)
        self.assertEqual(payload.get("code"), "DENIED_DB_ABSENT", payload)
        self.assertFalse(db_path.exists(), "a refused backup must never create a replacement database")

    def test_a_stale_rollback_journal_nobody_holds_is_rolled_back_and_the_backup_succeeds(self) -> None:
        """The deadlock this class exists to break, one level further down (plan task 2.7).

        A hot rollback journal must be rolled back before a single page can be read, a rollback is a
        write, and so ``mode=ro`` -- the only way this module opens anything -- fails outright. K3 is
        the operation the write gate's own ``required_action`` sends the operator to, so a leftover
        journal must not be the thing that stops it. Unheld, SQLite performs its own rollback and the
        snapshot proceeds; the journal is removed by that rollback, never by an ``unlink`` here.
        """
        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        _direct_sql(db_path, "INSERT OR REPLACE INTO db_settings(key,value,updated_at) "
                             "VALUES ('journal_probe','committed','2026-07-30T00:00:00+00:00')")
        journal = db_path.with_name(db_path.name + "-journal")
        journal.write_bytes(b"a rollback journal nobody rolled back")

        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["journal_recovery"], "recovered", payload)
        self.assertFalse(journal.exists(),
                         "SQLite removes the journal as the last step of the rollback it performed")
        manifest = self._manifest(root, payload)
        self.assertEqual(manifest["control"]["journal_recovery"], "recovered")
        self.assertEqual(manifest["control"]["classification"], "readable")
        self._assert_snapshot_is_a_usable_control_database(root, payload)
        snapshot = sqlite3.connect(str(self._snapshot_of(root, payload)))
        try:
            row = snapshot.execute(
                "SELECT value FROM db_settings WHERE key='journal_probe'").fetchone()
        finally:
            snapshot.close()
        self.assertEqual(row[0], "committed",
                         "a recovery that lost the last committed state is not a recovery")

    def test_a_stale_rollback_journal_another_process_holds_is_refused_and_preserved(self) -> None:
        """The other half, and the reason the first half is safe to do at all.

        The rollback is attempted with ``timeout=0``, so a database anyone else holds refuses in
        milliseconds instead of waiting -- and a journal that could not be rolled back is left
        exactly where it is, because it may hold the only copy of the pages a half-written
        transaction overwrote. The refusal has to say *which* fault it is: "resolve the read fault"
        is not an action anybody can take, and "stop every process holding it" is.
        """
        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        _hold_a_read_transaction(self, db_path)
        journal = db_path.with_name(db_path.name + "-journal")
        journal.write_bytes(b"a rollback journal nobody rolled back")
        before = journal.read_bytes()

        rc, payload = kaizen(root, "K3")
        self.assertNotEqual(rc, 0, payload)
        self.assertEqual(payload.get("code"), "DENIED_DB_SNAPSHOT_FAILED", payload)
        self.assertEqual(payload.get("journal_recovery"), "held", payload)
        self.assertIn("stop every process", payload.get("required_action", ""), payload)
        self.assertEqual(journal.read_bytes(), before,
                         "a journal that could not be rolled back is the database's only route back "
                         "to a consistent state and may never be touched")

