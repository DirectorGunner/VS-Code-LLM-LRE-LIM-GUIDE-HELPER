"""Both provider runners pin classification and retain incompatible bank evidence."""
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine.classification.catalog import active_catalog, load_catalog
from kaizen_components.reprose_engine.runners import claude_runner, codex_runner


class ContentRunnerIdentityTests(unittest.TestCase):
    def test_both_providers_hold_snapshot_during_span_authoring(self):
        files = dict(load_catalog().files)
        files["cpp/encoding.toml"] += "\n# Runner snapshot fixture.\n"
        selected = load_catalog(files=files)
        for runner_class in (claude_runner.ClaudeRunner, codex_runner.CodexRunner):
            runner = runner_class.__new__(runner_class)
            runner.campaign_root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
            runner.authoring_mode = "span"
            module = sys.modules[runner_class._solve.__module__]
            authority = SimpleNamespace(campaign=SimpleNamespace(content_catalog=selected))
            with patch.object(module, "FileAssessment", return_value=authority), patch.object(
                module, "solve_by_span", side_effect=lambda *_: active_catalog().digest,
            ):
                self.assertEqual(runner._solve({}, "fixture", lambda _: None), selected.digest)
        self.assertNotEqual(active_catalog().digest, selected.digest)

    def test_bad_assignment_is_refused_before_either_provider_call(self):
        for runner_class in (claude_runner.ClaudeRunner, codex_runner.CodexRunner):
            runner = runner_class.__new__(runner_class)
            runner.campaign_root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
            runner.authoring_mode = "span"
            module = sys.modules[runner_class._solve.__module__]
            with patch.object(module, "FileAssessment", side_effect=ValueError("mismatched assignment")), patch.object(
                module, "solve_by_span",
            ) as author:
                with self.assertRaisesRegex(ValueError, "mismatched"):
                    runner._solve({}, "fixture", lambda _: None)
            author.assert_not_called()

    def test_bank_identity_change_retains_exact_history(self):
        module = sys.modules[claude_runner.solve_by_span.__module__]
        with tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) as temporary:
            root = Path(temporary)
            first = module.SpanBank(root, "file.md", "a" * 64, ["span"], content_identity="old")
            first.accept("span", "Saved text")
            saved = first.path.read_bytes()
            changed = module.SpanBank(root, "file.md", "a" * 64, ["span"], content_identity="new")
            self.assertEqual(changed.accepted, {})
            changed.accept("span", "Current text")
            self.assertEqual((root/"spans/history"/(sha256(saved).hexdigest()+".json")).read_bytes(), saved)
            current = changed.path.read_bytes()
            source_changed = module.SpanBank(root, "file.md", "b" * 64, ["span"], content_identity="new")
            self.assertEqual(source_changed.accepted, {})
            source_changed.accept("span", "Updated source")
            self.assertEqual((root/"spans/history"/(sha256(current).hexdigest()+".json")).read_bytes(), current)
        self.assertFalse(root.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.reprose_engine.runners.codex_runner",
    ],
}


if __name__ == "__main__":
    unittest.main()
