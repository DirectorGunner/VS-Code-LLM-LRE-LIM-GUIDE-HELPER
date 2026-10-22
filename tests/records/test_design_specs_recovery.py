"""Competing writers, commit uncertainty and interrupted specification installation."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from threading import Barrier
import unittest
from unittest.mock import patch

from design_spec_fixture import DesignSpecFixture
from kaizen_components.db_retry import with_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.design_specs import (
    assert_receipts_unreferenced, import_plan_spec, read_spec, recover_imports,
)
from kaizen_components.design_specs import storage
from kaizen_components.design_specs.journal import create_journal
from kaizen_components.design_specs.provenance import assemble, capture_sources
from kaizen_components.design_specs.validation import capture_manifest


class PrefixConnection:
    """Independent SQLite connection addressing only the fixture's test-prefixed tables."""
    def __init__(self, path, names, *, fail_commit=None):
        self.raw = sqlite3.connect(path, timeout=5)
        self.names = names
        self.fail_commit = fail_commit

    @property
    def in_transaction(self):
        return self.raw.in_transaction

    def execute(self, sql, params=()):
        if sql == "COMMIT" and self.fail_commit == "before":
            raise ValueError("injected commit failure")

        def translate(match):
            token = match[0]
            return "test_" + token if token in self.names and not token.startswith("test_") else token

        result = self.raw.execute(re.sub(r"--[^\n]*|'(?:''|[^'])*'|[A-Za-z_]\w*", translate, sql), params)
        if sql == "COMMIT" and self.fail_commit == "after":
            raise ValueError("uncertain committed result")
        return result

    def close(self):
        self.raw.close()


class SpecificationRecoveryChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = DesignSpecFixture(self)
        self.database = self.fixture.root / "test_concurrency.db"
        with closing(sqlite3.connect(self.database)) as connection:
            self.fixture.records.db.backup(connection)
        self.names = self.fixture.records.names

    def writer(self, *, barrier=None, fail_commit=None):
        count = 0

        def write(operation, *, failure_cleanup=None):
            nonlocal count
            count += 1
            failure = fail_commit if count == 2 else None
            result = with_retry(lambda: PrefixConnection(self.database, self.names, fail_commit=failure),
                                operation, failure_cleanup=failure_cleanup)
            if count == 1 and barrier is not None:
                barrier.wait(timeout=10)
            return result

        return write

    def test_competing_identical_imports_share_one_bundle_and_artifact(self):
        barrier = Barrier(2)

        def run():
            return import_plan_spec(str(self.fixture.path), self.fixture.bind, write_tx=self.writer(barrier=barrier))

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run), executor.submit(run)]
            results = [future.result(timeout=20) for future in futures]
        self.assertEqual(results[0], results[1])
        with closing(PrefixConnection(self.database, self.names)) as connection:
            self.assertTrue(read_spec(connection, results[0])["integrity_ok"])
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM operation_receipt WHERE state='completed'")
                             .fetchone()[0], 2)
        self.assertFalse((storage.spec_root() / ".imports").exists())

    def test_commit_failure_cleans_before_rollback_and_reconciles_receipt(self):
        with self.assertRaises(ValueError):
            import_plan_spec(str(self.fixture.path), self.fixture.bind,
                             write_tx=self.writer(fail_commit="before"))
        with closing(PrefixConnection(self.database, self.names)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT state FROM operation_receipt").fetchone()[0], "failed")
        self.assertFalse(any(storage.spec_root().iterdir()))

    def test_uncertain_success_preserves_committed_bundle(self):
        with self.assertRaises(ValueError):
            import_plan_spec(str(self.fixture.path), self.fixture.bind,
                             write_tx=self.writer(fail_commit="after"))
        with closing(PrefixConnection(self.database, self.names)) as connection:
            binding = connection.execute("SELECT design_spec_json FROM plans WHERE id=?",
                                         (self.fixture.plan["id"],)).fetchone()[0]
            self.assertTrue(read_spec(connection, binding)["integrity_ok"])
            self.assertEqual(connection.execute("SELECT state FROM operation_receipt").fetchone()[0], "completed")

    def test_failed_verification_after_promotion_removes_owned_target(self):
        original = storage.verify_files
        calls = 0

        def fail_promoted(root, expected):
            nonlocal calls
            calls += 1
            original(root, expected)
            if calls == 2:
                raise ValueError("injected promoted verification failure")

        with patch.object(storage, "verify_files", side_effect=fail_promoted):
            with self.assertRaises(ValueError):
                self.fixture.import_spec()
        self.assertFalse(any(storage.spec_root().iterdir()))

    def test_recovery_refuses_missing_ownership_proof(self):
        captured = capture_manifest(str(self.fixture.path))

        def prepare(conn, _attempt):
            _manifest, files, bundle_hash = assemble(captured, capture_sources(conn, captured))
            create_journal(conn, "lost-owner", bundle_hash, files)
            return files, bundle_hash

        files, bundle_hash = self.fixture.write(prepare)
        target, _created = storage.install("lost-owner", bundle_hash, files)
        (target / ".owner.json").unlink()
        with self.assertRaises(KaizenDenied):
            self.fixture.write(lambda conn, _attempt: recover_imports(conn))
        self.assertTrue(target.exists())
        with self.assertRaises(KaizenDenied):
            assert_receipts_unreferenced(self.fixture.records, ["lost-owner"])

    def test_terminal_ownership_receipt_is_protected(self):
        binding = json.loads(self.fixture.import_spec())
        marker = storage.managed_path(binding["sha256"]) / ".owner.json"
        request_id = json.loads(marker.read_text("utf-8"))["request_id"]
        with self.assertRaises(KaizenDenied):
            assert_receipts_unreferenced(self.fixture.records, [request_id])


if __name__ == "__main__":
    unittest.main()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.design_specs.storage",
        "kaizen_components.design_specs.journal"
    ],
    "effect": "database"
}
