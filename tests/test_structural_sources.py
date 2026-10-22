"""Configured adapters retain exact original spans and independent edit ownership."""

from pathlib import Path
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.source_configuration import load_source_configuration
from kaizen_components.doctrine.portable_discovery import discover_sources
from kaizen_components.doctrine.structural_sources import read_structural_source
from tests.test_portable_metadata import metadata

ROOT = Path(__file__).resolve().parents[1]


class StructuralSourceChecks(unittest.TestCase):
    def test_actual_framework_and_setup_are_read_without_byte_changes(self):
        config = load_source_configuration(ROOT)
        documents = {document.path: document for document in discover_sources(ROOT, config)}
        for source, ownership in (("docs/KAIZEN_SYSTEM.md", "human"), ("setup/SETUP.md", "model")):
            with self.subTest(source=source):
                before = (ROOT / source).read_bytes()
                expected_count = len(config.adapters[source]["sections"]) if source in config.adapters \
                    else before.count(b"<!-- kaizen-rule\n")
                self.assertGreater(expected_count, 0)
                document = documents[source]
                self.assertEqual(document.raw, before)
                self.assertEqual((ROOT / source).read_bytes(), before)
                self.assertEqual(document.metadata["edit_ownership"], ownership)
                self.assertEqual(len(document.packets), expected_count)
                for record in document.packets:
                    self.assertEqual(before[slice(*record.body_span)], record.body.encode("utf-8"))

    def test_framework_reader_works_with_other_names_and_preserves_newlines(self):
        raw = "# Custom\r\n\r\n## 1. Scope\r\n\r\nKeep **é** exactly.\r\nSecond line.\r\n\r\nFurther text.\r\n".encode()
        options = {"reader": "framework-paragraphs", "metadata": metadata(edit_ownership="human"),
                   "sections": {"1. Scope": {"entity_id": "custom_scope", "display_id": "CX-01"}}}
        document = read_structural_source("manual/custom.md", raw, options)
        self.assertEqual(document.packets[0].body, "Keep **é** exactly.\r\nSecond line.\r\n")

    def test_setup_reader_retains_leading_space_and_multiline_body(self):
        raw = b'<ul>\r\n<li id="X-7" data-categories="setup"><a class="rule-id" href="#X-7">X-7</a> First.\r\n  Second.</li>\r\n</ul>'
        options = {"reader": "html-rule-list", "metadata": metadata(edit_ownership="model"),
                   "items": {"X-7": "installation_rule"}}
        document = read_structural_source("manual/install.md", raw, options)
        self.assertEqual(document.packets[0].body, " First.\r\n  Second.")
        self.assertEqual(document.metadata["edit_ownership"], "model")

    def test_coverage_changes_refuse_instead_of_inventing_identity(self):
        raw = b'<li id="X-8" data-categories="setup"><a class="rule-id" href="#X-8">X-8</a> Body.</li>'
        options = {"reader": "html-rule-list", "metadata": metadata(), "items": {"X-7": "installation_rule"}}
        with self.assertRaises(KaizenDenied):
            read_structural_source("manual/install.md", raw, options)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.structural_sources", "kaizen_components.doctrine.source_configuration"],
}
