"""Human-source admission compares exact structural spans and has no source write effect."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.document_operations import prepare_document
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.doctrine.structural_sources import read_structural_source
from tests.test_portable_metadata import metadata


class PreservedDocumentChecks(unittest.TestCase):
    def test_admission_keeps_human_bytes_and_refuses_substitution(self):
        with tempfile.TemporaryDirectory(prefix="human-admission-") as location:
            root = Path(location)
            (root / "docs").mkdir()
            raw = b"# Human source\r\n\r\n## 1. Scope\r\n\r\nKeep **exact** bytes.\r\n"
            source = root / "docs/framework.md"
            source.write_bytes(raw)
            declared = metadata(edit_ownership="human")
            adapter = {"reader": "framework-paragraphs", "metadata": declared,
                       "sections": {"1. Scope": {"entity_id": "scope", "display_id": "S-1"}}}
            config = SourceConfiguration("fixture", ("docs",), adapters={"docs/framework.md": adapter})
            document = read_structural_source("docs/framework.md", raw, adapter)
            packet = document.packets[0]
            selection = {"entity_id": packet.entity_id, "revision_id": packet.revision_id, "revision_sha256": packet.fields["revision_sha256"]}
            operation = {"path": "docs/framework.md", "metadata": declared, "preserve": True, "members": [selection]}
            revisions = {packet.revision_id: {"body": packet.body, "namespace_id": "fixture", "audience": "project"}}
            prepared = prepare_document(root, config, operation, revisions, noun="rules")
            self.assertEqual(prepared.raw, raw)
            for changed in (deepcopy(operation) | {"members": []}, deepcopy(operation) | {"preserve": False}):
                with self.assertRaises(KaizenDenied):
                    prepare_document(root, config, changed, revisions, noun="rules")
            with self.assertRaises(KaizenDenied):
                prepare_document(root, config, operation, revisions, noun="definitions")
            self.assertEqual(source.read_bytes(), raw)


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.doctrine.preserved_document", "kaizen_components.doctrine.document_operations"]}
