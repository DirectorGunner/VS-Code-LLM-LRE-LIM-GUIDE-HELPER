"""Machine publication stays inside the installation and refuses identity/configuration drift."""

from dataclasses import replace
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, publication_engine
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from tests.records.test_publication_engine import PublicationEngineChecks
from tests.test_portable_metadata import metadata


class MachinePublicationChecks(PublicationEngineChecks):
    def setUp(self):
        super().setUp()
        self.config = SourceConfiguration("fixture", ("user/files/machine_rules",), scope="machine", exclusions=(".git",))
        (self.root / "user/files/machine_rules").mkdir(parents=True)
        self.options = {"root": self.root, "config": self.config}
        self.identity = self.enterContext(patch("kaizen_components.doctrine.machine_identity.machine_id_hash", return_value="a" * 64))
        self.item = item_drafts.save_draft({"request_id": "private", "body": "Private **instruction**.\r\n",
            "metadata": {"categories": ["all"], "protection": {"kind": "protected-path", "prefixes": ["D:/Protected"]}},
            "placement": {"document_id": "machine", "display_id": "M-1", "order": 1}},
            kind="rule", namespace_id="fixture", audience="machine")["revision"]
        self.selection = {"entity_id": self.item["entity_id"], "revision_id": self.item["id"], "revision_sha256": self.item["revision_sha256"]}
        self.document = {"operation": {"path": "user/files/machine_rules/machine_rules.md",
            "metadata": metadata(document_id="machine", scope="machine", machine_id="a" * 64),
            "framing": [{"document_metadata": True}, {"text": "\n# Machine rules\n\n"}, {"entity_id": self.item["entity_id"]}],
            "members": [self.selection]}, "expected_revision_id": None, "expected_file_sha256": None}
        self.approved_documents = [{"document_id": "machine", "operation_sha256": envelope_sha256(self.document)}]
        answer = self.authorize()
        self.values = {"items": [self.selection], "documents": [self.document], "expected_heads": {self.item["entity_id"]: None},
                       "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}

    def test_private_publication_creates_no_public_disclosure_output(self):
        self.assertEqual(self.apply()["state"], "completed")
        self.assertEqual((self.root / "docs/BOOTSTRAP.md").read_bytes(), self.template)
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertFalse((self.root / ".gitattributes").exists())
        self.assertIn(self.item["body"].encode(), (self.root / "user/files/machine_rules/machine_rules.md").read_bytes())

    def test_machine_mismatch_refuses_without_creating_or_rebinding_source(self):
        self.identity.return_value = "b" * 64
        with self.assertRaises(KaizenDenied) as caught:
            self.apply()
        self.assertEqual(caught.exception.code, "DENIED_MACHINE_RULE_SELECTION")
        self.assertFalse((self.root / "user/files/machine_rules/machine_rules.md").exists())

    def test_machine_identity_is_rechecked_after_staging(self):
        publication_engine.prepare_publication(self.values, request_id="publish", noun="rules", **self.options)
        publication_engine.stage_publication("publish", **self.options)
        self.identity.return_value = "b" * 64
        with self.assertRaises(KaizenDenied):
            publication_engine.promote_publication("publish", **self.options)
        self.assertFalse((self.root / "user/files/machine_rules/machine_rules.md").exists())

    def test_changed_source_configuration_cannot_redirect_recovery(self):
        publication_engine.prepare_publication(self.values, request_id="publish", noun="rules", **self.options)
        changed = replace(self.config, comparison_min_words=13)
        with self.assertRaises(KaizenDenied):
            publication_engine.stage_publication("publish", root=self.root, config=changed)
        self.assertFalse((self.root / "user/files/machine_rules/machine_rules.md").exists())


def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(MachinePublicationChecks(name) for name in MachinePublicationChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.publication_engine"],
}
