"""A goal lists the plans, programs and research records its work consists of: each id is validated at write and
carried in the revision digest, implement refuses while a listed record is ready, a revision of the goal, of a listed
record, or of work under that record returns the goal to ready unless the goal is abandoned, and a goal's abandonment
abandons nothing under it."""

import unittest

from records_fixture import RecordsFixture, owner_completes, plan_payload
from kaizen_components import db, goal_records, plan_aggregate_records as plans, program_records
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle
import kaizen_components.scope.goal_authoring as scope_goal_authoring
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.denials import KaizenDenied

GROUP = "group-goal"
GOAL = {"title": "Goal", "summary": "A goal.", "goal_text": "Intent."}


class GoalWorkChecks(unittest.TestCase):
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
                           adapt_goal_lifecycle,
                           goal_records,
                           scope_goal_authoring,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                       )
        self.addCleanup(self.fixture.close)

    def _plan(self, **extra):
        return scope_plan_authoring.create_plan({**plan_payload(), **extra})

    def _program(self, *members):
        payload = {"plan_group_id": GROUP, "title": "Program", "summary": "A program."}
        if members:
            payload["members"] = [{"plan_id": member["id"], "plan_revision_id": member["revision_id"]}
                                  for member in members]
        return scope_program_authoring.create_program(payload)

    def _goal(self, *work, **extra):
        return scope_goal_authoring.create_goal({**GOAL, "work_ids": [record["id"] for record in work], **extra})

    def _record(self, goal_id):
        return goal_records.inspect_goal(goal_id)["record"]

    def _move(self, goal, action, **payload):
        current = self._record(goal["id"])["current_revision_id"]
        with owner_completes(goal=False):
            return (scope_goal_authoring.revise_goal(goal["id"], {"expected_revision_id": current, **payload}) if action == "revise" else adapt_goal_lifecycle.transition_goal(
                       goal["id"],
                       {"expected_revision_id": current, **payload},
                       action=action,
                   ))

    def _refused(self, goal, action, **payload):
        with self.assertRaises(KaizenDenied) as denied:
            self._move(goal, action, **payload)
        self.assertIn("required_action", denied.exception.fields, denied.exception.code)
        return denied.exception

    def _plan_record(self, plan_id):
        return plans.inspect_plan(plan_id)["record"]

    def _finish_plan(self, plan_id):
        """Complete every ready task of the plan, which derives implemented, then complete the plan."""

        record = self._plan_record(plan_id)
        for task in record["tasks"]:
            if tasks.inspect_task(task["task_id"])["record"]["state"] == "ready":
                adapt_task_lifecycle.transition_task(
                    task["task_id"],
                    {"expected_revision_id": task["task_revision_id"],
                                                     "expected_plan_revision_id": record["current_revision_id"]},
                    "complete",
                )
        with owner_completes(plan=False, research=False):
            adapt_plan_lifecycle.transition_plan(plan_id, {"expected_revision_id": record["current_revision_id"]},
                                                 "complete")

    def _finish_program(self, program_id):
        """Complete the program, implemented once its members are."""

        current = program_records.inspect_program(program_id)["record"]["current_revision_id"]
        with owner_completes(program=False):
            adapt_program_lifecycle.transition_program(program_id, {"expected_revision_id": current}, "complete")

    def _revise_plan(self, plan_id, **fields):
        current = self._plan_record(plan_id)["current_revision_id"]
        return scope_plan_authoring.revise_plan(plan_id, {"expected_revision_id": current, **fields})

    def _revise_program(self, program_id, **fields):
        current = program_records.inspect_program(program_id)["record"]["current_revision_id"]
        return scope_program_authoring.revise_program(program_id, {"expected_revision_id": current, **fields})

    def test_a_goal_lists_existing_records_once_and_the_list_is_content(self):
        plan, program = self._plan(), self._program()
        goal = self._goal(plan, program)
        self.assertEqual((goal["status"], goal["state"], goal["work_count"]), ("OK", "ready", 2))
        inspected = goal_records.inspect_goal(goal["id"])
        self.assertEqual(inspected["record"]["work_ids"], [plan["id"], program["id"]])
        self.assertTrue(inspected["content_hash_verified"] and inspected["links_ok"])
        self.assertEqual(self.fixture.execute("SELECT work_ids FROM goals WHERE id=?", (goal["id"],)).fetchone(),
                         (f'["{plan["id"]}","{program["id"]}"]',))
        for work_ids, code, detail in (
            (["p_missing"], "DENIED_RECORD_NOT_FOUND", {"id": "p_missing", "table": "plans", "field": "work_ids"}),
            (["prg_missing"], "DENIED_RECORD_NOT_FOUND", {"id": "prg_missing", "table": "programs"}),
            ([plan["id"], plan["id"]], "DENIED_DUPLICATE_REFERENCE", {"field": "work_ids", "id": plan["id"]}),
            (plan["id"], "DENIED_FIELD_VALUE", {"field": "work_ids"}),
            ([""], "DENIED_FIELD_VALUE", {"field": "work_ids"}),
        ):
            with self.subTest(work_ids=work_ids):
                with self.assertRaises(KaizenDenied) as denied:
                    scope_goal_authoring.create_goal({**GOAL, "work_ids": work_ids})
                self.assertEqual(denied.exception.code, code)
                self.assertEqual({key: denied.exception.fields[key] for key in detail}, detail)
                self.assertIn("required_action", denied.exception.fields)
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM goals").fetchone(), (1,))
        kept = self._move(goal, "revise", title="Renamed")
        self.assertEqual((kept["revision_number"], kept["work_count"]), (2, 2))
        self.assertEqual(self._record(goal["id"])["work_ids"], [plan["id"], program["id"]])
        cleared = self._move(goal, "revise", work_ids=[])
        self.assertEqual((cleared["revision_number"], cleared["work_count"], cleared["state"]), (3, 0, "ready"))
        self._refused(goal, "revise", work_ids=["p_missing"])
        inspected = goal_records.inspect_goal(goal["id"])
        self.assertEqual([revision["work_ids"] for revision in inspected["revisions"]],
                         [[plan["id"], program["id"]], [plan["id"], program["id"]], []])
        self.assertTrue(inspected["content_hash_verified"] and inspected["links_ok"])
        listed = goal_records.list_goals()["records"]
        self.assertEqual([(row["id"], row["state"]) for row in listed], [(goal["id"], "ready")])
        self.assertEqual(goal_records.search_goals({"query": "Renamed"})["records"][0]["state"], "ready")

    def test_implement_refuses_while_a_listed_record_is_ready(self):
        member = self._plan(plan_group_id=GROUP)
        plan, program = self._plan(), self._program(member)
        goal = self._goal(plan, program)
        denied = self._refused(goal, "implement")
        self.assertEqual((denied.code, denied.fields["ready_work_ids"]),
                         ("DENIED_RECORD_ITEMS_READY", [plan["id"], program["id"]]))
        self.assertEqual(self._record(goal["id"])["state"], "ready")
        self._finish_plan(plan["id"])
        self.assertEqual(self._refused(goal, "implement").fields["ready_work_ids"], [program["id"]])
        self._finish_plan(member["id"])
        self._finish_program(program["id"])
        implemented = self._move(goal, "implement")
        self.assertEqual((implemented["state"], implemented["revision_id"]), ("implemented", goal["revision_id"]))
        self.assertTrue(self._move(goal, "implement")["unchanged"])
        self.assertEqual(self._move(goal, "complete")["state"], "completed")
        self.assertTrue(self._move(goal, "complete")["unchanged"])
        self.assertEqual(self._refused(goal, "implement").code, "DENIED_RECORD_COMPLETED")
        self.assertEqual(self._record(goal["id"])["state"], "completed")
        # A listed record at implemented does not hold the goal; only ready does.
        other = self._plan()
        record = self._plan_record(other["id"])
        task = record["tasks"][0]
        adapt_task_lifecycle.transition_task(
            task["task_id"],
            {"expected_revision_id": task["task_revision_id"],
                                             "expected_plan_revision_id": other["revision_id"]},
            "complete",
        )
        self.assertEqual(self._plan_record(other["id"])["state"], "implemented")
        self.assertEqual(self._move(self._goal(other), "implement")["state"], "implemented")

    def test_a_revision_of_a_listed_record_or_of_work_under_it_returns_the_goal(self):
        plan = self._plan()
        self._finish_plan(plan["id"])
        goal = self._goal(plan)
        self._move(goal, "implement")
        revised = self._revise_plan(plan["id"], title="Renamed")
        self.assertEqual(revised["returned_goal_ids"], [goal["id"]])
        self.assertNotIn("returned_program_id", revised)
        record = self._record(goal["id"])
        self.assertEqual((record["state"], record["current_revision_id"]), ("ready", goal["revision_id"]))
        # The revised plan holds a settled task, so it is progressing, which does not hold the goal.
        self.assertEqual(self._plan_record(plan["id"])["state"], "progressing")
        self._move(goal, "implement")
        self._move(goal, "complete")
        task = self._plan_record(plan["id"])["tasks"][0]
        scope_task_revision.revise_task(
            task["task_id"],
            {"expected_revision_id": task["task_revision_id"],
                                             "expected_plan_revision_id": self._plan_record(plan["id"])["current_revision_id"],
                                             "title": "Renamed task"},
        )
        self.assertEqual(self._record(goal["id"])["state"], "ready")
        self._finish_plan(plan["id"])
        self._move(goal, "implement")
        scope_task_creation.create_task({"plan_id": plan["id"],
                           "expected_plan_revision_id": self._plan_record(plan["id"])["current_revision_id"],
                           "title": "More", "summary": "More work."})
        self.assertEqual(self._record(goal["id"])["state"], "ready")

    def test_a_program_revision_or_a_member_revision_returns_a_goal_listing_the_program(self):
        member = self._plan(plan_group_id=GROUP)
        program = self._program(member)
        self._finish_plan(member["id"])
        self._finish_program(program["id"])
        goal = self._goal(program)
        self._move(goal, "implement")
        revised = self._revise_plan(member["id"], title="Renamed member")
        self.assertEqual((revised["returned_program_id"], revised["returned_goal_ids"]), (program["id"], [goal["id"]]))
        self.assertEqual(self._record(goal["id"])["state"], "ready")
        self.assertEqual(program_records.inspect_program(program["id"])["record"]["state"], "progressing")
        self._move(goal, "implement")
        revised = self._revise_program(program["id"], title="Renamed")
        self.assertEqual((revised["state"], revised["returned_goal_ids"]), ("progressing", [goal["id"]]))
        self.assertEqual(self._record(goal["id"])["state"], "ready")

    def test_an_abandoned_goal_stays_and_its_abandonment_touches_nothing_under_it(self):
        plan = self._plan()
        goal = self._goal(plan)
        abandoned = self._move(goal, "abandon", reason="Stopped.")
        self.assertEqual((abandoned["state"], abandoned["abandon_reason"]), ("abandoned", "Stopped."))
        record = self._record(goal["id"])
        self.assertEqual((record["state"], record["abandon_reason"], record["abandoned_by"]),
                         ("abandoned", "Stopped.", None))
        self.assertEqual(self.fixture.execute("SELECT state, abandoned_by FROM plans WHERE id=?",
                                              (plan["id"],)).fetchone(), ("ready", None))
        revised = self._revise_plan(plan["id"], title="Renamed")
        self.assertNotIn("returned_goal_ids", revised)
        self.assertEqual(self._record(goal["id"])["state"], "abandoned")
        for action in ("implement", "complete"):
            self.assertEqual(self._refused(goal, action).code, "DENIED_RECORD_ABANDONED")
        self.assertTrue(self._move(goal, "abandon", reason="Again.")["unchanged"])
        returned = self._move(goal, "revise", summary="Resumed.")
        self.assertEqual((returned["state"], returned["revision_number"]), ("ready", 2))
        record = self._record(goal["id"])
        self.assertEqual((record["state"], record["abandon_reason"]), ("ready", None))
        self.assertEqual(self.fixture.execute("SELECT state FROM plans WHERE id=?", (plan["id"],)).fetchone(),
                         ("ready",))
        self.assertEqual(self._refused(goal, "complete").code, "DENIED_RECORD_NOT_IMPLEMENTED")
        with self.assertRaises(KaizenDenied) as stale:
            adapt_goal_lifecycle.transition_goal(
                goal["id"],
                {"expected_revision_id": goal["revision_id"]},
                action="implement",
            )
        self.assertEqual(stale.exception.code, "DENIED_STALE_REVISION")
        self.assertIn("scope goal return", stale.exception.fields["required_action"])
        with self.assertRaises(KaizenDenied):
            self._move(goal, "abandon")
        with self.assertRaises(KaizenDenied) as unknown:
            self._move(goal, "implement", title="Moved")
        self.assertEqual(unknown.exception.code, "DENIED_PAYLOAD_FIELDS")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.goal_lifecycle', 'kaizen_components.goal_records', 'kaizen_components.scope.goal_authoring',
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        "kaizen_components.plan_cascade_records",
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.scope.task_order_records",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
