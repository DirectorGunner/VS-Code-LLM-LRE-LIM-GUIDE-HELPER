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

from tests._crash_seams import SimulatedCrash, swap_interruption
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
    "import sqlite3, sys, time\n"
    "conn = sqlite3.connect(sys.argv[1], isolation_level=None, timeout=30.0)\n"
    "conn.execute('BEGIN')\n"
    "conn.execute('SELECT count(*) FROM db_settings').fetchone()\n"
    "sys.stdout.write('HELD\\n')\n"
    "sys.stdout.flush()\n"
    "time.sleep(60)\n"
)

_STATUS_CLIENT = (
    "import json\n"
    "from kaizen_components import vector_store\n"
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
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )

    def stop() -> None:
        holder.kill()
        holder.wait()
        holder.stdout.close()
        holder.stderr.close()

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
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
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


class DatabaseBackupTest(IsolatedDBTest):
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


class BackupWithoutSchemaAdvancementTest(unittest.TestCase, _PlaneMixin):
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


class ManifestExportWithoutSchemaAdvancementTest(unittest.TestCase, _PlaneMixin):
    """K6 exports on every fixture class K3 was freed for, and is still only a read (gap 2.1/4).

    Task 2.1 freed the backup path from ``ensure_schema`` because K3 is where the write gate's own
    ``required_action`` sends an operator whose database is behind, drifted, or damaged. K6 was not
    given the same freedom, so the manifest DESCRIBING such a database could not be exported for
    precisely the databases that most need one: the backup existed and nothing said what was in it.

    The freedom is bounded in the same way K3's is. ``ensure_schema`` is the WRITE gate, and these
    cases assert both halves of that: the export succeeds and changes no durable byte of the source,
    and a genuine write on the very same fixture is still refused.
    """

    def _behind(self, db_path: Path) -> None:
        _direct_sql(
            db_path, f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION - 1} WHERE id = 'current'")

    def _k6_without_mutation(self, label: str, mutate) -> tuple[Path, dict]:
        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        mutate(db_path)
        before = _plane_digests(db_path)
        self.assertIn(db_path.name, before, f"{label}: fixture has no control database")
        rc, payload = kaizen(root, "K6")
        self.assertEqual(rc, 0, f"{label}: K6 must succeed on this fixture; got {payload}")
        self._assert_source_intact(label, db_path, before, _plane_digests(db_path))
        return root, payload

    def _exported(self, root: Path, payload: dict) -> dict:
        """The manifest as it was written to disk, not merely as it was returned."""
        written = json.loads((root / payload["manifest_path"]).read_text(encoding="utf-8"))
        self.assertEqual(written, payload["manifest"],
                         "the returned manifest and the exported file must be the same document")
        return written

    def test_current_schema_exports_a_manifest(self) -> None:
        root, payload = self._k6_without_mutation("current", lambda db: None)
        manifest = self._exported(root, payload)
        self.assertTrue(manifest["schema"]["readable"], manifest["schema"])
        self.assertTrue(manifest["schema"]["schema_ok"], manifest["schema"])
        self.assertGreater(manifest["table_counts"]["schema_version"], 0, manifest["table_counts"])
        self.assertNotIn("table_counts_unreadable", manifest, manifest)

    def test_behind_schema_exports_a_manifest_that_says_it_is_behind(self) -> None:
        root, payload = self._k6_without_mutation("behind", self._behind)
        schema = self._exported(root, payload)["schema"]
        self.assertEqual(schema["schema_version"], SCHEMA_VERSION - 1, schema)
        self.assertFalse(schema["schema_ok"], schema)

    def test_newer_schema_exports_a_manifest_that_says_it_is_newer(self) -> None:
        root, payload = self._k6_without_mutation(
            "newer",
            lambda db: _direct_sql(
                db, f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION + 1} WHERE id = 'current'"
            ),
        )
        schema = self._exported(root, payload)["schema"]
        self.assertEqual(schema["schema_version"], SCHEMA_VERSION + 1, schema)
        self.assertFalse(schema["schema_ok"], schema)

    def test_drifted_manifest_exports_a_manifest_that_says_the_stamp_moved(self) -> None:
        root, payload = self._k6_without_mutation(
            "drifted",
            lambda db: _direct_sql(
                db, "UPDATE schema_version SET manifest_hash = 'drifted-manifest-hash' WHERE id = 'current'"
            ),
        )
        schema = self._exported(root, payload)["schema"]
        self.assertFalse(schema["manifest_match"], schema)
        self.assertTrue(schema["schema_ok"], "a drifted manifest is not a version change")

    def test_malformed_source_still_exports_and_reports_what_could_not_be_read(self) -> None:
        """The forensic case: an unreadable database is described, not silently counted as empty."""

        root, payload = self._k6_without_mutation(
            "malformed", lambda db: db.write_bytes(b"this is not a database" * 512))
        manifest = self._exported(root, payload)
        self.assertFalse(manifest["schema"]["readable"], manifest["schema"])
        self.assertEqual(manifest["table_counts"], {},
                         "a database that cannot be read has no counts, and must not report zeros")
        self.assertTrue(manifest["table_counts_unreadable"],
                        "MOO-006: what could not be counted is a finding, never an omission")
        self.assertTrue(any(entry["path"].endswith("kaizen.db") for entry in manifest["files"]), manifest)

    def test_absent_control_database_is_still_refused(self) -> None:
        """Removing the gate may not turn a missing database into an empty one (``ensure_schema``'s own rule)."""

        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        db_path.unlink()
        rc, payload = kaizen(root, "K6")
        self.assertNotEqual(rc, 0, payload)
        self.assertEqual(payload.get("code"), "DENIED_DB_ABSENT", payload)
        self.assertFalse(db_path.exists(), "a refused export must never create a replacement database")

    def test_the_write_gate_still_refuses_the_fixture_k6_now_exports(self) -> None:
        """The bound on this change: K6 is freed, writes are not. Same plane, both verdicts."""

        root = self._plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        rc, payload = kaizen(root, "K7")
        self.assertEqual(rc, 0, f"the write gate must pass on a current database; got {payload}")

        self._behind(db_path)
        rc, exported = kaizen(root, "K6")
        self.assertEqual(rc, 0, f"K6 must export on a behind-schema database; got {exported}")
        rc, refused = kaizen(root, "K7")
        self.assertNotEqual(rc, 0, f"a write on a behind-schema database must still be refused; got {refused}")
        self.assertEqual(refused.get("code"), "DENIED_SCHEMA_STATUS", refused)


class BackupManifestV2Test(IsolatedDBTest):
    """Manifest format v2: rooted relative paths, control hash/size, schema status, source commit,
    creation time, and a detached manifest hash (CODEX R-01; ARC-057 sets the detached-hash precedent)."""

    def test_manifest_v2_shape_and_detached_hash(self) -> None:
        rc, result = self.kz("K3")
        self.assertEqual(rc, 0, result)
        manifest_path = self.root / result["manifest"]
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))

        self.assertEqual(manifest["version"], 2)
        self.assertIn("created_at", manifest)
        self.assertEqual(manifest["source_db"], "AI/db/kaizen.db",
                         "v1's absolute db_path is the portability defect v2 removes")
        self.assertNotIn("db_path", manifest)
        for entry in manifest["files"]:
            self.assertFalse(Path(entry["path"]).is_absolute(), entry)
            self.assertTrue(entry["path"].startswith("AI/db/backups/"), entry)

        control = manifest["control"]
        self.assertEqual(control["classification"], "readable")
        self.assertEqual(control["sha256"], manifest["files"][0]["sha256"])
        self.assertGreater(int(control["bytes"]), 0)

        schema = manifest["schema"]
        self.assertTrue(schema["readable"])
        self.assertEqual(schema["schema_version"], SCHEMA_VERSION)
        self.assertTrue(schema["schema_ok"])
        self.assertTrue(schema["manifest_match"])

        commit = manifest["source_commit"]
        self.assertTrue(
            commit is None or (len(commit) in (40, 64) and all(c in "0123456789abcdef" for c in commit)),
            f"source_commit must be a resolved commit sha or None, got {commit!r}")

        expected = hashlib.sha256(raw).hexdigest()
        detached = manifest_path.with_name(manifest_path.name + ".sha256")
        self.assertTrue(detached.is_file(), "v2 requires a detached manifest hash beside the manifest")
        self.assertEqual(detached.read_text(encoding="utf-8").strip(), expected)
        self.assertEqual(result["manifest_sha256"], expected)


class BackupShardSnapshotTest(IsolatedDBTest):
    """The shard branch is decided by the funnel lifetime lock, never by a liveness ping.

    ``funnel_is_live()`` then ``shutil.copy2`` was unsound in both directions: a funnel could start
    in the gap and the copy would tear, and a live funnel made a perfectly copyable shard skip.
    """

    def _runtime_dir(self) -> Path:
        return self.root / "AI" / "work" / "orchestration" / "vector" / "evidence"

    def _shard_path(self) -> Path:
        return self.root / "AI" / "db" / "vectors" / "evidence.db"

    def _client(self, script: str, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        return subprocess.run([sys.executable, "-c", script, *args],
                              capture_output=True, text=True, timeout=90, cwd=str(REPO_ROOT), env=env)

    def _seed_plain_shard(self) -> Path:
        """A standalone database standing in for an unowned shard file."""
        shard = self._shard_path()
        shard.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(shard))
        try:
            conn.execute("CREATE TABLE probe(id INTEGER PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO probe(value) VALUES ('shard-content')")
            conn.commit()
        finally:
            conn.close()
        gc.collect()
        return shard

    def _hold_funnel_lock(self):
        """Start a process holding ``funnel.lock``; returns an idempotent release callable."""
        runtime = self._runtime_dir()
        runtime.mkdir(parents=True, exist_ok=True)
        sentinel = self.root / "release-funnel-lock"
        holder = subprocess.Popen(
            [sys.executable, "-c", _HOLD_FUNNEL_LOCK, str(runtime), str(sentinel)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(REPO_ROOT),
        )
        released = {"done": False}

        def release() -> None:
            if released["done"]:
                return
            released["done"] = True
            sentinel.touch()
            try:
                holder.wait(timeout=20)
            except subprocess.TimeoutExpired:
                holder.kill()
                holder.wait(timeout=10)
            finally:
                for stream in (holder.stdout, holder.stderr):
                    try:
                        stream.close()
                    except OSError:
                        pass

        self.addCleanup(release)
        line = holder.stdout.readline().strip()
        if line != "held":
            detail = holder.stderr.read()
            release()
            raise AssertionError(f"lock holder did not start: {line!r} {detail}")
        return release

    def test_shard_omitted_with_rebuild_required_when_neither_live_nor_lockable(self) -> None:
        shard = self._seed_plain_shard()
        source_bytes = shard.read_bytes()
        self._hold_funnel_lock()

        rc, result = self.kz("K3")
        self.assertEqual(rc, 0, result)
        self.assertEqual(_shard_entries(result), [],
                         "an unlockable shard must never be copied: a funnel may start mid-copy")
        omitted = result.get("shards_omitted") or []
        entry = next(item for item in omitted if item["corpus_id"] == "evidence")
        self.assertTrue(entry["rebuild_required"])
        self.assertIn("reason", entry)
        backup_dir = self.root / result["backup_dir"]
        self.assertEqual(sorted(p.name for p in backup_dir.iterdir() if p.name.endswith(".db")),
                         ["kaizen.db"], "no shard artefact may exist in the backup")
        manifest = json.loads((self.root / result["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["shards_omitted"], omitted)
        self.assertEqual(shard.read_bytes(), source_bytes, "K3 must not touch the shard it omitted")

    def test_shard_is_copied_under_the_lifetime_lock_when_nothing_holds_it(self) -> None:
        shard = self._seed_plain_shard()
        source_bytes = shard.read_bytes()

        rc, result = self.kz("K3")
        self.assertEqual(rc, 0, result)
        entries = _shard_entries(result)
        self.assertEqual(len(entries), 1, result)
        entry = entries[0]
        self.assertEqual(entry["corpus_id"], "evidence")
        self.assertEqual(entry["snapshot"], "locked-copy")
        copied = self.root / entry["path"]
        self.assertEqual(copied.read_bytes(), source_bytes)
        self.assertEqual(entry["sha256"], hashlib.sha256(source_bytes).hexdigest())
        self.assertEqual(result.get("shards_omitted", []), [])

    def test_copy_branch_is_gated_on_the_lock_not_on_a_liveness_ping(self) -> None:
        """The TOCTOU closure, stated as a difference: same shard, same absence of any funnel
        process, opposite outcomes -- decided solely by whether the lifetime lock was obtainable."""
        self._seed_plain_shard()
        release = self._hold_funnel_lock()
        rc, blocked = self.kz("K3")
        self.assertEqual(rc, 0, blocked)
        self.assertEqual(_shard_entries(blocked), [])

        release()

        rc, allowed = self.kz("K3")
        self.assertEqual(rc, 0, allowed)
        self.assertEqual(len(_shard_entries(allowed)), 1,
                         "the same shard must be copied once the lock is free")

    def test_live_funnel_supplies_the_shard_snapshot(self) -> None:
        try:
            import turso  # noqa: F401
        except ImportError:  # pragma: no cover - environment without the shard driver
            self.skipTest("pyturso is unavailable; the funnel branch cannot be exercised")

        proc = self._client(_STATUS_CLIENT)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        pidfile = self._runtime_dir() / "funnel.json"
        self.assertTrue(pidfile.is_file(), "funnel pidfile missing after spawn")
        pid = int(json.loads(pidfile.read_text(encoding="utf-8"))["pid"])

        def ensure_dead() -> None:
            self._client(_SHUTDOWN_CLIENT)
            deadline = time.monotonic() + 15.0
            while pidfile.exists() and time.monotonic() < deadline:
                time.sleep(0.2)

        self.addCleanup(ensure_dead)

        rc, result = self.kz("K3")
        self.assertEqual(rc, 0, result)
        entries = _shard_entries(result)
        self.assertEqual(len(entries), 1, result)
        entry = entries[0]
        self.assertEqual(entry["corpus_id"], "evidence")
        self.assertEqual(entry["snapshot"], "funnel",
                         "a live funnel owns the shard; the snapshot must come from it")
        snapshot = self.root / entry["path"]
        self.assertTrue(snapshot.is_file())
        verdict = self._client(_SHARD_INTEGRITY_CLIENT, str(snapshot))
        self.assertEqual(verdict.returncode, 0, verdict.stderr or verdict.stdout)
        self.assertEqual(verdict.stdout.strip().splitlines()[-1].lower(), "ok",
                         "a funnel-produced snapshot must be a complete, standalone database")
        self.assertFalse(list((self.root / "AI" / "db" / "vectors").glob("*.snapshot-*")),
                         "the funnel's staging file must not be left beside the shard")


def _hold_funnel_lock(case: unittest.TestCase, runtime_dir: Path, sentinel: Path):
    """Hold ``funnel.lock`` from another process; returns an idempotent release callable.

    Standalone rather than a method so both the K3 shard tests and the K4 planning tests can reach
    the same primitive without either owning the other's fixture root.
    """
    runtime_dir.mkdir(parents=True, exist_ok=True)
    holder = subprocess.Popen(
        [sys.executable, "-c", _HOLD_FUNNEL_LOCK, str(runtime_dir), str(sentinel)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(REPO_ROOT),
    )
    released = {"done": False}

    def release() -> None:
        if released["done"]:
            return
        released["done"] = True
        sentinel.touch()
        try:
            holder.wait(timeout=20)
        except subprocess.TimeoutExpired:
            holder.kill()
            holder.wait(timeout=10)
        finally:
            for stream in (holder.stdout, holder.stderr):
                try:
                    stream.close()
                except OSError:
                    pass

    case.addCleanup(release)
    line = holder.stdout.readline().strip()
    if line != "held":
        detail = holder.stderr.read()
        release()
        raise AssertionError(f"lock holder did not start: {line!r} {detail}")
    return release


class _RestorePlanMixin(_PlaneMixin):
    """A real K3 backup in a throwaway plane, then an in-process K4 plan over it (plan task 2.2).

    The plan is driven in process rather than through the CLI on purpose: planning takes its roots as
    explicit arguments (``RestoreTargets``) and never reads ``paths.DB_PATH``, which resolves against
    the LIVE plane whenever ``KAIZEN_REPO_ROOT`` is unset. ``K4RestoreCommandSurfaceTest`` covers the
    argv path separately, now that the operation code is allocated.
    """

    def _targets(self, root: Path):
        from kaizen_components.db_recovery.planning import RestoreTargets

        return RestoreTargets.from_repo_root(root)

    def _plan(self, root: Path, raw) -> dict:
        from kaizen_components.db_recovery import planning

        return planning.plan_restore(raw, targets=self._targets(root))

    def _denied(self, root: Path, raw):
        from kaizen_components.denials import KaizenDenied

        with self.assertRaises(KaizenDenied) as caught:
            self._plan(root, raw)
        return caught.exception

    def _backed_up_plane(self, mutate=None, seed=None) -> tuple[Path, str, dict]:
        """K1 + optional fixture staging + K3; returns (plane root, backup dir name, K3 payload)."""
        root = self._plane()
        if seed is not None:
            seed(root)
        if mutate is not None:
            mutate(root / "AI" / "db" / "kaizen.db")
        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, f"K3 must succeed before a restore can be planned: {payload}")
        return root, Path(payload["backup_dir"]).name, payload

    def _seed_shard(self, root: Path, name: str, value: str) -> Path:
        shard = root / "AI" / "db" / "vectors" / name
        shard.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(shard))
        try:
            conn.execute("CREATE TABLE probe(id INTEGER PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO probe(value) VALUES (?)", (value,))
            conn.commit()
        finally:
            conn.close()
        gc.collect()
        return shard

    def _tree(self, root: Path) -> set[str]:
        return {p.relative_to(root).as_posix() for p in root.rglob("*")}

    def _disposition(self, plan: dict, corpus_id: str) -> dict:
        return next(item for item in plan["shards"] if item["corpus_id"] == corpus_id)

    def _blocker_codes(self, plan: dict) -> list[str]:
        return [item["code"] for item in plan["blockers"]]


class RestorePlanConfinementTest(unittest.TestCase, _RestorePlanMixin):
    """A restore input may never leave the backup root, and aliases of one directory are one plan."""

    def test_path_aliases_of_one_backup_produce_one_identical_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        backups = root / "AI" / "db" / "backups"
        aliases = [
            name,
            os.path.join(".", name),
            os.path.join(name, "..", name),
            str(backups / name),
            str(backups / name) + os.sep,
        ]
        if os.name == "nt":
            aliases.append(str(backups / name).upper())
        hashes = {alias: self._plan(root, alias)["plan_sha256"] for alias in aliases}
        self.assertEqual(len(set(hashes.values())), 1,
                         f"one backup directory must yield exactly one plan hash: {hashes}")
        self.assertEqual(self._plan(root, name)["backup_dir"], f"AI/db/backups/{name}")

    def test_relative_escape_above_the_backup_root_is_refused(self) -> None:
        root, name, _ = self._backed_up_plane()
        denial = self._denied(root, os.path.join("..", "..", "..", name))
        self.assertEqual(denial.code, "DENIED_RESTORE_PATH_ESCAPE", denial.fields)

    def test_absolute_path_outside_the_backup_root_is_refused(self) -> None:
        root, _, _ = self._backed_up_plane()
        denial = self._denied(root, str(root / "AI" / "db"))
        self.assertEqual(denial.code, "DENIED_RESTORE_PATH_ESCAPE", denial.fields)

    def test_missing_path_argument_is_refused(self) -> None:
        root, _, _ = self._backed_up_plane()
        self.assertEqual(self._denied(root, None).code, "DENIED_RESTORE_PATH_REQUIRED")
        self.assertEqual(self._denied(root, "   ").code, "DENIED_RESTORE_PATH_REQUIRED")

    def test_absent_backup_directory_is_refused(self) -> None:
        root, _, _ = self._backed_up_plane()
        denial = self._denied(root, "20200101T000000Z")
        self.assertEqual(denial.code, "DENIED_RESTORE_BACKUP_NOT_FOUND", denial.fields)

    def test_reparse_point_inside_the_backup_root_is_refused(self) -> None:
        from tests._fixture_isolation import make_link

        root, name, _ = self._backed_up_plane()
        backups = root / "AI" / "db" / "backups"
        link = backups / "aliased"
        if not make_link(link, backups / name):
            self.skipTest("this platform cannot create a directory link without privilege")
        denial = self._denied(root, "aliased")
        self.assertEqual(denial.code, "DENIED_RESTORE_PATH_REPARSE", denial.fields)


class RestorePlanVerificationTest(unittest.TestCase, _RestorePlanMixin):
    """Manifest, per-file hashes, integrity, and schema compatibility decide applicability."""

    def test_clean_backup_plans_applicably_with_canonical_operations(self) -> None:
        root, name, payload = self._backed_up_plane()
        plan = self._plan(root, name)
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertEqual(plan["blockers"], [])
        self.assertEqual(plan["manifest_sha256"], payload["manifest_sha256"])
        self.assertEqual(plan["target_db"], "AI/db/kaizen.db")
        self.assertTrue(plan["control"]["verified"])
        self.assertEqual(plan["control"]["integrity"], "ok")
        self.assertEqual(plan["schema"]["classification"], "current")
        ops = [item["op"] for item in plan["operations"]]
        self.assertEqual(ops[0], "rescue-snapshot")
        # The sidecars go before the replacement, never after it: a log left beside a name while a
        # different database is renamed onto that name is a log SQLite may replay into the wrong
        # bytes. Task 2.3 pinned this order when it implemented the cutover.
        self.assertEqual(ops[1], "clear-sidecars")
        self.assertEqual(ops[2], "replace-control")
        self.assertEqual(ops[-1], "validate")
        self.assertEqual(len(plan["plan_sha256"]), 64)

    def test_plan_is_a_pure_read_and_repeats_byte_for_byte(self) -> None:
        root, name, _ = self._backed_up_plane()
        before = self._tree(root)
        first = self._plan(root, name)
        second = self._plan(root, name)
        self.assertEqual(first, second, "planning twice must produce the identical plan")
        self.assertEqual(self._tree(root), before,
                         "planning must create, delete, or rename nothing")

    def test_plan_hash_ignores_key_order(self) -> None:
        from kaizen_components.hashing import utc_text_hash

        root, name, _ = self._backed_up_plane()
        plan = self._plan(root, name)
        body = {key: value for key, value in plan.items() if key != "plan_sha256"}
        shuffled = dict(reversed(list(body.items())))
        self.assertNotEqual(list(body), list(shuffled))
        self.assertEqual(utc_text_hash(shuffled), plan["plan_sha256"],
                         "the plan hash must be canonical, so key order cannot change it")

    def test_reordered_manifest_json_is_refused_even_though_it_is_equivalent(self) -> None:
        root, name, _ = self._backed_up_plane()
        manifest_path = root / "AI" / "db" / "backups" / name / "backup-manifest.json"
        original = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_path.write_text(json.dumps(original, indent=2, sort_keys=True) + "\n",
                                 encoding="utf-8")
        self.assertEqual(json.loads(manifest_path.read_text(encoding="utf-8")), original,
                         "the fixture must change only key order, not content")
        denial = self._denied(root, name)
        self.assertEqual(denial.code, "DENIED_RESTORE_MANIFEST_TAMPERED", denial.fields)

    def test_manifest_without_its_detached_hash_is_refused(self) -> None:
        root, name, _ = self._backed_up_plane()
        (root / "AI" / "db" / "backups" / name / "backup-manifest.json.sha256").unlink()
        self.assertEqual(self._denied(root, name).code, "DENIED_RESTORE_MANIFEST_UNHASHED")

    def test_tampered_control_snapshot_blocks_the_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        clean = self._plan(root, name)["plan_sha256"]
        snapshot = root / "AI" / "db" / "backups" / name / "kaizen.db"
        with snapshot.open("ab") as handle:
            handle.write(b"tamper")
        plan = self._plan(root, name)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_CONTROL_UNVERIFIED", self._blocker_codes(plan))
        self.assertFalse(plan["control"]["verified"])
        self.assertEqual(plan["operations"], [], "an inapplicable plan proposes no operations")
        self.assertNotEqual(plan["plan_sha256"], clean)

    def test_newer_than_engine_control_schema_is_refused(self) -> None:
        root, name, _ = self._backed_up_plane(
            mutate=lambda db: _direct_sql(
                db, f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION + 1} WHERE id = 'current'"
            ),
        )
        denial = self._denied(root, name)
        self.assertEqual(denial.code, "DENIED_RESTORE_SCHEMA_NEWER", denial.fields)
        self.assertEqual(denial.fields["backup_schema_version"], SCHEMA_VERSION + 1)
        self.assertEqual(denial.fields["engine_schema_version"], SCHEMA_VERSION)

    def test_older_control_schema_is_compatible_and_still_applicable(self) -> None:
        root, name, _ = self._backed_up_plane(
            mutate=lambda db: _direct_sql(
                db, f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION - 1} WHERE id = 'current'"
            ),
        )
        plan = self._plan(root, name)
        self.assertEqual(plan["schema"]["classification"], "older_compatible")
        self.assertTrue(plan["applicable"], plan["blockers"])

    def test_drifted_manifest_is_classified_and_still_applicable(self) -> None:
        root, name, _ = self._backed_up_plane(
            mutate=lambda db: _direct_sql(
                db, "UPDATE schema_version SET manifest_hash = 'drifted' WHERE id = 'current'"
            ),
        )
        plan = self._plan(root, name)
        self.assertEqual(plan["schema"]["classification"], "drifted")
        self.assertFalse(plan["schema"]["manifest_match"])
        self.assertTrue(plan["applicable"],
                        "a drifted manifest is repaired by K1 --restamp-manifest, not by refusing rescue")

    def test_stale_sidecar_beside_a_backed_up_database_blocks_the_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        clean = self._plan(root, name)["plan_sha256"]
        (root / "AI" / "db" / "backups" / name / "kaizen.db-wal").write_bytes(b"stale frames")
        plan = self._plan(root, name)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_STALE_SIDECAR", self._blocker_codes(plan))
        self.assertNotEqual(plan["plan_sha256"], clean,
                            "a sidecar must not be able to reproduce an already-confirmed hash")

    def test_restated_constants_match_the_modules_that_own_them(self) -> None:
        """Guard for the deliberate constant duplication: read the owners as text, never import them.

        ``database_lifecycle/__init__.py`` imports ``queries_and_integrity`` -> ``db_support``, whose
        module scope calls ``ensure_runtime_dirs()`` against the LIVE plane, and ``vector_funnel``
        pulls in the shard driver and the registry's process-global path anchors. The planner
        restates four literals instead of importing either module; this is what stops them drifting.
        """
        from kaizen_components.db_recovery import process_absence, verification

        package = Path(REPO_ROOT) / "kaizen_components"
        writer = (package / "database_lifecycle" / "backup_snapshot.py").read_text(encoding="utf-8")
        self.assertIn(f'MANIFEST_NAME = "{verification.MANIFEST_NAME}"', writer)
        self.assertIn(f"MANIFEST_VERSION = {verification.SUPPORTED_MANIFEST_VERSION}", writer)
        funnel = (package / "vector_funnel.py").read_text(encoding="utf-8")
        self.assertIn(f'PIDFILE_NAME = "{process_absence.IDENTITY_NAME}"', funnel)
        self.assertIn(f'LOCKFILE_NAME = "{process_absence.LOCKFILE_NAME}"', funnel)


class RestorePlanShardDispositionTest(unittest.TestCase, _RestorePlanMixin):
    """Every corpus lands in exactly one of restore, quarantine, omit, rebuild."""

    def test_verified_shard_restores_and_corrupt_shard_quarantines(self) -> None:
        root, name, payload = self._backed_up_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "kept"),
        )
        self.assertEqual([entry["corpus_id"] for entry in _shard_entries(payload)], ["evidence"])
        plan = self._plan(root, name)
        self.assertEqual(self._disposition(plan, "evidence")["disposition"], "restore")
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertIn("replace-shard", [item["op"] for item in plan["operations"]])

        copy = root / "AI" / "db" / "backups" / name / "evidence.db"
        with copy.open("ab") as handle:
            handle.write(b"corrupt")
        quarantined = self._plan(root, name)
        entry = self._disposition(quarantined, "evidence")
        self.assertEqual(entry["disposition"], "quarantine")
        self.assertTrue(entry["rebuild_required"])
        self.assertNotIn("replace-shard", [item["op"] for item in quarantined["operations"]])
        self.assertTrue(quarantined["applicable"],
                        "a bad shard is derived data; it must never fail the control restore (R6)")
        self.assertEqual(copy.read_bytes()[-7:], b"corrupt",
                         "a quarantined artefact stays exactly where it is; a backup is evidence")

    def test_omitted_shard_becomes_rebuild_and_unbuilt_corpus_becomes_omit(self) -> None:
        root = self._plane()
        self._seed_shard(root, "evidence.db", "unreachable")
        runtime = root / "AI" / "work" / "orchestration" / "vector" / "evidence"
        release = _hold_funnel_lock(self, runtime, root / "release-funnel-lock")
        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_shard_entries(payload), [], "the fixture requires an omitted shard")
        self.assertTrue(payload["shards_omitted"][0]["rebuild_required"])
        release()

        plan = self._plan(root, Path(payload["backup_dir"]).name)
        self.assertEqual(self._disposition(plan, "evidence")["disposition"], "rebuild")
        self.assertEqual(self._disposition(plan, "code-vectors")["disposition"], "omit")
        self.assertTrue(plan["applicable"], plan["blockers"])
        marks = [item for item in plan["operations"] if item["op"] == "mark-rebuild"]
        self.assertEqual([item["corpus_id"] for item in marks], ["evidence"])


class RestorePlanProcessAbsenceTest(unittest.TestCase, _RestorePlanMixin):
    """A restore may only be planned against a quiescent workspace."""

    def test_held_funnel_lock_blocks_the_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        clean = self._plan(root, name)
        self.assertTrue(clean["applicable"])
        runtime = root / "AI" / "work" / "orchestration" / "vector" / "evidence"
        _hold_funnel_lock(self, runtime, root / "release-funnel-lock")
        plan = self._plan(root, name)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_FUNNEL_LIVE", self._blocker_codes(plan))
        self.assertEqual(plan["operations"], [])
        self.assertNotEqual(plan["plan_sha256"], clean["plan_sha256"],
                            "a held lock must not be able to reproduce an already-confirmed hash")

    def test_a_funnel_the_backup_never_named_still_blocks_the_plan(self) -> None:
        """Apply swaps the control database every corpus's registry row lives in, so a funnel the
        TARGET workspace has and the backup does not would be orphaned by the swap."""
        root, name, _ = self._backed_up_plane()
        runtime = root / "AI" / "work" / "orchestration" / "vector" / "extra-corpus"
        _hold_funnel_lock(self, runtime, root / "release-funnel-lock")
        plan = self._plan(root, name)
        self.assertNotIn("extra-corpus", [item["corpus_id"] for item in plan["shards"]])
        self.assertFalse(plan["applicable"])
        blocker = next(item for item in plan["blockers"]
                       if item["code"] == "DENIED_RESTORE_FUNNEL_LIVE")
        self.assertEqual(blocker["subject"], "extra-corpus")

    def test_live_engine_pidfile_blocks_the_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        pidfile = root / "AI" / "work" / "orchestration" / "runtime" / "supervisor.pid"
        pidfile.parent.mkdir(parents=True, exist_ok=True)
        pidfile.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
        plan = self._plan(root, name)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_ENGINE_LIVE", self._blocker_codes(plan))

    def test_a_dead_pid_in_the_engine_pidfile_does_not_block(self) -> None:
        root, name, _ = self._backed_up_plane()
        pidfile = root / "AI" / "work" / "orchestration" / "runtime" / "supervisor.pid"
        pidfile.parent.mkdir(parents=True, exist_ok=True)
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                              capture_output=True, text=True)
        pidfile.write_text(json.dumps({"pid": int(dead.stdout.strip())}), encoding="utf-8")
        plan = self._plan(root, name)
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertFalse(plan["process_absence"]["engine"]["live"])


_RESTORE_PROBE = "restore_probe"


def _immutable(db_path: Path) -> sqlite3.Connection:
    """Open read-only WITHOUT creating a sidecar, so an assertion cannot manufacture its own fixture."""
    return sqlite3.connect(f"{db_path.absolute().as_uri()}?mode=ro&immutable=1", uri=True)


def _control_stamp(db_path: Path) -> str | None:
    """The restore probe a control database currently holds, or ``None`` when it holds none."""
    if not db_path.is_file():
        return None
    try:
        conn = _immutable(db_path)
    except sqlite3.Error:
        return None
    try:
        row = conn.execute(
            "SELECT value FROM db_settings WHERE key = ?", (_RESTORE_PROBE,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return row[0] if row else None


def _is_valid_control(db_path: Path) -> bool:
    """Integrity-clean and carrying a readable schema stamp: the definition of 'still usable'."""
    if not db_path.is_file():
        return False
    try:
        conn = _immutable(db_path)
    except sqlite3.Error:
        return False
    try:
        verdict = conn.execute("PRAGMA integrity_check").fetchone()
        stamp = conn.execute(
            "SELECT schema_version FROM schema_version WHERE id = 'current'").fetchone()
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return bool(verdict and str(verdict[0]).lower() == "ok" and stamp)


class _RestoreApplyMixin(_RestorePlanMixin):
    """A backed-up plane whose live control database has since MOVED ON, plus an in-process apply.

    Every apply proof turns on one question -- which database sits in the target position -- so the
    fixture writes a distinguishable value into ``db_settings`` before the backup and a different one
    after it. ``in-backup`` proves the restore landed, ``after-backup`` proves the rescue rolled it
    back, and anything else is a third state neither outcome permits.
    """

    IN_BACKUP = "in-backup"
    AFTER_BACKUP = "after-backup"

    def _stamp(self, db_path: Path, value: str) -> None:
        conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=10.0)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO db_settings(key,value,updated_at) VALUES (?,?,?)",
                (_RESTORE_PROBE, value, "2026-07-30T00:00:00+00:00"),
            )
        finally:
            conn.close()
        gc.collect()

    def _moved_on_plane(self, seed=None) -> tuple[Path, str, dict]:
        root = self._plane()
        if seed is not None:
            seed(root)
        db_path = root / "AI" / "db" / "kaizen.db"
        self._stamp(db_path, self.IN_BACKUP)
        rc, payload = kaizen(root, "K3")
        self.assertEqual(rc, 0, f"K3 must succeed before an apply can be proven: {payload}")
        self._stamp(db_path, self.AFTER_BACKUP)
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP,
                         "the fixture requires a live database that has moved on since the backup")
        return root, Path(payload["backup_dir"]).name, payload

    def _apply(self, root: Path, raw, confirm: str, *,
               accept_missing_rescue: bool = False) -> dict:
        from kaizen_components.db_recovery import apply

        return apply.apply_restore(raw, targets=self._targets(root), confirm_plan=confirm,
                                   accept_missing_rescue=accept_missing_rescue)

    def _denied_apply(self, root: Path, raw, confirm: str):
        from kaizen_components.denials import KaizenDenied

        with self.assertRaises(KaizenDenied) as caught:
            self._apply(root, raw, confirm)
        return caught.exception

    def _confirmed(self, root: Path, name: str) -> str:
        plan = self._plan(root, name)
        self.assertTrue(plan["applicable"], plan["blockers"])
        return plan["plan_sha256"]

    def _staging(self):
        from kaizen_components.db_recovery import staging

        return staging

    def _db_dir(self, root: Path) -> Path:
        return root / "AI" / "db"

    def _siblings(self, root: Path, fragment: str) -> list[str]:
        return sorted(p.name for p in self._db_dir(root).iterdir() if fragment in p.name)

    def _digests(self, root: Path) -> dict[str, str]:
        """Every byte of the data plane. Scoped to ``AI/db`` because that is where every artefact an
        apply can create lives -- the staged copy, the retired original, the rescue directory and
        the target itself -- and because a fixture's own lock holder keeps a file open elsewhere."""
        return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self._db_dir(root).rglob("*")) if p.is_file()}


class RestoreApplyConfirmationTest(unittest.TestCase, _RestoreApplyMixin):
    """Apply happens only against a plan hash recomputed here and matching exactly (plan task 2.3)."""

    def test_apply_requires_the_exact_recomputed_plan_hash(self) -> None:
        root, name, _ = self._moved_on_plane()
        self._confirmed(root, name)
        before = self._digests(root)
        denial = self._denied_apply(root, name, "0" * 64)
        self.assertEqual(denial.code, "DENIED_RESTORE_PLAN_STALE", denial.fields)
        self.assertEqual(self._denied_apply(root, name, "").code, "DENIED_RESTORE_CONFIRM_REQUIRED")
        self.assertEqual(self._digests(root), before,
                         "a refused apply must not create, delete, or rewrite a single file")
        self.assertEqual(_control_stamp(root / "AI" / "db" / "kaizen.db"), self.AFTER_BACKUP)

    def test_a_plan_that_is_no_longer_applicable_is_refused_even_with_its_own_hash(self) -> None:
        root, name, _ = self._moved_on_plane()
        runtime = root / "AI" / "work" / "orchestration" / "vector" / "evidence"
        release = _hold_funnel_lock(self, runtime, root / "release-funnel-lock")
        self.addCleanup(release)
        blocked = self._plan(root, name)
        self.assertFalse(blocked["applicable"])
        before = self._digests(root)
        denial = self._denied_apply(root, name, blocked["plan_sha256"])
        self.assertEqual(denial.code, "DENIED_RESTORE_NOT_APPLICABLE", denial.fields)
        self.assertIn("DENIED_RESTORE_FUNNEL_LIVE",
                      [item["code"] for item in denial.fields["blockers"]])
        self.assertEqual(self._digests(root), before)

    def test_confirmed_apply_installs_the_backup_and_clears_only_that_database_sidecars(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        decoy = self._db_dir(root) / "fleet.db-wal"
        decoy.write_bytes(b"another database's log")
        result = self._apply(root, name, self._confirmed(root, name))

        self.assertTrue(result["restored"])
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP,
                         "the backup's content must be what sits in the target position")
        self.assertTrue(_is_valid_control(db_path))
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists(),
                             f"the replaced database's {suffix} must be gone")
        self.assertTrue(decoy.is_file(), "only the replaced database's own sidecars may be touched")
        self.assertEqual(decoy.read_bytes(), b"another database's log")
        self.assertEqual(self._siblings(root, ".staged-"), [])
        self.assertEqual(self._siblings(root, ".retired-"), [])
        self.assertTrue(Path(root / result["rescue"]["path"]).is_file())

    def test_the_rescue_snapshot_is_taken_fresh_from_the_live_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        result = self._apply(root, name, self._confirmed(root, name))
        rescue = root / result["rescue"]["path"]
        self.assertTrue(result["rescue"]["available"])
        self.assertEqual(_control_stamp(rescue), self.AFTER_BACKUP,
                         "a rescue taken from the backup instead of the live database rescues nothing")
        self.assertTrue(_is_valid_control(rescue))
        self.assertEqual(result["rescue"]["integrity"], "ok")


class RestoreApplyRescueGateTest(unittest.TestCase, _RestoreApplyMixin):
    """A restore that could take no rollback copy is one-way, so it is refused (plan task 2.7).

    The plan cannot decide this. It is assembled without opening the target at all -- being
    unreadable is the usual reason a restore is happening -- so whether a rescue copy can be taken
    is not knowable until it is attempted, which is after the operator has already confirmed the
    plan hash. The gate therefore lives in apply, and the only thing that opens it is a second
    argument the operator has to type.

    Every way a rescue can fail reduces here to the one fact apply acts on, so the fixture injects
    that fact directly rather than one cause of it. The causes are drilled where they belong: the
    R-04 matrix runs the real hot-journal-held workspace end to end.
    """

    def _no_rescue(self):
        from kaizen_components.db_recovery import apply as apply_module
        from kaizen_components.db_recovery.rescue import Rescue

        unavailable = Rescue(
            available=False, path=None, sha256=None, integrity="unreadable",
            classification="failed", journal_recovery="held",
            reason="the rescue snapshot could not be taken: DENIED_DB_SNAPSHOT_FAILED",
        )
        return mock.patch.object(apply_module.rescue_support, "take_rescue",
                                 lambda target_db, rescue_dir: unavailable)

    def test_an_apply_that_could_take_no_rescue_copy_is_refused_and_moves_nothing(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        confirm = self._confirmed(root, name)
        before = self._digests(root)
        with self._no_rescue():
            denial = self._denied_apply(root, name, confirm)
        self.assertEqual(denial.code, "DENIED_RESTORE_NO_RESCUE", denial.fields)
        self.assertFalse(denial.fields["rescue"]["available"])
        self.assertEqual(denial.fields["rescue"]["journal_recovery"], "held",
                         "the refusal must name why no rescue exists, not merely that none does")
        self.assertIn("--accept-missing-rescue", denial.fields["required_action"],
                      "a refusal an operator cannot get past is a deadlock, not a safeguard")
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP,
                         "the live control database must still be the one that was there")
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(self._digests(root), before,
                         "a refused apply must not create, delete, or rewrite a single file")

    def test_explicit_acceptance_is_what_opens_the_gate_and_is_recorded_as_taken(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        confirm = self._confirmed(root, name)
        with self._no_rescue():
            result = self._apply(root, name, confirm, accept_missing_rescue=True)
        self.assertTrue(result["restored"])
        self.assertTrue(result["rescue_accepted_absent"],
                        "an accepted one-way restore must say so in its own durable record")
        self.assertFalse(result["rescue"]["available"])
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertTrue(_is_valid_control(db_path))

    def test_an_absent_target_is_not_gated_because_there_is_nothing_to_roll_back_to(self) -> None:
        """The exemption, stated as a test so it cannot be widened by accident.

        The gate protects a LIVE control database from a one-way replacement. Where there is no
        database at the target there is nothing to lose and nothing an operator would be accepting,
        so requiring the acceptance argument there would be a refusal with no risk behind it.
        """
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        confirm = self._confirmed(root, name)
        db_path.unlink()
        result = self._apply(root, name, confirm)
        self.assertTrue(result["restored"])
        self.assertFalse(result["rescue"]["available"])
        self.assertEqual(result["rescue"]["classification"], "absent")
        self.assertFalse(result["rescue_accepted_absent"],
                         "nothing was accepted: there was no live database to lose")
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertTrue(_is_valid_control(db_path))


class RestoreApplyInterruptionTest(unittest.TestCase, _RestoreApplyMixin):
    """Interruption before and after every stage and swap boundary (CODEX R-03 proof line).

    Every case must leave one of exactly three states: the old valid control database, the restored
    valid database, or preserved evidence from which one of the two can be recovered by hand.
    """

    def test_interruption_before_the_staged_copy_exists_leaves_the_old_control_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        staging = self._staging()
        with mock.patch.object(staging, "copy_flushed",
                               side_effect=SimulatedCrash("stage", 1)):
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP)
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(self._siblings(root, ".staged-"), [])
        self.assertEqual(self._siblings(root, ".retired-"), [])

    def test_interruption_before_the_retire_rename_leaves_the_old_control_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        with swap_interruption(boundary="control-swap", scope=self._db_dir(root),
                               phase="before_retire") as mark:
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(mark.tripped, "the drill proves nothing unless it reached its boundary")
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP)
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(len(self._siblings(root, ".staged-")), 1,
                         "the staged replacement is evidence and must survive an interruption")

    def test_interruption_between_the_two_renames_preserves_the_old_database_as_evidence(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        with swap_interruption(boundary="control-swap", scope=self._db_dir(root),
                               phase="before_install") as mark:
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(mark.tripped)
        self.assertFalse(db_path.exists(), "the drill requires the gap between the two renames")
        retired = self._siblings(root, ".retired-")
        self.assertEqual(len(retired), 1)
        preserved = self._db_dir(root) / retired[0]
        self.assertTrue(_is_valid_control(preserved),
                        "the retired original must still be a usable control database")
        self.assertEqual(_control_stamp(preserved), self.AFTER_BACKUP)
        self.assertEqual(len(self._siblings(root, ".staged-")), 1)

    def test_interruption_after_the_install_rename_leaves_the_restored_database(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        with swap_interruption(boundary="control-swap", scope=self._db_dir(root),
                               phase="after_install") as mark:
            with self.assertRaises(SimulatedCrash):
                self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(mark.tripped)
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        for suffix in ("-wal", "-shm"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists(),
                             "no sidecar of the replaced database may outlive the swap boundary")
        self.assertEqual(len(self._siblings(root, ".retired-")), 1)

    def test_a_failed_swap_is_attempted_once_and_never_retried(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        real_rename = os.rename
        calls: list[tuple[str, str]] = []

        def flaky(src, dst, **kwargs):
            calls.append((str(src), str(dst)))
            if len(calls) == 2:
                # A message db_retry.is_retryable WOULD match, so a swap inside with_retry would
                # loop on it. The swap must live outside every retry wrapper (STOP condition).
                raise OSError(13, "the process cannot access the file because it is locked")
            return real_rename(src, dst, **kwargs)

        with mock.patch("os.rename", flaky):
            denial = self._denied_apply(root, name, self._confirmed(root, name))
        self.assertEqual(denial.code, "DENIED_RESTORE_SWAP_FAILED", denial.fields)
        self.assertEqual(len(calls), 3,
                         f"retire, one failed install, one rename-back -- no retry: {calls}")
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP)
        self.assertIn("lock", json.dumps(denial.fields).lower())


class RestoreApplyRollbackTest(unittest.TestCase, _RestoreApplyMixin):
    """Validation failure rolls back to the rescue; rescue failure preserves everything."""

    def _tear_at_the_swap(self, limit: int | None):
        """Tear the staged bytes in the window between the pre-swap check and the post-swap one.

        Post-swap validation exists for exactly what can change AFTER a staged copy was proven good,
        so a drill that corrupted the copy earlier would be caught by the earlier check and would
        never reach the rollback it is meant to exercise. ``limit=None`` tears every swap, which is
        what makes the rescue copy fail too.
        """
        staging = self._staging()
        real = staging.swap_into_place
        seen: list[Path] = []

        def tearing(staged, target):
            seen.append(Path(staged))
            if limit is None or len(seen) <= limit:
                with open(staged, "ab") as handle:
                    handle.write(b"torn-tail")
            return real(staged, target)

        return mock.patch.object(staging, "swap_into_place", tearing), seen

    def test_validation_failure_restores_and_validates_the_rescue_copy(self) -> None:
        root, name, _ = self._moved_on_plane()
        db_path = root / "AI" / "db" / "kaizen.db"
        patch, seen = self._tear_at_the_swap(limit=1)
        with patch:
            denial = self._denied_apply(root, name, self._confirmed(root, name))
        self.assertEqual(denial.code, "DENIED_RESTORE_VALIDATION_FAILED", denial.fields)
        self.assertTrue(denial.fields["rolled_back"])
        self.assertGreaterEqual(len(seen), 2, "the rollback must stage the rescue copy of its own")
        self.assertTrue(_is_valid_control(db_path))
        self.assertEqual(_control_stamp(db_path), self.AFTER_BACKUP,
                         "a failed restore must put the pre-restore database back")
        self.assertEqual(len(self._siblings(root, ".failed-validation-")), 1,
                         "the database that failed validation is evidence and is preserved")

    def test_rescue_failure_preserves_every_artefact_and_returns_a_stable_terminal_code(self) -> None:
        root, name, _ = self._moved_on_plane()
        patch, _ = self._tear_at_the_swap(limit=None)
        with patch:
            denial = self._denied_apply(root, name, self._confirmed(root, name))
        self.assertEqual(denial.code, "DENIED_RESTORE_TERMINAL_RESCUE_FAILED", denial.fields)
        self.assertEqual(denial.fields["deleted"], [])
        preserved = denial.fields["preserved"]
        self.assertTrue(preserved)
        for relative in preserved:
            self.assertTrue((root / relative).exists(),
                            f"terminal rollback failure may delete no evidence, but {relative} is gone")
        self.assertEqual(len(self._siblings(root, ".retired-")), 1)
        self.assertEqual(len(self._siblings(root, ".failed-validation-")), 1)


class RestoreApplyShardTest(unittest.TestCase, _RestoreApplyMixin):
    """A shard is derived data: it is quarantined and marked, never a control-restore failure (R6)."""

    def test_verified_shard_is_installed_alongside_the_control_restore(self) -> None:
        root, name, _ = self._moved_on_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "in-backup"),
        )
        shard = root / "AI" / "db" / "vectors" / "evidence.db"
        conn = sqlite3.connect(str(shard), isolation_level=None)
        try:
            conn.execute("UPDATE probe SET value = 'after-backup'")
        finally:
            conn.close()
        gc.collect()
        result = self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(result["restored"])
        entry = next(item for item in result["shards"] if item["corpus_id"] == "evidence")
        self.assertEqual(entry["outcome"], "restored")
        conn = _immutable(shard)
        try:
            self.assertEqual(conn.execute("SELECT value FROM probe").fetchone()[0], "in-backup")
        finally:
            conn.close()
        self.assertEqual(result["rebuild_required"], [])

    def test_shard_defect_quarantines_and_marks_rebuild_required_without_failing_the_restore(self) -> None:
        root, name, _ = self._moved_on_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "in-backup"),
        )
        db_path = root / "AI" / "db" / "kaizen.db"
        copy = root / "AI" / "db" / "backups" / name / "evidence.db"
        with copy.open("ab") as handle:
            handle.write(b"corrupt")
        result = self._apply(root, name, self._confirmed(root, name))

        self.assertTrue(result["restored"], "a shard defect must never fail the control restore")
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertEqual(result["rebuild_required"], ["evidence"])
        entry = next(item for item in result["shards"] if item["corpus_id"] == "evidence")
        self.assertEqual(entry["disposition"], "quarantine")
        self.assertTrue(entry["rebuild_required"])
        self.assertEqual(copy.read_bytes()[-7:], b"corrupt",
                         "a backup is evidence: a quarantined copy stays exactly where it is")

    def test_an_unexpected_shard_fault_is_contained_and_never_fails_the_control_restore(self) -> None:
        """Containment may not depend on having anticipated the exception type.

        The control database is already restored and validated by the time a shard is touched, so a
        fault class nobody enumerated must still end as a quarantine rather than as a failed apply.
        """
        root, name, _ = self._moved_on_plane(
            seed=lambda plane: self._seed_shard(plane, "evidence.db", "in-backup"),
        )
        db_path = root / "AI" / "db" / "kaizen.db"
        shard = root / "AI" / "db" / "vectors" / "evidence.db"
        staging = self._staging()
        real = staging.stage_sibling
        calls: list[Path] = []

        def failing(source, target, **kwargs):
            calls.append(Path(target))
            if len(calls) > 1:  # the control database stages first; the shard is next
                raise RuntimeError("an unforeseen shard fault")
            return real(source, target, **kwargs)

        with mock.patch.object(staging, "stage_sibling", failing):
            result = self._apply(root, name, self._confirmed(root, name))
        self.assertTrue(result["restored"])
        self.assertEqual(_control_stamp(db_path), self.IN_BACKUP)
        self.assertEqual(result["rebuild_required"], ["evidence"])
        entry = next(item for item in result["shards"] if item["corpus_id"] == "evidence")
        self.assertEqual(entry["outcome"], "quarantined")
        self.assertFalse(shard.exists(), "the unusable shard is moved aside, not left in place")
        self.assertTrue(entry["quarantined"], entry)
        self.assertTrue((root / entry["quarantined"]).is_file())


class K4RestoreCommandSurfaceTest(unittest.TestCase, _RestoreApplyMixin):
    """``K4`` reaches the restore engine from argv, and apply refuses without the hash (plan task 2.6).

    Every other restore proof in this file calls ``planning`` and ``apply`` directly, which leaves the
    one path an operator actually uses unproven: that the operation code parses, that the workspace it
    plans over is the one ``KAIZEN_REPO_ROOT`` names, and that the ``plan_sha256`` one action prints is
    the value the other action demands back. These run the real CLI as a subprocess for that reason.
    """

    def _bare_root(self) -> Path:
        """A workspace with no database, for the cases that must answer before one is opened."""
        root = Path(tempfile.mkdtemp(prefix="kaizen-k4-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        return root

    def test_help_documents_the_restore_flags(self) -> None:
        proc = run(self._bare_root(), "K4", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # Collapsed because argparse hard-wraps help text at the terminal width, so a fragment that
        # is one phrase in the source is not one line on screen.
        rendered = " ".join(proc.stdout.split())
        for fragment in ("--backup-dir", "--confirm-plan", "K4: plan|apply"):
            self.assertIn(fragment, rendered, fragment)

    def test_plan_emits_an_applicable_plan_with_its_confirmation_hash(self) -> None:
        root, name, _ = self._moved_on_plane()
        before = self._digests(root)
        rc, plan = kaizen(root, "K4", "--action", "plan", "--backup-dir", name)
        self.assertEqual(rc, 0, plan)
        self.assertEqual(plan.get("status"), "OK", plan)
        self.assertEqual((plan.get("operation"), plan.get("action")), ("db-restore", "plan"), plan)
        self.assertEqual(plan["backup_dir"], f"AI/db/backups/{name}", plan)
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertRegex(plan["plan_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(self._digests(root), before, "planning is a read; it may change nothing")

    def test_apply_is_refused_without_a_confirmation_and_with_a_wrong_one(self) -> None:
        """Both refusals, asserted through argv: neither prompts, and neither moves a byte."""
        root, name, _ = self._moved_on_plane()
        rc, plan = kaizen(root, "K4", "--action", "plan", "--backup-dir", name)
        self.assertEqual(rc, 0, plan)
        before = self._digests(root)
        cases = {
            "DENIED_RESTORE_CONFIRM_REQUIRED": ("--action", "apply", "--backup-dir", name),
            "DENIED_RESTORE_PLAN_STALE": (
                "--action", "apply", "--backup-dir", name, "--confirm-plan", "0" * 64),
        }
        for expected, argv in cases.items():
            with self.subTest(denial=expected):
                rc, payload = kaizen(root, "K4", *argv)
                self.assertEqual(rc, 2, payload)
                self.assertEqual(payload.get("status"), "DENIED", payload)
                self.assertEqual(payload.get("code"), expected, payload)
        self.assertEqual(self._digests(root), before, "a refused apply may not touch a single byte")
        self.assertEqual(_control_stamp(root / "AI" / "db" / "kaizen.db"), self.AFTER_BACKUP)

    def test_apply_installs_the_backup_when_the_planned_hash_is_confirmed(self) -> None:
        root, name, _ = self._moved_on_plane()
        rc, plan = kaizen(root, "K4", "--action", "plan", "--backup-dir", name)
        self.assertEqual(rc, 0, plan)
        rc, result = kaizen(root, "K4", "--action", "apply", "--backup-dir", name,
                            "--confirm-plan", plan["plan_sha256"])
        self.assertEqual(rc, 0, result)
        self.assertTrue(result["restored"], result)
        self.assertEqual(result["plan_sha256"], plan["plan_sha256"], result)
        self.assertEqual(_control_stamp(root / "AI" / "db" / "kaizen.db"), self.IN_BACKUP,
                         "the confirmed hash must reach apply, not merely parse")

    def test_an_unrecognized_action_is_refused_before_any_root_is_read(self) -> None:
        rc, payload = kaizen(self._bare_root(), "K4", "--action", "restore")
        self.assertEqual(rc, 2, payload)
        self.assertEqual(payload.get("code"), "DENIED_USAGE", payload)


class RestoreRecoveryDrillSchemaAndSourceTest(
        unittest.TestCase, _RestoreApplyMixin, RecoveryDrillSupport, SchemaAndSourceDrills):
    """R-04 recovery drill, cases 1-5: pending migration, older/newer schema, source, manifest.

    Composed from ``tests/recovery_drill_cases/`` rather than written here because the matrix is
    long enough to bury the K3/K4 regressions it sits beside, and because a subpackage is invisible
    to ``lane_manifest.root_test_modules`` (``lane_manifest.py:186-188``) -- so the matrix grows
    without a shared-registry edit and without a new root module that would break every concurrent
    lane run. AUTHORED FOR THE OWNER-RUN ``slow`` LANE (D-07); see ``tests/recovery_drill_cases``.
    """


class RestoreRecoveryDrillShardAndProcessTest(
        unittest.TestCase, _RestoreApplyMixin, RecoveryDrillSupport, ShardAndProcessDrills):
    """R-04 recovery drill, cases 5-8 and 11: shard defects, live owners, stale sidecars.

    AUTHORED FOR THE OWNER-RUN ``slow`` LANE (D-07).
    """


class RestoreRecoveryDrillInterruptionAndRollbackTest(
        unittest.TestCase, _RestoreApplyMixin, RecoveryDrillSupport, InterruptionAndRollbackDrills):
    """R-04 recovery drill, cases 9, 10, 12 and 13: interruption, validation, terminal rollback.

    AUTHORED FOR THE OWNER-RUN ``slow`` LANE (D-07).
    """


class DatabaseIntegrityTest(IsolatedDBTest):
    def test_evidence_chunk_orphan_is_reported_by_integrity_scan(self) -> None:
        # chunk_embeddings moved to the evidence corpus shard (ARC-053); the control-side scan now
        # proves the same class of fault on the evidence_chunks -> evidence_documents relation.
        db_path = str(self.k1_payload["schema"]["db_path"])
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "INSERT INTO evidence_chunks(id,created_at,document_id,chunk_index,text,chunker,content_hash) VALUES (?,?,?,?,?,?,?)",
                ("orphan-chunk", "2026-07-16T00:00:00+00:00", "missing-document", 0, "text", "recursive", "chunk-hash"),
            )
            conn.commit()
        finally:
            conn.close()
        del conn
        gc.collect()
        rc, result = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, result)
        integrity = result["integrity"]
        self.assertFalse(integrity["ok"])
        orphan = next(row for row in integrity["orphaned_relationships"] if row["child"] == "evidence_chunks.document_id")
        self.assertEqual(orphan["parent"], "evidence_documents.id")
        self.assertEqual(orphan["orphans"], 1)


if __name__ == "__main__":
    unittest.main()
