"""Portable revision provenance and recovery of the separate integrity manifest."""
import json
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, item_integrity, published_import, publication_engine
from kaizen_components.doctrine.application_selection import published_document
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.integrity_manifest import load_manifest, manifest_path
from kaizen_components.doctrine.integrity_manifest import item_entry, render_manifest
from kaizen_components.doctrine.document_operations import render_document_marker
from kaizen_components.doctrine.exact_packets import packet_fields, render_packet
from kaizen_components.doctrine.portable_discovery import discover_sources
from kaizen_components.doctrine.published_generation import read_generation
from tests.records.test_publication_engine import PublicationEngineChecks
from tests.test_portable_metadata import metadata


class ManifestPublicationChecks(PublicationEngineChecks):
    def test_import_distinguishes_an_existing_revision_without_approving_it(self):
        prepared = self.prepare().documents[0]
        assert prepared.raw is not None
        (self.root / prepared.path).write_bytes(prepared.raw)
        (self.root / manifest_path(self.config)).write_bytes(render_manifest({"widget_guidance": prepared.integrity}))
        with patch.object(published_import, "write_tx", self.fixture.write), self.assertRaises(KaizenDenied) as denied:
            published_import.import_published_sources(request_id="known", noun="rules", **self.options)
        self.assertEqual(denied.exception.fields["collision_kind"], "same_revision")
        self.assertIsNone(self.fixture.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?",
                                             (self.item["entity_id"],)).fetchone()[0])

    def test_independent_identity_collision_is_not_merged(self):
        self.apply()
        body = "Independent conflicting source."
        fields = packet_fields(entity_id=self.item["entity_id"], kind="rule", body=body, term="",
            metadata=self.item["metadata"], predecessor=None,
            placement=self.item["placement"] | {"document_id": "independent"})
        raw = render_document_marker(metadata(document_id="independent")) + render_packet("rule", fields, body)
        (self.root / "docs/items.md").write_bytes(raw)
        (self.root / manifest_path(self.config)).write_bytes(render_manifest({"independent": {
            self.item["entity_id"]: item_entry(fields)}}))
        before = self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0]
        with patch.object(published_import, "write_tx", self.fixture.write), self.assertRaises(KaizenDenied) as denied:
            published_import.import_published_sources(request_id="collision", noun="rules", **self.options)
        self.assertEqual(denied.exception.fields["collision_kind"], "unresolved_entity_identity")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], before)
        self.assertEqual((self.root / "docs/items.md").read_bytes(), raw)

    def test_manifest_is_required_and_tampering_is_reported_without_repair(self):
        self.apply()
        path = self.root / manifest_path(self.config)
        original = path.read_bytes()
        path.unlink()
        with self.assertRaises(KaizenDenied):
            discover_sources(self.root, self.config)
        path.write_bytes(original)
        envelope = json.loads(original)
        entry = next(iter(next(iter(envelope["documents"].values())).values()))
        entry["revision"] = "0" * 64
        changed = json.dumps(envelope).encode()
        path.write_bytes(changed)
        with self.assertRaises(KaizenDenied):
            discover_sources(self.root, self.config)
        result = item_integrity.check_items(root=self.root, namespace_id="fixture", kind="rule", config=self.config)
        self.assertEqual(result["integrity"], "failed")
        self.assertEqual(path.read_bytes(), changed)

    def test_interruption_before_manifest_promotion_restores_the_collection(self):
        self.interrupt(fail_at=2)
        self.assertTrue((self.root / "docs/items.md").exists())
        self.assertFalse((self.root / manifest_path(self.config)).exists())
        publication_engine.restore_publication("publish", **self.options)
        self.assertFalse((self.root / "docs/items.md").exists())
        self.assertFalse((self.root / manifest_path(self.config)).exists())
        self.assertIsNone(self.fixture.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?",
                                             (self.item["entity_id"],)).fetchone()[0])

    def test_fresh_import_retains_predecessor_and_reports_unknown_ancestry(self):
        self.apply()
        old = self.item
        revised = item_drafts.save_draft({"request_id": "revised", "entity_id": old["entity_id"],
            "expected_revision_id": old["id"], "body": "Revised exact prose.\r\n", "metadata": old["metadata"],
            "placement": old["placement"]}, kind="rule", namespace_id="fixture", audience="project")["revision"]
        member = {"entity_id": revised["entity_id"], "revision_id": revised["id"],
                  "revision_sha256": revised["revision_sha256"]}
        current = published_document(self.fixture, old["placement"]["document_id"])
        assert current is not None
        wrapper = {"operation": self.document["operation"] | {"members": [member]},
                   "expected_revision_id": current["id"], "expected_file_sha256": current["file_sha256"]}
        answer = self.authorize(items=[member], documents=[{"document_id": current["document_id"],
                                                           "operation_sha256": envelope_sha256(wrapper)}])
        self.values = {"items": [member], "documents": [wrapper], "expected_heads": {old["entity_id"]: old["id"]},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        self.apply("revised-publication")
        entry = load_manifest(self.root, self.config)[current["document_id"]][old["entity_id"]]
        self.assertEqual(entry["previous"], old["revision_sha256"])
        fresh = RecordsFixture(published_import)
        self.addCleanup(fresh.close)
        receipt = published_import.import_published_sources(request_id="fresh", noun="rules", **self.options)
        self.assertEqual(receipt["provenance"]["owner_review"], "unknown")
        restored = read_generation(fresh, namespace_id="fixture")["items"][old["entity_id"]]
        self.assertEqual(restored["id"], revised["id"])
        self.assertEqual(restored["body"].encode(), revised["body"].encode())
        self.assertEqual(restored["predecessor"]["revision_id"], old["id"])
        with patch.object(item_integrity, "read_retry", lambda operation: operation(fresh)):
            result = item_integrity.check_items(root=self.root, namespace_id="fixture", kind="rule", config=self.config)
        self.assertEqual(result["integrity"], "passed")
        self.assertIn(revised["id"], result["unknown_ancestry"])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(ManifestPublicationChecks(name) for name in ManifestPublicationChecks.__dict__
                              if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database", "subjects": [
    "kaizen_components.doctrine.integrity_manifest", "kaizen_components.doctrine.publication_manifest",
    "kaizen_components.doctrine.published_import"]}
