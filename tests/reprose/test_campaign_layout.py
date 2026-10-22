"""The campaign layout: one ID names a campaign-files folder and a work folder, and each maps to the other.

The campaign root binding and the Claude runner accept a location only below the campaign work anchor.
"""

from __future__ import annotations

from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine import campaign_layout, campaign_root
from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.reprose_engine.database.connection import database_path
from kaizen_components.reprose_engine.runners import claude_runner
from kaizen_components.workspace_allocation import WorkContainmentError
from tests.reprose import campaign_fixture

NOW = datetime(2026, 9, 28, 0, 0, tzinfo=timezone.utc)
FIRST = "202609280000_alpha_beta_gamma"
SECOND = "202609280001_alpha_beta_gamma"


def entries(folder: Path) -> dict[str, tuple[str, int]]:
    """Every entry below folder with its size ("dir" for a folder) and modification time."""

    return {path.relative_to(folder).as_posix(): ("dir" if path.is_dir() else str(path.stat().st_size), path.stat().st_mtime_ns)
            for path in folder.rglob("*")}


class LayoutFixture(unittest.TestCase):
    """Both anchors inside this test's temporary directory."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.campaigns = self.base / "generation" / "reprose" / "campaigns"
        self.work = self.base / "work"
        self.work.mkdir()
        for name, value in (("CAMPAIGNS_ROOT", self.campaigns), ("WORK_ROOT", self.work)):
            patcher = patch.object(campaign_layout, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class MappingChecks(LayoutFixture):
    def test_each_folder_maps_to_the_other(self) -> None:
        pair = (self.campaigns / FIRST, self.work / FIRST)
        self.assertEqual(campaign_layout.pair(self.campaigns / FIRST), pair)
        self.assertEqual(campaign_layout.pair(self.work / FIRST), pair)

    def test_shards_map_below_both_anchors(self) -> None:
        pair = (self.campaigns / FIRST / "shard-1", self.work / FIRST / "shard-1")
        self.assertEqual(campaign_layout.pair(self.work / FIRST / "shard-1"), pair)
        self.assertEqual(campaign_layout.pair(self.campaigns / FIRST / "shard-1"), pair)
        self.assertEqual(campaign_layout.campaign_id(self.work / FIRST / "shard-1"), FIRST)

    def test_configuration_lives_in_the_campaign_files_folder(self) -> None:
        expected = self.campaigns / FIRST / "shard-0" / campaign_layout.CAMPAIGN_FILE
        self.assertEqual(campaign_layout.config_path(self.work / FIRST / "shard-0"), expected)
        self.assertEqual(campaign_layout.config_for(expected), expected)
        self.assertEqual(campaign_layout.config_for(self.work / FIRST / "shard-0" / "campaign.json"), expected)

    def test_a_path_below_neither_anchor_refuses(self) -> None:
        for location in (self.base / "elsewhere" / FIRST, self.campaigns, self.work, self.base):
            with self.subTest(location=location), self.assertRaisesRegex(campaign_layout.CampaignLayoutError, "outside every allocated folder of"):
                campaign_layout.pair(location)
        self.assertTrue(issubclass(campaign_layout.CampaignLayoutError, WorkContainmentError))

    def test_the_campaign_database_sits_at_the_data_root_of_the_campaigns_anchor(self) -> None:
        self.assertEqual(database_path(), self.base / "db" / "reprose.db")
        self.assertFalse((self.base / "db").exists())


class AllocationChecks(LayoutFixture):
    def test_one_name_is_claimed_in_both_anchors(self) -> None:
        allocated = campaign_layout.allocate_campaign_pair("alpha_beta_gamma", now=NOW)
        self.assertEqual(allocated.campaign_id, FIRST)
        self.assertEqual((allocated.campaign_folder, allocated.work_folder), (self.campaigns / FIRST, self.work / FIRST))
        self.assertTrue(allocated.campaign_folder.is_dir() and allocated.work_folder.is_dir())
        self.assertEqual(campaign_layout.require_campaign_folder(allocated.campaign_folder), allocated.campaign_folder)
        self.assertEqual(campaign_layout.require_work_folder(allocated.work_folder), allocated.work_folder)
        with self.assertRaises(WorkContainmentError):
            campaign_layout.require_campaign_folder(allocated.work_folder)
        with self.assertRaises(WorkContainmentError):
            campaign_layout.require_work_folder(allocated.campaign_folder)

    def test_an_invalid_name_refuses_before_any_folder_exists(self) -> None:
        for name in ("two_words", "Alpha_beta_gamma", "alpha_beta_gamma_delta_epsilon", "alpha-beta-gamma"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                campaign_layout.allocate_campaign_pair(name, now=NOW)
        self.assertFalse(self.campaigns.exists())
        self.assertEqual(list(self.work.iterdir()), [])

    def test_an_existing_campaign_files_folder_advances_the_minute(self) -> None:
        (self.campaigns / FIRST).mkdir(parents=True)
        allocated = campaign_layout.allocate_campaign_pair("alpha_beta_gamma", now=NOW)
        self.assertEqual(allocated.campaign_id, SECOND)
        self.assertFalse((self.work / FIRST).exists())

    def test_an_existing_work_folder_advances_the_minute_and_removes_the_half_made(self) -> None:
        (self.work / FIRST).mkdir()
        allocated = campaign_layout.allocate_campaign_pair("alpha_beta_gamma", now=NOW)
        self.assertEqual(allocated.campaign_id, SECOND)
        self.assertFalse((self.campaigns / FIRST).exists())
        self.assertEqual(sorted(path.name for path in self.campaigns.iterdir()), [SECOND])


class LoadingChecks(unittest.TestCase):
    def test_a_created_campaign_loads_from_either_folder_and_writes_nothing_under_its_campaign_files(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        base = Path(scratch.name).resolve()
        source = base / "source"
        source.mkdir()
        (source / "guide.md").write_text("# Guide\n\nThe widget stores one named value.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, base, source)
        folder, work = pair.campaign_folder, pair.work_folder
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["campaign.json", "manifest.json", "policy.json"])
        before = entries(folder)
        for value in (folder, work, folder / "campaign.json", work / "campaign.json"):
            with self.subTest(value=value):
                campaign = configuration.load_campaign(value)
                self.assertEqual((campaign.config_root, campaign.root), (folder, work))
                self.assertEqual((campaign.source_manifest, campaign.policy_path), (folder / "manifest.json", folder / "policy.json"))
                self.assertEqual(campaign.working_root, work / configuration.DEFAULT_WORKING_ROOT)
                self.assertEqual((campaign.raw["campaign_id"], campaign.source_root), (pair.campaign_id, source))
        self.assertEqual(entries(folder), before)


class WorkAnchorChecks(LayoutFixture):
    """A folder outside the campaign work anchor, beside it in the same scratch folder, refuses."""

    def setUp(self) -> None:
        super().setUp()
        self.pair = campaign_layout.allocate_campaign_pair("alpha_beta_gamma", now=NOW)
        self.outside = self.base / "outside"
        self.outside.mkdir()
        self.addCleanup(campaign_root.unbind)

    def test_a_bound_campaign_root_lies_below_the_campaign_work_anchor(self) -> None:
        self.assertEqual(campaign_root.bind(self.pair.work_folder), self.pair.work_folder)
        self.assertEqual(campaign_root.configuration_path(), self.pair.campaign_folder / "campaign.json")
        with self.assertRaises(campaign_root.CampaignRootError):
            campaign_root.bind(self.outside)

    def test_the_claude_runner_refuses_a_campaign_root_or_scratch_outside_the_campaign_work_anchor(self) -> None:
        scratch = self.pair.work_folder / "process" / "scratch" / "fixture"
        args = Namespace(scratch=str(scratch), usage_log=None, campaign_root=str(self.pair.work_folder),
                         stock_system_prompt=True)
        with patch.object(claude_runner, "resolve_runner", return_value=args), \
                patch.object(claude_runner, "resolve_claude", return_value=SimpleNamespace(path="claude")):
            runner = claude_runner.ClaudeRunner(args)
            self.assertEqual((runner.campaign_root, runner.scratch), (self.pair.work_folder, scratch))
            for field, value in (("campaign_root", self.outside), ("scratch", self.outside / "scratch")):
                with self.subTest(field=field), self.assertRaises(WorkContainmentError):
                    claude_runner.ClaudeRunner(Namespace(**{**vars(args), field: str(value)}))
        self.assertEqual(list(self.outside.iterdir()), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign_layout",
        "kaizen_components.reprose_engine.campaign_init",
        "kaizen_components.reprose_engine.campaign_root",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.workspace_allocation",
    ],
}


if __name__ == "__main__":
    unittest.main()
