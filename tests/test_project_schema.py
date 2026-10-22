"""manage database schema --projects through the real kaizen.py as a child process over scratch roots
(tests/project_fixture.py): run from the tool root it carries a regenerate or a check to every registered project, and
run from a project it is refused."""

from __future__ import annotations

import hashlib
import shutil
import unittest
from pathlib import Path
from typing import Any

from tests.project_fixture import ScratchRoots, scratch_base

PAGES = ("DB_SCHEMA_KAIZEN.md", "DB_SCHEMA_VECTOR.md")


def pages(data: Path) -> dict[str, str | None]:
    """Each schema page of a Kaizen folder as its SHA-256, None when absent."""

    return {page: hashlib.sha256((data / "docs" / page).read_bytes()).hexdigest()
            if (data / "docs" / page).is_file() else None for page in PAGES}


class ProjectSchemaChecks(unittest.TestCase):
    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "schema-"))
        self.roots.reconcile()
        self.code, self.data = {}, {}
        for name in ("alpha", "beta"):
            self.code[name] = self.roots.code_folder(name, git=False)
            self.data[name] = self.roots.projects / self.ok(self.code[name], "manage", "projects", "initialize")["data_root"]

    def ok(self, cwd: Path, *argv: str) -> dict[str, Any]:
        answer, exit_code = self.roots.run(cwd, *argv)
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        return answer

    def batch(self, action: str) -> dict[str, dict[str, Any]]:
        """schema with action and --projects from the tool root: each project's entry by project name."""

        answer = self.ok(self.roots.tool, "manage", "database", "schema", action, "--projects")
        return {entry["project"]: entry for entry in answer["projects"]}

    def test_regenerate_from_the_tool_root_writes_both_pages_in_every_kaizen_folder(self):
        for data in self.data.values():
            for page in PAGES:
                (data / "docs" / page).unlink()
        entries = self.batch("--regenerate")
        self.assertEqual(sorted(entries), ["alpha", "beta"])
        for name, entry in entries.items():
            with self.subTest(project=name):
                self.assertEqual((entry["reconcile"]["status"], entry["schema"]["status"]), ("OK", "OK"), entry)
                self.assertEqual(pages(self.data[name]), pages(self.roots.tool))

    def test_check_reports_a_page_changed_by_hand_as_drift_and_writes_nothing(self):
        page = self.data["alpha"] / "docs" / PAGES[0]
        page.write_bytes(page.read_bytes() + b"\nA line written by hand.\n")
        before = {name: pages(data) for name, data in self.data.items()}
        entries = self.batch("--check")
        self.assertEqual({name: (entry["schema"]["status"], entry["schema"]["drift"]) for name, entry in entries.items()},
                         {"alpha": ("OK", True), "beta": ("OK", False)})
        self.assertEqual({name: pages(data) for name, data in self.data.items()}, before)

    def test_a_project_whose_code_folder_is_gone_is_reported_missing_and_skipped(self):
        for page in PAGES:
            (self.data["beta"] / "docs" / page).unlink()
        shutil.rmtree(self.code["beta"])
        entries = self.batch("--regenerate")
        self.assertEqual(entries["beta"], {"project": "beta", "data_root": self.data["beta"].name,
                                           "missing": "folder_missing"})
        self.assertEqual(entries["alpha"]["schema"]["status"], "OK", entries["alpha"])
        self.assertEqual(pages(self.data["beta"]), dict.fromkeys(PAGES))

    def test_projects_run_from_a_project_is_refused(self):
        for cwd in (self.code["alpha"], self.data["alpha"]):
            with self.subTest(cwd=cwd.name):
                answer, exit_code = self.roots.run(cwd, "manage", "database", "schema", "--check", "--projects")
                self.assertEqual((answer.get("code"), exit_code), ("DENIED_SCHEMA_PROJECTS_KAIZEN_ONLY", 2), answer)
                self.assertTrue(answer.get("required_action"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.manage.reference_service"],
}


if __name__ == "__main__":
    unittest.main()
