"""Each publication boundary stages from the journal and converges after a fresh invocation."""

import sqlite3
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import publication_archive as archives, publication_engine as engine
from kaizen_components.doctrine.publication_journal import publication
from tests.records.test_publication_engine import PublicationEngineChecks


class PublicationRecoveryChecks(PublicationEngineChecks):
    def restart(self, case):
        path = case.root / "fixture_restart.sqlite"
        persisted = sqlite3.connect(path)
        case.fixture.db.backup(persisted)
        persisted.close()
        case.fixture.db.close()
        case.fixture.db = sqlite3.connect(path)
        case.addCleanup(case.fixture.db.close)

    def test_each_promotion_boundary_resumes_exactly_once(self):
        # Every subcase gets its own records and files, including output attributes.
        for fail_at in range(1, 5):
            case = PublicationEngineChecks()
            case.setUp()
            try:
                case.interrupt(fail_at)
                request = publication(case.fixture, "publish")
                self.assertEqual(request["state"], "recoverable")
                self.assertIsNone(case.fixture.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?",
                                                      (case.item["entity_id"],)).fetchone()[0])
                self.restart(case)
                self.assertEqual(case.apply()["state"], "completed")
                self.assertEqual(case.apply()["state"], "completed")
                self.assertEqual(case.fixture.execute("SELECT count(*) FROM doctrine_document_revision").fetchone()[0], 1)
                archives.verify_outputs(case.root, publication(case.fixture, "publish")["request"]["outputs"])
                self.assertFalse((case.root / archives.operation_directory("publish")).exists())
            finally:
                case.doCleanups()

    def test_staging_flush_interruption_and_partial_file_restage_from_journal_on_retry(self):
        with patch.object(archives.os, "fsync", side_effect=OSError("injected flush interruption")), self.assertRaises(OSError):
            self.apply()
        self.assertEqual(publication(self.fixture, "publish")["state"], "recoverable")
        directory = self.root / archives.operation_directory("publish")
        first = publication(self.fixture, "publish")["request"]["outputs"][0]["path"]
        retained = list(directory.rglob("*.interrupted-*"))
        self.assertEqual([path.read_bytes() for path in retained], [self.recorded("publish", first, "content")])
        (directory / "staging/0.bin.pending").write_bytes(b"Partial write left by a stopped process")
        self.assertEqual(self.apply()["state"], "completed")
        self.assertEqual((self.root / first).read_bytes(), self.recorded("publish", first, "content"))
        self.assertFalse(directory.exists())

    def test_failure_before_staged_event_is_replayable(self):
        actual = engine._advance
        def fail(conn, record, state, **details):
            if state == "staged":
                raise OSError("injected event write failure")
            return actual(conn, record, state, **details)
        with patch.object(engine, "_advance", side_effect=fail), self.assertRaises(OSError):
            self.apply()
        self.assertEqual(publication(self.fixture, "publish")["state"], "prepared")
        self.assertFalse((self.root / "docs/items.md").exists())
        self.assertEqual(self.apply()["state"], "completed")

    def test_uncertain_completed_database_commit_reopens_without_duplicate_effects(self):
        def uncertain(action):
            result = self.fixture.write(action)
            if isinstance(result, dict) and result.get("state") == "completed":
                raise OSError("injected response loss after commit")
            return result
        with patch.object(engine, "write_tx", side_effect=uncertain), self.assertRaises(OSError):
            self.apply()
        self.assertEqual(publication(self.fixture, "publish")["state"], "completed")
        self.restart(self)
        self.assertEqual(self.apply()["state"], "completed")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_document_revision").fetchone()[0], 1)

    def test_cleanup_failure_after_files_does_not_claim_completed_heads(self):
        with patch.object(engine, "cleanup_staging", side_effect=OSError("injected cleanup failure")), self.assertRaises(OSError):
            self.apply()
        self.assertEqual(publication(self.fixture, "publish")["state"], "recoverable")
        self.assertIsNone(self.fixture.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?",
                                                      (self.item["entity_id"],)).fetchone()[0])
        self.assertTrue((self.root / archives.operation_directory("publish")).exists())
        self.assertEqual(self.apply()["state"], "completed")
        self.assertFalse((self.root / archives.operation_directory("publish")).exists())

    def test_owner_change_between_stage_and_promotion_is_not_overwritten(self):
        engine.prepare_publication(self.values, request_id="publish", noun="rules", **self.options)
        engine.stage_publication("publish", **self.options)
        source = self.root / "docs/items.md"
        source.write_bytes(b"Owner changed source after staging")
        with self.assertRaises(KaizenDenied):
            engine.promote_publication("publish", **self.options)
        with self.assertRaises(KaizenDenied):
            engine.restore_publication("publish", **self.options)
        self.assertEqual(source.read_bytes(), b"Owner changed source after staging")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(PublicationRecoveryChecks(name) for name in PublicationRecoveryChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.publication_engine", "kaizen_components.doctrine.publication_archive"]}
