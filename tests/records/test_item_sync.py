"""Sync keeps every original byte and independently drafts valid supplied items."""

import json
from pathlib import Path
import tempfile
import unittest

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, item_sync
from kaizen_components.doctrine.exact_packets import packet_fields, render_packet
from kaizen_components.doctrine.item_store import read_revision
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from tests.test_portable_metadata import metadata


class ItemSyncChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(item_drafts, item_sync)
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(prefix="item-sync-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.source = self.root / "supplied.md"
        self.config = SourceConfiguration("fixture", ("docs",))

    def packet(self, number, body="  **Exact é** e\u0301\r\n\r\n- One\r\n- Two\r\n "):
        fields = packet_fields(entity_id=f"source_item_{number}", kind="rule", body=body, term="", predecessor=None,
            metadata={"categories": ["docs"]}, placement={"document_id": "supplied", "display_id": f"R-{number}", "order": number})
        return render_packet("rule", fields, body)

    def sync(self, request="sync", kind="rule"):
        return item_sync.sync_file(source_path=self.source, request_id=request,
            document=metadata(kind="rules" if kind == "rule" else "definitions"), path="docs/items.md",
            root=self.root, config=self.config, kind=kind)

    def test_mixed_file_retains_full_original_and_individual_item_spans(self):
        raw = b"Owner introduction\r\n\r\n" + self.packet(1) + b"\n<!-- kaizen-rule\ninvalid json\n-->\nBroken\n<!-- /kaizen-rule -->\n" + self.packet(3)
        self.source.write_bytes(raw)
        result = self.sync()
        self.assertEqual(len(result["items"]), 3)
        self.assertEqual([item["revision_id"] is not None for item in result["items"]], [True, False, True])
        self.assertEqual(self.fixture.execute("SELECT source_bytes FROM doctrine_sync_source").fetchone()[0], raw)
        self.assertEqual(self.fixture.execute("SELECT source_path FROM doctrine_sync_source").fetchone()[0], "supplied.md")
        for candidate in (result["items"][0], result["items"][2]):
            self.assertTrue(raw[slice(*candidate["packet_span"])].startswith(b"### R-"))
            start, end = candidate["body_span"]
            self.assertEqual(read_revision(self.fixture, candidate["revision_id"])["body"].encode(), raw[start:end])
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertEqual(list((self.root / "docs").iterdir()), [])

    def test_manual_body_change_is_a_new_draft_without_restamping_source(self):
        raw = self.packet(1, "Original authored prose").replace(b"Original authored prose", b"User edited **prose** with a [link](https://example.invalid/new)")
        self.source.write_bytes(raw)
        result = self.sync()
        self.assertIsNotNone(result["items"][0]["revision_id"])
        self.assertEqual(read_revision(self.fixture, result["items"][0]["revision_id"])["body"],
                         "User edited **prose** with a [link](https://example.invalid/new)")
        self.assertEqual(self.source.read_bytes(), raw)

    def test_retry_preserves_results_and_changed_request_refuses(self):
        self.source.write_bytes(self.packet(1))
        first = self.sync()
        repeated = self.sync()
        self.assertEqual(first["items"], repeated["items"])
        self.assertTrue(repeated["replayed"])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 1)
        self.source.write_bytes(self.packet(2))
        with self.assertRaises(KaizenDenied):
            self.sync()

    def test_invalid_utf8_and_unmarked_input_are_retained_as_findings(self):
        for index, raw in enumerate((b"bad\xffutf8", b"Unmarked manual text")):
            self.source.write_bytes(raw)
            result = self.sync(f"invalid-{index}")
            self.assertIsNone(result["items"][0]["revision_id"])
            self.assertTrue(result["items"][0]["findings"])
            self.assertEqual(self.fixture.execute("SELECT source_bytes FROM doctrine_sync_source WHERE request_id=?",
                                                  (f"invalid-{index}",)).fetchone()[0], raw)

    def test_initial_rule_metadata_retains_raw_body_and_categories(self):
        fields = {"id": "FLT-001", "data-categories": "fleet,process"}
        body = "Exact **body**.\r\n\r\n"
        text = "<!-- kaizen-rule\n" + json.dumps(fields) + '\n-->\n\n<a name="FLT-001"></a>\n\n### FLT-001\n\n' + body + "<!-- /kaizen-rule -->\n"
        self.source.write_bytes(text.encode())
        result = self.sync()
        record = read_revision(self.fixture, result["items"][0]["revision_id"])
        self.assertEqual(record["body"], body)
        self.assertEqual(record["metadata"]["categories"], ["fleet", "process"])

    def test_definition_term_and_meaning_are_not_normalized(self):
        fields = {"id": "DIC-001", "data-semantic-key": "widget", "data-category": "technical"}
        body = "Meaning with `code`.\n\n"
        text = "<!-- kaizen-definition\n" + json.dumps(fields) + '\n-->\n\n<a name="DIC-001"></a>\n\n### DIC-001:  Café e\u0301  \n\n*technical*\n\n' + body + "<!-- /kaizen-definition -->\n"
        self.source.write_bytes(text.encode())
        result = self.sync(kind="definition")
        record = read_revision(self.fixture, result["items"][0]["revision_id"])
        self.assertEqual(record["body"], body)
        self.assertEqual(record["term"], " Café e\u0301  ")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.item_sync", "kaizen_components.doctrine.sync_packets",
                 "kaizen_components.doctrine.sync_schema"],
}
