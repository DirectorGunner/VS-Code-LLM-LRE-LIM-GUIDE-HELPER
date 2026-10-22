"""A rules application deletes a published rule: the document is published without it, every row of the entity
leaves the database in the publication's transaction with the delete guards recreated, the generation snapshot
names it nowhere and its display id is free; the selection refuses a deletion that is malformed, unpublished, still
listed, outside the rewritten documents or referenced by another published item. The fixture prefixes every table
and trigger with test_, so the deletion tables are patched to those names."""

import hashlib
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, publication_commit, publication_engine
from kaizen_components.doctrine.application_selection import prepare_application, published_document
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from tests.doctrine_manifest_fixture import read_published
from kaizen_components.doctrine.published_generation import read_generation
from tests.records.test_item_drafts import payload
from tests.records.test_publication_engine import PublicationEngineChecks
from tests.test_portable_metadata import metadata

UNPUBLISHED = "a deleted entity must be published at its expected revision in this namespace and scope"


def selection(revision):
    return {"entity_id": revision["entity_id"], "revision_id": revision["id"], "revision_sha256": revision["revision_sha256"]}


class RuleDeletionChecks(PublicationEngineChecks):
    def setUp(self):
        super().setUp()
        self.tables = tuple(("test_" + table, column, "test_" + guard)
                            for table, column, guard in publication_commit.DELETION_TABLES)
        self.enterContext(patch.object(publication_commit, "DELETION_TABLES", self.tables))

    def second_rule(self):
        """Publish the fixture rule, then a second rule R-002 beside it: the deletion target."""
        self.apply()
        self.second = item_drafts.save_draft(payload("second", "The second rule.\r\n") | {"placement": {
            "document_id": "widget_guidance", "display_id": "R-002", "order": 2}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        self.publish("second", [selection(self.second)], [selection(self.item), selection(self.second)],
                     {self.second["entity_id"]: None})

    def operation(self, members):
        current = published_document(self.fixture, "widget_guidance")
        assert current is not None
        return {"operation": {"path": "docs/items.md", "metadata": metadata(),
                              "framing": [{"document_metadata": True}, {"text": "\n# Items\n\n"},
                                          *({"entity_id": member["entity_id"]} for member in members)],
                              "members": members},
                "expected_revision_id": current["id"], "expected_file_sha256": current["file_sha256"]}

    def application(self, items, members, expected_heads, deletions=None):
        document = self.operation(members)
        approved = [{"document_id": "widget_guidance", "operation_sha256": envelope_sha256(document)}]
        answer = self.authorize(items=items, documents=approved)
        values = {"items": items, "documents": [document], "expected_heads": expected_heads,
                  "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        if deletions is not None:
            values["deletions"] = deletions
        return values

    def publish(self, request, items, members, expected_heads, deletions=None):
        values = self.application(items, members, expected_heads, deletions)
        return publication_engine.apply_publication(values, request_id=request, noun="rules", **self.options)

    def deletion(self):
        return {"entity_id": self.second["entity_id"], "expected_revision_id": self.second["id"]}

    def rows_naming(self, entity_id):
        counts = {table: self.fixture.execute(f'SELECT count(*) FROM "{table}" WHERE "{column}"=?', (entity_id,)).fetchone()[0]
                  for table, column, _guard in self.tables}
        counts["owned references"] = self.fixture.execute(
            "SELECT count(*) FROM doctrine_reference WHERE owner_revision_id IN (SELECT id FROM doctrine_revision WHERE entity_id=?)",
            (entity_id,)).fetchone()[0]
        return counts

    def guards(self):
        names = tuple(guard for _table, _column, guard in self.tables)
        placeholders = ",".join("?" * len(names))
        return sorted(row[0] for row in self.fixture.execute(
            f"SELECT name FROM sqlite_master WHERE type='trigger' AND name IN ({placeholders})", names))

    def refusal(self, values):
        with self.assertRaises(KaizenDenied) as denied:
            prepare_application(self.fixture, values, root=self.root, config=self.config, noun="rules")
        self.assertEqual(denied.exception.code, "DENIED_RULE_APPLICATION_SELECTION")
        return denied.exception.fields["reason"]

    def test_deletion_publishes_without_the_rule_and_leaves_no_row(self):
        self.second_rule()
        entity = self.second["entity_id"]
        guards_before = self.guards()
        self.assertEqual(len(guards_before), len(self.tables))
        before = self.rows_naming(entity)
        self.assertEqual((before["test_doctrine_entity"], before["test_doctrine_revision"], before["test_doctrine_membership"]),
                         (1, 1, 1))
        result = self.publish("delete", [], [selection(self.item)], {}, [self.deletion()])
        self.assertEqual(result["state"], "completed")
        packets = read_published(self.root, self.config, (self.root / "docs/items.md").read_bytes(), "docs/items.md")
        self.assertEqual([packet.body.encode() for packet in packets], [self.item["body"].encode()])
        self.assertEqual(self.rows_naming(entity), {key: 0 for key in before})
        self.assertEqual(self.guards(), guards_before)
        with self.assertRaises(Exception):
            self.fixture.execute("DELETE FROM doctrine_revision WHERE id=?", (self.item["id"],))
        self.fixture.db.rollback()
        generation = read_generation(self.fixture, namespace_id="fixture")
        self.assertEqual(list(generation["items"]), [self.item["entity_id"]])
        document = published_document(self.fixture, "widget_guidance")
        assert document is not None
        self.assertEqual(hashlib.sha256((self.root / "docs/items.md").read_bytes()).hexdigest(),
                         document["file_sha256"])
        fresh = item_drafts.save_draft(payload("fresh", "A fresh rule.\r\n") | {"placement": {
            "document_id": "widget_guidance", "display_id": "R-002", "order": 2}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        self.assertEqual(fresh["placement"]["display_id"], "R-002")
        self.assertNotEqual(fresh["entity_id"], entity)

    def test_a_listed_malformed_or_unpublished_deletion_is_refused_before_any_change(self):
        self.second_rule()
        listed = self.application([], [selection(self.item), selection(self.second)], {}, [self.deletion()])
        malformed = [self.application([], [selection(self.item)], {}, entry if isinstance(entry, list) else [entry])
                     for entry in ({"entity_id": self.second["entity_id"]},
                                   {"entity_id": 7, "expected_revision_id": self.second["id"]},
                                   [self.deletion(), self.deletion()])]
        stale = self.application([], [selection(self.item)], {}, [self.deletion() | {"expected_revision_id": self.item["id"]}])
        unknown = self.application([], [selection(self.item)], {}, [{"entity_id": "rule_missing", "expected_revision_id": "x"}])
        before = list(self.fixture.db.iterdump())
        self.assertEqual(self.refusal(listed), "a document operation still lists a deleted entity")
        for values in malformed:
            self.assertTrue(self.refusal(values).startswith("invalid deletion"), values["deletions"])
        self.assertEqual(self.refusal(stale), UNPUBLISHED)
        self.assertEqual(self.refusal(unknown), UNPUBLISHED)
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertEqual(len(read_published(self.root, self.config, (self.root / "docs/items.md").read_bytes(), "docs/items.md")), 2)

    def test_a_deletion_outside_the_rewritten_documents_or_referenced_by_a_published_item_is_refused(self):
        self.second_rule()
        third = item_drafts.save_draft(payload("third", "The other document's rule.\r\n") | {"placement": {
            "document_id": "other_guidance", "display_id": "R-010", "order": 1}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        other = {"operation": {"path": "docs/other.md", "metadata": metadata(document_id="other_guidance", title="Other"),
                               "framing": [{"document_metadata": True}, {"entity_id": third["entity_id"]}],
                               "members": [selection(third)]},
                 "expected_revision_id": None, "expected_file_sha256": None}
        answer = self.authorize(items=[selection(third)], documents=[
            {"document_id": "other_guidance", "operation_sha256": envelope_sha256(other)}])
        elsewhere = {"items": [selection(third)], "documents": [other], "expected_heads": {third["entity_id"]: None},
                     "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}],
                     "deletions": [self.deletion()]}
        self.assertEqual(self.refusal(elsewhere),
                         "a deletion requires the complete operation of the document the entity is published in")
        referencing = item_drafts.save_draft({"request_id": "referencing", "entity_id": self.item["entity_id"],
            "expected_revision_id": self.item["id"], "body": self.item["body"], "placement": self.item["placement"],
            "metadata": self.item["metadata"] | {"references": [{"entity_id": self.second["entity_id"]}]}},
            kind="rule", namespace_id="fixture", audience="project")["revision"]
        self.publish("reference", [selection(referencing)], [selection(referencing), selection(self.second)],
                     {self.item["entity_id"]: self.item["id"]})
        referenced = self.application([], [selection(referencing)], {}, [self.deletion()])
        self.assertEqual(self.refusal(referenced), "another published item references a deleted entity")
        self.assertEqual(self.rows_naming(self.second["entity_id"])["test_doctrine_entity"], 1)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(RuleDeletionChecks(name) for name in RuleDeletionChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.application_selection", "kaizen_components.doctrine.publication_commit"],
}


if __name__ == "__main__":
    unittest.main()
