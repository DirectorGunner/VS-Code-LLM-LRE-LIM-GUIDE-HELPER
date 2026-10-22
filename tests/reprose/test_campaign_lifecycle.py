"""Create, rename and delete reprose campaigns through manage engines reprose, and the succession supervisor's creation
through the same function.

Both anchors, the campaign database and discovery sit in the test's scratch folder, the delete question reads a
patched stdin, and the supervisor never reaches a controller join. After a rename, the listing, search, command
answers, the campaign status helper, the discovery data the monitor window reads, the monitor's progress snapshot and
subtitle, and supervision all show the new name with the same ID and folders; no window opens. The campaign roots, the
source root and a project's data root are checked in test_campaign_roots.py with the same fixture.
"""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
import unittest

from tests.reprose.campaign_lifecycle_support import NAME, RENAMED, CampaignCommandFixture, files, write
from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.reprose_engine import campaign_init, campaign_layout
from kaizen_components.reprose_engine.controllers import succession
from kaizen_components.reprose_engine.database import controllers, records
from kaizen_components.reprose_engine.monitor import campaign_discovery
from kaizen_components.reprose_engine.monitor import group_progress, monitor_projection, progress_reader
from kaizen_components.savmi import parser

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.manage.engine_service",
        "kaizen_components.reprose_engine.campaign_init",
        "kaizen_components.reprose_engine.campaign_layout",
        "kaizen_components.reprose_engine.campaign.campaign_commands",
        "kaizen_components.reprose_engine.controllers.succession",
        "kaizen_components.reprose_engine.database.campaigns",
        "kaizen_components.reprose_engine.monitor.campaign_discovery",
        "kaizen_components.reprose_engine.monitor.group_progress",
        "kaizen_components.reprose_engine.monitor.monitor_projection",
        "kaizen_components.reprose_engine.monitor.progress_reader",
        "kaizen_components.savmi.parser",
        "kaizen_components.savmi.contract",
    ],
}


def renames(identifier: str) -> list[tuple[str, str]]:
    """The names and previous names of every rename one campaign recorded, oldest first."""

    events = records.recent_events(identifier, kinds=("campaign-renamed",), limit=50)
    return [(event["detail"]["name"], event["detail"]["previous_name"]) for event in reversed(events)]


class CreateChecks(CampaignCommandFixture):
    def test_create_writes_both_folders_and_one_campaign_row(self) -> None:
        answer = self.create()
        identifier = answer["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        self.assertEqual((answer["status"], answer["name"], answer["skill"], answer["markdown_files"]),
                         ("CREATED", NAME, "fixture", 2))
        self.assertTrue(identifier.endswith("_" + NAME), identifier)
        self.assertEqual((answer["campaign_folder"], answer["work_folder"]),
                         (paths.stored_path(pair.campaign_folder), paths.stored_path(pair.work_folder)))
        self.assertTrue(answer["campaign_folder"].endswith("generation/reprose/campaigns/" + identifier))
        self.assertFalse(Path(answer["work_folder"]).is_absolute())
        self.assertEqual(sorted(path.name for path in pair.campaign_folder.iterdir()),
                         ["campaign.json", "manifest.json", "policy.json"])
        self.assertEqual(sorted(path.relative_to(pair.work_folder).as_posix()
                                for path in pair.work_folder.rglob("*") if path.is_dir()),
                         ["working", "working/reports", "working/reports/content_templates"])
        stored = json.loads((pair.campaign_folder / "campaign.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["campaign_id"], identifier)
        self.assertEqual([(row["campaign_id"], row["name"], row["skill"], row["shards"], row["stage"])
                          for row in self.rows()], [(identifier, NAME, "fixture", None, "authoring")])

    def test_shards_lie_below_both_folders_under_one_id(self) -> None:
        answer = self.create(NAME, "--shards", "2", "--mode", "span")
        identifier = answer["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        self.assertEqual((answer["shards"], answer["authoring_mode"]), (2, "span"))
        for index in range(2):
            config = pair.campaign_folder / f"shard-{index}" / "campaign.json"
            self.assertEqual(json.loads(config.read_text(encoding="utf-8"))["campaign_id"], identifier)
            self.assertEqual([path.name for path in (pair.work_folder / f"shard-{index}").iterdir()], ["working"])
        self.assertEqual([(row["campaign_id"], row["shards"]) for row in self.rows()], [(identifier, 2)])

    def test_a_bad_name_mode_shard_count_or_input_refuses_before_any_folder_exists(self) -> None:
        source = str(self.source)
        cases = (
            ("DENIED_ENGINE_CAMPAIGN_NAME", ("--create_campaign", "Alpha_beta_gamma", "--input_dir", source)),
            ("DENIED_ENGINE_CAMPAIGN_NAME", ("--create_campaign", "alpha_beta", "--input_dir", source)),
            ("DENIED_ENGINE_MODE", ("--create_campaign", NAME, "--input_dir", source, "--mode", "lines")),
            ("DENIED_ENGINE_SHARDS", ("--create_campaign", NAME, "--input_dir", source, "--shards", "0")),
            ("DENIED_ENGINE_SHARDS", ("--create_campaign", NAME, "--input_dir", source, "--shards", "many")),
            ("DENIED_ENGINE_COMPANION", ("--create_campaign", NAME)),
            ("DENIED_ENGINE_INPUT", ("--create_campaign", NAME, "--input_dir", str(self.base / "absent"))),
            ("DENIED_ENGINE_INPUT", ("--create_campaign", NAME, "--input_dir", str(self.source / "guide.md"))),
        )
        for code, arguments in cases:
            with self.subTest(arguments=arguments):
                self.refused(code, *arguments)
                self.assertFalse(self.campaigns.exists())
                self.assertFalse(self.work.exists())
                self.assertEqual(self.rows(), [])

    def test_a_failure_after_allocation_removes_the_empty_pair_and_records_nothing(self) -> None:
        empty = self.base / "empty"
        empty.mkdir()
        self.refused("DENIED_ENGINE_CAMPAIGN", "--create_campaign", NAME, "--input_dir", str(empty))
        self.assertEqual((list(self.campaigns.iterdir()), list(self.work.iterdir())), ([], []))
        self.assertEqual(self.rows(), [])


class RenameChecks(CampaignCommandFixture):
    def test_rename_changes_the_row_name_and_no_file(self) -> None:
        created = self.create()
        identifier = created["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        before = (files(pair.campaign_folder), files(pair.work_folder))
        answer = self.invoke("--rename_campaign", identifier, RENAMED)
        self.assertEqual((answer["status"], answer["campaign_id"], answer["name"], answer["previous_name"]),
                         ("RENAMED", identifier, RENAMED, NAME))
        self.assertEqual((answer["campaign_folder"], answer["work_folder"]),
                         (created["campaign_folder"], created["work_folder"]))
        self.assertEqual((files(pair.campaign_folder), files(pair.work_folder)), before)
        self.assertEqual([(row["campaign_id"], row["name"], row["skill"]) for row in self.rows()],
                         [(identifier, RENAMED, "fixture")])
        self.assertEqual(renames(identifier), [(RENAMED, NAME)])

    def test_rename_refuses_an_unknown_id_a_bad_name_and_a_malformed_pair(self) -> None:
        identifier = self.create()["campaign_id"]
        rows = self.rows()
        self.refused("DENIED_ENGINE_CAMPAIGN", "--rename_campaign", "202601010000_" + NAME, RENAMED)
        self.refused("DENIED_ENGINE_CAMPAIGN", "--rename_campaign", "not-an-id", RENAMED)
        self.refused("DENIED_ENGINE_CAMPAIGN_NAME", "--rename_campaign", identifier, "Delta")
        for tokens in (["--rename_campaign", identifier], ["--rename_campaign", identifier, "--output_json"],
                       [f"--rename_campaign={identifier}", RENAMED], ["--rename_campaign", "", RENAMED]):
            with self.subTest(tokens=tokens):
                with self.assertRaises(KaizenDenied) as denied:
                    parser.parse(["manage", "engines", "reprose", *tokens])
                self.assertEqual(denied.exception.code, "DENIED_FLAG_VALUE_REQUIRED")
        self.assertEqual(self.rows(), rows)
        self.assertEqual(renames(identifier), [])

    def test_every_read_after_a_rename_shows_the_new_name_with_the_same_id_and_folders(self) -> None:
        created = self.create()
        identifier = created["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        self.invoke("--rename_campaign", identifier, RENAMED)
        shown = (identifier, RENAMED, created["campaign_folder"], created["work_folder"])
        listed = [entry for entry in self.invoke("--list_campaigns")["campaigns"] if entry["id"] == identifier]
        for entries in (listed, self.invoke("--search_campaigns", "delta")["campaigns"]):
            self.assertEqual([(entry["id"], entry["name"], entry["campaign_folder"], entry["work_folder"])
                              for entry in entries], [shown])
        for arguments in (("--shutdown", str(pair.work_folder)),
                          ("--recover_launches", str(pair.work_folder), "--dry_run")):
            with self.subTest(arguments=arguments):
                answer = self.invoke(*arguments)
                self.assertEqual((answer["campaign_id"], answer["name"]), (identifier, RENAMED))
        groups = [group for group in campaign_discovery.discover_groups().groups if group.identifier == identifier]
        self.assertEqual([(group.label, group.roots) for group in groups],
                         [(f"{RENAMED} ({identifier})", (pair.work_folder,))])
        status = self.helper("--campaign", str(pair.campaign_folder / "campaign.json"), "status")
        self.assertEqual((status["campaign_id"], status["registered"], status["manifest_count"]), (identifier, True, 2))
        inspection, _selected = self.supervise(pair.campaign_folder, dry_run=True)
        self.assertEqual(inspection["skills"][0]["names"], [RENAMED])
        result, selected = self.supervise(pair.campaign_folder)
        self.assertEqual(result["stop_reason"], "complete", result)
        self.assertEqual([(Path(event["campaign"]), event["name"]) for event in selected],
                         [(pair.campaign_folder, RENAMED)])

    def test_the_monitor_snapshot_and_subtitle_show_the_new_name_with_the_id(self) -> None:
        single = self.create()["campaign_id"]
        sharded = self.create("theta_iota_kappa", "--shards", "2")["campaign_id"]
        self.invoke("--rename_campaign", single, RENAMED)
        self.invoke("--rename_campaign", sharded, "lambda_mu_nu")
        snapshot = progress_reader.ProgressReader(campaign_layout.pair_for(single).work_folder, recent_limit=5).read()
        self.assertEqual((snapshot.campaign_id, snapshot.campaign_name), (single, RENAMED))
        self.assertEqual(monitor_projection.build_presentation(snapshot, {}, root_text="root").subtitle,
                         f"{RENAMED} ({single}) | root")
        work = campaign_layout.pair_for(sharded).work_folder
        group = group_progress.GroupReader((work / "shard-0", work / "shard-1"), recent_limit=5).read()
        self.assertEqual((group.campaign_id, group.campaign_name), (f"{sharded} (2 roots)", "lambda_mu_nu"))
        self.assertEqual(monitor_projection.build_presentation(group, {}, root_text="root").subtitle,
                         f"lambda_mu_nu ({sharded} (2 roots)) | root")


class DeleteChecks(CampaignCommandFixture):
    def test_any_answer_but_yes_keeps_the_campaign(self) -> None:
        created = self.create()
        identifier = created["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        count = len(files(pair.campaign_folder))
        for answer in ("no", "", "y", "yes please"):
            with self.subTest(answer=answer):
                result, prompt = self.delete(identifier, answer)
                assert isinstance(result, KaizenDenied)
                self.assertEqual(result.code, "DENIED_ENGINE_DELETE_NOT_CONFIRMED")
                for text in (identifier, NAME, created["campaign_folder"], created["work_folder"], f"{count} file(s)"):
                    self.assertIn(text, prompt)
                self.assertTrue((pair.campaign_folder / "campaign.json").is_file())
        self.assertEqual([row["campaign_id"] for row in self.rows()], [identifier])

    def test_yes_removes_only_the_campaign_files_and_its_row(self) -> None:
        identifier = self.create()["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        count = len(files(pair.campaign_folder))
        kept = (files(pair.work_folder), files(self.source))
        result, _prompt = self.delete(identifier, "yes")
        assert isinstance(result, dict)
        self.assertEqual((result["status"], result["campaign_id"], result["name"], result["files_removed"]),
                         ("DELETED", identifier, NAME, count))
        self.assertFalse(pair.campaign_folder.exists())
        self.assertEqual((files(pair.work_folder), files(self.source)), kept)
        self.assertEqual(self.rows(), [])
        self.assertNotIn(identifier, [entry["id"] for entry in self.invoke("--list_campaigns")["campaigns"]])
        self.refused("DENIED_ENGINE_CAMPAIGN", "--rename_campaign", identifier, RENAMED)
        self.refused("DENIED_ENGINE_CAMPAIGN", "--delete_campaign", identifier)

    def test_a_live_controller_or_a_source_inside_the_campaign_files_refuses_before_the_question(self) -> None:
        identifier = self.create(NAME, "--shards", "2")["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        controllers.join("fixture-controller", identifier, harness="codex", pid=os.getpid(), workers=1, shard=1)
        result, prompt = self.delete(identifier, "yes")
        assert isinstance(result, KaizenDenied)
        self.assertEqual((result.code, prompt), ("DENIED_ENGINE_CAMPAIGN_LIVE", ""))
        self.assertEqual([(row["controller_id"], row["shard"], row["state"]) for row in self.controllers()],
                         [("fixture-controller", 1, "running")])
        self.assertTrue((pair.campaign_folder / "shard-1" / "campaign.json").is_file())
        controllers.end("fixture-controller", "stopped")
        config = pair.campaign_folder / "shard-0" / "campaign.json"
        stored = json.loads(config.read_text(encoding="utf-8"))
        stored["source_root"] = paths.stored_path(pair.campaign_folder) + "/documents"
        write(config, json.dumps(stored))
        result, prompt = self.delete(identifier, "yes")
        assert isinstance(result, KaizenDenied)
        self.assertEqual((result.code, prompt), ("DENIED_ENGINE_CAMPAIGN_SOURCE", ""))
        self.assertTrue(config.is_file())
        self.assertEqual([row["campaign_id"] for row in self.rows()], [identifier])


class SupervisorCreationChecks(CampaignCommandFixture):
    def test_the_supervisor_and_the_create_flag_share_one_creation_function(self) -> None:
        for function in (succession.ensure_campaign, succession.supervise_campaigns):
            self.assertIs(inspect.signature(function).parameters["create_campaign"].default,
                          campaign_init.create_campaign)
        shared = self.patch(campaign_init, "create_campaign", side_effect=campaign_init.create_campaign)
        answer = self.create()
        shared.assert_called_once()
        self.assertEqual(shared.call_args.args[0], NAME)
        self.assertEqual(answer["name"], NAME)

    def test_a_missing_campaign_is_created_registered_and_then_selected(self) -> None:
        first = campaign_layout.pair_for(self.create()["campaign_id"]).campaign_folder
        write(self.staged / "manual-3-14" / "index.md", "# Index\n\nThe second skill has one page.\n")
        inspection, _selected = self.supervise(first, dry_run=True)
        self.assertEqual([(row["skill"], row["missing"]) for row in inspection["skills"]],
                         [("fixture", False), ("manual-3-14", True)])
        self.assertEqual([path.name for path in self.campaigns.iterdir()], [first.name])
        result, selected = self.supervise(first)
        self.assertEqual(result["stop_reason"], "complete", result)
        rows = [row for row in self.rows() if row["skill"] == "manual-3-14"]
        self.assertEqual([row["name"] for row in rows], ["reprose_manual_campaign"])
        pair = campaign_layout.pair_for(rows[0]["campaign_id"])
        self.assertTrue((pair.work_folder / "working").is_dir())
        self.assertFalse((pair.work_folder / "attempts").exists())
        self.assertEqual([(event["skill"], Path(event["campaign"]), event["name"], event["created"])
                          for event in selected],
                         [("fixture", first, NAME, False),
                          ("manual-3-14", pair.campaign_folder, "reprose_manual_campaign", True)])
        self.invoke("--rename_campaign", pair.campaign_id, "manual_reference_docs")
        result, selected = self.supervise(first)
        self.assertEqual(result["stop_reason"], "complete", result)
        self.assertEqual([(Path(event["campaign"]), event["name"], event["created"]) for event in selected],
                         [(first, NAME, False), (pair.campaign_folder, "manual_reference_docs", False)])
        self.assertEqual(sorted(path.name for path in self.campaigns.iterdir()),
                         sorted((first.name, pair.campaign_id)))
        self.assertEqual(sorted((row["skill"], row["name"]) for row in self.rows()),
                         [("fixture", NAME), ("manual-3-14", "manual_reference_docs")])
        self.assertEqual(renames(pair.campaign_id), [("manual_reference_docs", "reprose_manual_campaign")])

    def test_another_campaigns_root_stops_before_selection_with_its_required_action(self) -> None:
        first = campaign_layout.pair_for(self.create()["campaign_id"]).campaign_folder
        write(self.staged / "manual-3-14" / "index.md", "# Index\n\nThe second skill has one page.\n")
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        rows = self.rows()
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                result, selected = self.supervise(first, campaigns_root=elsewhere, dry_run=dry_run)
                self.assertEqual(result["stop_reason"], "campaigns-root-mismatch", result)
                self.assertEqual((result["campaigns_root"], result["campaigns_folder"]),
                                 (paths.shown_path(elsewhere), paths.shown_path(self.campaigns)))
                self.assertIn(f"--campaigns-root {result['campaigns_folder']}", result["required_action"])
                self.assertEqual(selected, [])
        self.assertEqual([path.name for path in self.campaigns.iterdir()], [first.name])
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertEqual(self.rows(), rows)


if __name__ == "__main__":
    unittest.main()
