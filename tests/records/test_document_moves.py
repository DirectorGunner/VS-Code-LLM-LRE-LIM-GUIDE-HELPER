"""Approved file renames and complete cross-document moves retain original bytes and identities."""

from copy import deepcopy

from kaizen_components.doctrine import item_drafts
from kaizen_components.doctrine.application_selection import published_document
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.publication_archive import operation_directory
from kaizen_components.denials import KaizenDenied
from tests.records.test_publication_engine import PublicationEngineChecks
from tests.test_portable_metadata import metadata


class DocumentMoveChecks(PublicationEngineChecks):
    def rename_payload(self):
        current = published_document(self.fixture, "widget_guidance")
        changed = deepcopy(self.document)
        changed["operation"]["path"] = "docs/renamed.md"
        changed["expected_revision_id"] = current["id"]
        changed["expected_file_sha256"] = None
        self.approved_documents = [{"document_id": "widget_guidance", "operation_sha256": envelope_sha256(changed)}]
        answer = self.authorize(items=[])
        self.values = {"items": [], "documents": [changed], "expected_heads": {},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}

    def test_document_rename_retains_identity_and_archives_exact_source(self):
        self.apply()
        original = (self.root / "docs/items.md").read_bytes()
        self.rename_payload()
        self.assertEqual(self.apply("rename")["state"], "completed")
        self.assertFalse((self.root / "docs/items.md").exists())
        self.assertEqual((self.root / "docs/renamed.md").read_bytes(), original)
        current = published_document(self.fixture, "widget_guidance")
        self.assertEqual(current["path"], "docs/renamed.md")
        self.assertEqual(current["revision_number"], 2)
        self.assertEqual(self.recorded("rename", "docs/items.md"), original)
        self.assertFalse((self.root / operation_directory("rename")).exists())
        self.assertNotIn(b"docs/items.md", (self.root / "AGENTS.md").read_bytes())
        self.assertIn(b"docs/renamed.md", (self.root / "CLAUDE.md").read_bytes())

    def test_source_change_after_rename_planning_is_preserved(self):
        self.apply()
        self.rename_payload()
        (self.root / "docs/items.md").write_bytes(b"New owner text\n")
        with self.assertRaises(KaizenDenied):
            self.apply("rename")
        self.assertEqual((self.root / "docs/items.md").read_bytes(), b"New owner text\n")
        self.assertFalse((self.root / "docs/renamed.md").exists())

    def test_cross_document_move_can_retire_empty_source_without_losing_history(self):
        self.apply()
        original = (self.root / "docs/items.md").read_bytes()
        source = published_document(self.fixture, "widget_guidance")
        record = item_drafts.save_draft({"request_id": "move_draft", "entity_id": self.item["entity_id"],
            "expected_revision_id": self.item["id"], "body": self.item["body"], "term": "", "metadata": self.item["metadata"],
            "placement": {"document_id": "other", "display_id": "Q-1", "order": 1}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        self.selection = {"entity_id": record["entity_id"], "revision_id": record["id"], "revision_sha256": record["revision_sha256"]}
        destination = {"operation": {"path": "docs/other.md", "metadata": metadata(document_id="other"),
            "framing": [{"document_metadata": True}, {"text": "\n# Other\n\n"}, {"entity_id": record["entity_id"]}],
            "members": [self.selection]}, "expected_revision_id": None, "expected_file_sha256": None}
        removal = {"operation": {"path": "docs/items.md", "metadata": source["metadata"], "remove": True},
                   "expected_revision_id": source["id"], "expected_file_sha256": source["file_sha256"]}
        documents = [destination, removal]
        self.approved_documents = [{"document_id": wrapper["operation"]["metadata"]["document_id"],
                                    "operation_sha256": envelope_sha256(wrapper)} for wrapper in documents]
        answer = self.authorize()
        self.values = {"items": [self.selection], "documents": documents,
                       "expected_heads": {record["entity_id"]: self.item["id"]},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        self.assertEqual(self.apply("move")["state"], "completed")
        self.assertFalse((self.root / "docs/items.md").exists())
        self.assertIsNone(published_document(self.fixture, "widget_guidance"))
        self.assertEqual(published_document(self.fixture, "other")["members"][0]["entity_id"], self.item["entity_id"])
        self.assertEqual(self.recorded("move", "docs/items.md"), original)
        self.assertFalse((self.root / operation_directory("move")).exists())
        rows = self.fixture.execute("SELECT entity_id, revision_number, json_extract(placement_json, '$.document_id') "
                                    "FROM doctrine_revision WHERE entity_id=? ORDER BY rowid",
                                    (self.item["entity_id"],)).fetchall()
        self.assertEqual([tuple(row) for row in rows], [(self.item["entity_id"], 1, "widget_guidance"),
                                                        (self.item["entity_id"], 2, "other")])


def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(DocumentMoveChecks(name) for name in DocumentMoveChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.application_selection", "kaizen_components.doctrine.publication_engine",
                 "kaizen_components.doctrine.publication_commit"],
}
