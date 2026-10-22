"""Existing Scope answers authorize only the exact authored item and document inputs."""

from copy import deepcopy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import plan_qa_records as qa
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts
from kaizen_components.doctrine.application_authorization import consume_authorization, selection_block
from kaizen_components.doctrine.application_selection import prepare_application
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.exact_packets import read_exact_packets
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from tests.records.test_item_drafts import payload
from tests.test_portable_metadata import metadata


class ApplicationSelectionChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           qa,
                           item_drafts,
                       )
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(prefix="application-selection-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.config = SourceConfiguration("fixture", ("docs",))
        self.plan = scope_plan_authoring.create_plan(plan_payload())
        self.item = item_drafts.save_draft(payload() | {"placement": {
            "document_id": "widget_guidance", "display_id": "R-001", "order": 1}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        self.selection = {"entity_id": self.item["entity_id"], "revision_id": self.item["id"],
                          "revision_sha256": self.item["revision_sha256"]}
        self.document = {"operation": {"path": "docs/items.md", "metadata": metadata(),
            "framing": [{"document_metadata": True}, {"text": "\n# Items\n\n"}, {"entity_id": self.item["entity_id"]}],
            "members": [self.selection]}, "expected_revision_id": None, "expected_file_sha256": None}
        self.approved_documents = [{"document_id": "widget_guidance", "operation_sha256": envelope_sha256(self.document)}]
        self.answer = self.authorize()
        self.values = {"items": [self.selection], "documents": [self.document],
                       "expected_heads": {self.item["entity_id"]: None},
                       "authorization": [{"qa_id": self.answer["id"], "content_hash": self.answer["content_hash"]}]}

    def authorize(self, decision="approved", answered_by="owner", items=None, documents=None):
        block = selection_block(namespace_id=self.config.namespace_id, items=[self.selection] if items is None else items,
                                 documents=self.approved_documents if documents is None else documents)
        question = qa.add_question(SimpleNamespace(id=self.plan["id"], body="Apply these exact selections?\n\n" + block,
                                   body_file=None, expected_record_revision_id=self.plan["revision_id"]))
        return qa.answer_question(SimpleNamespace(id=question["id"], body="Approved as specified.", body_file=None,
            expected_content_hash=question["content_hash"], expected_record_revision_id=self.plan["revision_id"],
            answered_by=answered_by, decision=decision))

    def prepare(self, values=None):
        return prepare_application(self.fixture, self.values if values is None else values,
                                   root=self.root, config=self.config, noun="rules")

    def test_exact_scope_selection_prepares_without_records_or_files(self):
        before = list(self.fixture.db.iterdump())
        prepared = self.prepare()
        raw = prepared.files["docs/items.md"]
        assert raw is not None
        self.assertEqual(read_exact_packets(raw, "docs/items.md",
                                           manifest=prepared.documents[0].integrity)[0].body.encode(),
                         self.item["body"].encode())
        self.assertEqual(prepared.request["authorization"][0]["id"], self.answer["id"])
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertEqual(list((self.root / "docs").iterdir()), [])

    def test_changed_document_or_selected_metadata_needs_its_exact_authorization(self):
        changed = deepcopy(self.values)
        changed["documents"][0]["operation"]["metadata"]["title"] = "Other title"
        with self.assertRaises(KaizenDenied) as denied:
            self.prepare(changed)
        self.assertEqual(denied.exception.code, "DENIED_RULE_APPLICATION_AUTHORIZATION")
        changed = deepcopy(self.values)
        changed["items"][0]["revision_sha256"] = "a" * 64
        with self.assertRaises(KaizenDenied):
            self.prepare(changed)

    def test_rejected_or_unrelated_answer_cannot_authorize(self):
        for answer in (self.authorize(decision="rejected"), self.authorize(items=[], documents=[])):
            values = self.values | {"authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
            with self.subTest(answer=answer["id"]), self.assertRaises(KaizenDenied):
                self.prepare(values)

    def test_superseded_answer_or_changed_question_hash_refuses(self):
        qa.supersede_question(SimpleNamespace(id=self.answer["id"], summary="Owner superseded this selection.", body_file=None,
            expected_content_hash=self.answer["content_hash"], expected_record_revision_id=self.plan["revision_id"]))
        with self.assertRaises(KaizenDenied):
            self.prepare()

    def test_changed_file_or_published_head_rejects_before_preparation(self):
        (self.root / "docs/items.md").write_bytes(b"Uncaptured owner edit\r\n")
        with self.assertRaises(KaizenDenied):
            self.prepare()
        self.assertEqual((self.root / "docs/items.md").read_bytes(), b"Uncaptured owner edit\r\n")

    def test_an_unselected_newer_draft_does_not_substitute_its_text(self):
        item_drafts.save_draft(payload("newer", "New unapproved text") | {
            "entity_id": self.item["entity_id"], "expected_revision_id": self.item["id"],
            "placement": self.item["placement"]}, kind="rule", namespace_id="fixture", audience="project")
        prepared = self.prepare()
        raw = prepared.files["docs/items.md"]
        assert raw is not None
        self.assertEqual(read_exact_packets(raw, "docs/items.md",
                                           manifest=prepared.documents[0].integrity)[0].body, self.item["body"])

    def test_missing_selection_does_not_implicitly_approve_any_revision(self):
        with self.assertRaises(KaizenDenied):
            consume_authorization(self.fixture, [], namespace_id="fixture", items=[self.selection], documents=[])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.application_selection", "kaizen_components.doctrine.application_authorization"],
}
