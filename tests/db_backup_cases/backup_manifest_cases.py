"""Manifest export, backup manifest, and vector-shard backup cases."""

from __future__ import annotations

import gc
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path

from kaizen_components.db_schema import SCHEMA_VERSION
from tests._harness import REPO_ROOT, IsolatedDBTest, kaizen, run
from tests.db_backup_cases.backup_cases import (
    _HOLD_FUNNEL_LOCK,
    _SHARD_INTEGRITY_CLIENT,
    _SHUTDOWN_CLIENT,
    _STATUS_CLIENT,
    _PlaneMixin,
    _direct_sql,
    _plane_digests,
    _shard_entries,
)


class ManifestExportWithoutSchemaAdvancementCases(unittest.TestCase, _PlaneMixin):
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
        rc, payload = kaizen(root, "W1", "--title", "Write gate", "--summary", "Current schema write.")
        self.assertEqual(rc, 0, f"the write gate must pass on a current database; got {payload}")

        self._behind(db_path)
        rc, exported = kaizen(root, "K6")
        self.assertEqual(rc, 0, f"K6 must export on a behind-schema database; got {exported}")
        rc, refused = kaizen(root, "W1", "--title", "Blocked write", "--summary", "Behind schema write.")
        self.assertNotEqual(rc, 0, f"a write on a behind-schema database must still be refused; got {refused}")
        self.assertEqual(refused.get("code"), "DENIED_SCHEMA_STATUS", refused)


class BackupManifestV2Cases(IsolatedDBTest):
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


class BackupShardSnapshotCases(IsolatedDBTest):
    """The shard branch is decided by the funnel lifetime lock, never by a liveness ping.

    ``funnel_is_live()`` then ``shutil.copy2`` was unsound in both directions: a funnel could start
    in the gap and the copy would tear, and a live funnel made a perfectly copyable shard skip.
    """

    def _runtime_dir(self) -> Path:
        return self.root / "AI" / "runtime" / "orchestration" / "vector" / "evidence"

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

