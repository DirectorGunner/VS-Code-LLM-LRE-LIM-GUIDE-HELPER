"""Captured source retirement preserves data, behavior and resumable cleanup."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import instruction_candidates, instruction_retirement, machine_rule_runtime
from kaizen_components.doctrine.item_store import read_revision
from kaizen_components.doctrine.machine_rule_sources import MachineSources
from kaizen_components.doctrine.source_archives import read_archive
from kaizen_components.orchestration.policy_snapshots.paths_and_snapshots import canonicalize_path
from tests.records.test_instruction_preservation import InstructionPreservationChecks


class InstructionRetirementChecks(InstructionPreservationChecks):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(instruction_retirement, "write_tx", self.fixture.write))
        self.enterContext(patch.object(instruction_candidates, "machine_id_hash", return_value="a" * 64))
        self.source = self.preserve()
        self.conversion = instruction_candidates.prepare_instruction_candidates(
            archive_id=self.source["archive_id"], request_id="convert")
        self.dispositions = [{"source_id": row["source_id"], "action": "published",
                              "revision_ids": [item["revision_id"] for item in row["revisions"]]}
                             for row in self.conversion["conversion"]["dispositions"]]
        items = [read_revision(self.fixture, identity) for identity in self.conversion["conversion"]["revision_ids"]]
        self.items = {item["entity_id"]: item for item in items}
        packets = [SimpleNamespace(entity_id=item["entity_id"], revision_id=item["id"], body=item["body"],
                                   fields={"revision_sha256": item["revision_sha256"]}) for item in items]
        self.sources = MachineSources("matched", (SimpleNamespace(path="machine.md", packets=packets),))
        self.enterContext(patch.object(instruction_retirement, "read_generation",
            return_value={"generation_id": "published_fixture", "items": self.items}))
        self.enterContext(patch.object(instruction_retirement, "read_machine_sources", return_value=self.sources))

    def retire(self):
        return instruction_retirement.retire_instructions(request_id="retire", archive_id=self.source["archive_id"],
            conversion_archive_id=self.conversion["archive_id"], dispositions=self.dispositions,
            installation_root=self.root, user_root=self.user)

    def test_retirement_keeps_exact_archives_and_switches_the_protection_source(self):
        from kaizen_components.doctrine.instruction_transition import pending_protected_prefixes

        before = pending_protected_prefixes(self.fixture, canonicalize=canonicalize_path)
        self.assertEqual(self.retire()["state"], "completed")
        self.assertIsNone(pending_protected_prefixes(self.fixture, canonicalize=canonicalize_path))
        with patch.object(machine_rule_runtime, "read_retry", lambda operation, **kwargs: operation(self.fixture)), \
                patch.object(machine_rule_runtime, "read_machine_sources", return_value=self.sources), \
                patch.object(machine_rule_runtime, "_published", return_value=self.items):
            self.assertEqual(machine_rule_runtime.load_machine_protected_paths(), before)
        self.assertFalse(self.mirror.exists())
        saved = read_archive(self.fixture, self.source["archive_id"])
        self.assertEqual(saved["payload"]["tables"]["private_policy"]["rows"][0]["body"], self.body)
        self.assertEqual(self.retire()["state"], "completed")

    def test_missing_disposition_or_changed_restriction_retains_sources(self):
        self.dispositions = []
        with self.assertRaises(KaizenDenied):
            self.retire()
        self.assertTrue(self.mirror.exists())
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM private_policy").fetchone()[0], 1)

    def test_changed_source_cannot_be_deleted_under_an_earlier_archive(self):
        self.mirror.write_bytes(b"new user edit")
        with self.assertRaises(KaizenDenied):
            self.retire()
        self.assertEqual(self.mirror.read_bytes(), b"new user edit")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM private_policy").fetchone()[0], 1)

    def test_interrupted_cleanup_retries_without_losing_archived_sources(self):
        with patch.object(instruction_retirement, "_remove_mirrors", side_effect=OSError("injected cleanup failure")):
            with self.assertRaises(OSError):
                self.retire()
        self.assertFalse(self.fixture.execute("PRAGMA table_info(private_policy)").fetchall())
        self.assertTrue(self.mirror.exists())
        self.assertEqual(self.retire()["state"], "completed")
        self.assertFalse(self.mirror.exists())

    def test_unexpected_edit_after_retirement_is_preserved_on_retry(self):
        with patch.object(instruction_retirement, "_remove_mirrors", side_effect=OSError("injected cleanup failure")):
            with self.assertRaises(OSError):
                self.retire()
        self.mirror.write_bytes(b"later user edit")
        with self.assertRaises(KaizenDenied):
            self.retire()
        self.assertEqual(self.mirror.read_bytes(), b"later user edit")

    def test_changed_selection_cannot_replay_completed_retirement(self):
        self.retire()
        self.dispositions[0]["action"] = "archive"
        with self.assertRaises(KaizenDenied):
            self.retire()


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(InstructionRetirementChecks(name) for name in InstructionRetirementChecks.__dict__
                              if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.instruction_retirement", "kaizen_components.doctrine.instruction_transition"]}
