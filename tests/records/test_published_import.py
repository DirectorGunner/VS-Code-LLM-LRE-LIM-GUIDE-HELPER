"""Fresh installations retain exact source identities and disclose unavailable ancestry."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, item_integrity, published_import
from kaizen_components.doctrine.item_store import read_revision
from kaizen_components.doctrine.published_generation import read_generation
from kaizen_components.doctrine.portable_discovery import discover_sources
from tests.records.test_publication_engine import PublicationEngineChecks


class PublishedImportChecks(PublicationEngineChecks):
    def fresh(self):
        fixture = RecordsFixture(published_import)
        self.addCleanup(fixture.close)
        return fixture

    def import_sources(self, request="first-install"):
        return published_import.import_published_sources(request_id=request, noun="rules", **self.options)

    def test_fresh_import_preserves_source_bytes_identity_and_truthful_provenance(self):
        self.apply()
        before = (self.root / "docs/items.md").read_bytes()
        fixture = self.fresh()
        result = self.import_sources()
        record = read_revision(fixture, self.item["id"])
        self.assertEqual(record["body"], self.item["body"])
        self.assertEqual(result["provenance"], {"kind": "published_source_import", "owner_review": "unknown"})
        self.assertEqual(record["import_origin"]["ancestry"], "source_root")
        self.assertEqual((self.root / "docs/items.md").read_bytes(), before)
        self.assertEqual(read_generation(fixture, namespace_id="fixture")["items"][self.item["entity_id"]]["id"], self.item["id"])
        self.assertEqual(self.import_sources()["request_sha256"], result["request_sha256"])
        self.assertEqual(fixture.execute("SELECT count(*) FROM doctrine_publication").fetchone()[0], 1)

    def test_imported_predecessor_is_unknown_without_inventing_a_local_revision(self):
        self.apply()
        changed = item_drafts.save_draft({"request_id": "edit-before-distribution", "entity_id": self.item["entity_id"],
            "expected_revision_id": self.item["id"], "body": "Revised **exact** body.\r\n", "metadata": self.item["metadata"],
            "placement": self.item["placement"]}, kind="rule", namespace_id="fixture", audience="project")["revision"]
        choice = {"entity_id": changed["entity_id"], "revision_id": changed["id"], "revision_sha256": changed["revision_sha256"]}
        answer = self.authorize(items=[choice], documents=[])
        self.values = {"items": [choice], "documents": [], "expected_heads": {changed["entity_id"]: self.item["id"]},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        self.apply("edited-publication")
        fixture = self.fresh()
        self.import_sources()
        imported = read_revision(fixture, changed["id"])
        self.assertEqual(imported["predecessor"], changed["predecessor"])
        self.assertEqual(imported["import_origin"]["ancestry"], "unknown")
        self.assertIsNone(fixture.execute("SELECT id FROM doctrine_revision WHERE id=?", (self.item["id"],)).fetchone())
        with patch.object(item_integrity, "read_retry", lambda operation: operation(fixture)):
            self.assertEqual(item_integrity.check_items(root=self.root, namespace_id="fixture", kind="rule")["integrity"], "passed")
        with patch.object(item_drafts, "write_tx", fixture.write):
            newer = item_drafts.save_draft({"request_id": "local-edit", "entity_id": changed["entity_id"],
                "expected_revision_id": changed["id"], "body": "Next local revision", "metadata": changed["metadata"],
                "placement": changed["placement"]}, kind="rule", namespace_id="fixture", audience="project")["revision"]
        self.assertEqual(newer["previous_revision_id"], changed["id"])

    def test_corrupt_source_refuses_without_rows_or_file_changes(self):
        self.apply()
        source = self.root / "docs/items.md"
        changed = source.read_bytes().replace(self.item["body"].encode(), b"Corrupted source body")
        source.write_bytes(changed)
        fixture = self.fresh()
        with self.assertRaises(KaizenDenied):
            self.import_sources()
        self.assertEqual(fixture.execute("SELECT count(*) FROM doctrine_entity").fetchone()[0], 0)
        self.assertEqual(source.read_bytes(), changed)

    def test_existing_namespace_requires_original_request_or_individual_drafts(self):
        self.apply()
        fixture = self.fresh()
        self.import_sources()
        before = list(fixture.db.iterdump())
        with self.assertRaises(KaizenDenied):
            self.import_sources("different-request")
        self.assertEqual(list(fixture.db.iterdump()), before)

    def test_copied_machine_source_reports_identity_mismatch_without_importing(self):
        self.apply()
        document = discover_sources(self.root, self.config)[0]
        machine = replace(document, metadata=document.metadata | {"scope": "machine", "machine_id": "a" * 64})
        fixture = self.fresh()
        config = replace(self.config, scope="machine")
        with patch.object(published_import, "discover_sources", return_value=(machine,)), \
                patch("kaizen_components.doctrine.machine_identity.machine_id_hash", return_value="b" * 64), \
                self.assertRaises(KaizenDenied) as caught:
            published_import.import_published_sources(request_id="copied-machine", root=self.root, config=config, noun="rules")
        self.assertEqual(caught.exception.fields["machine_rules"], "mismatch")
        self.assertEqual(fixture.execute("SELECT count(*) FROM doctrine_entity").fetchone()[0], 0)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(PublishedImportChecks(name) for name in PublishedImportChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.published_import", "kaizen_components.doctrine.import_origin",
                 "kaizen_components.doctrine.import_schema", "kaizen_components.doctrine.item_store"],
}
