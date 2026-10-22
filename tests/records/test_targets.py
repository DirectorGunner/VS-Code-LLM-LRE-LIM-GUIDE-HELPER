"""Focused explicit target and independent-plan regression checks."""

import unittest

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components import program_records
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import contract


class TargetChecks(unittest.TestCase):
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
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                       )
        self.addCleanup(self.fixture.close)

    def test_each_lifecycle_refuses_an_action_other_than_complete_or_abandon_without_a_write(self):
        plan = scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": "group-guard"})
        task = plans.inspect_plan(plan["id"])["record"]["tasks"][0]
        program = scope_program_authoring.create_program({
            "plan_group_id": "group-guard", "title": "Program", "summary": "A program.",
            "members": [{"plan_id": plan["id"], "plan_revision_id": plan["revision_id"]}]})
        calls = (
            lambda: adapt_plan_lifecycle.transition_plan(plan["id"], {"expected_revision_id": plan["revision_id"]},
                                                         "implement"),
            lambda: adapt_program_lifecycle.transition_program(
                program["id"], {"expected_revision_id": program["revision_id"]}, "implement"),
            lambda: adapt_task_lifecycle.transition_task(task["task_id"], {
                "expected_revision_id": task["task_revision_id"],
                "expected_plan_revision_id": plan["revision_id"]}, "implement"),
        )
        before = list(self.fixture.db.iterdump())
        for call in calls:
            with self.assertRaises(KaizenDenied) as denied:
                call()
            self.assertEqual((denied.exception.code, denied.exception.fields["allowed"]),
                             ("DENIED_ACTION_INVALID", ["complete", "abandon"]))
            self.assertIn("required_action", denied.exception.fields)
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_independent_plans_complete_their_own_tasks(self):
        for _number in range(2):
            created = scope_plan_authoring.create_plan(plan_payload())
            task = plans.inspect_plan(created["id"])["record"]["tasks"][0]
            payload = {
                "expected_revision_id": task["task_revision_id"],
                "expected_plan_revision_id": created["revision_id"],
            }
            completed = adapt_task_lifecycle.transition_task(task["task_id"], payload, "complete")
            self.assertEqual((completed["id"], completed["state"]), (task["task_id"], "completed"))
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM tasks WHERE state='completed'").fetchone()[0], 2)

    def test_the_last_task_derives_implemented_on_only_its_plan_and_complete_checks_revision(self):
        created = scope_plan_authoring.create_plan(plan_payload())
        other = scope_plan_authoring.create_plan(plan_payload())
        task = plans.inspect_plan(created["id"])["record"]["tasks"][0]
        payload = {"expected_revision_id": created["revision_id"]}
        with self.assertRaises(KaizenDenied) as denied:
            adapt_plan_lifecycle.transition_plan(created["id"], payload, "complete")
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_RECORD_NOT_IMPLEMENTED", "ready"))
        adapt_task_lifecycle.transition_task(
            task["task_id"],
            {"expected_revision_id": task["task_revision_id"],
                                             "expected_plan_revision_id": created["revision_id"]},
            "complete",
        )
        # Deriving implemented is a state move on the head row, so the plan keeps the revision it had.
        record = plans.inspect_plan(created["id"])["record"]
        self.assertEqual((record["current_revision_id"], record["state"]), (created["revision_id"], "implemented"))
        self.assertEqual(plans.inspect_plan(other["id"])["record"]["state"], "ready")
        with self.assertRaises(KaizenDenied) as denied:
            adapt_plan_lifecycle.transition_plan(created["id"], {"expected_revision_id": "stale"}, "complete")
        self.assertEqual(denied.exception.code, "DENIED_STALE_REVISION")

    def test_resume_is_read_only_and_state_moves_are_anchored(self):
        for area in ("plan", "program"):
            leaf = contract.LEAVES[("adapt", area, "resume")]
            self.assertEqual(leaf.flags, ("--output_json", "--id"))
            for verb in ("complete", "abandon"):
                self.assertIn("--id", contract.LEAVES[("adapt", area, verb)].flags)
            for verb in ("start", "reopen", "implement"):
                self.assertNotIn(("adapt", area, verb), contract.LEAVES)
        self.assertNotIn(("adapt", "task", "resume"), contract.LEAVES)
        self.assertNotIn(("adapt", "task", "reopen"), contract.LEAVES)
        self.assertNotIn(("adapt", "program", "release"), contract.LEAVES)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.savmi.contract",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main(verbosity=2)
