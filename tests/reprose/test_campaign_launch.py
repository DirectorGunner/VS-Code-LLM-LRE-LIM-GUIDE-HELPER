"""Public launch routing, side-effect-free previews, and truthful controller outcomes."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture, test_settings
from kaizen_components import configuration_settings, paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.reprose_engine.provider_executable import ProviderExecutable
from kaizen_components.reprose_engine.controllers import harness_identity, launcher
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.savmi import catalogue
from kaizen_components.manage import command_doc
from kaizen_components.manage import engine_launch_service as launch_service
from kaizen_components.manage import engine_service
from kaizen_components.savmi import help_text
from kaizen_components.savmi import parser
from kaizen_components.savmi.contract import BOOLEAN_FLAGS, LEAVES, PAIR_FLAGS


LEAF = LEAVES[("manage", "engines", "reprose")]


class CampaignLaunchTests(unittest.TestCase):
    def setUp(self) -> None:
        base = test_settings.WORK_ROOT
        existed = base.exists()
        base.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(base.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="campaign launch ", dir=base)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.pair = campaign_fixture.allocate(self, self.root)
        self.campaign = self.pair.campaign_folder / "campaign.json"
        self.campaign.write_text("{}\n", encoding="utf-8")
        campaign_rows.register(self.pair.campaign_id, campaign_fixture.NAME, "fixture", None,
                               [(0, "fixture/guide.md", None)])
        self.tree = tomllib.loads(test_settings.CONFIGURATION)
        self.patch(configuration_settings, "document", side_effect=lambda: test_settings.fixture_document(self.tree))
        self.patch(catalogue, "pack_name", return_value="english")
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.detect = self.patch(harness_identity, "detect", return_value=SimpleNamespace(harness="codex", evidence="fixture lineage"))
        self.patch(launch_service.cooperative_loop, "load_or_drift", return_value=SimpleNamespace(raw={}))
        self.claude_executable = self.patch(launch_service, "resolve_claude", return_value=ProviderExecutable(
            str(self.root / "claude.exe"), "2.1.281", "native-install",
        ))

    def patch(self, target, name, **kwargs):
        replacement = patch.object(target, name, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def invoke(self, *arguments):
        invocation = parser.parse(["manage", "engines", "reprose", *arguments])
        assert isinstance(invocation, parser.Invocation)
        return engine_service._engine(invocation.leaf, invocation.leaf.verb, invocation.options)

    def join(self, *arguments):
        return self.invoke("--campaign", str(self.campaign), *arguments)

    def completed(self):
        return {"stop_reason": "complete", "controller_id": "codex-1", "files_claimed": 1, "files_completed": 1,
                "campaign_completed": 1, "campaign_total": 1}

    def files_outside_the_database(self):
        return {item.relative_to(self.root).as_posix(): item.read_bytes() for item in self.root.rglob("*")
                if item.is_file() and item.relative_to(self.root).parts[0] != "db"}

    def test_clean_ends_return_the_record_and_name_the_controller_and_its_claims(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        for record in (self.completed(), {**self.completed(), "stop_reason": "stop-requested"},
                       {**self.completed(), "stop_reason": "file-limit", "files_failed": 0}):
            with self.subTest(stop_reason=record["stop_reason"]):
                run.return_value = record
                result = self.join("--provider", "codex", "--output_json")
                self.assertEqual((result["stop_reason"], result["controller_id"]), (record["stop_reason"], "codex-1"))
                self.assertEqual(result["message"], f"controller codex-1 ended: {record['stop_reason']} after 1 "
                                                    "claim(s), 1 completed; campaign at 1/1")

    def test_explicit_provider_routes_foreground_independently_of_invoker(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign", return_value=self.completed())
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                result = self.join("--provider", provider, "--workers", "2", "--output_json")
                self.assertEqual(result["provider"], provider)
                self.assertEqual(result["invoking_harness"], "codex")
                self.assertEqual(result["provider_source"], "explicit")
                self.assertEqual(run.call_args.kwargs, {"harness": provider, "workers": 2, "emit": None})

    def test_claude_preview_reports_the_selected_executable_without_path_changes(self):
        before = dict(os.environ)
        result = self.join("--provider", "claude", "--workers", "1", "--max_files", "1", "--dry_run")
        self.assertEqual(result["provider_executable"], self.claude_executable.return_value.as_dict())
        self.assertEqual(dict(os.environ), before)
        self.assertEqual(result["status"], "PREVIEW")

    def test_omitted_provider_detects_claude(self):
        self.detect.return_value = SimpleNamespace(harness="claude", evidence="Claude fixture")
        run = self.patch(launch_service.cooperative_loop, "join_campaign", return_value=self.completed())
        result = self.join("--output_json")
        self.assertEqual(result["provider"], "claude")
        self.assertEqual(result["provider_source"], "detected")
        self.assertEqual(run.call_args.kwargs["harness"], "claude")

    def test_file_limit_reaches_foreground_and_detached_commands(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign", return_value={
            **self.completed(), "stop_reason": "file-limit", "files_claimed": 1,
        })
        result = self.join("--provider", "codex", "--workers", "1", "--max_files", "1", "--output_json")
        self.assertEqual(run.call_args.kwargs["max_files"], 1)
        self.assertEqual(result["stop_reason"], "file-limit")
        for provider in ("codex", "claude"):
            preview = self.join("--provider", provider, "--workers", "1", "--max_files", "1", "--dry_run")
            command = preview["controllers"][0]["command"]
            self.assertEqual(command[command.index("--max_files") + 1], "1")
            self.assertEqual(preview["max_files_per_controller"], 1)
            self.assertEqual(preview["controller_readiness"], "not attempted")

    def test_invalid_file_limit_fails_without_launching(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        launch = self.patch(launcher, "launch")
        for value in ("0", "-1", "many"):
            with self.subTest(value=value), self.assertRaises(KaizenDenied):
                self.join("--max_files", value)
        with self.assertRaises(KaizenDenied):
            self.invoke("--list_campaigns", "--max_files", "1")
        run.assert_not_called()
        launch.assert_not_called()

    def test_bounded_run_with_failed_files_keeps_nonzero_denial_and_findings(self):
        record = {"stop_reason": "file-limit", "files_failed": 1,
                  "last_record": {"findings": ["exact verification failure"]}}
        self.patch(launch_service.cooperative_loop, "join_campaign", return_value=record)
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--max_files", "1", "--output_json")
        self.assertEqual(denied.exception.fields["result"], record)
        self.assertIn("failed file findings", denied.exception.fields["required_action"])

    def test_launch_recovery_denial_keeps_exact_evidence_and_remedy_in_preview(self):
        finding = {"journal": "retained.json", "pids": [123], "problem": "unproven ownership"}
        error = launcher.launcher_recovery.RecoveryAdmissionError("retained launch is unresolved", findings=[finding])
        spawn = self.patch(launcher, "_spawn")
        self.patch(launcher.launcher_reconciliation, "check_admission", side_effect=error)
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--provider", "claude", "--background", "--workers", "5", "--max_files", "5", "--dry_run")
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_LAUNCH")
        self.assertEqual(denied.exception.fields["recovery_findings"], [finding])
        self.assertEqual(denied.exception.fields["required_action"], error.required_action)
        spawn.assert_not_called()

    def test_foreground_and_preview_apply_the_same_retained_journal_gate(self):
        directory = self.pair.work_folder / "process/controllers"
        directory.mkdir(parents=True)
        retained = directory / "launcher-recovery-unreadable.json"
        retained.write_bytes(b"not-json")
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        before = retained.read_bytes()
        problems = []
        for arguments in (("--dry_run",), ()):
            with self.assertRaises(KaizenDenied) as denied:
                self.join("--provider", "claude", *arguments)
            self.assertEqual(denied.exception.code, "DENIED_ENGINE_LAUNCH")
            problems.append(denied.exception.fields["recovery_findings"])
        self.assertEqual(problems[0], problems[1])
        self.assertEqual(problems[0][0]["journal"], paths.shown_path(retained))
        self.assertEqual(retained.read_bytes(), before)
        run.assert_not_called()

    def test_explicit_provider_works_without_detectable_harness(self):
        self.detect.side_effect = harness_identity.HarnessUnknown({"ancestors_walked": []})
        self.patch(launch_service.cooperative_loop, "join_campaign", return_value=self.completed())
        result = self.join("--provider", "claude", "--output_json")
        self.assertIsNone(result["invoking_harness"])
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--output_json")
        self.assertEqual(denied.exception.code, "DENIED_HARNESS_UNKNOWN")
        self.assertIn("--provider", denied.exception.fields["required_action"])

    def test_dry_run_creates_no_campaign_files_processes_or_lease_and_preserves_argv(self):
        spawn = self.patch(launcher, "_spawn")
        journal = self.patch(launcher.launcher_recovery.LaunchJournal, "create")
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        initial = self.files_outside_the_database()
        rows = (campaign_rows.registered(), controller_rows.listing())
        for provider in ("codex", "claude"):
            for background in (False, True):
                with self.subTest(provider=provider, background=background):
                    arguments = ["--provider", provider, "--dry_run", "--workers", "2", "--output_json"]
                    if background:
                        arguments += ["--background", "--controllers", "2"]
                    result = self.join(*arguments)
                    self.assertEqual(result["status"], "PREVIEW")
                    self.assertEqual(result["admission"], "not attempted")
                    self.assertEqual(result["controller_count"], 2 if background else 1)
                    for key in ("controller_model", "controller_effort", "runner_model", "runner_effort"):
                        self.assertEqual(result[key], self.tree["reprose_engine"][provider][key])
                    for row in result["controllers"]:
                        self.assertIsNone(row["pid"])
                        command = row["command"]
                        self.assertEqual(command[command.index("--campaign") + 1], str(self.campaign))
                        self.assertEqual(command[command.index("--provider") + 1], provider)
                        self.assertNotIn("--background", command)
                        self.assertNotIn("--dry_run", command)
        spawn.assert_not_called()
        journal.assert_not_called()
        run.assert_not_called()
        self.assertEqual(initial, self.files_outside_the_database())
        self.assertEqual((campaign_rows.registered(), controller_rows.listing()), rows)
        self.assertEqual(list(self.pair.campaign_folder.iterdir()), [self.campaign])
        self.assertEqual(list(self.pair.work_folder.iterdir()), [])

    def test_join_answers_carry_the_campaign_id_and_its_renamed_name(self):
        identifier = self.pair.campaign_id
        renamed = self.invoke("--rename_campaign", identifier, "renamed_fixture_campaign", "--output_json")
        self.assertEqual((renamed["campaign_id"], renamed["name"]), (identifier, "renamed_fixture_campaign"))
        self.patch(launch_service.cooperative_loop, "join_campaign", return_value=self.completed())
        spawn = self.patch(launcher, "_spawn")
        for arguments in (("--dry_run",), ("--background", "--dry_run"), ()):
            with self.subTest(arguments=arguments):
                result = self.invoke("--campaign", str(self.pair.work_folder), "--provider", "codex", *arguments,
                                     "--output_json")
                self.assertEqual((result["campaign_id"], result["name"]), (identifier, "renamed_fixture_campaign"))
        spawn.assert_not_called()

    def test_background_reuses_launcher_and_reports_pending_admission(self):
        launch = self.patch(launcher, "launch", return_value=[{"pid": 123, "log": "fixture.log", "command": []}])
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        result = self.join("--provider", "claude", "--background", "--controllers", "2", "--workers", "3")
        launch.assert_called_once_with(self.campaign, controllers=2, workers=3, provider="claude", dry_run=False,
                                      provider_executable=self.claude_executable.return_value.path)
        run.assert_not_called()
        self.assertEqual(result["requested_workers"], 6)
        self.assertEqual(result["admission"], "each child joins the campaign database within the worker budget")
        self.assertEqual(result["controllers"][0]["pid"], 123)

    def test_real_cli_previews_both_providers_without_changing_fresh_campaign(self):
        source = self.root / "source"
        source.mkdir()
        (source / "guide.md").write_text("# Example guide\n\nThe widget stores one named value.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, self.root, source, name="fresh_campaign_run", authoring_mode="span")
        campaign = pair.campaign_folder
        bootstrap = self.root / "bootstrap"
        bootstrap.mkdir()
        (bootstrap / "sitecustomize.py").write_text(campaign_fixture.child_anchors(self.root), encoding="utf-8")
        configured = tomllib.loads((test_settings.ROOT / "configuration.toml").read_text(encoding="utf-8"))["reprose_engine"]

        def snapshot():
            return {path.relative_to(self.root).as_posix(): path.read_bytes() if path.is_file() else None
                    for path in self.root.rglob("*")}

        before = snapshot()
        environment = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(
            (str(bootstrap), str(test_settings.ROOT), os.environ.get("PYTHONPATH", ""))))
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                result = subprocess.run(
                    [sys.executable, "-B", str(test_settings.ROOT / "kaizen.py"), "manage", "engines", "reprose",
                     "--campaign", str(campaign), "--provider", provider, "--background", "--dry_run", "--output_json"],
                    cwd=test_settings.ROOT, env=environment, capture_output=True, text=True, encoding="utf-8", timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stderr, "")
                preview = json.loads(result.stdout)
                self.assertEqual(preview["status"], "PREVIEW")
                self.assertEqual(preview["provider"], provider)
                self.assertEqual(preview["provider_source"], "explicit")
                self.assertEqual(preview["admission"], "not attempted")
                self.assertFalse(preview["controller_settings_applied"])
                for key in ("controller_model", "controller_effort", "runner_model", "runner_effort"):
                    self.assertEqual(preview[key], configured[provider][key])
                self.assertEqual(len(preview["controllers"]), 1)
                self.assertIsNone(preview["controllers"][0]["pid"])
                self.assertFalse(Path(preview["controllers"][0]["log"]).exists())
                self.assertEqual(snapshot(), before)

    def test_disabled_provider_and_worker_caps_cannot_be_bypassed_by_preview(self):
        self.tree["reprose_engine"]["claude"]["enabled"] = False
        launch = self.patch(launcher, "launch")
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--provider", "claude", "--dry_run")
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_SETTINGS")
        launch.assert_not_called()
        self.tree["reprose_engine"]["claude"]["enabled"] = True
        with self.assertRaises(KaizenDenied):
            self.join("--provider", "claude", "--workers", "7", "--dry_run")
        launch.assert_not_called()

    def test_background_aggregate_limit_rejects_before_spawn(self):
        spawn = self.patch(launcher, "_spawn")
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--provider", "claude", "--background", "--controllers", "7", "--workers", "6", "--dry_run")
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_LAUNCH")
        self.assertIn("max_total_workers", denied.exception.fields["message"])
        spawn.assert_not_called()

    def test_companions_and_values_fail_before_launch(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        for arguments in (("--controllers", "2"), ("--provider", "both"), ("--workers", "0"),
                          ("--background", "--controllers", "0")):
            with self.subTest(arguments=arguments), self.assertRaises(KaizenDenied):
                self.join(*arguments)
        for option in ("--background", "--dry_run"):
            with self.assertRaises(KaizenDenied) as denied:
                self.invoke("--list_campaigns", option)
            self.assertEqual(denied.exception.code, "DENIED_ENGINE_COMPANION")
        run.assert_not_called()

    def test_drift_preview_preserves_actionable_evidence(self):
        self.patch(launch_service.cooperative_loop, "load_or_drift",
                   side_effect=launch_service.cooperative_loop_steps.ControllerStop(
                       "tool-hash-drift", {"repin_command": "retained command"}))
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--dry_run")
        self.assertEqual(denied.exception.fields["result"]["repin_command"], "retained command")

    def test_an_unregistered_or_unreadable_campaign_refuses_before_controller_launch(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        spawn = self.patch(launcher, "_spawn")
        with patch.object(campaign_rows, "get", side_effect=DatabaseError("database is locked")):
            with self.assertRaises(KaizenDenied) as denied:
                self.join("--provider", "codex", "--output_json")
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_CAMPAIGN")
        self.assertIn("database is locked", denied.exception.fields["message"])
        campaign_rows.delete(self.pair.campaign_id)
        for arguments in (("--dry_run",), ("--output_json",)):
            with self.subTest(arguments=arguments):
                with self.assertRaises(KaizenDenied) as denied:
                    self.join("--provider", "codex", *arguments)
                self.assertEqual(denied.exception.code, "DENIED_ENGINE_CONTROLLER")
                self.assertEqual(denied.exception.fields["stop_reason"], "unregistered")
                self.assertIn("--list_campaigns", denied.exception.fields["required_action"])
        run.assert_not_called()
        spawn.assert_not_called()

    def test_abnormal_stops_are_denied_with_complete_retained_result(self):
        run = self.patch(launch_service.cooperative_loop, "join_campaign")
        for reason in ("tool-hash-drift", "blocked", "cleanup-unproven", "interrupted", "set-aside", "unregistered",
                       "runner-missing", "controller-unavailable", "controller-paused", "controller-stopped",
                       "run-failed", "heartbeat-failed", "upkeep-failed", "end-unrecorded", "unknown-reason"):
            with self.subTest(reason=reason):
                record = {"stop_reason": reason, "last_record": {"findings": ["exact detail"]}}
                run.return_value = record
                with self.assertRaises(KaizenDenied) as denied:
                    self.join("--output_json")
                self.assertEqual(denied.exception.code, "DENIED_ENGINE_CONTROLLER")
                self.assertEqual(denied.exception.fields["result"], record)
                self.assertTrue(denied.exception.fields["required_action"])

    def test_lane_budget_denial_preserves_holders_and_full_result(self):
        record = {"stop_reason": "lane-budget", "requested": 3, "budget": 6, "available": 2,
                  "holders": [{"owner": "peer", "workers": 4}], "lease_problem": "exact detail"}
        self.patch(launch_service.cooperative_loop, "join_campaign", return_value=record)
        with self.assertRaises(KaizenDenied) as denied:
            self.join("--output_json")
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_LANE_BUDGET")
        self.assertEqual(denied.exception.fields["result"], record)
        self.assertIn("--workers 2", denied.exception.fields["required_action"])

    def test_foreground_json_suppresses_progress_without_claiming_completion_early(self):
        def run(_campaign, **options):
            if options["emit"] is not None:
                options["emit"]({"event": "controller-start"})
            return self.completed()
        self.patch(launch_service.cooperative_loop, "join_campaign", side_effect=run)
        for json_mode in (False, True):
            output = io.StringIO()
            with redirect_stdout(output):
                self.join(*(["--output_json"] if json_mode else []))
            if json_mode:
                self.assertEqual(output.getvalue(), "")
            else:
                self.assertEqual(json.loads(output.getvalue()), {"event": "controller-start"})

    def test_help_and_reference_explain_launch_modes_and_role_settings(self):
        output = help_text.render_leaf("manage", "engines", "reprose")
        pages = command_doc.render_tree()
        reference = pages[f"{command_doc.DIRECTORY}/{command_doc.page_path('manage', 'engines', 'reprose')}"]
        area_page = pages[f"{command_doc.DIRECTORY}/{command_doc.page_path('manage', 'engines')}"]
        guidance = catalogue.word("help.leaf.manage.engines.reprose").rstrip("\n")
        self.assertIn(guidance, reference)
        self.assertNotIn(guidance, area_page)
        for flag in command_doc.ENGINE_ARGUMENTS:
            key = catalogue.flag_key(flag)
            for field in ("requires", "purpose"):
                self.assertIn(catalogue.word(f"doc.engine.{key}.{field}").replace("|", "\\|"), reference)
        for key in ("doc.engine.configuration.settings", "doc.engine.configuration.failure",
                    "doc.engine.configuration.resume", "doc.engine.reprocessing.preview", "doc.engine.reprocessing.evidence"):
            self.assertIn(catalogue.word(key), reference)
            self.assertNotIn(catalogue.word(key), area_page)
        for text in (output, reference):
            for term in ("Windows PowerShell", "--provider claude", "--provider codex", "--background",
                         "--controllers", "--dry_run", "runner_model", "controller_model", "foreground",
                         "Python/venvs/kaizen/Scripts/python.exe", "--create_campaign", "--rename_campaign",
                         "--delete_campaign", "controller-ready",
                         "controller-end", "set-aside", "reprocess", "purge", "manage gui monitor",
                         "Get-Content -LiteralPath", "required_action"):
                self.assertIn(term, text)
            for term in ("pause-status", "--pause-id", "failure pause", "existing leases"):
                self.assertNotIn(term, text)

    def test_documented_examples_parse_with_their_actual_entrypoints(self):
        from kaizen_components.reprose_engine.campaign import campaign_commands

        output = help_text.render_leaf("manage", "engines", "reprose")
        invocations, helpers = [], []
        for line in output.splitlines():
            if not line.startswith("    ") or "& $reprosePython " not in line:
                continue
            words = shlex.split(line.partition("& $reprosePython ")[2].partition(" | ")[0])
            with self.subTest(example=line):
                if words[0] == "kaizen.py":
                    parsed = parser.parse(words[1:])
                    assert isinstance(parsed, parser.Invocation)
                    self.assertIn(parsed.leaf, (LEAF, LEAVES["manage", "gui", "monitor"]))
                    invocations.append(parsed)
                else:
                    self.assertEqual(words[:2], ["-m", campaign_commands.__name__])
                    parsed = campaign_commands._parser().parse_args(words[2:])
                    self.assertTrue(parsed.campaign.endswith("/campaign.json"))
                    helpers.append(parsed)
        self.assertEqual([item.command for item in helpers], ["status", "reprocess", "purge"])
        self.assertEqual(helpers[1].rel, "<set-aside file>")
        trials = [item.options for item in invocations if item.options.get("--max_files") == "1"]
        self.assertEqual(len(trials), 2)
        preview, launch = trials
        self.assertTrue(preview["--dry_run"])
        self.assertEqual({key: value for key, value in preview.items() if key != "--dry_run"}, launch)
        self.assertEqual((launch["--workers"], launch["--provider"], launch["--background"]), ("1", "codex", True))
        self.assertEqual(next(item.options["--search_campaigns"] for item in invocations
                              if "--search_campaigns" in item.options), "cpp api")
        self.assertTrue(any(item.leaf == LEAVES["manage", "gui", "monitor"] for item in invocations))

    def test_flag_value_syntax_matches_parser_contract_without_changing_other_leaves(self):
        for flag in LEAF.flags:
            metavar = help_text.flag_metavar(LEAF, flag)
            self.assertEqual(bool(metavar), flag not in BOOLEAN_FLAGS, flag)
            if metavar:
                values = ["first", "second"] if flag in PAIR_FLAGS else ["value"]
                invocation = parser.parse(["manage", "engines", "reprose", flag, *values])
                assert isinstance(invocation, parser.Invocation)
                self.assertEqual(invocation.options[flag], tuple(values) if flag in PAIR_FLAGS else "value")
        for key, leaf in LEAVES.items():
            if leaf == LEAF:
                continue
            self.assertTrue(all(not help_text.flag_metavar(leaf, flag) for flag in leaf.flags), key)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.configuration_settings",
        "kaizen_components.manage.command_doc",
        "kaizen_components.manage.engine_launch_service",
        "kaizen_components.reprose_engine.controllers.cooperative_loop_steps",
        "kaizen_components.manage.engine_service",
        "kaizen_components.reprose_engine.campaign.campaign_commands",
        "kaizen_components.reprose_engine.controllers.harness_identity",
        "kaizen_components.reprose_engine.database.campaigns",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.controllers.launcher_reconciliation",
        "kaizen_components.reprose_engine.provider_executable",
        "kaizen_components.savmi.contract",
        "kaizen_components.savmi.help_text",
        "kaizen_components.savmi.parser",
    ],
}


if __name__ == "__main__":
    unittest.main()
