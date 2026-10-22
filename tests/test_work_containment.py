"""The allocated-work check: every write location outside an allocated work folder refuses before any write."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kaizen_components import paths
from kaizen_components.workspace_allocation import WorkContainmentError, require_work_descendant

ALLOCATED = "202609280000_alpha_beta_gamma"


def make_link(link: Path, target: Path) -> bool:
    """Create a directory link at link, a junction on Windows and a symlink elsewhere; False when unsupported."""
    try:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(str(target), str(link), target_is_directory=True)
    except (AttributeError, ImportError, NotImplementedError, OSError, ValueError):
        return False
    return True


class RepositoryRootChecks(unittest.TestCase):
    """The real work root: these locations refuse by path alone, so nothing is created."""

    def test_repository_root_refuses(self) -> None:
        with self.assertRaises(WorkContainmentError):
            require_work_descendant(paths.TOOL_ROOT)

    def test_work_root_itself_refuses(self) -> None:
        with self.assertRaises(WorkContainmentError):
            require_work_descendant(paths.WORK_ROOT)


class AllocatedFolderChecks(unittest.TestCase):
    """A fake work root inside this test's temporary directory, so no case can write outside the run root."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.work = self.base / "work"
        self.allocated = self.work / ALLOCATED
        self.allocated.mkdir(parents=True)
        patcher = patch.object(paths, "WORK_ROOT", self.work)
        patcher.start()
        self.addCleanup(patcher.stop)

    def refuses(self, location: Path | str) -> None:
        with self.assertRaises(WorkContainmentError):
            require_work_descendant(location)

    def test_relative_path_refuses(self) -> None:
        self.refuses(Path("work") / ALLOCATED / "process")

    def test_parent_of_the_work_root_refuses(self) -> None:
        self.refuses(self.base)

    def test_work_root_itself_refuses(self) -> None:
        self.refuses(self.work)

    def test_unallocated_name_refuses(self) -> None:
        stray = self.work / "campaign"
        stray.mkdir()
        self.refuses(stray / "process")

    def test_allocated_name_that_was_never_made_refuses(self) -> None:
        self.refuses(self.work / "202609280001_alpha_beta_gamma" / "process")

    def test_another_drive_refuses(self) -> None:
        if not self.work.drive:
            self.skipTest("drive letters are a Windows construct")
        other = "Y:" if self.work.drive.upper() == "Z:" else "Z:"
        self.refuses(Path(other + "/") / "work" / ALLOCATED / "process")

    def test_link_beneath_an_allocated_folder_refuses(self) -> None:
        target = self.base / "elsewhere"
        target.mkdir()
        link = self.allocated / "linked"
        if not make_link(link, target):
            self.skipTest("this platform cannot create a directory link here")
        self.refuses(link / "process")

    def test_allocated_folder_passes(self) -> None:
        self.assertEqual(require_work_descendant(self.allocated), self.allocated)

    def test_path_beneath_an_allocated_folder_passes_without_creating_it(self) -> None:
        location = self.allocated / "campaign" / "process"
        self.assertEqual(require_work_descendant(location), location)
        self.assertFalse((self.allocated / "campaign").exists())

    def test_parent_segments_resolve_before_the_check(self) -> None:
        escaped = self.allocated / ".." / "campaign"
        self.refuses(escaped)
        inside = self.allocated / "campaign" / ".." / "process"
        self.assertEqual(require_work_descendant(inside), self.allocated / "process")


class CampaignsAnchorChecks(unittest.TestCase):
    """A named anchor replaces the work root; each anchor admits only its own allocated folders."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.work = self.base / "work"
        self.campaigns = self.base / "generation" / "reprose" / "campaigns"
        (self.work / ALLOCATED).mkdir(parents=True)
        (self.campaigns / ALLOCATED).mkdir(parents=True)
        patcher = patch.object(paths, "WORK_ROOT", self.work)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_allocated_campaign_folder_passes_against_its_anchor(self) -> None:
        location = self.campaigns / ALLOCATED / "shard-0"
        self.assertEqual(require_work_descendant(location, self.campaigns), location)

    def test_campaign_folder_refuses_against_the_default_work_anchor(self) -> None:
        with self.assertRaises(WorkContainmentError):
            require_work_descendant(self.campaigns / ALLOCATED)

    def test_work_folder_refuses_against_the_campaigns_anchor(self) -> None:
        with self.assertRaises(WorkContainmentError):
            require_work_descendant(self.work / ALLOCATED, self.campaigns)

    def test_campaigns_anchor_itself_refuses(self) -> None:
        with self.assertRaises(WorkContainmentError):
            require_work_descendant(self.campaigns, self.campaigns)

    def test_refusal_names_the_anchor_checked(self) -> None:
        with self.assertRaises(WorkContainmentError) as raised:
            require_work_descendant(self.campaigns / "202609280001_alpha_beta_gamma", self.campaigns)
        self.assertIn(f"outside every allocated folder of {paths.shown_path(self.campaigns)}", str(raised.exception))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.workspace_allocation"],
}


if __name__ == "__main__":
    unittest.main()
