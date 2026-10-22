"""Catalog extensibility and exact protection of mixed encoding data."""
from __future__ import annotations

import tomllib
import unittest

from kaizen_components.reprose_engine.classification import catalog, fixtures, matchers
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError, Pattern
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans

# The rule files for statements, markup, structured values and comment tails, all in the pack both profiles include.
NEW_RULE_FILES = ("common/python_statements.toml", "common/shell_command_lines.toml",
                  "common/javascript_statements.toml", "common/rust_statements.toml", "common/lua_statements.toml",
                  "common/markup_elements.toml", "common/structured_values.toml", "common/comment_tails.toml")


class ContentTemplateTests(unittest.TestCase):
    def test_shipped_fixtures(self):
        result = fixtures.validate_fixtures(catalog.load_catalog())
        self.assertEqual(result["failures"], [])
        self.assertGreater(result["fixtures"], 0)

    def test_new_rules_are_active_in_both_profiles_whose_selection_is_unchanged(self):
        loaded = catalog.load_catalog()
        self.assertEqual(tomllib.loads(loaded.files["profiles.toml"]), {
            "schema_version": 1, "default": "cpp-api", "mandatory_rules": [],
            "profiles": {"common": ["common"], "cpp-api": ["common", "cpp"]}})
        self.assertEqual(loaded.profile, "cpp-api")
        new = [rule for rule in loaded.rules if rule["file"] in NEW_RULE_FILES]
        self.assertEqual({rule["file"] for rule in new}, set(NEW_RULE_FILES))
        for rule in new:
            with self.subTest(rule=rule["id"]):
                # A positive, a negative and a mixed fixture.
                self.assertTrue(any(fixture["protected"] for fixture in rule["fixtures"]))
                self.assertTrue(any(not fixture["protected"] for fixture in rule["fixtures"]))
                self.assertIn("mixed", [fixture["name"] for fixture in rule["fixtures"]])
        for profile in ("common", "cpp-api"):
            with self.subTest(profile=profile):
                selected = catalog.load_catalog(profile=profile)
                self.assertEqual(selected.profile, profile)
                self.assertLessEqual({rule["id"] for rule in new}, {rule["id"] for rule in selected.rules})
                self.assertEqual(fixtures.validate_fixtures(selected)["failures"], [])

    def test_encoding_mixed_ranges(self):
        source = ("Encoding Examples -42 => ZigZag => 0x53 => 0x53 0x123 => 0x81 0x23 "
                  "Measure the length in bytes (1-9) of an encoded variable-length integer.")
        document = parse_document(source.encode(), "sample/topic.md")
        spans = _required_narrative_spans(document)
        self.assertTrue(any("Measure the length" in span.text for span in spans))
        self.assertFalse(any("0x" in span.text for span in spans))
        self.assertEqual(render_document(document, {}), source.encode())

    def test_full_encoding_source(self):
        lines = [
            "Encoded unsigned integers sort the same in a byte-wise comparison as when their decoded values are "
            "compared.",
            "",
            "0x0000'0000'0000'0000 - 0x0000'0000'0000'007f : 0b0**__*** 1 byte 0x0000'0000'0000'0080 - "
            "0x0000'0000'0000'3fff : 0b10***__* 2 bytes 0x0000'0000'0000'4000 - 0x0000'0000'001f'ffff : 0b110***** "
            "3 bytes",
            "",
            "Encoding Examples -42 => ZigZag => 0x53 => 0x53 42 => ZigZag => 0x54 => 0x54 0x123 => 0x81 0x23 "
            "Measure the length in bytes (1-9) of an encoded variable-length integer.",
        ]
        raw = ("\n".join(lines) + "\n").encode()
        doc = parse_document(raw, "sample/encoding.md")
        required = _required_narrative_spans(doc)
        self.assertTrue(any(span.line_index == 1 for span in required))
        self.assertFalse(any(span.line_index == 3 for span in required))
        self.assertTrue(any(span.line_index == 5 and "Measure" in span.text for span in required))
        self.assertFalse(any(span.line_index == 5 and "0x" in span.text for span in required))
        self.assertEqual(render_document(doc, {}), raw)

    def test_new_definition_needs_no_python_registration(self):
        loaded = catalog.load_catalog()
        files = dict(loaded.files)
        files["common/project_marker.toml"] = '''schema_version = 1
[[rules]]
id = "common.fixture.marker"
revision = 1
description = "Protect project marker"
rationale = "Literal token"
[rules.scope]
containers = ["inline"]
[rules.match]
kind = "literal"
values = ["TOKEN42"]
[rules.effect]
action = "preserve"
content_kind = "identifier"
reason = "Literal token"
[[rules.fixtures]]
name = "mixed"
input = "This uses TOKEN42 for addressing."
protected = ["TOKEN42"]
rewrite = ["for addressing."]
[[rules.fixtures]]
name = "negative"
input = "This is ordinary prose."
protected = []
'''
        extended = catalog.load_catalog(files=files)
        self.assertNotEqual(extended.digest, loaded.digest)
        self.assertEqual(fixtures.validate_fixtures(extended)["failures"], [])
        doc = parse_document(b"This uses TOKEN42 for addressing.", "sample/a.md", catalog=extended)
        self.assertFalse(any("TOKEN42" in span.text for span in doc.prose_spans))

    def test_duplicate_id_is_rejected(self):
        files = dict(catalog.load_catalog().files)
        files["cpp/duplicate.toml"] = files["cpp/encoding.toml"]
        with self.assertRaisesRegex(ClassificationError, "duplicate rule ID"):
            catalog.load_catalog(files=files)

    def test_balanced_and_repeated_primitives(self):
        node = {"kind": "balanced", "open": "(", "close": ")"}
        self.assertEqual(matchers.match_ranges(node, "A (x(y)) tail", {}, "test"), [(2, 8)])
        with self.assertRaises(ClassificationError):
            matchers.match_ranges(node, "A (x", {}, "test")

    def test_regex_execution_bound(self):
        with self.assertRaisesRegex(ClassificationError, "bound"):
            Pattern(r"(a+)+$", rule_id="adversarial").search("a" * 100000 + "!")

    def test_utf8_bom_crlf_round_trip(self):
        raw = "\ufeffRésumé:\r\n0x00 - 0x7f : 0b0******* 1 byte 0x80 - 0x3fff : 0b10****** 2 bytes\r\n".encode()
        doc = parse_document(raw, "sample/a.md")
        self.assertEqual(render_document(doc, {}), raw)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.classification.bounded_regex",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.classification.fixtures",
        "kaizen_components.reprose_engine.classification.matchers",
        "kaizen_components.reprose_engine.markdown.document_api",
    ],
}


if __name__ == "__main__":
    unittest.main()
