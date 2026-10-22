"""Counterexamples for scoped templates, review boundaries, and source authority."""
from __future__ import annotations

from dataclasses import asdict
from hashlib import sha256
import json
import unittest
from types import SimpleNamespace

from kaizen_components.reprose_engine.classification import catalog, evidence, ownership
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate


def extension(*, container="inline", action="preserve", scope=None, match=None, value="sealed marker"):
    selected = catalog.load_catalog()
    files = dict(selected.files)
    def fields(values):
        return "\n".join(f"{name} = {json.dumps(item)}" for name, item in values.items())
    files["common/range_fixture.toml"] = (
        'schema_version = 1\n[[rules]]\nid = "common.test.marker"\nrevision = 1\n'
        'description = "Scoped marker"\nrationale = "Literal fixture"\n[rules.scope]\n'
        + fields({"containers": [container], **(scope or {})})
        + '\n[rules.match]\n' + fields(match or {"kind": "literal", "values": [value]})
        + '\n[rules.effect]\n' + fields({"action": action, "content_kind": "literal", "reason": "Exact marker"})
        + '\n[[rules.fixtures]]\nname = "positive"\n' + fields({"input": value, "protected": [value]})
        + ('\n[rules.fixtures.context]\n' + fields({"heading": "Data"}) if scope else '')
        + '\n[[rules.fixtures]]\nname = "negative"\ninput = "Ordinary prose survives."\nprotected = []\n'
    )
    return catalog.load_catalog(files=files)


class ContentRangeTests(unittest.TestCase):
    def test_wrapped_quote_maps_original_bytes(self):
        selected = extension(container="paragraph", match={"kind": "block", "open": "BEGIN", "close": "END", "max_chars": 100},
                             value="BEGIN\r\nsealed marker\r\nEND")
        raw = b"> Before the block. BEGIN\r\n> sealed marker\r\n> END Read the remaining sentence.\r\n"
        document = parse_document(raw, "sample.md", catalog=selected)
        self.assertEqual(render_document(document, {}), raw)
        self.assertFalse(any("sealed marker" in span.text for span in document.prose_spans))
        self.assertTrue(any("remaining sentence" in span.text for span in document.prose_spans))

    def test_line_match_sees_list_content_without_marker(self):
        selected = extension(container="line", match={"kind": "regex", "pattern": "^sealed marker$"})
        raw = b"- sealed marker\n- Read this explanatory sentence.\n"
        document = parse_document(raw, "sample.md", catalog=selected)
        self.assertFalse(any("sealed marker" in span.text for span in document.prose_spans))
        self.assertTrue(any("explanatory" in span.text for span in document.prose_spans))
        self.assertEqual(render_document(document, {}), raw)

    def test_heading_scope_is_bounded(self):
        selected = extension(scope={"heading": "^Data$"})
        raw = b"# Data\nRead sealed marker exactly.\n# Prose\nRead sealed marker normally.\n"
        document = parse_document(raw, "sample.md", catalog=selected)
        self.assertFalse(any("sealed marker" in span.text and span.line_index == 2 for span in document.prose_spans))
        self.assertTrue(any("sealed marker" in span.text and span.line_index == 4 for span in document.prose_spans))

    def test_review_stops_assignment_and_explains_location(self):
        selected = extension(action="review")
        raw = b"Review the sealed marker before rewriting this sentence."
        with self.assertRaisesRegex(ClassificationError, "sample.md:1: common.test.marker"):
            parse_document(raw, "sample.md", catalog=selected)
        with ownership.source_view(explain_review=True):
            document = parse_document(raw, "sample.md", catalog=selected)
        report = evidence.explain(document, selected)
        self.assertGreater(report["review_spans"], 0)

    def test_review_cannot_reopen_inline_code(self):
        selected = extension(action="review")
        raw = b"Read `sealed marker` exactly before continuing."
        document = parse_document(raw, "sample.md", catalog=selected)
        self.assertFalse(any("sealed marker" in span.text for span in document.prose_spans))
        self.assertEqual(evidence.explain(document, selected)["review_spans"], 0)

    def test_inline_preservation_cannot_expose_adjacent_functional_fragments(self):
        from kaizen_components.reprose_engine.classification.comparison import _difference
        raw = b"Example: [Guard](../guard) ScopeLock(mutex); ... // shared data }"
        base_files = dict(catalog.load_catalog().files)
        base_files.pop("cpp/call_statements.toml")
        selected_files = dict(extension(value="ScopeLock(mutex);").files)
        selected_files.pop("cpp/call_statements.toml")
        selected = catalog.load_catalog(files=selected_files)
        baseline = parse_document(raw, "sample.md", catalog=catalog.load_catalog(files=base_files))
        extended = parse_document(raw, "sample.md", catalog=selected)
        before = [(span.start, span.end) for span in baseline.prose_spans]
        after = [(span.start, span.end) for span in extended.prose_spans]
        self.assertEqual(_difference(after, before), [])
        self.assertEqual(render_document(extended, {}), raw)

    def test_forged_mapping_cannot_expose_data(self):
        raw = b"0x00 - 0x7f : 0b0******* 1 byte 0x80 - 0x3fff : 0b10****** 2 bytes"
        document = parse_document(raw, "sample.md")
        forged = SimpleNamespace(**{**asdict(document), "spans": tuple(
            SimpleNamespace(**{**asdict(span), "kind": "prose"}) for span in document.spans
        )})
        result = verify_candidate(raw, "sample.md", [], document=forged, source_sha256=sha256(raw).hexdigest())
        self.assertIn("SRC_CONTENT_OWNERSHIP_MISMATCH", {item.code for item in result.blocking})

    def test_invalid_fixture_stops_catalog_load(self):
        files = dict(catalog.load_catalog().files)
        files["cpp/encoding.toml"] = files["cpp/encoding.toml"].replace('protected = ["Encoding Examples"]', 'protected = ["wrong"]')
        with self.assertRaisesRegex(ClassificationError, "fixtures failed"):
            catalog.load_catalog(files=files)

    def test_case_collision_is_rejected(self):
        files = dict(catalog.load_catalog().files)
        files["CPP/encoding.toml"] = files["cpp/encoding.toml"]
        with self.assertRaisesRegex(ClassificationError, "case-colliding"):
            catalog.load_catalog(files=files)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.classification.bounded_regex",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.classification.comparison",
        "kaizen_components.reprose_engine.classification.evidence",
        "kaizen_components.reprose_engine.classification.ownership",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
    ],
}


if __name__ == "__main__":
    unittest.main()
