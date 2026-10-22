"""Strict definition validation and source ownership across catalog contexts."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import unittest

from kaizen_components.reprose_engine.classification import catalog, fixtures, matchers
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.markdown.document_model import PatchError
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate


class ContentCatalogTests(unittest.TestCase):
    def altered(self, source, expected, replacement):
        files = dict(catalog.load_catalog().files)
        self.assertIn(expected, files[source])
        files[source] = files[source].replace(expected, replacement, 1)
        return files

    def test_schema_rejects_unknown_fields(self):
        files = self.altered("cpp/encoding.toml", "revision = 1", "revision = 1\nunknown = true")
        with self.assertRaisesRegex(ClassificationError, "unknown field"):
            catalog.load_catalog(files=files)

    def test_schema_version_boolean_is_invalid(self):
        files = self.altered("cpp/encoding.toml", "schema_version = 1", "schema_version = true")
        with self.assertRaises(ClassificationError):
            catalog.load_catalog(files=files)

    def test_missing_capture_is_invalid(self):
        files = self.altered("cpp/encoding.toml", 'capture = "data"', 'capture = "absent"')
        with self.assertRaisesRegex(ClassificationError, "unknown capture"):
            catalog.load_catalog(files=files)

    def test_fixture_requires_input(self):
        files = self.altered("cpp/encoding.toml", 'name = "mixed"', 'name = "mixed"\ninput_file = "../../outside.txt"')
        with self.assertRaises(ClassificationError):
            catalog.load_catalog(files=files)

    def with_definitions(self, source, text):
        files = dict(catalog.load_catalog().files)
        files[source] += text
        return files

    def test_words_maps_and_numbers_load_from_a_pack(self):
        files = self.with_definitions("common/code_labels.toml", (
            '\n[words."test.words"]\ndescription = "Words."\nvalues = ["b", "a"]\n'
            '\n[maps."test.map"]\ndescription = "A table."\nvalues = { "k" = "v", "j" = "w" }\n'
            '\n[numbers."test.number"]\ndescription = "A number."\nvalue = 3\n'))
        loaded = catalog.load_catalog(files=files)
        self.assertEqual(list(catalog.definition("words", "test.words", loaded)), ["b", "a"])
        self.assertEqual(list(catalog.definition("maps", "test.map", loaded).items()), [("k", "v"), ("j", "w")])
        self.assertEqual(catalog.definition("numbers", "test.number", loaded), 3)
        self.assertNotEqual(loaded.digest, catalog.load_catalog().digest)

    def test_repeated_definition_name_is_refused(self):
        for text in ('\n[words."common.code_labels.transcripts"]\ndescription = "Again."\nvalues = ["x"]\n',
                     '\n[numbers."common.code_labels.transcripts"]\ndescription = "Again."\nvalue = 1\n'):
            with self.subTest(text=text), self.assertRaisesRegex(
                    ClassificationError, "duplicate definition ID common.code_labels.transcripts"):
                catalog.load_catalog(files=self.with_definitions("common/code_shapes.toml", text))

    def test_definition_shapes_are_checked(self):
        for text in ('\n[numbers."test.number"]\ndescription = "Below zero."\nvalue = -1\n',
                     '\n[words."test.words"]\nvalues = ["no description"]\n',
                     '\n[maps."test.map"]\ndescription = "A number inside."\nvalues = { "k" = 1 }\n'):
            with self.subTest(text=text), self.assertRaises(ClassificationError):
                catalog.load_catalog(files=self.with_definitions("common/code_labels.toml", text))

    def test_missing_definition_is_refused_by_its_name(self):
        loaded = catalog.load_catalog()
        with self.assertRaisesRegex(ClassificationError, "missing content definition absent.name"):
            catalog.definition("words", "absent.name", loaded)
        # A name of another kind is missing from this one.
        with self.assertRaisesRegex(ClassificationError, "missing content definition common.code_labels.transcripts"):
            catalog.definition("numbers", "common.code_labels.transcripts", loaded)

    def test_catalog_order_does_not_change_identity(self):
        original = catalog.load_catalog()
        reversed_files = dict(reversed(list(original.files.items())))
        reordered = catalog.load_catalog(files=reversed_files)
        self.assertEqual(original.digest, reordered.digest)
        self.assertEqual(original.rules, reordered.rules)

    def test_common_profile_preserves_copyright_without_hiding_document_prose(self):
        selected = catalog.load_catalog(profile="common")
        document = parse_document(b"Copyright 2026 Example Authors.\n\nRead the following instructions.\n",
                                  "manual/legal.md", catalog=selected)
        self.assertEqual([span.text for span in document.prose_spans], ["Read the following instructions."])

    def test_forged_native_ownership_is_rejected(self):
        raw = b"0x00 - 0x7f : 0b0******* 1 byte 0x80 - 0x3fff : 0b10****** 2 bytes"
        document = parse_document(raw, "fixture/sample.md")
        changed = tuple(replace(span, kind="prose") for span in document.spans)
        forged = replace(document, spans=changed)
        result = verify_candidate(raw, document.rel, [], source_sha256=sha256(raw).hexdigest(), document=forged)
        self.assertIn("SRC_CONTENT_OWNERSHIP_MISMATCH", {finding.code for finding in result.blocking})

    def test_protected_number_edit_is_rejected(self):
        raw = b"0x00 - 0x7f : 0b0******* 1 byte 0x80 - 0x3fff : 0b10****** 2 bytes"
        document = parse_document(raw, "fixture/sample.md")
        span = document.immutable_spans[0]
        with self.assertRaises(PatchError):
            render_document(document, {span.span_id: span.text.replace("0x7f", "0x8f")})

    def test_block_and_boolean_matchers(self):
        block = {"kind": "block", "open": "BEGIN", "close": "END", "max_chars": 32}
        self.assertEqual(matchers.match_ranges(block, "See BEGIN\ndata\nEND here", {}, "test"), [(4, 18)])
        expression = {"kind": "all", "children": [
            {"kind": "literal", "values": ["TOKEN"]},
            {"kind": "not", "children": [{"kind": "literal", "values": ["IGNORE"]}]},
        ]}
        self.assertEqual(matchers.match_ranges(expression, "TOKEN data", {}, "test"), [(0, 5)])
        self.assertEqual(matchers.match_ranges(expression, "IGNORE TOKEN data", {}, "test"), [])

    def test_a_code_blocks_flattened_copy_is_found_whatever_follows_it(self):
        node = {"kind": "fence_copy"}

        def copies(text):
            return [text[start:end] for start, end in matchers.match_ranges(node, text, {}, "test")]

        # After a top-level fence, and after a fence in a list item with a list number the export broke below it.
        text = ("Run the check:\n\n```\nqueue-tool --check\n    --quiet\n```\n\nqueue-tool --check --quiet\n\n"
                "1. Open the log:\n\n   ```text\n   tail queue.log\n   ```\n\ntail queue.log\n4.\n")
        self.assertEqual(copies(text), ["queue-tool --check --quiet", "tail queue.log"])
        # A changed copy, a line opening a fence and a line after an unclosed fence are no copy.
        self.assertEqual(copies("```\nqueue-tool --check\n```\n\nqueue-tool --check --all\n"), [])
        self.assertEqual(copies("```\nrun\n```\n```\nrun\n```\n"), [])
        self.assertEqual(copies("```\nrun\n\nrun\n"), [])
        # A scan of lines, so a document over the bound the other kinds keep is read.
        long = "word\n" * 60000 + "```\nrun\n```\n\nrun\n"
        self.assertGreater(len(long), 262144)
        self.assertEqual(copies(long), ["run"])
        matchers.validate_match(node, {}, "test")
        with self.assertRaises(ClassificationError):
            matchers.validate_match({"kind": "fence_copy", "pattern": "run"}, {}, "test")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.classification.catalog",
                 "kaizen_components.reprose_engine.classification.matchers"],
}


if __name__ == "__main__":
    unittest.main()
