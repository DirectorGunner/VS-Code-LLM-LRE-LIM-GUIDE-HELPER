"""The adaptive supervisor's first increment: its policy facts, the decision's guidance and retirements, the quiet
batch, the guidance a packet carries and the runner renders, the retirement of a file in the campaign database, and the
scheduler's dead-end stop, each proved on the fixture campaign without a provider."""

import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock

from tests.reprose import campaign_fixture
from tests.reprose import test_controller_readiness as readiness
from tests.reprose.test_settings import WORK_ROOT
from kaizen_components.reprose_engine.campaign import configuration, submission
from kaizen_components.reprose_engine.classification import catalog as catalog_module
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.controllers import controller_decisions
from kaizen_components.reprose_engine.coordination.task_execution import TaskExecution
from kaizen_components.reprose_engine.database import records, tasks
from kaizen_components.reprose_engine.monitor import controller_supervision, supervision_policy
from kaizen_components.reprose_engine.runners import unit_requests

FINDING = "span-000001-abc:FID_VERBATIM_OVERLAP:Candidate retains a prohibited logical source-prose word run."
NEGATION = "deterministic:NEGATION_CHANGED:"
REVIEW = "span-000002-abc:NEGATION_CHANGED:negation count differs: 1 -> 0"
REVIEW_MODAL = "span-000003-abc:MODALITY_DROPPED:source modal/qualifier 'must' missing from replacement"


class DecisionValidationTests(unittest.TestCase):
    def test_guidance_and_retire_default_to_empty_lists_and_follow_the_allowed_sets(self):
        plain = controller_decisions.validate({"action": "continue", "reason": "facts permit work"})
        self.assertEqual(plain, {"action": "continue", "reason": "facts permit work", "guidance": [], "retire": []})
        full = controller_decisions.validate(
            {"action": "continue", "reason": "runs recur", "guidance": ["verbatim_overlap"], "retire": ["a.md"]},
            guidance_names={"verbatim_overlap", "meaning"}, retirable={"a.md", "b.md"})
        self.assertEqual((full["guidance"], full["retire"]), (["verbatim_overlap"], ["a.md"]))
        refused = [
            {"action": "continue", "reason": "x", "guidance": ["ghost"]},
            {"action": "continue", "reason": "x", "retire": ["c.md"]},
            {"action": "continue", "reason": "x", "guidance": ["meaning", "meaning"]},
            {"action": "continue", "reason": "x", "guidance": "meaning"},
            {"action": "continue", "reason": "x", "extra": True},
            {"action": "continue", "reason": "x", "guidance": [""]},
            {"action": "stop", "reason": "x"},
        ]
        for value in refused:
            with self.subTest(value=value):
                with self.assertRaises(controller_decisions.ControllerDecisionError):
                    controller_decisions.validate(value, guidance_names={"meaning"}, retirable={"a.md"})

    def test_the_provider_schema_requires_all_four_fields_and_the_prompt_carries_the_policy(self):
        schema = json.loads(controller_decisions.DECISION_SCHEMA)
        self.assertEqual(schema["required"], ["action", "reason", "guidance", "retire"])
        self.assertFalse(schema["additionalProperties"])
        prompt = controller_decisions.prompt_for(
            "c", "review", {"policy": {"guidance_available": [{"name": "meaning"}], "batch_codes": {"X": 2}}}, [])
        self.assertIn("guidance_available", prompt)
        self.assertIn("guidance_at_admission", prompt)
        self.assertIn("context policy controller", prompt)
        self.assertIn("inner_codes", prompt)
        self.assertIn("guidance_hold", prompt)
        self.assertIn('"batch_codes": {"X": 2}', prompt.replace(",", ", ").replace("{\"X\":2}", "{\"X\": 2}"))


class StatisticsTests(unittest.TestCase):
    def test_codes_are_counted_and_a_repeated_rejection_is_flagged(self):
        batch = [
            {"rel": "a.md", "outcome": "rejected", "findings": [FINDING, NEGATION, FINDING],
             "runner": {"calls": 2, "repair_rounds": 1,
                        "inner_codes": {"VERBATIM_RUN": 2, "CRITICAL_TOKEN_LOST": 1}}},
            {"rel": "b.md", "outcome": "completed", "review": [REVIEW, REVIEW_MODAL, REVIEW]},
        ]
        recent = [{"rel": "z.md", "outcome": "rejected", "findings": [NEGATION]},
                  {"rel": "y.md", "outcome": "completed", "review": [REVIEW]}, *batch]
        previous = {"a.md": ["NEGATION_CHANGED", "FID_VERBATIM_OVERLAP"]}
        facts = supervision_policy.statistics(batch, recent, previous)
        self.assertEqual(facts["batch_codes"], {"FID_VERBATIM_OVERLAP": 1, "NEGATION_CHANGED": 1})
        self.assertEqual(facts["recent_codes"], {"FID_VERBATIM_OVERLAP": 1, "NEGATION_CHANGED": 2})
        self.assertEqual(facts["batch_review_codes"], {"MODALITY_DROPPED": 1, "NEGATION_CHANGED": 1})
        self.assertEqual(facts["recent_review_codes"], {"MODALITY_DROPPED": 1, "NEGATION_CHANGED": 2})
        self.assertEqual(facts["batch_inner_codes"], {"CRITICAL_TOKEN_LOST": 1, "VERBATIM_RUN": 2})
        self.assertEqual(facts["recent_inner_codes"], {"CRITICAL_TOKEN_LOST": 1, "VERBATIM_RUN": 2})
        self.assertEqual(facts["files"][0], {"rel": "a.md", "outcome": "rejected",
                                             "codes": ["FID_VERBATIM_OVERLAP", "NEGATION_CHANGED"], "review": [],
                                             "inner_codes": ["VERBATIM_RUN", "CRITICAL_TOKEN_LOST"],
                                             "repair_rounds": 1, "repeated_rejection": True})
        self.assertEqual(facts["files"][1], {"rel": "b.md", "outcome": "completed", "codes": [],
                                             "review": ["NEGATION_CHANGED", "MODALITY_DROPPED"], "inner_codes": [],
                                             "repair_rounds": 0, "repeated_rejection": False})
        supervision_policy.remember(batch, previous)
        self.assertEqual(previous, {"a.md": ["FID_VERBATIM_OVERLAP", "NEGATION_CHANGED"]})
        supervision_policy.remember([{"rel": "a.md", "outcome": "completed"}], previous)
        self.assertEqual(previous, {})

    def test_a_quiet_batch_holds_completed_results_alone_and_only_verdicts_are_retirable(self):
        self.assertTrue(supervision_policy.quiet([{"outcome": "completed"}, {"outcome": "completed"}]))
        self.assertFalse(supervision_policy.quiet([{"outcome": "completed"}, {"outcome": "rejected"}]))
        self.assertFalse(supervision_policy.quiet([{"outcome": "completed"}, {"outcome": "completed",
                                                                              "review": [REVIEW]}]))
        self.assertFalse(supervision_policy.quiet([]))
        batch = [{"rel": "a.md", "outcome": "rejected"}, {"rel": "b.md", "outcome": "runner-failed"},
                 {"rel": "c.md", "outcome": "claim-failed"}, {"rel": "d.md", "outcome": "completed"}]
        self.assertEqual(supervision_policy.retirable(batch), ["a.md", "c.md"])

    def test_the_result_facts_keep_the_runner_facts_bounded(self):
        facts = controller_supervision._result_facts({"rel": "a.md", "outcome": "completed", "runner": {
            "calls": 2, "repair_rounds": 1, "inner_codes": {"A": 1, "B": "x"}, "seconds": 3.5}})
        self.assertEqual(facts["runner"], {"calls": 2, "repair_rounds": 1, "inner_codes": {"A": 1}})
        self.assertNotIn("runner", controller_supervision._result_facts({"rel": "a.md", "outcome": "completed"}))

    def test_clean_files_count_toward_each_addendum_hold_and_an_early_drop_is_held(self):
        loaded = catalog_module.load_catalog()
        active = ["verbatim_overlap", "meaning"]
        clean: dict[str, int] = {}
        batch = [
            {"rel": "a.md", "outcome": "completed", "runner": {"inner_codes": {"VERBATIM_RUN": 1}}},
            {"rel": "b.md", "outcome": "completed"},
            {"rel": "c.md", "outcome": "rejected", "findings": [NEGATION]},
        ]
        supervision_policy.count_clean(batch, loaded, active, clean)
        self.assertEqual(clean, {"verbatim_overlap": 1, "meaning": 0})
        self.assertEqual(supervision_policy.held_addenda([], active, loaded, clean),
                         ["verbatim_overlap", "meaning"])
        self.assertEqual(supervision_policy.held_addenda(["meaning"], active, loaded, clean), ["verbatim_overlap"])
        supervision_policy.count_clean([{"rel": "d.md", "outcome": "completed"}] * 3, loaded, active, clean)
        self.assertEqual(clean, {"verbatim_overlap": 4, "meaning": 3})
        self.assertEqual(supervision_policy.held_addenda([], active, loaded, clean), [])
        self.assertEqual(supervision_policy.hold_facts(active, loaded, clean), {
            "verbatim_overlap": {"clean_files": 4, "hold_files": 3},
            "meaning": {"clean_files": 3, "hold_files": 3}})
        self.assertEqual(supervision_policy.hold_facts(["ghost"], loaded, clean),
                         {"ghost": {"clean_files": 0, "hold_files": 0}})


class CatalogGuidanceTests(unittest.TestCase):
    def test_the_repository_catalog_offers_the_addenda_with_their_markdown_files(self):
        loaded = catalog_module.load_catalog()
        self.assertEqual(list(loaded.guidance), ["verbatim_overlap", "meaning", "protected_tokens", "patch_form",
                                                 "repetition"])
        for name, entry in loaded.guidance.items():
            with self.subTest(name=name):
                self.assertTrue(entry["file"].endswith(".md") and entry["file"] in loaded.files)
                self.assertTrue(entry["description"] and entry["findings"])
                self.assertTrue(loaded.files[entry["file"]].startswith("GUIDANCE: "))
        offered = supervision_policy.guidance_available(loaded)
        self.assertEqual(offered[0]["name"], "verbatim_overlap")
        self.assertEqual(offered[0]["findings"], ["FID_VERBATIM_OVERLAP", "VERBATIM_RUN"])
        self.assertEqual([entry["hold_files"] for entry in offered], [3] * 5)
        self.assertEqual((offered[0]["at_admission_for"], offered[1]["name"], offered[1]["at_admission_for"]),
                         ([], "meaning", ["cpp-api"]))
        self.assertEqual(supervision_policy.admission_guidance(loaded, "cpp-api"), ["meaning"])
        self.assertEqual(supervision_policy.admission_guidance(loaded, "common"), [])

    def test_a_snapshot_without_the_section_offers_nothing_and_a_bad_entry_is_refused(self):
        files = dict(catalog_module.load_catalog().files)
        bare = {name: text for name, text in files.items()
                if name != "common/guidance.toml" and not name.startswith("common/guidance/")}
        self.assertEqual(dict(catalog_module.load_catalog(files=bare).guidance), {})
        ghost = dict(files)
        ghost["common/guidance.toml"] += (
            '\n[[guidance]]\nid = "ghost"\nfile = "common/guidance/ghost.md"\ndescription = "x"\nfindings = ["X"]\n')
        with self.assertRaises(ClassificationError):
            catalog_module.load_catalog(files=ghost)
        twice = dict(files)
        twice["common/guidance.toml"] += (
            '\n[[guidance]]\nid = "repetition"\nfile = "common/guidance/repetition.md"\ndescription = "x"\n'
            'findings = ["X"]\n')
        with self.assertRaises(ClassificationError):
            catalog_module.load_catalog(files=twice)
        negative = dict(files)
        negative["common/guidance.toml"] = negative["common/guidance.toml"].replace(
            "hold_files = 3", "hold_files = -1", 1)
        with self.assertRaises(ClassificationError):
            catalog_module.load_catalog(files=negative)


class RenderingTests(unittest.TestCase):
    def setUp(self):
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="guidance-", dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / "source"
        source.mkdir()
        (source / "example.md").write_text(
            "Passing INDEX_NONE as index will make this handle Invalid\n\nUse INDEX_NONE here.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, self.root, source)
        self.campaign = configuration.load_campaign(pair.campaign_folder / "campaign.json")
        self.packet = submission.prepare_packet(self.campaign, "fixture/example.md")

    def render(self, packet):
        with catalog_module.using_catalog(self.campaign.content_catalog):
            return unit_requests.render_request(packet)

    def test_named_addenda_follow_the_instructions_in_catalog_order_and_unknown_names_are_ignored(self):
        self.assertNotIn("GUIDANCE:", self.render(self.packet))
        self.packet["guidance"] = ["repetition", "verbatim_overlap", "ghost"]
        text = self.render(self.packet)
        instructions = text.index("You rewrite narrative prose")
        runs, repetition = text.index("GUIDANCE: shared word runs"), text.index("GUIDANCE: repetition and filler")
        self.assertLess(instructions, runs)
        self.assertLess(runs, repetition)
        self.assertLess(repetition, text.index("Document: \"fixture/example.md\""))
        self.assertNotIn("ghost", text)
        self.assertNotIn("GUIDANCE: negation", text)


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self.fixture = readiness.fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.campaign_id, self.database = self.fixture.campaign_id, self.fixture.database

    def retire(self, subject):
        return tasks.retire(self.campaign_id, subject,
                            {"reason": "repeated rejection", "controller_id": "c", "call_id": "k"},
                            path=self.database)

    def test_a_retired_task_is_set_aside_for_good_and_a_claimed_one_is_refused(self):
        holder = tasks.holder_for("claude-1", 0)
        claimed = tasks.claim(self.campaign_id, holder, lease_seconds=30, path=self.database)
        assert claimed is not None
        with self.assertRaises(tasks.TaskRefused):
            self.retire(claimed.subject)
        tasks.release(claimed.task_id, holder, environment=False, reason="fixture", path=self.database)
        self.assertIsNone(self.retire("fixture/ghost.md"))
        subjects = [task.subject for task in tasks.listing(self.campaign_id, kinds=("author",), path=self.database)]
        retired = [self.retire(subject) for subject in subjects]
        for task in retired:
            assert task is not None
            self.assertEqual((task.state, task.verdicts, "reoffers" in task.detail),
                             ("set_aside", tasks.SET_ASIDE_VERDICTS, False))
            self.assertEqual(task.detail["retirement"]["reason"], "repeated rejection")
        self.assertIsNone(tasks.claim(self.campaign_id, holder, lease_seconds=30, path=self.database))
        events = records.recent_events(self.campaign_id, kinds=("task-retired",), path=self.database)
        self.assertEqual(sorted(event["detail"]["subject"] for event in events), sorted(subjects))
        again = self.retire(subjects[0])
        assert again is not None
        self.assertEqual(again.state, "set_aside")

    def test_active_guidance_is_the_newest_policy_event_filtered_to_the_catalog(self):
        campaign = configuration.load_campaign(self.fixture.root)
        read = lambda: supervision_policy.active_guidance(self.campaign_id, campaign.content_catalog, self.database)
        self.assertEqual(read(), [])
        records.event(self.campaign_id, supervision_policy.POLICY_EVENT, {"message": "m", "guidance": ["meaning"]},
                      path=self.database)
        records.event(self.campaign_id, supervision_policy.POLICY_EVENT,
                      {"message": "m", "guidance": ["repetition", "ghost", "verbatim_overlap"]}, path=self.database)
        self.assertEqual(read(), ["verbatim_overlap", "repetition"])
        cost = supervision_policy.cost_facts(self.campaign_id, self.database)
        self.assertEqual((cost["available"], cost["runner_calls"], cost["completed_files"]), (True, 0, 0))
        self.assertIsNone(cost["cost_per_completed_file_usd"])


class SupervisionTests(unittest.TestCase):
    def setUp(self):
        self.case = readiness.ControllerReadinessTests("test_repeated_validation_does_not_repeat_admission")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.fixture = self.case.fixture

    def author_task(self, subject):
        for task in tasks.listing(self.fixture.campaign_id, kinds=("author",), path=self.fixture.database):
            if task.subject == subject:
                return task
        self.fail(subject)

    def test_a_completed_batch_is_quiet_and_a_rejected_batch_is_reviewed_with_policy_then_applied(self):
        controller = self.case.controller()
        controller.validate_runner()
        admission = self.case.calls[0][1]
        self.assertEqual(admission["policy"]["guidance_active"], [])
        self.assertEqual((admission["content_profile"], admission["policy"]["guidance_at_admission"]),
                         ("cpp-api", ["meaning"]))
        self.assertIn("verbatim_overlap", [entry["name"] for entry in admission["policy"]["guidance_available"]])
        alpha = self.author_task("fixture/alpha.md")
        controller._controller_result({"rel": alpha.subject, "outcome": "completed", "task": alpha.task_id})
        self.case.until(lambda: controller.snapshot()["ai_controller"]["quiet_reviews"] == 1)
        self.assertEqual(self.case.reviews(), [])
        self.case.decision = {"action": "continue", "reason": "the run recurs", "guidance": ["verbatim_overlap"],
                              "retire": [alpha.subject]}
        controller._controller_result({"rel": alpha.subject, "outcome": "rejected", "task": alpha.task_id,
                                       "findings": [FINDING], "attempt_count": 3, "verdicts": 1})
        self.case.until(lambda: len(self.case.reviews()) == 1)
        facts = self.case.reviews()[0]["policy"]
        self.assertEqual(facts["batch_codes"], {"FID_VERBATIM_OVERLAP": 1})
        self.assertEqual((facts["files"][0]["rel"], facts["files"][0]["repeated_rejection"]), (alpha.subject, False))
        self.assertTrue(facts["cost"]["available"])
        self.case.until(lambda: controller.snapshot()["ai_controller"]["retired"] == 1)
        standing = controller.snapshot()["ai_controller"]
        self.assertEqual((standing["guidance"], standing["quiet_reviews"]), (["verbatim_overlap", "meaning"], 1))
        policy = records.recent_events(self.fixture.campaign_id, kinds=(supervision_policy.POLICY_EVENT,),
                                       path=self.fixture.database)
        # Newest first: the review's list, with the admission's meaning addendum held since fewer than its hold of
        # clean files have passed, then the admission's, which carried the template's meaning addendum.
        self.assertEqual([event["detail"]["guidance"] for event in policy],
                         [["verbatim_overlap", "meaning"], ["meaning"]])
        self.assertEqual(policy[0]["detail"]["held"], ["meaning"])
        campaign = configuration.load_campaign(self.fixture.root)
        self.assertEqual(supervision_policy.active_guidance(self.fixture.campaign_id, campaign.content_catalog,
                                                            self.fixture.database), ["verbatim_overlap", "meaning"])
        retired = self.author_task(alpha.subject)
        self.assertEqual((retired.state, retired.detail["retirement"]["reason"]), ("set_aside", "the run recurs"))
        controller.close()

    def test_a_decision_naming_unknown_guidance_is_a_failed_review_that_applies_nothing(self):
        controller = self.case.controller()
        controller.validate_runner()
        alpha = self.author_task("fixture/alpha.md")
        self.case.decision = {"action": "continue", "reason": "x", "guidance": ["ghost"]}
        controller._controller_result({"rel": alpha.subject, "outcome": "rejected", "task": alpha.task_id,
                                       "findings": [FINDING], "attempt_count": 3, "verdicts": 1})
        self.case.until(lambda: controller.snapshot()["ai_controller"]["failed_reviews"] == 1)
        policy = records.recent_events(self.fixture.campaign_id, kinds=(supervision_policy.POLICY_EVENT,),
                                       path=self.fixture.database)
        self.assertEqual([event["detail"]["guidance"] for event in policy], [["meaning"]], "the admission alone")
        self.assertEqual(self.author_task(alpha.subject).state, "ready")
        controller.close()


class DeadEndTests(unittest.TestCase):
    def execution(self, verdicts) -> Any:
        # A stand-in with the attributes _resolve_task reads, typed Any since its collaborators are mocks.
        execution: Any = TaskExecution.__new__(TaskExecution)
        execution._stop = threading.Event()
        execution.max_attempts = 3
        execution._commit_candidate = Mock(side_effect=verdicts)
        execution._prepare_repair_packet = Mock()
        execution._reject_task = Mock()
        execution._release_interrupted_task = Mock()

        def exchange(client, task):
            task.attempt_count += 1
            return {"type": "task/completed"}

        execution._exchange = Mock(side_effect=exchange)
        return execution

    def test_a_rejection_repeating_the_previous_findings_ends_the_claim_at_once(self):
        task = SimpleNamespace(attempt_count=1, rel="fixture/alpha.md")
        execution = self.execution([(False, [FINDING]), (False, [FINDING])])
        execution._resolve_task(None, task, {"type": "task/completed"})
        self.assertEqual(execution._exchange.call_count, 1)
        execution._reject_task.assert_called_once_with(task, findings=[FINDING], repeated=True)

    def test_differing_findings_use_every_attempt_before_the_rejection(self):
        task = SimpleNamespace(attempt_count=1, rel="fixture/alpha.md")
        execution = self.execution([(False, ["a:X:1"]), (False, ["a:Y:2"]), (False, ["a:Z:3"])])
        execution._resolve_task(None, task, {"type": "task/completed"})
        self.assertEqual(execution._exchange.call_count, 2)
        execution._reject_task.assert_called_once_with(task, findings=["a:Z:3"], repeated=False)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.controllers.controller_decisions",
        "kaizen_components.reprose_engine.coordination.task_execution",
        "kaizen_components.reprose_engine.database.tasks",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
        "kaizen_components.reprose_engine.monitor.supervision_policy",
        "kaizen_components.reprose_engine.runners.unit_requests",
    ],
}


if __name__ == "__main__":
    unittest.main()
