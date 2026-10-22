"""Stable publication requests, recoverable progress and transaction rollback."""

import sqlite3
import unittest

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.publication_journal import begin_publication, advance_publication, publication


class PublicationJournalChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture()
        self.addCleanup(self.fixture.close)
        self.request = {"selected_revisions": [{"entity_id": "item", "revision_id": "revision", "sha256": "a" * 64}],
                        "authorization": {"plan_revision_id": "approved_plan", "question_id": "decision"},
                        "expected_heads": {"item": "published_revision"},
                        "outputs": [{"path": "docs/rules.md", "before_sha256": "b" * 64,
                                     "after_sha256": "c" * 64, "recovery_path": "db/rule_recovery/source"}]}

    def begin(self, request=None, namespace="project_a"):
        return self.fixture.write(lambda conn, attempt: begin_publication(
            conn, request_id="request", namespace_id=namespace,
            request=self.request if request is None else request, created_at="stamp"))

    def advance(self, current, state):
        return self.fixture.write(lambda conn, attempt: advance_publication(
            conn, request_id="request", expected_event_sha256=current["event_sha256"],
            state=state, details={"completed_files": []}, created_at="stamp"))

    def test_repeated_request_returns_same_operation_without_more_events(self):
        first = self.begin()
        self.assertEqual(self.begin(), first)
        reordered = dict(reversed(list(self.request.items())))
        self.assertEqual(self.begin(reordered), first)
        self.assertEqual(len(first["events"]), 1)

    def test_altered_selection_authorization_outputs_or_namespace_refuse(self):
        first = self.begin()
        for key in self.request:
            changed = self.request | {key: []}
            with self.subTest(key=key), self.assertRaises(KaizenDenied) as denied:
                self.begin(changed)
            self.assertEqual(denied.exception.code, "DENIED_RULE_PUBLICATION_REQUEST")
        with self.assertRaises(KaizenDenied):
            self.begin(namespace="other_project")
        self.assertEqual(publication(self.fixture, "request"), first)

    def test_recovery_chain_is_retrievable_and_stale_progress_refuses(self):
        first = self.begin()
        current = self.advance(first, "staged")
        with self.assertRaises(KaizenDenied):
            self.advance(first, "staged")
        for state in ("promoting", "recoverable", "promoting", "completed"):
            current = self.advance(current, state)
        self.assertEqual(publication(self.fixture, "request"), current)
        self.assertEqual([event["state"] for event in current["events"]],
                         ["prepared", "staged", "promoting", "recoverable", "promoting", "completed"])
        with self.assertRaises(KaizenDenied):
            self.advance(current, "aborted")

    def test_invalid_transition_and_direct_rewrite_refuse(self):
        current = self.begin()
        with self.assertRaises(KaizenDenied):
            self.advance(current, "completed")
        for table in ("doctrine_publication", "doctrine_publication_event"):
            with self.subTest(table=table), self.assertRaises(sqlite3.IntegrityError):
                self.fixture.execute(f"DELETE FROM {table}")

    def test_uncertain_transaction_rolls_back_without_partial_receipt(self):
        def operation(conn, attempt):
            begin_publication(conn, request_id="request", namespace_id="project_a",
                              request=self.request, created_at="stamp")
            raise RuntimeError("injected failure before commit")
        with self.assertRaises(RuntimeError):
            self.fixture.write(operation)
        self.assertIsNone(publication(self.fixture, "request"))
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_publication_event").fetchone()[0], 0)

    def test_journal_does_not_create_items_documents_or_approvals(self):
        self.begin()
        for table in ("doctrine_entity", "doctrine_document", "doctrine_revision", "plan_qa"):
            with self.subTest(table=table):
                self.assertEqual(self.fixture.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_corrupt_event_is_detected_without_disabling_history_protection(self):
        current = self.begin()
        self.fixture.execute("INSERT INTO doctrine_publication_event VALUES (?,?,?,?,?,?,?)",
                             ("request", 2, "staged", '{}', "f" * 64, current["event_sha256"], "stamp"))
        with self.assertRaises(KaizenDenied) as denied:
            publication(self.fixture, "request")
        self.assertEqual(denied.exception.code, "DENIED_RULE_PUBLICATION_INTEGRITY")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.publication_schema", "kaizen_components.doctrine.publication_journal"],
}
