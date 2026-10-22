"""A batched review sees each result's file task as the campaign database holds it, with the pass its next claim runs
and its units accepted, flagged and set aside, and this controller's recent outcomes, within the provider's bounds,
and its rule keeps file outcomes, flagged files among them, from pausing a controller."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from tests.reprose import test_controller_readiness as readiness
from kaizen_components.json_text import json_text
from kaizen_components.reprose_engine.controllers import controller_decisions
from kaizen_components.reprose_engine.database import tasks
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.reprose_engine.monitor import controller_supervision as supervision

OTHER = tasks.holder_for("codex-77", 0)


class FileOutcomeFactsTests(unittest.TestCase):
    def setUp(self):
        self.case = readiness.ControllerReadinessTests("test_repeated_validation_does_not_repeat_admission")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.database, self.campaign_id = self.case.fixture.database, self.case.fixture.campaign_id

    def review(self, results, *, controller=None, scheduler=None):
        """The facts of the supervisor's first review of ``results``, all queued before its review thread starts so
        that they form one batch, as results arriving during a slow review do."""

        controller = controller or self.case.controller()
        with patch.object(controller, "_start_reviews"):
            controller.validate_runner()
        if scheduler is not None:
            controller._scheduler = scheduler
        for result in results:
            controller._controller_result(result)
        controller._start_reviews()
        self.case.until(lambda: controller.snapshot()["ai_controller"]["decision_count"] == 2)
        stage, facts = self.case.calls[-1]
        self.assertEqual(stage, "review")
        return facts

    def claim(self, holder) -> tasks.Task:
        claimed = tasks.claim(self.campaign_id, holder, lease_seconds=600, path=self.database)
        assert claimed is not None
        return claimed

    def test_each_result_carries_its_file_task_as_the_database_holds_it(self):
        controller = self.case.controller()
        assert controller.controller_id is not None
        mine = self.claim(tasks.holder_for(controller.controller_id, 0))
        other = self.claim(OTHER)
        facts = self.review([
            {"rel": mine.subject, "outcome": "completed", "task": mine.task_id},
            {"rel": other.subject, "outcome": "rejected", "task": other.task_id},
            {"rel": "fixture/gone.md", "outcome": "rejected", "task": 999999},
            {"rel": mine.subject, "outcome": "environment"},
        ], controller=controller)
        self.assertEqual([result["file_state"] for result in facts["results"]], [
            {"available": True, "state": "claimed", "verdicts": 0, "pass": 1,
             "units": {"accepted": 0, "flagged": 0, "set_aside": 0},
             "claimed_by_this_controller": True, "claimed_by_another_controller": False},
            {"available": True, "state": "claimed", "verdicts": 0, "pass": 1,
             "units": {"accepted": 0, "flagged": 0, "set_aside": 0},
             "claimed_by_this_controller": False, "claimed_by_another_controller": True},
            {"available": False},
            {"available": False},
        ])
        self.assertEqual([result["outcome"] for result in facts["results"]],
                         ["completed", "rejected", "rejected", "environment"])
        self.assertEqual((facts["results_not_shown"], facts["campaign_id"], facts["controller_id"]),
                         (0, self.campaign_id, controller.controller_id))

    def test_a_file_set_aside_shows_its_state_and_verdicts_and_no_claim(self):
        other = self.claim(OTHER)
        tasks.set_aside(other.task_id, OTHER, {"outcome": "claim-failed", "error": "fixture refusal"},
                        path=self.database)
        [result] = self.review([{"rel": other.subject, "outcome": "claim-failed", "task": other.task_id}])["results"]
        self.assertEqual(result["file_state"], {
            "available": True, "state": "set_aside", "verdicts": 2, "pass": 1,
            "units": {"accepted": 0, "flagged": 0, "set_aside": 0},
            "claimed_by_this_controller": False, "claimed_by_another_controller": False,
        })

    def test_a_flagged_file_shows_its_pass_and_its_units(self):
        controller = self.case.controller()
        assert controller.controller_id is not None
        flagged = self.claim(OTHER)
        rows = [
            {"unit_id": "unit-0-10", "position": 0, "state": "accepted", "pass_number": 1, "attempts": 1,
             "codes": [], "findings": [], "patches": [{"span_id": "a", "replacement_text": "Reworded."}]},
            {"unit_id": "unit-12-20", "position": 1, "state": "flagged", "pass_number": 1, "attempts": 1,
             "codes": ["X"], "findings": [{"span_id": "b", "code": "X", "message": "m"}], "patches": []},
        ]
        tasks.flag(flagged.task_id, OTHER, {"stage": "verifier", "attempt_count": 1}, rows, path=self.database)
        judged = {"accepted": 1, "flagged": 1, "set_aside": 0}
        [result] = self.review([{"rel": flagged.subject, "outcome": "flagged", "task": flagged.task_id,
                                 "units": judged}], controller=controller)["results"]
        self.assertEqual(result["file_state"], {
            "available": True, "state": "ready", "verdicts": 1, "pass": 2, "units": judged,
            "claimed_by_this_controller": False, "claimed_by_another_controller": False,
        })
        self.assertEqual(result["units"], judged)

    def test_an_unreadable_task_is_reported_and_the_review_still_runs(self):
        with patch.object(supervision.tasks, "get", side_effect=DatabaseError("database is locked")):
            facts = self.review([{"rel": "fixture/alpha.md", "outcome": "rejected", "task": 1}])
        self.assertEqual(facts["results"][0]["file_state"],
                         {"available": False, "error": "DatabaseError: database is locked"})

    def test_recent_outcomes_count_results_and_unfinished_files(self):
        recent = [{"rel": "a.md", "outcome": "completed"}, {"rel": "b.md", "outcome": "rejected"},
                  {"rel": "b.md", "outcome": "rejected"}, {"rel": "c.md", "outcome": "runner-failed"}]
        scheduler = Mock(cleanup_proven=True)
        scheduler.recent_results.return_value = recent
        facts = self.review([{"rel": "b.md", "outcome": "rejected"}], scheduler=scheduler)
        self.assertEqual(facts["recent_results"], {
            "available": True, "results": 4, "by_outcome": {"completed": 1, "rejected": 2, "runner-failed": 1},
            "files_not_completed": 2,
        })

    def test_recent_outcomes_keep_their_window_and_report_an_unreadable_scheduler(self):
        window = Mock(cleanup_proven=True)
        window.recent_results.return_value = [{"rel": f"{index}.md", "outcome": "completed"}
                                              for index in range(supervision.RECENT_OUTCOME_WINDOW + 5)]
        facts = self.review([{"rel": "a.md", "outcome": "rejected"}], scheduler=window)
        self.assertEqual(facts["recent_results"]["results"], supervision.RECENT_OUTCOME_WINDOW)
        broken = Mock(cleanup_proven=True)
        broken.recent_results.side_effect = OSError("results unavailable")
        facts = self.review([{"rel": "a.md", "outcome": "rejected"}], scheduler=broken)
        self.assertEqual(facts["recent_results"], {"available": False, "error": "OSError: results unavailable"})

    def test_a_backlog_keeps_its_newest_results_and_counts_the_rest(self):
        extra = 5
        results = [{"rel": f"fixture/{index:02d}.md", "outcome": "rejected"}
                   for index in range(controller_decisions.MAX_REVIEW_RESULTS + extra)]
        facts = self.review(results)
        self.assertEqual([result["rel"] for result in facts["results"]], [result["rel"] for result in results[extra:]])
        self.assertEqual(facts["results_not_shown"], extra)

    def test_a_batch_past_the_byte_bound_leaves_its_oldest_results_out_and_counts_them(self):
        wide = "\U0001d538" * 400
        results = [{"rel": f"fixture/{index:02d}-{wide}", "outcome": "rejected", "worker_id": wide, "error": wide,
                    "findings": [wide] * 3} for index in range(controller_decisions.MAX_REVIEW_RESULTS)]
        facts = self.review(results)
        shown = facts["results"]
        self.assertLess(len(shown), len(results))
        self.assertEqual([result["rel"] for result in shown],
                         [result["rel"][:400] for result in results[len(results) - len(shown):]])
        self.assertEqual(facts["results_not_shown"], len(results) - len(shown))
        self.assertLessEqual(len(json_text(facts, sort_keys=True).encode("utf-8")), controller_decisions.MAX_FACT_BYTES)
        controller_decisions.prompt_for("fixture-controller", "review", facts, [])


class FileOutcomeRuleTests(unittest.TestCase):
    def test_the_rule_names_file_outcomes_as_no_reason_to_pause(self):
        prompt = controller_decisions.prompt_for("fixture-controller", "review",
                                                 {"results": [{"outcome": "rejected"}]}, [])
        self.assertIn("is a file outcome, not a campaign failure", prompt)
        self.assertIn("never warrant a pause", prompt)
        self.assertIn("pass one flags the file's refused units", prompt)
        self.assertIn("its units accepted, flagged and set aside", prompt)

    def test_a_review_of_one_result_is_no_longer_a_stage(self):
        with self.assertRaises(controller_decisions.ControllerDecisionError):
            controller_decisions.prompt_for("fixture-controller", "result", {"recorded_result": {}}, [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.controller_decisions",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
    ],
}


if __name__ == "__main__":
    unittest.main()
