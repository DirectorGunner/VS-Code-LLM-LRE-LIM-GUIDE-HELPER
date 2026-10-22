"""Machine text is local-only; write restrictions come solely from explicit metadata."""

from types import SimpleNamespace
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.machine_rule_sources import MachineSources
from kaizen_components.doctrine.machine_rule_selection import local_machine_context, protected_machine_prefixes
from kaizen_components.orchestration.policy import Actor, RequestedAction
from kaizen_components.orchestration.policy_snapshots.paths_and_snapshots import (
    canonicalize_path, build_policy_snapshot, snapshot_to_json, snapshot_from_json)
from tests.test_portable_metadata import metadata


class MachineSelectionChecks(unittest.TestCase):
    def setUp(self):
        self.record = {"id": "revision_fixture", "entity_id": "machine_item", "body": "Private local guidance.\r\n",
                       "audience": "machine", "kind": "rule", "revision_sha256": "b" * 64,
                       "metadata": {"categories": ["all"], "protection": {"kind": "protected-path",
                                   "prefixes": ["D:/Sensitive", "/srv/private", "\\\\host\\share\\sealed"]}}}
        packet = SimpleNamespace(entity_id="machine_item", revision_id="revision_fixture", body=self.record["body"],
                                  fields={"revision_sha256": "b" * 64})
        document = SimpleNamespace(path="user/files/machine_rules/machine_rules.md", packets=(packet,),
            metadata=metadata(document_id="machine", scope="machine", machine_id="a" * 64))
        self.sources = MachineSources("matched", (document,))
        self.published = {"machine_item": self.record}

    def test_local_context_preserves_prose_and_has_conditional_navigation(self):
        context = local_machine_context(self.sources, self.published, local_model=True)
        self.assertEqual(context["context"], self.record["body"])
        self.assertEqual(context["navigation"][0]["path"], self.sources.documents[0].path)
        self.assertEqual(local_machine_context(self.sources, self.published, local_model=False), {"context": ""})

    def test_equivalent_prefixes_and_snapshots_retain_existing_decisions(self):
        prefixes = protected_machine_prefixes(self.sources, self.published, canonicalize=canonicalize_path)
        baseline = [canonicalize_path(value) for value in self.record["metadata"]["protection"]["prefixes"]]
        self.assertEqual(prefixes, baseline)
        options = {"engine": "local_llm", "permission_mode": "ask", "workspace_root": "D:/project",
                   "designated_write_roots": ["D:/project"], "rules": [], "vendor_config_paths": []}
        before = build_policy_snapshot(**options, protected_paths=baseline)
        after = build_policy_snapshot(**options, protected_paths=prefixes)
        self.assertEqual(snapshot_to_json(before), snapshot_to_json(after))
        self.record["metadata"]["protection"]["prefixes"].append("D:/new")
        self.assertEqual(snapshot_from_json(snapshot_to_json(after)), before)

    def test_prose_never_generates_a_protected_prefix(self):
        self.record["metadata"].pop("protection")
        self.assertEqual(protected_machine_prefixes(self.sources, self.published, canonicalize=canonicalize_path), [])

    def test_a_machine_rule_in_draft_adds_neither_guidance_nor_protection(self):
        self.record["metadata"]["status"] = "draft"
        self.assertEqual(protected_machine_prefixes(self.sources, self.published, canonicalize=canonicalize_path), [])
        context = local_machine_context(self.sources, self.published, local_model=True)
        self.assertEqual(context["context"], "")
        self.assertEqual(context["navigation"][0]["path"], self.sources.documents[0].path)
        self.record["metadata"].pop("status")
        self.assertEqual(local_machine_context(self.sources, self.published, local_model=True)["context"],
                         self.record["body"])

    def test_write_action_decisions_and_frozen_snapshot_match_the_existing_engine(self):
        original = list(self.record["metadata"]["protection"]["prefixes"])
        selected = protected_machine_prefixes(self.sources, self.published, canonicalize=canonicalize_path)
        options = {"engine": "local_llm", "permission_mode": "full", "workspace_root": "D:/project",
                   "designated_write_roots": [], "rules": [], "vendor_config_paths": []}
        before = build_policy_snapshot(**options, protected_paths=original)
        after = build_policy_snapshot(**options, protected_paths=selected)
        actor = Actor("local_llm", "session_fixture", 1)
        actions = [RequestedAction(actor, "file_write", targets=(path,)) for path in (
            "D:/Sensitive/a.txt", "d:/sensitive/../sensitive/a.txt", "/mnt/d/Sensitive/a.txt",
            "\\\\?\\D:\\Sensitive\\a.txt", "/srv/private/a", "\\\\host\\share\\sealed\\a")]
        actions += [RequestedAction(actor, verb, command=command, raw={"cwd": "D:/Sensitive"})
                    for verb in ("exec", "spawn") for command in (
                        "echo x > D:/Sensitive/a.txt", "Set-Content D:/Sensitive/a.txt value", "echo x > child.txt")]
        for action in actions:
            with self.subTest(action=action):
                self.assertEqual(before.decide(action, 1), after.decide(action, 1))
                self.assertEqual(after.decide(action, 1).invariant_id, "INV_PROTECTED_PATH")
        for verb, target in (("file_read", "D:/Sensitive/a.txt"), ("file_write", "D:/SensitiveElsewhere/a"),
                             ("file_write", "/srv/Private/a")):
            action = RequestedAction(actor, verb, targets=(target,))
            self.assertEqual(before.decide(action, 1), after.decide(action, 1))
            self.assertNotEqual(after.decide(action, 1).invariant_id, "INV_PROTECTED_PATH")
        original.clear()
        selected.clear()
        self.record["metadata"]["protection"]["prefixes"].clear()
        self.assertEqual(snapshot_to_json(after), snapshot_to_json(before))
        self.assertEqual(after.decide(actions[0], 1).invariant_id, "INV_PROTECTED_PATH")

    def test_mismatched_missing_or_changed_sources_cannot_silently_drop_protection(self):
        for state in ("mismatch", "unavailable", "missing"):
            with self.subTest(state=state), self.assertRaises(KaizenDenied):
                protected_machine_prefixes(MachineSources(state), self.published, canonicalize=canonicalize_path)
        with self.assertRaises(KaizenDenied):
            protected_machine_prefixes(self.sources, {}, canonicalize=canonicalize_path)
        self.assertEqual(protected_machine_prefixes(MachineSources("missing"), {}, canonicalize=canonicalize_path), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.machine_rule_selection"],
}
