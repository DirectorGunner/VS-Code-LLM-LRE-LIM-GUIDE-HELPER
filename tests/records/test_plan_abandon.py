"""Focused checks for plan states: abandoning a plan abandons each ready task of its current revision stamped with
the plan's id and leaves the others as they were, a revision of the plan returns exactly the tasks its abandonment
stamped and resumes at the first of them, a task abandoned on its own returns only through its own revision, and
each state move refuses what the state forbids."""

import unittest

from records_fixture import RecordsFixture, owner_completes, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt.plan_resume import resume_standalone_plan

LISTED = (
    {"title": "First task", "summary": "Runs first."},
    {"title": "Second task", "summary": "Runs second."},
    {"title": "Third task", "summary": "Runs third."},
)


class PlanAbandonChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           adapt_task_lifecycle,
                           scope_task_revision,
                           tasks,
                           scope_task_creation,
                           scope_task_revision,
                       )
        self.addCleanup(self.fixture.close)
        self.plan_id = scope_plan_authoring.create_plan({**plan_payload(), "tasks": [dict(item) for item in LISTED]})["id"]
        self.first, self.second, self.third = (
            item["task_id"] for item in plans.inspect_plan(self.plan_id)["record"]["tasks"])

    def _plan_revision(self):
        return plans.inspect_plan(self.plan_id)["record"]["current_revision_id"]

    def _task(self, task_id, action, **extra):
        revision = self.fixture.execute(
            "SELECT current_revision_id FROM tasks WHERE id=?", (task_id,)).fetchone()[0]
        return (scope_task_revision.revise_task(
                   task_id,
                   {"expected_revision_id": revision,
                                            "expected_plan_revision_id": self._plan_revision(),
                                            **extra},
               ) if action == "revise" else adapt_task_lifecycle.transition_task(
                   task_id,
                   {"expected_revision_id": revision,
                                            "expected_plan_revision_id": self._plan_revision(),
                                            **extra},
                   action,
               ))

    def _plan(self, action, **extra):
        return (scope_plan_authoring.revise_plan(
                   self.plan_id,
                   {"expected_revision_id": self._plan_revision(),
                                                 **extra},
               ) if action == "revise" else adapt_plan_lifecycle.transition_plan(
                   self.plan_id,
                   {"expected_revision_id": self._plan_revision(),
                                                 **extra},
                   action,
               ))

    def _states(self):
        return self.fixture.execute(
            "SELECT id, state, abandon_reason, abandoned_by FROM tasks WHERE plan_id=? ORDER BY task_order",
            (self.plan_id,)).fetchall()

    def _assert_linked(self):
        inspected = plans.inspect_plan(self.plan_id)
        self.assertTrue(inspected["links_ok"])
        current = dict(self.fixture.execute(
            "SELECT id, current_revision_id FROM tasks WHERE plan_id=?", (self.plan_id,)).fetchall())
        self.assertEqual({item["task_id"]: item["task_revision_id"] for item in inspected["record"]["tasks"]},
                         current)
        return inspected

    def test_abandoning_a_plan_abandons_its_ready_tasks(self):
        self._task(self.first, "complete")
        self._task(self.second, "abandon", reason="Dropped.")
        revision = self._plan_revision()
        result = self._plan("abandon", reason="Stopped.")
        self.assertEqual((result["state"], result["abandon_reason"], result["abandoned_task_ids"],
                          result["revision_id"]), ("abandoned", "Stopped.", [self.third], revision))
        # The reason lives on the plan; a task the cascade took down carries the plan's id instead.
        self.assertEqual(self._states(), [(self.first, "completed", None, None),
                                          (self.second, "abandoned", "Dropped.", None),
                                          (self.third, "abandoned", None, self.plan_id)])
        self.assertEqual(self.fixture.execute(
            "SELECT state, abandon_reason, abandoned_by, current_revision_id FROM plans WHERE id=?",
            (self.plan_id,)).fetchone(), ("abandoned", "Stopped.", None, revision))
        self._assert_linked()
        self.assertTrue(self._plan("abandon", reason="Again.")["unchanged"])
        with self.assertRaises(KaizenDenied) as denied:
            self._plan("complete")
        self.assertEqual((denied.exception.code, denied.exception.fields["abandon_reason"]),
                         ("DENIED_RECORD_ABANDONED", "Stopped."))
        self.assertIn("revise the abandoned plan", denied.exception.fields["required_action"])
        with self.assertRaises(KaizenDenied) as denied:
            resume_standalone_plan(self.plan_id)
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_STANDALONE_PLAN_NOT_EXECUTABLE", "abandoned"))
        self.assertIn("required_action", denied.exception.fields)
        # A task revised back to ready returns the abandoned plan to progressing, so its work can be reworked.
        returned = self._task(self.third, "revise", title="Reworked")
        self.assertEqual((returned["state"], returned["plan_state"]), ("ready", "progressing"))
        self.assertEqual(self.fixture.execute(
            "SELECT state, abandon_reason, abandoned_by FROM plans WHERE id=?",
            (self.plan_id,)).fetchone(), ("progressing", None, None))

    def test_a_revision_of_the_plan_returns_what_its_abandonment_stamped(self):
        self._task(self.second, "abandon", reason="Dropped.")
        result = self._plan("abandon", reason="Stopped.")
        self.assertEqual(result["abandoned_task_ids"], [self.first, self.third])
        revised = self._plan("revise", title="Plan, revised")
        self.assertEqual((revised["state"], revised["revision_number"], revised["returned_task_ids"]),
                         ("progressing", 2, [self.first, self.third]))
        self.assertEqual(self._states(), [(self.first, "ready", None, None),
                                          (self.second, "abandoned", "Dropped.", None),
                                          (self.third, "ready", None, None)])
        self.assertEqual(self.fixture.execute(
            "SELECT state, abandon_reason, abandoned_by FROM plans WHERE id=?",
            (self.plan_id,)).fetchone(), ("progressing", None, None))
        self._assert_linked()
        resumed = resume_standalone_plan(self.plan_id)
        self.assertEqual((resumed["task_count"], resumed["resume_state"], resumed["current"]["task_number"],
                          resumed["current"]["task_revision"]["task_id"], resumed["plan"]["state"]),
                         (3, "task", 1, self.first, "progressing"))
        self._task(self.first, "complete")
        # A task abandoned on its own returns only through its own revision.
        returned = self._task(self.second, "revise", summary="Runs second, after all.")
        self.assertEqual((returned["state"], returned["abandon_reason"], returned["revision_number"]),
                         ("ready", None, 2))
        current = resume_standalone_plan(self.plan_id)["current"]
        self.assertEqual((current["task_number"], current["task_revision"]["task_id"]), (2, self.second))
        self.assertNotIn("returned_task_ids", self._plan("revise", title="Plan, revised again"))

    def test_each_state_move_refuses_what_the_state_forbids(self):
        self._task(self.first, "complete")
        self._task(self.second, "abandon", reason="Dropped.")
        with self.assertRaises(KaizenDenied) as denied:
            self._task(self.first, "abandon", reason="Undo.")
        self.assertEqual(denied.exception.code, "DENIED_RECORD_COMPLETED")
        with self.assertRaises(KaizenDenied) as denied:
            self._task(self.second, "complete")
        self.assertEqual((denied.exception.code, denied.exception.fields["abandon_reason"]),
                         ("DENIED_RECORD_ABANDONED", "Dropped."))
        self.assertTrue(self._task(self.first, "complete")["unchanged"])
        self.assertTrue(self._task(self.second, "abandon", reason="Again.")["unchanged"])
        self.assertEqual(self._states()[1], (self.second, "abandoned", "Dropped.", None))
        with self.assertRaises(KaizenDenied) as denied:
            self._plan("complete")
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_RECORD_NOT_IMPLEMENTED", "progressing"))
        self.assertEqual(resume_standalone_plan(self.plan_id)["current"]["task_revision"]["task_id"], self.third)
        # The last task settled derives implemented.
        self._task(self.third, "complete")
        self.assertEqual(plans.inspect_plan(self.plan_id)["record"]["state"], "implemented")
        with self.assertRaises(KaizenDenied) as denied:
            resume_standalone_plan(self.plan_id)
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_STANDALONE_PLAN_NOT_EXECUTABLE", "implemented"))
        with owner_completes(plan=False):
            self.assertEqual(self._plan("complete")["state"], "completed")
        with self.assertRaises(KaizenDenied) as denied:
            self._plan("abandon", reason="Too late.")
        self.assertEqual(denied.exception.code, "DENIED_RECORD_COMPLETED")
        revised = self._plan("revise", title="Plan, revised")
        self.assertEqual((revised["state"], plans.inspect_plan(self.plan_id)["record"]["state"]),
                         ("progressing", "progressing"))
        self.assertNotIn("returned_task_ids", revised)
        self.assertEqual(resume_standalone_plan(self.plan_id)["resume_state"], "awaiting-task")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        "kaizen_components.adapt.plan_resume",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
