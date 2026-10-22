"""Both transports consume authenticated units; grouped repair and bank reuse stay exact."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from tests.reprose import campaign_fixture
from tests.reprose.test_settings import WORK_ROOT
from kaizen_components.reprose_engine.campaign import configuration, submission
from kaizen_components.reprose_engine.runners import claude_runner, codex_runner, unit_requests
from kaizen_components.reprose_engine.runners import claude_runner_service
from kaizen_components.reprose_engine.runners.file_assessment import FileAssessment
from kaizen_components.reprose_engine.classification import catalog


class UnitRunnerTests(unittest.TestCase):
    def setUp(self):
        existed = WORK_ROOT.exists()
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(WORK_ROOT.rmdir)
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / "source"
        source.mkdir()
        (source / "example.md").write_text(
            "Passing INDEX_NONE as index will make this handle Invalid\n\nUse INDEX_NONE here.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, self.root, source)
        self.campaign = configuration.load_campaign(pair.campaign_folder / "campaign.json")
        self.packet = submission.prepare_packet(self.campaign, "fixture/example.md")
        self.good = [
            {"span_id": span["span_id"], "replacement_text": text}
            for span, text in zip(
                self.packet["spans"],
                ["Passing", "as the index will render this handle Invalid", "Apply", "there."],
                strict=True,
            )
        ]

    def runner(self, provider, mode) -> Any:
        """A runner built without its constructor, whose model call is a mock the tests set and read."""

        runner = provider.__new__(provider)
        runner.campaign_root = self.campaign.root
        runner.authoring_mode = mode
        runner.args = SimpleNamespace(max_repairs=1)
        runner.preamble = "Fixture protocol"
        runner._call = Mock()
        return runner

    def test_both_adapters_file_and_span_modes_use_identical_unit_contract(self):
        for provider in (claude_runner.ClaudeRunner, codex_runner.CodexRunner):
            for mode in ("file", "span"):
                with self.subTest(provider=provider.__name__, mode=mode):
                    runner = self.runner(provider, mode)
                    responses = [(self.good, {})] if mode == "file" else [(self.good[:2], {}), (self.good[2:], {})]
                    runner._call.side_effect = responses
                    patches, totals = runner._solve(self.packet, "fixture", Mock())
                    self.assertEqual(patches, self.good)
                    self.assertEqual(totals["unresolved_spans"], 0)
                    self.assertEqual(totals["inner_codes"], {})
                    self.assertEqual(runner._call.call_count, len(responses))
                    for call in runner._call.call_args_list:
                        self.assertIn('"kind": "immutable"', call.args[0])
                        self.assertIn('"policy_id": "common.narrative-unit"', call.args[0])
                    verified = submission._verify_prepared_submission(
                        self.campaign, submission._prepare_source(self.campaign, self.packet["rel"]), patches)
                    self.assertEqual(verified.blocking, ())

    def test_file_repair_requests_and_accepts_whole_affected_unit(self):
        runner = self.runner(claude_runner.ClaudeRunner, "file")
        bad = deepcopy(self.good)
        bad[1]["replacement_text"] = self.packet["spans"][1]["text"]
        runner._call.side_effect = [(bad, {}), (self.good[:2], {})]
        patches, totals = runner._solve(self.packet, "fixture", Mock())
        self.assertEqual(patches, self.good)
        self.assertEqual(totals["repair_rounds"], 1)
        # The totals report the codes of the refusal the runner's own check made before the repair.
        authority = FileAssessment(self.campaign.root, self.packet)
        with catalog.using_catalog(authority.campaign.content_catalog):
            refused = authority.check(bad)
        expected = Counter(str(finding["code"]) for row in refused for finding in row["findings"])
        self.assertTrue(expected)
        self.assertEqual(totals["inner_codes"], dict(expected))
        repair = runner._call.call_args_list[1].args[0]
        # The request names the spans by their aliases and never by a span id.
        aliases = unit_requests.alias_map(self.packet)
        self.assertIn('"' + aliases[self.good[0]["span_id"]] + '"', repair)
        self.assertIn('"' + aliases[self.good[1]["span_id"]] + '"', repair)
        self.assertNotIn('"' + aliases[self.good[2]["span_id"]] + '"', repair)
        for patch in self.good:
            self.assertNotIn(patch["span_id"], repair)

    def test_the_rate_is_the_sum_of_the_reported_rates_or_none(self):
        runner = self.runner(claude_runner.ClaudeRunner, "file")
        runner._call.side_effect = [(self.good, {"input_tokens": 5})]
        _, totals = runner._solve(self.packet, "fixture", Mock())
        self.assertIsNone(totals["rate_at_api_pricing_usd"])
        runner = self.runner(claude_runner.ClaudeRunner, "file")
        bad = deepcopy(self.good)
        bad[1]["replacement_text"] = self.packet["spans"][1]["text"]
        runner._call.side_effect = [(bad, {"rate_at_api_pricing_usd": 0.25}),
                                    (self.good[:2], {"rate_at_api_pricing_usd": 0.5})]
        _, totals = runner._solve(self.packet, "fixture", Mock())
        self.assertEqual((totals["repair_rounds"], totals["rate_at_api_pricing_usd"]), (1, 0.75))

    def test_the_usage_report_carries_the_inner_codes_bounded_and_never_a_non_count(self):
        usage = claude_runner_service._usage({"calls": 2, "seconds": 1.5,
                                             "inner_codes": {"A": 2, "B": 0, "C": "x"}})
        self.assertEqual(usage, {"calls": 2, "duration_ms": 1500, "inner_codes": {"A": 2}})
        self.assertNotIn("inner_codes", claude_runner_service._usage({"calls": 1, "inner_codes": "none"}))

    def test_group_bank_reuses_only_previously_verified_whole_units(self):
        runner = self.runner(claude_runner.ClaudeRunner, "span")
        runner.args.max_repairs = 0
        bad = [{"span_id": span["span_id"], "replacement_text": span["text"]} for span in self.packet["spans"][2:]]
        runner._call.side_effect = [(self.good[:2], {}), (bad, {})]
        _, totals = runner._solve(self.packet, "first", Mock())
        self.assertEqual(totals["unresolved_spans"], 2)
        runner._call.reset_mock(side_effect=True)
        runner._call.side_effect = [(self.good[2:], {})]
        patches, totals = runner._solve(self.packet, "second", Mock())
        self.assertEqual(patches, self.good)
        self.assertEqual(totals["spans_reused_from_bank"], 2)
        self.assertEqual(runner._call.call_count, 1)

    def test_forged_unit_or_unchanged_policy_refuses_before_transport(self):
        variants = []
        changed = deepcopy(self.packet)
        changed["authoring_units"][0]["parts"][1]["text"] = " NEW_TOKEN "
        variants.append(changed)
        changed = deepcopy(self.packet)
        changed["spans"][1]["allow_unchanged"] = True
        variants.append(changed)
        changed = deepcopy(self.packet)
        changed["authoring_units"][0]["parts"][0]["allow_unchanged"] = 1
        variants.append(changed)
        changed = deepcopy(self.packet)
        del changed["authoring_units"]
        variants.append(changed)
        for packet in variants:
            runner = self.runner(codex_runner.CodexRunner, "span")
            with self.assertRaisesRegex(ValueError, "differ"):
                runner._solve(packet, "fixture", Mock())
            runner._call.assert_not_called()

    def test_extra_reply_is_not_silently_discarded_in_file_mode(self):
        runner = self.runner(claude_runner.ClaudeRunner, "file")
        runner._call.return_value = (self.good + [{"span_id": "unknown", "replacement_text": "bad"}], {})
        with self.assertRaisesRegex(ValueError, "unexpected"):
            runner._solve(self.packet, "fixture", Mock())

    def test_claude_transport_refuses_non_object_patch_and_extra_envelope_keys(self):
        runner = self.runner(claude_runner.ClaudeRunner, "file")
        runner.executable = "never-executed"
        runner.scratch = self.root
        runner.context_flags = []
        runner.args = SimpleNamespace(runner_model="fixture", runner_effort="high", call_timeout=1)
        for structured in ({"patches": [*self.good, "unexpected"]}, {"patches": self.good, "extra": True}):
            raw = json.dumps({"type": "result", "structured_output": structured}).encode()
            module = __import__(runner._call_provider.__module__, fromlist=["run_provider"])
            with patch.object(module, "run_provider", return_value=(0, raw, b"")):
                with self.assertRaisesRegex(RuntimeError, "non-object|invalid patch envelope"):
                    runner._call_provider("fixture", "task", "author", Mock())

    def test_claude_transport_starts_the_provider_in_safe_mode_with_strict_mcp_config(self):
        """No CLAUDE.md, memory index, skill, plugin, hook or MCP connector may enter an author call."""

        runner = self.runner(claude_runner.ClaudeRunner, "file")
        runner.executable = "never-executed"
        runner.scratch = self.root
        prompt_file = str(self.root / "system-prompt.txt")
        runner.context_flags = ["--system-prompt-file", prompt_file]
        runner.args = SimpleNamespace(runner_model="fixture", runner_effort="high", call_timeout=1)
        raw = json.dumps({"type": "result", "structured_output": {"patches": self.good}}).encode()
        module = __import__(runner._call_provider.__module__, fromlist=["run_provider"])
        with patch.dict(os.environ, {"CLAUDE_CODE_EFFORT_LEVEL": "low"}):
            with patch.object(module, "run_provider", return_value=(0, raw, b"")) as invoke:
                patches, _ = runner._call_provider("fixture", "task", "author", Mock())
            self.assertEqual(os.environ["CLAUDE_CODE_EFFORT_LEVEL"], "low")
        self.assertEqual(patches, self.good)
        command = invoke.call_args.args[0]
        self.assertEqual(command[:3], ["never-executed", "-p", "--safe-mode"])
        self.assertIn("--strict-mcp-config", command)
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertEqual(command[command.index("--system-prompt-file") + 1], prompt_file)
        environment = invoke.call_args.kwargs["env"]
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", environment)
        self.assertEqual(environment["CLAUDE_CODE_SKIP_PROMPT_HISTORY"], "1")

    def test_missing_unit_part_never_enters_bank(self):
        runner = self.runner(claude_runner.ClaudeRunner, "span")
        runner._call.return_value = (self.good[:1], {})
        with self.assertRaisesRegex(ValueError, "omitted"):
            runner._solve(self.packet, "fixture", Mock())
        self.assertFalse((self.campaign.root / "spans").exists())

    def test_scheduler_accepts_short_part_using_authenticated_packet(self):
        from kaizen_components.reprose_engine.coordination import claim_allocation, patch_validation
        from kaizen_components.reprose_engine.coordination.scheduler_settings import SchedulerError

        self.assertEqual(list(claim_allocation._validate_patches(self.good, self.packet)), self.good)
        patches, findings = patch_validation.assess_patch_content(self.good, self.packet["spans"], error=SchedulerError)
        self.assertEqual((list(patches), findings), (self.good, []))

    def test_campaign_snapshot_owns_request_after_repository_template_changes(self):
        files = dict(catalog.load_catalog().files)
        files["common/authoring_request.md"] += "\nREPOSITORY ONLY MARKER\n"
        changed = catalog.load_catalog(files=files)
        runner = self.runner(codex_runner.CodexRunner, "file")
        runner._call.return_value = (self.good, {})
        with catalog.using_catalog(changed):
            runner._solve(self.packet, "fixture", Mock())
        self.assertNotIn("REPOSITORY ONLY MARKER", runner._call.call_args.args[0])

    def test_prepared_prelint_keeps_pinned_policy_outside_runner_context(self):
        from kaizen_components.reprose_engine.verification import prelint

        files = dict(catalog.load_catalog().files)
        files["common/authoring.toml"] = files["common/authoring.toml"].replace(
            "unchanged_fragment_max_words = 1", "unchanged_fragment_max_words = 0")
        changed = catalog.load_catalog(files=files)
        prepared = submission._prepare_source(self.campaign, self.packet["rel"])
        with catalog.using_catalog(changed):
            self.assertEqual(prelint.lint_submission(prepared, self.good)["warnings"], [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.submission",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.coordination.claim_allocation",
        "kaizen_components.reprose_engine.coordination.patch_validation",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.reprose_engine.runners.codex_runner",
        "kaizen_components.reprose_engine.verification.prelint",
    ],
}


if __name__ == "__main__":
    unittest.main()
