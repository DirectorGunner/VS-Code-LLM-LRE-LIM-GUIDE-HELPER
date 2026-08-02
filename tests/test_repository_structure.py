"""Fresh clones retain public directory shells while their contents stay local."""

from __future__ import annotations

import unittest
from pathlib import Path

from kaizen_components.markdown_exports import stub_for
from tests._harness import REPO_ROOT


AI_SHELLS = ("db", "generation", "runtime", "support_scripts_work", "work")
CHILD_IGNORE_RULES = ("*", "*/", "!.gitignore")


def _rules(path: Path) -> tuple[str, ...]:
    return tuple(path.read_text(encoding="utf-8").splitlines())


class RepositoryStructureTest(unittest.TestCase):
    def test_ai_parent_exposes_only_structural_ignore_files(self):
        expected = {"!.gitignore"}
        for name in AI_SHELLS:
            expected.update((f"!{name}/", f"!{name}/.gitignore"))

        actual = {rule for rule in _rules(REPO_ROOT / "AI" / ".gitignore") if rule.startswith("!")}
        self.assertEqual(actual, expected)

    def test_ai_shells_ignore_everything_except_their_structural_file(self):
        for name in AI_SHELLS:
            with self.subTest(name=name):
                self.assertEqual(_rules(REPO_ROOT / "AI" / name / ".gitignore"), CHILD_IGNORE_RULES)

    def test_user_parent_exposes_current_layout_only(self):
        expected = {
            "!.gitignore",
            "!README.md",
            "!files/",
            "!files/.gitignore",
            "!plans/",
            "!plans/.gitignore",
        }
        actual = {rule for rule in _rules(REPO_ROOT / "user" / ".gitignore") if rule.startswith("!")}
        self.assertEqual(actual, expected)

    def test_user_shells_ignore_everything_except_their_structural_file(self):
        for name in ("files", "plans"):
            with self.subTest(name=name):
                self.assertEqual(_rules(REPO_ROOT / "user" / name / ".gitignore"), CHILD_IGNORE_RULES)

    def test_private_eval_research_stays_out_of_the_public_surface(self):
        self.assertEqual(_rules(REPO_ROOT / "evals" / ".gitignore"), ("model-candidates.json",))
        self.assertFalse((REPO_ROOT / "evals" / "model-candidates.json").exists())

    def test_public_gotcha_surface_is_only_the_default_stub(self):
        actual = (REPO_ROOT / "evals" / "GOTCHA.md").read_text(encoding="utf-8")
        self.assertEqual(actual, stub_for("GOTCHA.md"))
