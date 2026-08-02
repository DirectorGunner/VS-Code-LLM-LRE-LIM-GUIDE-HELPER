"""Restore planning, apply, recovery-drill, and integrity cases for database backups."""

from __future__ import annotations

import gc
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components.db_schema import SCHEMA_VERSION
from tests._harness import REPO_ROOT, IsolatedDBTest, kaizen, run
from tests.db_backup_cases.backup_cases import (
    _PlaneMixin,
    _direct_sql,
    _shard_entries,
)
from tests.db_backup_cases.backup_manifest_cases import _hold_funnel_lock
from tests.recovery_drill_cases.interruption_and_rollback import InterruptionAndRollbackDrills
from tests.recovery_drill_cases.schema_and_source import SchemaAndSourceDrills
from tests.recovery_drill_cases.shards_and_process import ShardAndProcessDrills
from tests.recovery_drill_cases.support import RecoveryDrillSupport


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


class RestorePlanConfinementCases(unittest.TestCase, _RestorePlanMixin):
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


class RestorePlanVerificationCases(unittest.TestCase, _RestorePlanMixin):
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

        The planner remains decoupled from the database writer and vector-funnel dependency graphs.
        It restates four literals instead of importing either module, and this assertion prevents
        those duplicated protocol values from drifting.
        """
        from kaizen_components.db_recovery import process_absence, verification

        package = Path(REPO_ROOT) / "kaizen_components"
        writer = (package / "database_lifecycle" / "backup_snapshot.py").read_text(encoding="utf-8")
        self.assertIn(f'MANIFEST_NAME = "{verification.MANIFEST_NAME}"', writer)
        self.assertIn(f"MANIFEST_VERSION = {verification.SUPPORTED_MANIFEST_VERSION}", writer)
        funnel = (package / "vector_funnel.py").read_text(encoding="utf-8")
        self.assertIn(f'PIDFILE_NAME = "{process_absence.IDENTITY_NAME}"', funnel)
        self.assertIn(f'LOCKFILE_NAME = "{process_absence.LOCKFILE_NAME}"', funnel)


class RestorePlanShardDispositionCases(unittest.TestCase, _RestorePlanMixin):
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
        runtime = root / "AI" / "runtime" / "orchestration" / "vector" / "evidence"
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


class RestorePlanProcessAbsenceCases(unittest.TestCase, _RestorePlanMixin):
    """A restore may only be planned against a quiescent workspace."""

    def test_held_funnel_lock_blocks_the_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        clean = self._plan(root, name)
        self.assertTrue(clean["applicable"])
        runtime = root / "AI" / "runtime" / "orchestration" / "vector" / "evidence"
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
        runtime = root / "AI" / "runtime" / "orchestration" / "vector" / "extra-corpus"
        _hold_funnel_lock(self, runtime, root / "release-funnel-lock")
        plan = self._plan(root, name)
        self.assertNotIn("extra-corpus", [item["corpus_id"] for item in plan["shards"]])
        self.assertFalse(plan["applicable"])
        blocker = next(item for item in plan["blockers"]
                       if item["code"] == "DENIED_RESTORE_FUNNEL_LIVE")
        self.assertEqual(blocker["subject"], "extra-corpus")

    def test_live_engine_pidfile_blocks_the_plan(self) -> None:
        root, name, _ = self._backed_up_plane()
        pidfile = root / "AI" / "runtime" / "orchestration" / "runtime" / "supervisor.pid"
        pidfile.parent.mkdir(parents=True, exist_ok=True)
        pidfile.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
        plan = self._plan(root, name)
        self.assertFalse(plan["applicable"])
        self.assertIn("DENIED_RESTORE_ENGINE_LIVE", self._blocker_codes(plan))

    def test_a_dead_pid_in_the_engine_pidfile_does_not_block(self) -> None:
        root, name, _ = self._backed_up_plane()
        pidfile = root / "AI" / "runtime" / "orchestration" / "runtime" / "supervisor.pid"
        pidfile.parent.mkdir(parents=True, exist_ok=True)
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                              capture_output=True, text=True)
        pidfile.write_text(json.dumps({"pid": int(dead.stdout.strip())}), encoding="utf-8")
        plan = self._plan(root, name)
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertFalse(plan["process_absence"]["engine"]["live"])
