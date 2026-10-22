"""The HEAD reader in process over scratch git repositories: head reads HEAD and its ref from the .git folder without
starting git, contains asks git for a commit, and record and recorded keep the commit a Kaizen folder last saw."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from kaizen_components import project_head
from tests.project_fixture import ScratchRoots, scratch_base


class HeadChecks(unittest.TestCase):
    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "head-"))
        self.code = self.roots.code_folder("app")

    def rev_parse(self, folder) -> str:
        return self.roots.git(folder, "rev-parse", "HEAD")

    def test_head_reads_a_branch_a_detached_head_and_a_ref_only_in_packed_refs(self):
        self.assertEqual(project_head.head(self.code), (self.rev_parse(self.code), None))
        self.roots.git(self.code, "checkout", "--quiet", "--detach")
        self.assertEqual(project_head.head(self.code), (self.rev_parse(self.code), None))
        self.roots.git(self.code, "checkout", "--quiet", "main")
        self.roots.git(self.code, "pack-refs", "--all", "--prune")
        self.assertFalse((self.code / ".git" / "refs" / "heads" / "main").exists())
        self.assertEqual(project_head.head(self.code), (self.rev_parse(self.code), None))

    def test_head_reads_a_worktree_whose_git_entry_is_a_gitdir_file(self):
        worktree = self.roots.devroot / "app_side"
        self.roots.git(self.code, "worktree", "add", "--quiet", "-b", "side", str(worktree))
        self.assertTrue((worktree / ".git").is_file())
        self.assertEqual(project_head.head(worktree), (self.rev_parse(worktree), None))

    def test_head_answers_none_for_an_unborn_branch_and_a_folder_without_git(self):
        unborn = self.roots.devroot / "unborn"
        unborn.mkdir()
        self.roots.git(unborn, "init", "--quiet", "--initial-branch=main")
        plain = self.roots.code_folder("plain", git=False)
        for folder in (unborn, plain):
            with self.subTest(folder=folder.name):
                self.assertEqual(project_head.head(folder), (None, None))

    def test_head_starts_no_process(self):
        expected = self.rev_parse(self.code)
        with patch.object(project_head.subprocess, "run") as run:
            self.assertEqual(project_head.head(self.code), (expected, None))
        run.assert_not_called()

    def test_a_reftable_repository_starts_git_only_after_its_table_list_changes(self):
        folder = self.roots.devroot / "tables"
        folder.mkdir()
        self.roots.git(folder, "init", "--quiet", "--initial-branch=main", "--ref-format=reftable")
        (folder / "app.py").write_bytes(b"print('tables')\n")
        self.roots.git(folder, "add", "app.py")
        self.roots.git(folder, "commit", "--quiet", "-m", "first")
        first = self.rev_parse(folder)
        commit, stamp = project_head.head(folder)
        self.assertEqual(commit, first)
        self.assertIsNotNone(stamp)
        with patch.object(project_head.subprocess, "run") as run:
            self.assertEqual(project_head.head(folder, stamp, first), (first, stamp))
        run.assert_not_called()
        (folder / "app.py").write_bytes(b"print('second')\n")
        self.roots.git(folder, "commit", "--quiet", "-am", "second")
        with patch.object(project_head.subprocess, "run", wraps=project_head.subprocess.run) as run:
            commit, moved = project_head.head(folder, stamp, first)
        self.assertEqual((commit, run.call_count), (self.rev_parse(folder), 1))
        self.assertNotEqual(moved, stamp)

    def test_contains_asks_git_for_a_commit(self):
        commit = self.rev_parse(self.code)
        self.assertTrue(project_head.contains(self.code, commit))
        self.assertFalse(project_head.contains(self.code, "0" * 40))
        with patch.object(project_head.subprocess, "run", side_effect=FileNotFoundError("git")):
            self.assertFalse(project_head.contains(self.code, commit))

    def test_record_and_recorded_round_trip_the_commit_and_stamp_as_lf_bytes(self):
        data = self.roots.projects / "Kaizen_app"
        data.mkdir()
        commit = self.rev_parse(self.code)
        self.assertEqual(project_head.recorded(data), (None, None))
        project_head.record(data, commit, "120:1700000000000000000")
        self.assertEqual(project_head.recorded(data), (commit, "120:1700000000000000000"))
        self.assertEqual((data / project_head.RECORDED_COMMIT).read_bytes(),
                         f"{commit}\n120:1700000000000000000\n".encode("ascii"))
        project_head.record(data, commit)
        self.assertEqual(project_head.recorded(data), (commit, None))
        self.assertEqual((data / project_head.RECORDED_COMMIT).read_bytes(), f"{commit}\n".encode("ascii"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.project_head"],
}


if __name__ == "__main__":
    unittest.main()
