"""Migration candidates preserve raw body spans and leave durable guidance unchanged."""

import base64
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import discovery, itemizer, source_migration, source_migration_read
from kaizen_components.doctrine.exact_packets import read_exact_packets
from kaizen_components.doctrine.item_store import read_revision
from kaizen_components.doctrine.source_archives import read_archive
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from tests.test_portable_metadata import metadata


class SourceMigrationChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(source_migration)
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(prefix="source-migration-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.config = SourceConfiguration("fixture", ("docs",))
        self.body = "  **Exact** [link](https://example.invalid/target) e\u0301\r\n\r\n- List\r\n\r\n"
        self.raw = ('<!-- kaizen-document\n{"schema_version":1,"kind":"rules"}\n-->\n\n# Rules\n\n'
            '<!-- kaizen-rule\n{"id":"KAI-101","status":"approved","data-categories":"docs"}\n-->\n\n'
            '<a name="KAI-101"></a>\n\n### KAI-101\n\n' + self.body + '<!-- /kaizen-rule -->\n').encode()
        self.path = self.root / "docs/rules.md"
        self.path.write_bytes(self.raw)
        self.declarations = [{"path": "docs/rules.md", "metadata": metadata(), "expected_sha256": hashlib.sha256(self.raw).hexdigest()}]
        self.rows = [{"id": "KAI-101", "source_doc": "docs/rules.md", "status": "approved", "content_hash": "a" * 64, "definition_ids": []}]
        self.enterContext(patch.object(source_migration_read, "parse_doctrine_projection", side_effect=lambda root: (self.rows, [], [], {})))

    def prepare(self):
        return source_migration.prepare_source_migration(request_id="migration", declarations=self.declarations,
                                                         root=self.root, config=self.config, noun="rules")

    def test_exact_source_candidate_and_draft_match_independent_original_span(self):
        result = self.prepare()
        archive = read_archive(self.fixture, result["archive_id"])["payload"]
        source = archive["sources"][0]
        self.assertEqual(base64.b64decode(source["original"]), self.raw)
        packet = read_exact_packets(base64.b64decode(source["content"]), "docs/rules.md", manifest=source["integrity"])[0]
        self.assertEqual(packet.body, self.body)
        origin = archive["identity_map"][0]
        self.assertEqual(self.raw[slice(*origin["body_span"])], packet.body.encode())
        record = read_revision(self.fixture, packet.revision_id)
        self.assertEqual(record["body"], self.body)
        self.assertEqual(record["metadata"], {"categories": ["docs"]})
        self.assertEqual(record["import_origin"]["provenance"]["owner_review"], "unknown")
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(self.fixture.execute("SELECT published_revision_id FROM doctrine_entity").fetchone(), (None,))
        self.assertTrue(self.prepare()["replayed"])

    def test_an_old_packet_carrying_configuration_toml_is_refused(self):
        self.raw = self.raw.replace(b'"data-categories":"docs"', b'"data-categories":"docs","configuration-toml":"true"')
        self.path.write_bytes(self.raw)
        self.declarations[0]["expected_sha256"] = hashlib.sha256(self.raw).hexdigest()
        with patch.object(source_migration_read, "parse_doctrine_projection", itemizer.parse_doctrine_projection), \
                patch.object(discovery, "FIXED_RULE_DOCS", ()), self.assertRaises(KaizenDenied) as denied:
            self.prepare()
        self.assertEqual((denied.exception.code, denied.exception.fields["reason"]),
                         ("DENIED_DOCTRINE_DOCUMENT_INVALID", "record metadata has unknown fields or non-string values"))
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_source_archive").fetchone()[0], 0)
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 0)
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_changed_source_refuses_and_preserves_prior_candidate(self):
        self.prepare()
        self.path.write_bytes(self.raw + b"owner edit")
        with self.assertRaises(KaizenDenied):
            self.prepare()
        self.assertEqual(self.path.read_bytes(), self.raw + b"owner edit")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_source_archive").fetchone()[0], 1)

    def test_unreviewed_source_is_a_named_finding_and_remains_unpublished(self):
        self.rows[0]["status"] = "in-review"
        result = self.prepare()
        self.assertEqual(result["findings"][0]["source_status"], "in-review")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_publication").fetchone()[0], 0)

    def test_human_framework_has_no_candidate_byte_changes(self):
        self.raw = b"# Framework\n\n## 1. Scope\n\nExact framework wording.\n"
        self.path.write_bytes(self.raw)
        declared = metadata(edit_ownership="human")
        adapter = {"reader": "framework-paragraphs", "metadata": declared,
                   "sections": {"1. Scope": {"entity_id": "framework_scope", "display_id": "KS-1"}}}
        self.config = replace(self.config, adapters={"docs/rules.md": adapter})
        self.declarations = [{"path": "docs/rules.md", "metadata": declared, "expected_sha256": hashlib.sha256(self.raw).hexdigest()}]
        self.rows[0]["id"] = "KS-1"
        result = self.prepare()
        source = read_archive(self.fixture, result["archive_id"])["payload"]["sources"][0]
        self.assertEqual(base64.b64decode(source["content"]), self.raw)
        self.assertEqual(self.path.read_bytes(), self.raw)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.source_migration", "kaizen_components.doctrine.source_migration_read",
                 "kaizen_components.doctrine.source_migration_render"],
}
