"""An unrelated project publishes and imports while staging stays beneath the data root's runtime folder, never in the project."""

from dataclasses import replace
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.doctrine import item_drafts, item_integrity, publication_archive, published_import
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.document_operations import render_document_marker
from tests.doctrine_manifest_fixture import read_published
from kaizen_components.doctrine.portable_discovery import discover_sources
from kaizen_components.doctrine.published_generation import read_generation
from tests.records.test_publication_engine import AGENTS_TAIL, CLAUDE_TAIL, PublicationEngineChecks
from tests.test_portable_metadata import metadata


class PortablePublicationChecks(PublicationEngineChecks):
    def setUp(self):
        super().setUp()
        storage = tempfile.TemporaryDirectory(prefix="portable-harness-")
        self.addCleanup(storage.cleanup)
        self.storage = Path(storage.name)
        self.enterContext(patch.object(publication_archive, "DATA_ROOT", self.storage))
        self.enterContext(patch.object(publication_archive, "DB_PATH", self.storage / "db/kaizen.db"))
        self.enterContext(patch.object(publication_archive, "PROJECT_RUNTIME_ROOT", self.storage / "runtime"))
        (self.root / "handbook/nested").mkdir(parents=True)
        self.config = replace(self.config, namespace_id="orchard", source_roots=("handbook",), display_id_pattern=r"ORCH_[0-9]+")
        self.options = {"root": self.root, "config": self.config}
        self.sync_template("orchard")
        self.declared = metadata(document_id="orchard_practices", title="Orchard practices", coverage="Orchard operations", load_when="working on orchards")
        records = []
        for number in (1, 2):
            fields: dict[str, object] = {"categories": ["orchard"]}
            if records:
                fields["references"] = [{"entity_id": records[0]["entity_id"]}]
            records.append(item_drafts.save_draft({"request_id": "orchard/" + str(number),
                "body": f"  Orchard **rule {number}**.\r\n[guide](https://example.invalid/fruit)  ", "metadata": fields,
                "placement": {"document_id": "orchard_practices", "display_id": f"ORCH_{number}", "order": number}},
                kind="rule", namespace_id="orchard", audience="project")["revision"])
        self.items = records
        self.selection = [{"entity_id": item["entity_id"], "revision_id": item["id"], "revision_sha256": item["revision_sha256"]}
                          for item in records]
        self.document = {"operation": {"path": "handbook/nested/practices.md", "metadata": self.declared,
            "framing": [{"document_metadata": True}, {"text": "\n# Orchard\n\n"},
                        *({"entity_id": item["entity_id"]} for item in records)], "members": self.selection},
            "expected_revision_id": None, "expected_file_sha256": None}
        answer = self.authorize(items=self.selection, documents=[{"document_id": "orchard_practices", "operation_sha256": envelope_sha256(self.document)}])
        self.values = {"items": self.selection, "documents": [self.document], "expected_heads": {item["entity_id"]: None for item in records},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}

    def test_unrelated_project_move_discovery_and_fresh_database(self):
        self.apply()
        source = self.root / "handbook/nested/practices.md"
        original = source.read_bytes()
        self.assertFalse((self.root / "db").exists())
        self.assertFalse((self.storage / "db").exists())
        self.assertEqual(list((self.storage / "runtime/doctrine/publication").iterdir()), [])
        agents, claude = (self.root / "AGENTS.md").read_bytes(), (self.root / "CLAUDE.md").read_bytes()
        self.assertEqual(agents.removesuffix(AGENTS_TAIL), claude.removesuffix(CLAUDE_TAIL))
        self.assertIn(b"- [Orchard practices](handbook/nested/practices.md): Orchard operations. working on orchards.", agents)
        self.assertIn(b"working on orchards", claude)
        current = self.fixture.execute("SELECT published_revision_id FROM doctrine_document WHERE id='orchard_practices'").fetchone()[0]
        wrapper = {"operation": self.document["operation"] | {"path": "handbook/practices.md"},
                   "expected_revision_id": current, "expected_file_sha256": None}
        answer = self.authorize(items=[], documents=[{"document_id": "orchard_practices", "operation_sha256": envelope_sha256(wrapper)}])
        self.values = {"items": [], "documents": [wrapper], "expected_heads": {},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        self.apply("move")
        self.assertFalse(source.exists())
        moved = self.root / "handbook/practices.md"
        self.assertEqual(moved.read_bytes(), original)
        self.assertEqual(self.recorded("move", "handbook/nested/practices.md"), original)
        self.assertFalse((self.storage / publication_archive.operation_directory("move")).exists())
        for name, raw in (("notes.md", b"Unmarked notes"), ("example.html", b"<html>Example</html>"),
                          ("backups/practices.md", original)):
            path = self.root / "handbook" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        design = metadata(document_id="orchard_layout", kind="design-reference")
        design_raw = render_document_marker(design) + b"<html><style>.fruit{color:red}</style><div>Fruit</div></html>"
        (self.root / "handbook/visual.html").write_bytes(design_raw)
        self.assertEqual({doc.path for doc in discover_sources(self.root, self.config)}, {"handbook/practices.md", "handbook/visual.html"})
        fresh = RecordsFixture(published_import)
        self.addCleanup(fresh.close)
        imported = published_import.import_published_sources(request_id="fresh-orchard", noun="rules", **self.options)
        self.assertEqual(imported["state"], "completed")
        generation = read_generation(fresh, namespace_id="orchard")
        for packet in read_published(self.root, self.config, original, "handbook/practices.md"):
            record = generation["items"][packet.entity_id]
            self.assertEqual(record["body"].encode(), packet.body.encode())
            self.assertEqual(record["body_sha256"], hashlib.sha256(packet.body.encode()).hexdigest())
        edges = [edge for values in generation["references"].values() for edge in values]
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["entity_id"], self.items[0]["entity_id"])
        with patch.object(item_integrity, "read_retry", lambda action: action(fresh)):
            self.assertEqual(item_integrity.check_items(root=self.root, namespace_id="orchard", kind="rule",
                                                       config=self.config)["integrity"], "passed")
        self.assertEqual(moved.read_bytes(), original)
        self.assertEqual((self.root / "handbook/visual.html").read_bytes(), design_raw)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(PortablePublicationChecks(name) for name in PortablePublicationChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.publication_archive", "kaizen_components.doctrine.published_import"]}
