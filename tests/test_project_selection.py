"""Project selection from the working directory and the KAIZEN and DEVROOT variables: the real kaizen.py run as a child
process over scratch roots (tests/project_fixture.py), and the selection's own reads in process."""

from __future__ import annotations

import hashlib
import os
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kaizen_components import project_selection
from tests.project_fixture import ScratchRoots, scratch_base


def tree(folder: Path) -> dict[str, str]:
    """Every entry below a folder: a folder as 'dir', a file as its SHA-256."""

    return {path.relative_to(folder).as_posix(): "dir" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*")}


class SelectionChecks(unittest.TestCase):
    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "selection-"))

    def status(self, cwd: Path, environment: dict[str, str] | None = None) -> tuple[dict, int]:
        return self.roots.run(cwd, "manage", "harness", "status", environment=environment)

    def refused(self, cwd: Path, code: str, **fields: str) -> dict:
        answer, exit_code = self.status(cwd)
        self.assertEqual((answer.get("code"), exit_code), (code, 2), answer)
        for key, value in fields.items():
            self.assertEqual(answer.get(key), value, key)
        self.assertTrue(answer.get("required_action"))
        return answer

    def initialized(self, name: str, git: bool = True) -> tuple[Path, Path]:
        """A registered project: the scratch tool root reconciled, a code folder made, and initialize run in it."""

        self.roots.reconcile()
        code = self.roots.code_folder(name, git=git)
        answer, exit_code = self.roots.run(code, "manage", "projects", "initialize")
        self.assertEqual((answer.get("status"), answer.get("outcome"), exit_code), ("OK", "registered", 0), answer)
        return code, self.roots.projects / answer["data_root"]

    def test_an_unresolved_variable_is_refused_naming_the_variable_and_the_reason(self):
        code = self.roots.code_folder("app", git=False)
        for changes, variable, reason in (({"KAIZEN": None}, "KAIZEN", "unset"),
                                          ({"KAIZEN": str(self.roots.base / "absent")}, "KAIZEN", "not_a_folder"),
                                          ({"DEVROOT": None}, "DEVROOT", "unset")):
            with self.subTest(variable=variable, reason=reason):
                answer, exit_code = self.status(code, self.roots.environment(**changes))
                self.assertEqual((answer.get("code"), answer.get("variable"), answer.get("reason"), exit_code),
                                 ("DENIED_PATH_VARIABLE_UNRESOLVED", variable, reason, 2), answer)

    def test_the_tool_root_selects_kaizen_without_devroot_and_without_reading_the_export(self):
        self.roots.reconcile()
        for cwd in (self.roots.tool, self.roots.tool / "docs"):
            for environment in (self.roots.environment(), self.roots.environment(DEVROOT=None)):
                with self.subTest(cwd=cwd.name, devroot="DEVROOT" in environment):
                    answer, exit_code = self.status(cwd, environment)
                    self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
                    self.assertIn("projects_missing", answer)
        self.assertFalse((self.roots.tool / "runtime" / "projects.json").exists())
        with patch.object(project_selection, "read_pointers", side_effect=AssertionError("export read")), \
                patch.object(project_selection, "read_database_pointers", side_effect=AssertionError("database read")):
            selected = project_selection.select(self.roots.tool / "docs", self.roots.environment(DEVROOT=None))
        self.assertEqual((selected.kind, selected.data_root, selected.source_root),
                         ("kaizen", self.roots.tool, self.roots.tool))

    def test_a_folder_outside_the_allowed_locations_is_refused(self):
        outside = self.roots.base / "outside"
        loose = self.roots.projects / "loose"
        for folder in (outside, loose):
            folder.mkdir()
        for cwd in (outside, self.roots.devroot, self.roots.projects, loose):
            with self.subTest(cwd=cwd.name):
                self.refused(cwd, "DENIED_PROJECT_OUTSIDE")

    def test_an_uninitialized_code_folder_is_refused_and_nothing_is_created(self):
        code = self.roots.code_folder("app")
        (code / "src").mkdir()
        before = tree(self.roots.base)
        self.refused(code / "src", "DENIED_PROJECT_UNINITIALIZED", project="app", data_root="Kaizen_app")
        self.assertEqual(tree(self.roots.base), before)

    def test_an_unregistered_kaizen_folder_is_refused_and_left_unchanged(self):
        self.roots.reconcile()
        folder = self.roots.projects / "Kaizen_app"
        folder.mkdir()
        (folder / "note.md").write_bytes(b"no pointer names this folder\n")
        before = tree(folder)
        self.refused(folder, "DENIED_PROJECT_UNREGISTERED", data_root="Kaizen_app")
        self.assertEqual(tree(folder), before)

    def test_a_registered_project_is_selected_from_its_code_folder_at_any_depth_and_from_its_kaizen_folder(self):
        code, data = self.initialized("app")
        nested = code / "src" / "deep"
        nested.mkdir(parents=True)
        answers = []
        for cwd in (code, nested, data, data / "docs"):
            with self.subTest(cwd=cwd.name):
                answer, exit_code = self.status(cwd)
                self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
                self.assertNotIn("projects_missing", answer)
                answers.append(answer)
        self.assertTrue(all(answer == answers[0] for answer in answers), answers)

    def test_a_code_folder_whose_identity_matches_a_pointer_of_another_name_is_a_rename(self):
        code, data = self.initialized("app", git=False)
        renamed = self.roots.devroot / "web"
        os.rename(code, renamed)
        selected = project_selection.select(renamed, self.roots.environment())
        self.assertEqual((selected.state, selected.source_root, selected.data_root.name, selected.pointer["project"]),
                         ("rename", renamed, "Kaizen_web", "app"))
        self.assertTrue(data.is_dir())

    def test_a_kaizen_folder_whose_code_folder_is_gone_is_refused(self):
        code, data = self.initialized("app", git=False)
        shutil.rmtree(code)
        self.refused(data, "DENIED_PROJECT_FOLDER_MISSING", project="app", data_root="Kaizen_app")

    def test_a_taken_kaizen_folder_name_gives_the_next_suffix(self):
        (self.roots.projects / "Kaizen_app").mkdir()
        pointers = [{"project": "web", "data_root": "Kaizen_app", "identity": "1:1"}]
        self.assertEqual(project_selection.free_data_root(self.roots.devroot, "app", pointers).name, "Kaizen_app_2")
        (self.roots.projects / "Kaizen_app_2").mkdir()
        self.assertEqual(project_selection.free_data_root(self.roots.devroot, "app", pointers).name, "Kaizen_app_3")

    def test_an_unregistered_kaizen_folder_is_left_alone_while_its_project_takes_the_next_suffix(self):
        orphan = self.roots.projects / "Kaizen_app"
        orphan.mkdir()
        (orphan / "note.md").write_bytes(b"no pointer names this folder\n")
        before = tree(orphan)
        code, data = self.initialized("app")
        self.assertEqual(data.name, "Kaizen_app_2")
        self.assertEqual(tree(orphan), before)
        answer, exit_code = self.status(code)
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)

    def test_a_command_from_a_project_writes_only_the_project_database(self):
        code, data = self.initialized("app", git=False)
        answer, exit_code = self.roots.run(code, "scope", "plan", "create", "--initialize", "write_check_work")
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        self.assertTrue((data / answer["work_path"]).is_dir())
        project, _ = self.status(code)
        kaizen, _ = self.status(self.roots.tool)
        self.assertEqual((project.get("work_allocations_unbound"), kaizen.get("work_allocations_unbound")), (1, 0))

    def test_a_command_whose_export_entry_matches_opens_no_database(self):
        code, data = self.initialized("app")
        with patch.object(project_selection.sqlite3, "connect", side_effect=AssertionError("database opened")):
            for cwd in (code, data):
                with self.subTest(cwd=cwd.name):
                    selected = project_selection.select(cwd, self.roots.environment())
                    self.assertEqual((selected.state, selected.source_root, selected.data_root),
                                     ("ready", code, data))

    def test_a_volume_without_file_indexes_identifies_a_folder_by_its_creation_time(self):
        reported = SimpleNamespace(st_ino=0, st_dev=7, st_birthtime_ns=123456789)
        with patch.object(project_selection.os, "stat", return_value=reported):
            self.assertEqual(project_selection.identity(Path("folder")), "7:b123456789")

    def test_a_volume_without_file_indexes_or_creation_times_gives_every_folder_one_identity(self):
        reported = SimpleNamespace(st_ino=0, st_dev=7)
        with patch.object(project_selection.os, "stat", return_value=reported):
            self.assertEqual([project_selection.identity(Path(name)) for name in ("first", "second")], ["7:b0", "7:b0"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.project_selection"],
}


if __name__ == "__main__":
    unittest.main()
