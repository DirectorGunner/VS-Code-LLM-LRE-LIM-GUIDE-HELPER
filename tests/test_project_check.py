"""The per-command project check, run through the real kaizen.py as a child process over scratch roots
(tests/project_fixture.py): a HEAD that moved within its history is accepted after one git start, a code folder that is
no longer the project and a Kaizen folder missing a required folder are refused, and a renamed code folder renames its
Kaizen folder unless a process works in that folder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from kaizen_components import project_head, project_selection
from tests.project_fixture import FLAGS, ScratchRoots, scratch_base

ON_WINDOWS = os.name == "nt"
WINDOWS_ONLY = "only Windows refuses to rename a folder that holds a process's working directory"


def files(folder: Path) -> dict[str, bytes]:
    """Every file below a folder and its bytes."""

    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


class PerCommandChecks(unittest.TestCase):
    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "check-"))
        self.records = 0

    def initialized(self, git: bool = True) -> tuple[Path, Path]:
        """A registered project named app: the scratch tool root reconciled, the code folder made, and initialize run
        in it."""

        self.roots.reconcile()
        code = self.roots.code_folder("app", git=git)
        answer, exit_code = self.roots.run(code, "manage", "projects", "initialize")
        self.assertEqual((answer.get("status"), answer.get("outcome"), exit_code), ("OK", "registered", 0), answer)
        return code, self.roots.projects / answer["data_root"]

    def accepted(self, cwd: Path) -> list[str]:
        """harness status from cwd through the git start probe, which must answer OK; the git commands it started."""

        self.records += 1
        record = self.roots.base / f"git_starts_{self.records}.txt"
        answer, exit_code = self.roots.run(cwd, "manage", "harness", "status", git_starts=record)
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        return record.read_text(encoding="utf-8").splitlines() if record.exists() else []

    def refused(self, cwd: Path, code: str, **fields: str) -> dict:
        answer, exit_code = self.roots.run(cwd, "manage", "harness", "status")
        self.assertEqual((answer.get("code"), exit_code), (code, 2), answer)
        for key, value in fields.items():
            self.assertEqual(answer.get(key), value, key)
        self.assertTrue(answer.get("required_action"))
        return answer

    def test_a_command_with_nothing_moved_starts_no_git_process(self):
        code, data = self.initialized()
        for cwd in (code, data):
            with self.subTest(cwd=cwd.name):
                self.assertEqual(self.accepted(cwd), [])

    def test_a_commit_a_branch_switch_and_a_reset_each_start_git_once_on_the_next_command(self):
        code, data = self.initialized()
        (code / "app.py").write_bytes(b"print('second')\n")
        for move, arguments in (("commit", ("commit", "--quiet", "-am", "second")),
                                ("branch switch", ("switch", "--quiet", "-c", "side", "HEAD~1")),
                                ("reset", ("reset", "--quiet", "--hard", "main"))):
            with self.subTest(move=move):
                self.roots.git(code, *arguments)
                starts = self.accepted(code)
                self.assertEqual(len(starts), 1, starts)
                self.assertIn(" cat-file ", starts[0])
                self.assertEqual(project_head.recorded(data)[0], self.roots.git(code, "rev-parse", "HEAD"))
                self.assertEqual(self.accepted(code), [])

    def test_a_history_reset_to_an_orphan_commit_is_refused(self):
        code, data = self.initialized()
        recorded = project_head.recorded(data)[0]
        for arguments in (("checkout", "--quiet", "--orphan", "fresh"), ("commit", "--quiet", "-m", "orphan root"),
                          ("branch", "--quiet", "-D", "main"), ("reflog", "expire", "--expire=now", "--all"),
                          ("gc", "--quiet", "--prune=now")):
            self.roots.git(code, *arguments)
        with self.assertRaises(AssertionError):
            self.roots.git(code, "cat-file", "-e", f"{recorded}^{{commit}}")
        self.refused(code, "DENIED_PROJECT_MISMATCH", project="app", data_root=data.name, differs="recorded_commit")

    def test_a_clone_on_another_branch_and_a_copy_holding_the_recorded_commit_are_accepted_with_their_identity(self):
        code, data = self.initialized()
        self.roots.git(code, "switch", "--quiet", "-c", "side")
        (code / "app.py").write_bytes(b"print('side')\n")
        self.roots.git(code, "commit", "--quiet", "-am", "side")
        self.roots.git(code, "switch", "--quiet", "main")
        clone, copy = self.roots.base / "app_clone", self.roots.base / "app_copy"
        self.roots.git(self.roots.base, "clone", "--quiet", "--branch", "side", str(code), str(clone))
        # A move to another volume is a copy and a delete, so a copy stands in for it.
        shutil.copytree(code, copy)
        export = self.roots.tool / "runtime" / "projects.json"
        for label, replacement in (("clone", clone), ("copy", copy)):
            with self.subTest(replacement=label):
                os.rename(code, self.roots.base / f"app_before_{label}")
                os.rename(replacement, code)
                self.assertEqual(len(self.accepted(code)), 1)
                pointer = json.loads(export.read_text(encoding="utf-8"))["projects"][0]
                self.assertEqual(pointer["identity"], project_selection.identity(code))
                self.assertEqual(project_head.recorded(data)[0], self.roots.git(code, "rev-parse", "HEAD"))

    def test_a_removed_git_folder_is_refused(self):
        code, data = self.initialized()
        os.rename(code / ".git", self.roots.base / "git_aside")
        self.refused(code, "DENIED_PROJECT_MISMATCH", project="app", data_root=data.name, differs="recorded_commit")

    def test_a_git_less_folder_replaced_by_a_new_folder_of_the_same_name_is_refused(self):
        code, data = self.initialized(git=False)
        former = project_selection.identity(code)
        replacement = self.roots.code_folder("app_replacement", git=False)
        shutil.rmtree(code)
        os.rename(replacement, code)
        self.assertNotEqual(project_selection.identity(code), former)
        self.refused(code, "DENIED_PROJECT_MISMATCH", project="app", data_root=data.name, differs="identity")

    def test_a_missing_work_db_or_docs_folder_is_refused_by_name(self):
        code, data = self.initialized()
        for name in ("work", "db", "docs"):
            with self.subTest(folder=name):
                aside = self.roots.base / f"{name}_aside"
                os.rename(data / name, aside)
                try:
                    answer = self.refused(code, "DENIED_PROJECT_FOLDERS_MISSING", data_root=data.name)
                    self.assertEqual(answer.get("missing"), [name])
                finally:
                    os.rename(aside, data / name)
        self.accepted(code)

    def test_a_renamed_code_folder_is_followed_from_the_code_folder(self):
        code, data = self.initialized()
        renamed = self.roots.devroot / "web"
        os.rename(code, renamed)
        self.accepted(renamed)
        moved = self.roots.projects / "Kaizen_web"
        self.assertEqual((data.exists(), moved.is_dir()), (False, True))
        claude = json.loads((moved / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(claude["permissions"]["additionalDirectories"], [str(renamed)])
        self.assertIn(f"writable_roots = ['{renamed}']", (moved / ".codex" / "config.toml").read_text(encoding="utf-8"))
        export = json.loads((self.roots.tool / "runtime" / "projects.json").read_text(encoding="utf-8"))
        self.assertEqual([(row["project"], row["data_root"]) for row in export["projects"]], [("web", "Kaizen_web")])

    def test_a_code_folder_renamed_onto_the_name_of_a_project_whose_code_folder_is_gone_keeps_its_project(self):
        self.roots.reconcile()
        app, web = self.roots.code_folder("app"), self.roots.code_folder("web")
        # A commit of app's own, so the commit its Kaizen folder records cannot exist in web's repository.
        (app / "app.py").write_bytes(b"print('app')\n")
        self.roots.git(app, "commit", "--quiet", "-am", "app")
        for code in (app, web):
            answer, exit_code = self.roots.run(code, "manage", "projects", "initialize")
            self.assertEqual((answer.get("outcome"), exit_code), ("registered", 0), answer)
        os.rename(app, self.roots.base / "app_gone")
        os.rename(web, app)
        self.accepted(app)
        export = json.loads((self.roots.tool / "runtime" / "projects.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted((row["project"], row["data_root"]) for row in export["projects"]),
                         [("app", "Kaizen_app"), ("app", "Kaizen_app_2")])
        self.assertEqual(((self.roots.projects / "Kaizen_web").exists(),
                          (self.roots.projects / "Kaizen_app_2").is_dir()), (False, True))
        self.refused(self.roots.projects / "Kaizen_app", "DENIED_PROJECT_MISMATCH", project="app",
                     data_root="Kaizen_app", differs="recorded_commit")

    @unittest.skipUnless(ON_WINDOWS, WINDOWS_ONLY)
    def test_a_rename_run_from_the_kaizen_folder_is_refused_as_busy_and_changes_nothing(self):
        code, data = self.initialized()
        renamed = self.roots.devroot / "web"
        os.rename(code, renamed)
        export = self.roots.tool / "runtime" / "projects.json"
        before = files(self.roots.projects), export.read_bytes()
        self.refused(data, "DENIED_PROJECT_DATA_ROOT_BUSY", project="web", data_root=data.name)
        self.assertEqual((files(self.roots.projects), export.read_bytes()), before)

    @unittest.skipUnless(ON_WINDOWS, WINDOWS_ONLY)
    def test_a_rename_is_refused_while_another_process_works_in_the_kaizen_folder_and_completes_after_it_exits(self):
        code, data = self.initialized()
        renamed = self.roots.devroot / "web"
        os.rename(code, renamed)
        # Python reading its program from a pipe keeps its working directory until the pipe closes.
        holder = subprocess.Popen([sys.executable, "-B"], cwd=str(data), stdin=subprocess.PIPE, creationflags=FLAGS)
        try:
            self.refused(renamed, "DENIED_PROJECT_DATA_ROOT_BUSY", project="web", data_root=data.name)
            self.assertTrue(data.is_dir())
        finally:
            holder.stdin.close()
            holder.wait(timeout=60)
        self.accepted(renamed)
        self.assertEqual((data.exists(), (self.roots.projects / "Kaizen_web").is_dir()), (False, True))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.project_check"],
}


if __name__ == "__main__":
    unittest.main()
