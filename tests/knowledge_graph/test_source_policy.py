"""Configured filesystem selection, typed policy refusals and saved-policy freshness without Git enumeration."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components import configuration_settings
from kaizen_components.denials import KaizenDenied
from kaizen_components.graph.knowledge import configuration, history, inputs, reads
from tests.knowledge_graph import graph_fixture as fixture

PREFIX = "knowledge_graph.source_policy."
DECLARED = {PREFIX + "respect_gitignore": True, PREFIX + "excluded_names": ".git\nnode_modules\n__pycache__\n",
            PREFIX + "excluded_paths": ""}
POLICY = {"respect_gitignore": True, "excluded_names": [".git", "node_modules", "__pycache__"],
          "excluded_paths": []}


class SourcePolicyConfiguration(unittest.TestCase):
    def test_installed_settings_match_the_approved_policy_and_remain_scalar(self):
        settings = configuration.settings("manage graph select")
        self.assertEqual(settings["source_policy"], POLICY)
        values = configuration_settings.snapshot()
        self.assertEqual({key: values[key] for key in DECLARED}, DECLARED)
        self.assertTrue(all(type(value) in (bool, int, float, str) for value in values.values()))

    def test_missing_or_malformed_values_deny_with_the_exact_setting_and_remedy(self):
        for name, cases in (
            ("respect_gitignore", (None, 1, "true", [])),
            ("excluded_names", (None, True, [], ".", "..", "dir/name", "dir\\name", " name", "name ", "a\x00b", "C:cache")),
            ("excluded_paths", (None, 1, [], "/absolute", "../outside", "inside/../outside", "./inside", "inside//file", "inside/",
                                "D:/outside", "inside\\file", " inside/file", "inside/file ", "inside/\tfile")),
        ):
            for value in cases:
                with self.subTest(setting=name, value=value):
                    values = dict(DECLARED)
                    if value is None:
                        values.pop(PREFIX + name)
                    else:
                        values[PREFIX + name] = value
                    with self.assertRaises(KaizenDenied) as raised:
                        configuration.source_policy("manage graph select", values)
                    denial = raised.exception
                    self.assertEqual((denial.code, denial.fields["setting"], denial.fields["leaf"]),
                                     ("DENIED_SETTING_UNUSABLE", PREFIX + name, "manage graph select"))
                    self.assertIn(PREFIX + name, denial.fields["required_action"])

    def test_empty_entries_disable_explicit_exclusions_and_false_disables_ignore_rules(self):
        values = {PREFIX + "respect_gitignore": False, PREFIX + "excluded_names": "", PREFIX + "excluded_paths": "\n\n"}
        self.assertEqual(configuration.source_policy(values=values), {"respect_gitignore": False, "excluded_names": [], "excluded_paths": []})


class DefaultSourceSelection(unittest.TestCase):
    def setUp(self):
        self.root = fixture.scratch(self, "knowledge-default-policy-")

    def write(self, files):
        for relative, body in files.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")

    def test_default_scanning_and_freshness_need_no_git_and_exclude_generated_state(self):
        self.write({".gitignore": "ignored.py\n", "ignored.py": "bad syntax", "source.py": "def source(): pass\n",
                    "nested/.git/private.py": "", "nested/node_modules/package.py": "", "__pycache__/cache.py": "",
                    "work/.gitignore": "*\n*/\n!.gitignore\n", "work/scratch.py": ""})
        with patch.object(inputs, "git", side_effect=AssertionError("default source enumeration called Git")), \
                patch.object(history, "git", side_effect=AssertionError("plain folder history called Git")):
            listed, blobs, facts, gaps = inputs.worktree_snapshot(self.root)
            self.assertEqual(listed, [".gitignore", "source.py", "work/.gitignore"])
            self.assertEqual(set(blobs), {"source.py"})
            self.assertEqual((facts["source_policy"], facts["dirty"], gaps), (POLICY, None, {}))
            self.assertEqual(reads.freshness(self.root, facts)["state"], "fresh")

    def test_changed_configuration_is_stale_while_bytes_use_the_persisted_policy(self):
        self.write({"source.py": "source = 1\n", "selected/file.py": "selected = 1\n"})
        facts = inputs.worktree_identity(self.root)
        changed = {**DECLARED, PREFIX + "excluded_paths": DECLARED[PREFIX + "excluded_paths"] + "selected\n"}
        with patch.object(configuration_settings, "snapshot", return_value=changed):
            fresh_bytes = reads.freshness(self.root, facts)
            self.assertEqual((fresh_bytes["state"], fresh_bytes["differences"], fresh_bytes["policy_changed"]), ("stale", ["source_policy"], True))
            self.assertEqual(fresh_bytes["input_sha256"], facts["input_sha256"])
            self.assertIn("reconcile", fresh_bytes["required_action"])
            self.write({"selected/file.py": "selected = 2\n"})
            stale_bytes = reads.freshness(self.root, facts)
            self.assertIn("input_sha256", stale_bytes["differences"])
            refreshed = inputs.worktree_identity(self.root)
            self.assertEqual(refreshed["source_policy"]["excluded_paths"][-1], "selected")
            self.assertEqual(reads.freshness(self.root, refreshed)["state"], "fresh")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.configuration", "kaizen_components.graph.knowledge.folder_inputs",
                 "kaizen_components.graph.knowledge.inputs", "kaizen_components.graph.knowledge.reads"],
}


if __name__ == "__main__":
    unittest.main()
