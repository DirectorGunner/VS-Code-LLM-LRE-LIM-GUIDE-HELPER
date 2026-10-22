"""Actual source replacements and removals cannot bypass current human ownership."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.doctrine.source_ownership import promote_source, remove_source
from tests.test_portable_metadata import marker, metadata


class SourceOwnershipChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ownership-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.path = self.root / "docs/rules.md"
        self.staged_relative = "runtime/doctrine/publication/request/staging/0.bin"
        self.stage = self.root / self.staged_relative
        self.stage.parent.mkdir(parents=True)
        self.config = SourceConfiguration("fixture", ("docs",))

    def promote(self, original, candidate, proposed=None):
        self.stage.write_bytes(candidate)
        promote_source(self.root, self.config, "docs/rules.md", staged_relative=self.staged_relative,
                       expected_sha256=hashlib.sha256(original).hexdigest() if original is not None else None,
                       output_sha256=hashlib.sha256(candidate).hexdigest(),
                       proposed_metadata=metadata() if proposed is None else proposed)

    def test_current_human_only_source_cannot_be_demoted_by_proposed_metadata(self):
        original = marker(metadata(edit_ownership="human")).encode() + b"Human source\r\n"
        self.path.write_bytes(original)
        candidate = marker(metadata()).encode() + b"Changed"
        with self.assertRaises(KaizenDenied) as denied:
            self.promote(original, candidate)
        self.assertEqual(denied.exception.code, "DENIED_RULE_SOURCE_HUMAN")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.stage.read_bytes(), candidate)

    def test_configured_human_source_and_recovery_replacement_are_guarded(self):
        self.config.adapters["docs/rules.md"] = {"metadata": metadata(edit_ownership="human")}
        original = b"Human-owned unmarked source\r\n"
        self.path.write_bytes(original)
        for replacement in (b"Changed", b"Original recovery bytes"):
            with self.subTest(replacement=replacement), self.assertRaises(KaizenDenied):
                self.promote(original, replacement)
            self.assertEqual(self.path.read_bytes(), original)
        with self.assertRaises(KaizenDenied):
            remove_source(self.root, self.config, "docs/rules.md",
                          expected_sha256=hashlib.sha256(original).hexdigest(), metadata=metadata())
        self.assertEqual(self.path.read_bytes(), original)

    def test_human_only_new_source_cannot_be_created_through_candidate_mismatch(self):
        candidate = marker(metadata(edit_ownership="human")).encode() + b"New source"
        with self.assertRaises(KaizenDenied):
            self.promote(None, candidate)
        self.assertFalse(self.path.exists())

    def test_model_editable_source_promotes_exact_bytes_and_removes_owned_stage(self):
        original = marker(metadata()).encode() + b"Before"
        candidate = marker(metadata()).encode() + "  Exact é\r\n".encode()
        self.path.write_bytes(original)
        self.promote(original, candidate)
        self.assertEqual(self.path.read_bytes(), candidate)
        self.assertFalse(self.stage.exists())

    def test_stale_input_is_preserved(self):
        original = marker(metadata()).encode() + b"Before"
        changed = marker(metadata()).encode() + b"Human edit after read"
        self.path.write_bytes(changed)
        with self.assertRaises(KaizenDenied) as denied:
            self.promote(original, b"Candidate")
        self.assertEqual(denied.exception.code, "DENIED_RULE_SOURCE_STALE")
        self.assertEqual(self.path.read_bytes(), changed)

    def test_stage_outside_the_runtime_publication_root_is_refused(self):
        original = marker(metadata()).encode() + b"Before"
        candidate = marker(metadata()).encode() + b"After"
        self.path.write_bytes(original)
        for relative in ("docs/staged.md", "runtime/doctrine/staged.md", "runtime/doctrine/publication/staged.md"):
            stage = self.root / relative
            stage.parent.mkdir(parents=True, exist_ok=True)
            stage.write_bytes(candidate)
            with self.subTest(relative=relative), self.assertRaises(KaizenDenied) as denied:
                promote_source(self.root, self.config, "docs/rules.md", staged_relative=relative,
                               expected_sha256=hashlib.sha256(original).hexdigest(),
                               output_sha256=hashlib.sha256(candidate).hexdigest(), proposed_metadata=metadata())
            self.assertEqual(denied.exception.code, "DENIED_RULE_SOURCE_STAGE")
            self.assertEqual(self.path.read_bytes(), original)
            self.assertEqual(stage.read_bytes(), candidate)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.doctrine.source_ownership"],
}
