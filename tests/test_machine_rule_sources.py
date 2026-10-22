"""Machine sources remain installation-local, private and unchanged on mismatches."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.exact_packets import packet_fields, render_packet
from kaizen_components.doctrine import machine_rule_sources as machine
from tests.test_portable_metadata import marker, metadata
from tests.doctrine_manifest_fixture import write_fixture


class MachineRuleSourceChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="machine-rules-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write_rule(self, filename="machine_rules.md", identity="a" * 64, entity="machine_write_rule"):
        path = self.root / machine.MACHINE_RULE_DIRECTORY / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        doc_id = entity + "_document"
        header = marker(metadata(document_id=doc_id, scope="machine", targets=["all"], machine_id=identity))
        body = "Private instruction for this machine."
        fields = packet_fields(entity_id=entity, kind="rule", body=body, term="", metadata={"categories": ["all"]},
                               placement={"document_id": doc_id, "display_id": "M-001", "order": 1}, predecessor=None)
        write_fixture(self.root, path.relative_to(self.root).as_posix(), header.encode() + render_packet("rule", fields, body),
                      source_root=machine.MACHINE_RULE_DIRECTORY)
        return path

    def read(self):
        return machine.read_machine_sources(installation_root=self.root, identity_reader=lambda: "a" * 64)

    def test_missing_directory_does_not_create_files(self):
        before = list(self.root.rglob("*"))
        self.assertEqual(self.read().state, "missing")
        self.assertEqual(list(self.root.rglob("*")), before)

    def test_matching_and_additional_files_remain_private_in_status(self):
        self.write_rule()
        self.write_rule("additional_rules.md", entity="other_rule")
        result = self.read()
        self.assertEqual(result.state, "matched")
        self.assertEqual(len(result.documents), 2)
        status = json.dumps(result.status())
        self.assertNotIn("a" * 64, status)
        self.assertNotIn("Private instruction", status)

    def test_mismatch_reports_for_user_handling_without_any_rewrite(self):
        path = self.write_rule(identity="b" * 64)
        original = path.read_bytes()
        result = self.read()
        self.assertEqual(result.state, "mismatch")
        self.assertEqual(result.findings[0]["kind"], "machine_identity_mismatch")
        self.assertEqual(path.read_bytes(), original)
        self.assertNotIn("b" * 64, json.dumps(result.status()))

    def test_project_switch_does_not_redirect_default_machine_root(self):
        self.write_rule()
        with patch.object(machine, "ENGINE_ROOT", self.root), \
                patch.object(machine.machine_identity, "machine_id_hash", return_value="a" * 64):
            self.assertEqual(machine.read_machine_sources().state, "matched")

    def test_unreadable_source_and_identity_unavailable_are_truthful(self):
        path = self.write_rule()
        with patch.object(Path, "read_bytes", side_effect=PermissionError("fixture")):
            self.assertEqual(self.read().state, "unavailable")
        def unavailable():
            raise KaizenDenied("DENIED_MACHINE_ID_UNAVAILABLE", {"required_action": "restore the OS identity source"}, 2)
        result = machine.read_machine_sources(installation_root=self.root, identity_reader=unavailable)
        self.assertEqual(result.state, "unavailable")
        self.assertEqual(result.findings[0]["code"], "DENIED_MACHINE_ID_UNAVAILABLE")
        self.assertTrue(path.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.doctrine.machine_rule_sources"],
}
