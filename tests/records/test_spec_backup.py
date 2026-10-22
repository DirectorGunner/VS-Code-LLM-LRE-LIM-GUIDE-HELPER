"""Exact bundle backup and restore over test-prefixed, run-owned database snapshots."""

import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from design_spec_fixture import DesignSpecFixture
from records_fixture import RecordsFixture
from kaizen_components import db_schema, paths
from kaizen_components.database_lifecycle import backup_snapshot, spec_backup
from kaizen_components.db_recovery import apply, planning, rescue, spec_bundles, staging, verification
from kaizen_components.denials import KaizenDenied
from kaizen_components.design_specs import read_spec
from kaizen_components.design_specs.storage import spec_root
from kaizen_components.hashing import file_sha256, utc_text_hash


class SnapshotReader:
    execute = RecordsFixture.execute

    def __init__(self, connection, names):
        self.db, self.names = connection, names

    def close(self):
        self.db.close()


class SpecBackupTests(unittest.TestCase):
    def setUp(self):
        self.fixture = DesignSpecFixture(self)
        self.binding_json = self.fixture.import_spec()
        self.binding = json.loads(self.binding_json)
        root = self.fixture.root
        self.targets = planning.RestoreTargets(
            root, root / "db/backups", root / "db/rescue", paths.DB_PATH,
            root / "db/vectors", root / "runtime/vectors", root / "runtime/supervisor.pid")
        self.backup = self.targets.backups_root / "complete"
        self.backup.mkdir(parents=True)
        records = self.fixture.records
        records.execute(
            "INSERT INTO schema_version VALUES ('current',?,?,?,?,?)",
            (db_schema.SCHEMA_VERSION, db_schema.MIGRATION_ID, "2026-09-20T00:00:00Z", "test",
             utc_text_hash(db_schema.schema_manifest())))
        records.db.commit()
        self.control = self.backup / "kaizen.db"
        target = sqlite3.connect(self.control)
        try:
            records.db.backup(target)
            tables = target.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        finally:
            target.close()
        self.assertTrue(all(name.startswith(("test_", "sqlite_")) for (name,) in tables))
        original = verification.open_immutable
        reader = lambda path: SnapshotReader(original(path), records.names)
        for module in (verification, spec_backup, spec_bundles):
            self.enterContext(patch.object(module, "open_immutable", reader))
        self.entries = spec_backup.snapshot_spec_bundles(self.control, self.backup)
        self.manifest = {"files": [backup_snapshot.file_entry(self.control, role="control"), *self.entries]}
        self.write_manifest()

    def write_manifest(self):
        backup_snapshot.write_manifest(self.backup, self.manifest)

    def plan(self):
        return planning.plan_restore("complete", targets=self.targets)

    def remove_source(self):
        spec_bundles.remove_owned_tree(spec_root(), self.fixture.root)
        self.assertFalse(spec_root().exists())

    def apply(self, plan=None):
        plan = plan or self.plan()
        return apply.apply_restore("complete", targets=self.targets, confirm_plan=plan["plan_sha256"])

    def test_roundtrip_after_original_bundle_disappears(self):
        self.assertIn(".owner.json", {entry["bundle_path"] for entry in self.entries})
        expected = {entry["bundle_path"]: (self.backup / "design_specs" / self.binding["sha256"] /
                                          entry["bundle_path"]).read_bytes() for entry in self.entries}
        self.remove_source()
        plan = self.plan()
        self.assertTrue(plan["applicable"], plan["blockers"])
        self.assertEqual(plan, self.plan())
        result = self.apply(plan)
        self.assertTrue(result["restored"])
        self.assertEqual(file_sha256(self.targets.target_db), file_sha256(self.control))
        conn = verification.open_immutable(self.targets.target_db)
        try:
            view = read_spec(conn, self.binding_json)
            self.assertTrue(view["integrity_ok"])
        finally:
            conn.close()
        for name, data in expected.items():
            self.assertEqual((spec_root() / self.binding["sha256"] / name).read_bytes(), data)
        self.assertFalse(list(self.targets.target_db.parent.glob("*.staged-*")))

    def test_restore_reuses_exact_existing_bundle(self):
        directory = spec_root() / self.binding["sha256"]
        initial = {path.name: path.stat().st_mtime_ns for path in directory.iterdir()}
        self.apply()
        self.assertEqual(initial, {path.name: path.stat().st_mtime_ns for path in directory.iterdir()})

    def test_plan_rejects_missing_changed_duplicate_and_escaping_inventory(self):
        for fault in ("missing", "changed", "duplicate", "escape"):
            with self.subTest(fault=fault):
                entries = [dict(item) for item in self.entries]
                if fault == "missing":
                    entries.pop()
                elif fault == "changed":
                    entries[0]["sha256"] = "a" * 64
                elif fault == "duplicate":
                    entries.append(dict(entries[0]))
                else:
                    entries[0]["bundle_path"] = "../escape"
                self.manifest["files"] = [self.manifest["files"][0], *entries]
                self.write_manifest()
                plan = self.plan()
                self.assertFalse(plan["applicable"])
                self.assertIn("DENIED_RESTORE_DESIGN_SPEC", {item["code"] for item in plan["blockers"]})

    def test_plan_rejects_missing_and_conflicting_existing_bundle(self):
        leaf = spec_root() / self.binding["sha256"] / "CORE.md"
        original = leaf.read_bytes()
        leaf.unlink()
        self.assertFalse(self.plan()["applicable"])
        leaf.write_bytes(b"conflict")
        self.assertFalse(self.plan()["applicable"])
        self.assertEqual(leaf.read_bytes(), b"conflict")
        leaf.write_bytes(original)
        self.assertTrue(self.plan()["applicable"])

    def test_install_failure_cleans_only_created_bundle(self):
        self.remove_source()
        plan = self.plan()
        with patch.object(staging, "stage_sibling", side_effect=OSError("injected staging failure")):
            with self.assertRaises(OSError):
                self.apply(plan)
        self.assertFalse(spec_root().exists())
        self.assertFalse(self.targets.target_db.exists())
        self.assertTrue(self.control.is_file())

    def test_uncertain_control_failure_preserves_bundles(self):
        self.remove_source()
        plan = self.plan()
        original = verification.validate_database

        def fail_installed(path, **kwargs):
            if path == self.targets.target_db:
                return {"valid": False, "reason": "injected installed validation failure"}
            return original(path, **kwargs)

        with patch.object(verification, "validate_database", side_effect=fail_installed):
            with self.assertRaises(KaizenDenied) as denied:
                self.apply(plan)
        self.assertEqual(denied.exception.code, rescue.TERMINAL_CODE)
        self.assertTrue(spec_root().exists())
        self.assertTrue(any("design_specs" in path for path in denied.exception.fields["preserved"]))
        self.assertEqual(denied.exception.fields["deleted"], [])

    def test_source_change_during_install_is_refused_and_cleaned(self):
        self.remove_source()
        plan = self.plan()
        source = self.backup / "design_specs" / self.binding["sha256"] / "CORE.md"
        source.write_bytes(b"changed after planning")
        with self.assertRaises(KaizenDenied):
            with spec_bundles.installed_spec_bundles(plan["specifications"], self.targets):
                self.fail("corrupt source cannot install")
        self.assertFalse(spec_root().exists())

    def test_backup_copy_failure_removes_only_new_output(self):
        destination = self.backup.parent / "copy-failure"
        destination.mkdir()
        sentinel = destination / "keep.txt"
        sentinel.write_bytes(b"retained")
        original = Path.open

        def fail_copy(path, mode="r", *args, **kwargs):
            if "x" in mode and path.name == "CORE.md":
                raise OSError("injected backup copy failure")
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail_copy):
            with self.assertRaises(OSError):
                spec_backup.snapshot_spec_bundles(self.control, destination)
        self.assertFalse((destination / "design_specs").exists())
        self.assertEqual(sentinel.read_bytes(), b"retained")

    def test_verified_control_rollback_cleans_created_bundles(self):
        self.remove_source()
        plan = self.plan()
        original = verification.validate_database

        def fail_installed(path, **kwargs):
            if path == self.targets.target_db:
                return {"valid": False, "reason": "injected installed validation failure"}
            return original(path, **kwargs)

        failure = KaizenDenied("DENIED_RESTORE_VALIDATION_FAILED", {"rolled_back": True}, exit_code=2)
        with patch.object(verification, "validate_database", side_effect=fail_installed), \
                patch.object(apply, "_roll_back", return_value=failure):
            with self.assertRaises(KaizenDenied) as denied:
                self.apply(plan)
        self.assertIs(denied.exception, failure)
        self.assertFalse(spec_root().exists())


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.database_lifecycle.backup_snapshot',
        'kaizen_components.database_lifecycle.spec_backup',
    ],
    "effect": "database",
}
