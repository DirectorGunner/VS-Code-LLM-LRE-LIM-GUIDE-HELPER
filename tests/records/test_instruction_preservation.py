"""Operating-instruction preservation captures exact rows and files without changing enforcement."""

import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from tests.records.instruction_source_fixture import install_instruction_sources
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import instruction_candidates, instruction_preservation, item_drafts, source_archives
from kaizen_components.doctrine.item_store import read_revision


class InstructionPreservationChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(instruction_candidates, instruction_preservation, item_drafts, source_archives)
        self.addCleanup(self.fixture.close)
        install_instruction_sources(self.fixture)
        temporary = tempfile.TemporaryDirectory(prefix="instruction-archive-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.user = self.root / "user"
        self.mirror = self.user / "policies/project.md"
        self.mirror.parent.mkdir(parents=True)
        self.raw = b"Owner edited mirror\r\n**unpublished**\r\n"
        self.mirror.write_bytes(self.raw)
        self.body = " D:/Protected/One \r\nD:/Protected/Two\r\n"
        self.fixture.execute("INSERT INTO private_policy (id,created_at,updated_at,scope,trigger,priority,status,title,summary,body,"
            "content_hash,current_revision_id,machine_id_hash,creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("pol_fixture", "created", "updated", "project", "protected-path", "normal", "active", "Protected", "Keep prefixes",
             self.body, "hash", "polr_fixture", "a" * 64, "human"))
        self.fixture.execute("INSERT INTO private_policy_revision (id,policy_id,created_at,revision_number,trigger,priority,summary,"
            "body,status,content_hash,machine_id_hash,creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("polr_fixture", "pol_fixture", "created", 1, "protected-path", "normal", "Keep prefixes", self.body,
             "active", "hash", "a" * 64, "human"))
        self.fixture.db.commit()

    def preserve(self):
        return instruction_preservation.preserve_instructions(request_id="preserve", installation_root=self.root, user_root=self.user)

    def test_rows_history_mirrors_and_effective_prefixes_match_readback(self):
        before = instruction_preservation._tables(self.fixture)
        result = self.preserve()
        archive = source_archives.return_archive(result["archive_id"])["archive"]
        self.assertEqual(archive["payload"]["tables"], before)
        self.assertEqual(archive["payload"]["protected_paths"][0]["original_body"], self.body)
        self.assertEqual(archive["payload"]["protected_paths"][0]["effective_prefixes"], ["d:\\protected\\one", "d:\\protected\\two"])
        mirror = archive["payload"]["mirrors"][str(self.mirror.resolve())]
        self.assertEqual(base64.b64decode(mirror["content"]), self.raw)
        self.assertEqual(self.mirror.read_bytes(), self.raw)
        self.assertEqual(instruction_preservation._tables(self.fixture), before)
        self.assertEqual(self.preserve(), result)

    def test_changed_input_cannot_reuse_archive_request(self):
        self.preserve()
        self.mirror.write_bytes(self.raw + b"new edit")
        with self.assertRaises(KaizenDenied):
            self.preserve()
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_source_archive").fetchone()[0], 1)

    def test_source_change_during_capture_rolls_back_archive(self):
        original = instruction_preservation._mirrors
        calls = []

        def changed(roots):
            calls.append(True)
            if len(calls) == 2:
                self.mirror.write_bytes(b"owner concurrent edit")
            return original(roots)

        with patch.object(instruction_preservation, "_mirrors", side_effect=changed), self.assertRaises(KaizenDenied):
            self.preserve()
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_source_archive").fetchone()[0], 0)
        self.assertEqual(self.mirror.read_bytes(), b"owner concurrent edit")

    def test_protected_paths_become_individually_reviewable_unpublished_candidates(self):
        archive = self.preserve()
        with patch.object(instruction_candidates, "machine_id_hash", return_value="a" * 64):
            result = instruction_candidates.prepare_instruction_candidates(archive_id=archive["archive_id"], request_id="convert")
        values = result["conversion"]
        self.assertEqual(len(values["revision_ids"]), 2)
        for revision, original in zip(values["revision_ids"], self.body.splitlines(), strict=True):
            record = read_revision(self.fixture, revision)
            self.assertEqual(record["metadata"]["protection"]["prefixes"], [original])
        self.assertFalse(values["published"])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_entity WHERE published_revision_id IS NOT NULL").fetchone()[0], 0)
        self.assertIn("scope_review", values["dispositions"][0])
        self.assertFalse((self.user / "files/machine_rules").exists())
        repeated = instruction_candidates.prepare_instruction_candidates(archive_id=archive["archive_id"], request_id="convert")
        self.assertEqual(repeated["conversion"], values)

    def test_empty_archive_has_an_explicit_empty_conversion_without_machine_identity(self):
        self.fixture.execute("DELETE FROM private_policy_revision")
        self.fixture.execute("DELETE FROM private_policy")
        self.fixture.db.commit()
        archive = self.preserve()
        with patch.object(instruction_candidates, "machine_id_hash", side_effect=AssertionError("unnecessary identity read")):
            result = instruction_candidates.prepare_instruction_candidates(archive_id=archive["archive_id"], request_id="empty-convert")
        self.assertEqual(result["conversion"]["dispositions"], [])
        self.assertNotIn("destination", result["conversion"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.instruction_preservation", "kaizen_components.doctrine.source_archives"],
}
