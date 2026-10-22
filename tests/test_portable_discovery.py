"""Configured source roots and outputs in an unrelated repository fixture."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.portable_discovery import discover_sources
from kaizen_components.doctrine.source_configuration import SourceConfiguration, confined_path, load_source_configuration
from tests.test_exact_packets import source
from tests.doctrine_manifest_fixture import write_fixture
from tests.test_portable_metadata import marker, metadata


class PortableDiscoveryChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="portable-rules-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "guidance").mkdir()
        self.config = SourceConfiguration(namespace_id="unrelated_product", source_roots=("guidance",),
                                          display_id_pattern=r"W-[0-9]{3}")

    def write(self, path, raw):
        write_fixture(self.root, path, raw, source_root=path.split("/")[0])

    def test_nested_nonkaizen_names_work_without_framework_or_setup(self):
        self.write("guidance/nested/widgets.MD", source("Exact **widget** prose.\r\n"))
        self.write("guidance/README.md", b"# General notes\n")
        self.write("guidance/example.html", b"<html>No marker</html>")
        found = discover_sources(self.root, self.config)
        self.assertEqual([document.path for document in found], ["guidance/nested/widgets.MD"])
        self.assertEqual(found[0].packets[0].body, "Exact **widget** prose.\r\n")

    def test_backups_work_generated_and_configured_exclusions_are_ignored(self):
        self.write("guidance/current.md", source("Current"))
        for path in ("guidance/backups/copy.md", "guidance/generated/copy.md", "work/copy.md",
                     "guidance/ignored.md", "outside/copy.md"):
            self.write(path, source("Copy"))
        configured = replace(self.config, exclusions=(*self.config.exclusions, "guidance/ignored.md"))
        self.assertEqual([doc.path for doc in discover_sources(self.root, configured)], ["guidance/current.md"])

    def test_escaped_roots_and_links_refuse(self):
        for path in ("../elsewhere", "D:/elsewhere", "/tmp/elsewhere", "guidance/../outside"):
            with self.subTest(path=path), self.assertRaises(KaizenDenied):
                confined_path(self.root, path)
        with patch("kaizen_components.doctrine.source_configuration.is_link", return_value=True):
            with self.assertRaises(KaizenDenied):
                confined_path(self.root, "guidance")

    def test_duplicate_document_and_entity_identities_refuse(self):
        self.write("guidance/one.md", source("One"))
        self.write("guidance/two.md", source("One"))
        with self.assertRaises(KaizenDenied) as denied:
            discover_sources(self.root, self.config)
        self.assertIn("other_source", denied.exception.fields)
        (self.root / "guidance/one.md").unlink()
        (self.root / "guidance/two.md").unlink()
        raw = marker(metadata(kind="design-reference")).encode() + b"<html>Design</html>"
        self.write("guidance/one.html", raw)
        self.write("guidance/two.html", raw)
        with self.assertRaises(KaizenDenied) as denied:
            discover_sources(self.root, self.config)
        self.assertEqual(denied.exception.code, "DENIED_RULE_DOCUMENT_METADATA")

    def test_marked_source_at_a_rendered_output_refuses_and_the_template_is_never_a_source(self):
        self.write("guidance/output.md", source("Must not overwrite"))
        with self.assertRaises(KaizenDenied) as denied:
            discover_sources(self.root, self.config, outputs=("guidance/output.md",))
        self.assertEqual(denied.exception.fields["source_doc"], "guidance/output.md")
        self.assertEqual((self.root / "guidance/output.md").read_bytes(), source("Must not overwrite"))
        self.write("docs/BOOTSTRAP.md", b"# Template\n\n## Section\n<!-- kaizen-section {\"targets\": [\"all\"]} -->\n\nText.\n")
        self.write("docs/items.md", source("Configured"))
        found = discover_sources(self.root, replace(self.config, source_roots=("docs",)), outputs=("OTHER.md",))
        self.assertEqual([document.path for document in found], ["docs/items.md"])

    def test_display_grammar_is_configured(self):
        self.write("guidance/items.md", source("Body"))
        with self.assertRaises(KaizenDenied):
            discover_sources(self.root, replace(self.config, display_id_pattern=r"OTHER-[0-9]+"))

    def test_sources_are_fixed_in_code_and_checked_against_the_root(self):
        from kaizen_components import paths

        with patch.object(paths, "TOOL_ROOT", self.root.resolve()):
            with self.assertRaises(KaizenDenied) as denied:
                load_source_configuration(self.root)
            self.assertEqual(denied.exception.fields["path"], "docs")
            for folder in ("docs", "setup"):
                (self.root / folder).mkdir()
            loaded = load_source_configuration(self.root)
        self.assertEqual((loaded.namespace_id, loaded.source_roots, list(loaded.adapters)),
                         ("agent-kaizen", ("docs", "setup"), ["docs/KAIZEN_SYSTEM.md"]))
        self.assertEqual(loaded.adapters["docs/KAIZEN_SYSTEM.md"]["sections"]["2. Scope"],
                         {"entity_id": "framework_scope", "display_id": "KS-1"})
        project = load_source_configuration(self.root)
        self.assertEqual((project.namespace_id, project.source_roots, list(project.adapters)), ("project", ("docs",), []))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.doctrine.source_configuration", "kaizen_components.doctrine.portable_discovery"],
}
