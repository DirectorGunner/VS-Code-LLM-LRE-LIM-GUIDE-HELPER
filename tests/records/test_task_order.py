"""Focused checks for task numbers and task order: a plan runs its tasks in the order they are created, each task keeps
the number it was created with for life, neither is an input, `scope plan task_reorder` moves named ready tasks after a
named task or first while the plan keeps its revision, moves and deletes raise the plan's order_version so a paged
listing refuses a stale cursor, and a moved plan resumes and verifies in its new order."""

import sqlite3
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
import kaizen_components.scope.tasklist_revision as scope_tasklist_revision
from kaizen_components.adapt.plan_resume import resume_standalone_plan
from kaizen_components.scope import task_order_records as ordering
from kaizen_components.denials import KaizenDenied

LISTED = (
    {"title": "First task", "summary": "Runs first."},
    {"title": "Second task", "summary": "Runs second."},
    {"title": "Third task", "summary": "Runs third."},
)


class TaskOrderChecks(unittest.TestCase):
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
                           scope_tasklist_revision,
                           ordering,
                       )
        self.addCleanup(self.fixture.close)

    def _plan(self, listed=LISTED):
        created = scope_plan_authoring.create_plan({**plan_payload(), "tasks": [dict(item) for item in listed]})
        return created["id"], created["revision_id"]

    def _order(self, plan_id):
        record = plans.inspect_plan(plan_id)["record"]
        return record["current_revision_id"], [item["task_id"] for item in record["tasks"]]

    def _rows(self, plan_id):
        """The tasks table's (task_order, task_number, title) rows of the plan in its order."""

        return self.fixture.execute("SELECT task_order, task_number, title FROM tasks WHERE plan_id=? "
                                    "ORDER BY task_order", (plan_id,)).fetchall()

    def _counters(self, plan_id):
        return self.fixture.execute("SELECT next_task_number, order_version FROM plans WHERE id=?",
                                    (plan_id,)).fetchone()

    def _create(self, plan_id, revision_id, title, **extra):
        return scope_task_creation.create_task({"plan_id": plan_id,
                                  "expected_plan_revision_id": revision_id, "title": title,
                                  "summary": f"{title} runs.", **extra})

    def _move(self, plan_id, revision_id, task_ids, after=None):
        payload = {"expected_revision_id": revision_id, "task_ids": task_ids}
        if after is not None:
            payload["after_task_id"] = after
        return ordering.reorder_tasks(plan_id, payload)

    def _revision(self, task_id):
        return self.fixture.execute("SELECT current_revision_id FROM tasks WHERE id=?", (task_id,)).fetchone()[0]

    def _complete(self, plan_id, task_id):
        adapt_task_lifecycle.transition_task(
            task_id,
            {"expected_revision_id": self._revision(task_id), "expected_plan_revision_id": self._order(plan_id)[0]},
            "complete",
        )

    def _resume(self, plan_id):
        """The resume answer's task count, and its next task's number and id."""

        resumed = resume_standalone_plan(plan_id)
        current = resumed["current"]
        return resumed["task_count"], current["task_number"], current["task_revision"]["task_id"]

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        self.assertIn("required_action", denied.exception.fields)
        return denied.exception

    def test_plan_create_numbers_listed_tasks_from_one(self):
        plan_id, _revision = self._plan()
        self.assertEqual(self._rows(plan_id), [(1, 1, "First task"), (2, 2, "Second task"), (3, 3, "Third task")])
        self.assertEqual([item["task_number"] for item in plans.inspect_plan(plan_id)["record"]["tasks"]], [1, 2, 3])
        self.assertEqual(self._counters(plan_id), (4, 0))

    def test_created_tasks_take_the_next_number_and_place(self):
        plan_id, revision = self._plan(LISTED[:1])
        second = self._create(plan_id, revision, "Second task")
        third = self._create(plan_id, second["plan_revision_id"], "Third task")
        self.assertEqual((second["task_number"], third["task_number"]), (2, 3))
        self.assertNotIn("task_order", second)
        self.assertEqual(self._rows(plan_id), [(1, 1, "First task"), (2, 2, "Second task"), (3, 3, "Third task")])
        self.assertEqual(self._counters(plan_id), (4, 0))

    def test_neither_number_nor_place_is_an_input(self):
        plan_id, revision = self._plan(LISTED[:1])
        for field in ("task_order", "task_number"):
            with self.assertRaises(KaizenDenied) as denied:
                self._create(plan_id, revision, "Placed task", **{field: 2})
            self.assertEqual((denied.exception.code, denied.exception.fields["unknown_fields"]),
                             ("DENIED_PAYLOAD_FIELDS", [field]))
            with self.assertRaises(KaizenDenied) as denied:
                scope_plan_authoring.create_plan({**plan_payload(), "tasks": [{field: 1, **LISTED[0]}]})
            self.assertEqual((denied.exception.code, denied.exception.fields["unknown_fields"]),
                             ("DENIED_PAYLOAD_FIELDS", [field]))

    def test_a_deleted_number_is_never_given_again(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        deleted = ordering.delete_task(second, {"expected_plan_revision_id": revision})
        self.assertEqual((deleted["task_number"], deleted["moved_task_count"]), (2, 1))
        self.assertNotIn("tasks", deleted)
        self.assertEqual(self._rows(plan_id), [(1, 1, "First task"), (2, 3, "Third task")])
        fourth = self._create(plan_id, revision, "Fourth task")
        self.assertEqual(fourth["task_number"], 4)
        self.assertEqual(self._rows(plan_id)[-1], (3, 4, "Fourth task"))
        self.assertEqual(self._counters(plan_id), (5, 1))

    def test_a_task_number_never_changes(self):
        plan_id, _revision = self._plan()
        first = self._order(plan_id)[1][0]
        with self.assertRaises(sqlite3.DatabaseError) as raised:
            self.fixture.execute("UPDATE tasks SET task_number=9 WHERE id=?", (first,))
        self.assertIn("a task number is permanent", str(raised.exception))

    def test_revise_keeps_the_task_in_place_and_its_number(self):
        plan_id, revision = self._plan()
        order = self._order(plan_id)[1]
        revised = scope_task_revision.revise_task(
            order[1],
            {"expected_revision_id": self._revision(order[1]), "expected_plan_revision_id": revision,
             "title": "Second task, revised"},
        )
        record = plans.inspect_plan(plan_id)["record"]
        self.assertEqual([(item["task_number"], item["task_id"]) for item in record["tasks"]],
                         list(enumerate(order, start=1)))
        self.assertEqual(record["tasks"][1]["task_revision_id"], revised["revision_id"])

    def test_a_move_first_keeps_numbers_and_task_revisions(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        revisions = dict(self.fixture.execute(
            "SELECT id, current_revision_id FROM tasks WHERE plan_id=?", (plan_id,)).fetchall())
        result = self._move(plan_id, revision, [third])
        self.assertEqual((result["plan_revision_id"], result["moved_task_count"], result["after_task_id"]),
                         (revision, 3, None))
        self.assertEqual(result["tasks"], [{"task_id": third, "task_number": 3}])
        self.assertEqual(self._order(plan_id), (revision, [third, first, second]))
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM plan_revision WHERE plan_id=?",
                                              (plan_id,)).fetchone(), (1,))
        self.assertEqual(self._rows(plan_id), [(1, 3, "Third task"), (2, 1, "First task"), (3, 2, "Second task")])
        inspected = plans.inspect_plan(plan_id)
        self.assertEqual({item["task_id"]: item["task_revision_id"] for item in inspected["record"]["tasks"]},
                         revisions)
        self.assertTrue(inspected["links_ok"])
        fourth = self._create(plan_id, result["plan_revision_id"], "Fourth task")
        self.assertEqual(fourth["task_number"], 4)
        self.assertEqual(self._counters(plan_id), (5, 1))

    def test_a_move_after_a_task_places_the_named_block_in_its_order(self):
        plan_id, revision = self._plan([*LISTED, {"title": "Fourth task", "summary": "Runs fourth."}])
        first, second, third, fourth = self._order(plan_id)[1]
        self._move(plan_id, revision, [fourth, second], after=first)
        self.assertEqual(self._order(plan_id)[1], [first, fourth, second, third])
        self._move(plan_id, revision, [first], after=third)
        self.assertEqual(self._order(plan_id)[1], [fourth, second, third, first])
        self.assertEqual([row[1] for row in self._rows(plan_id)], [4, 2, 3, 1])

    def test_a_moved_plan_resumes_in_its_new_order(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        self.assertEqual(self._resume(plan_id), (3, 1, first))
        self._move(plan_id, revision, [third])
        self.assertEqual(self._resume(plan_id), (3, 3, third))
        self._complete(plan_id, third)
        self.assertEqual(self._resume(plan_id), (3, 1, first))

    def test_tasks_written_after_a_move_verify(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        self._move(plan_id, revision, [third])
        scope_task_revision.revise_task(
            second,
            {"expected_revision_id": self._revision(second), "expected_plan_revision_id": self._order(plan_id)[0],
             "title": "Second task, revised"},
        )
        fourth = self._create(plan_id, self._order(plan_id)[0], "Fourth task")
        self._move(plan_id, fourth["plan_revision_id"], [fourth["id"]])
        self.assertEqual(self._resume(plan_id), (4, 4, fourth["id"]))
        self.assertTrue(plans.inspect_plan(plan_id)["links_ok"])

    def test_an_unchanged_move_writes_nothing(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        for task_ids, after in (([first], None), ([second, third], first)):
            result = self._move(plan_id, revision, task_ids, after)
            self.assertTrue(result["unchanged"])
            self.assertEqual(result["plan_revision_id"], revision)
        self.assertEqual(self._order(plan_id), (revision, [first, second, third]))
        self.assertEqual(self._counters(plan_id), (4, 0))

    def test_completed_and_abandoned_tasks_never_move(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        self._complete(plan_id, first)
        denied = self.refused("DENIED_TASK_SETTLED", self._move, plan_id, revision, [third, first])
        self.assertEqual(denied.fields["task_ids"], [first])
        self._move(plan_id, revision, [third], after=first)
        self.assertEqual(self._order(plan_id)[1], [first, third, second])
        self._move(plan_id, revision, [second])
        self.assertEqual(self._order(plan_id)[1], [second, first, third])

    def test_a_task_list_revision_keeps_settled_tasks_in_their_order(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        self._complete(plan_id, first)
        self._complete(plan_id, second)
        denied = self.refused("DENIED_TASK_SETTLED", scope_tasklist_revision.revise_tasklist, plan_id,
                              {"expected_revision_id": revision,
                               "tasks": [{"id": second}, {"id": first}, {"id": third}]}, request=None)
        self.assertEqual(denied.fields["task_ids"], [second, first])
        self.assertEqual(self._order(plan_id)[1], [first, second, third])
        self.assertEqual(self._counters(plan_id), (4, 0))

    def test_a_stale_listing_cursor_is_refused(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        page = tasks.list_tasks(plan_id, 1)
        self.assertEqual([(item["id"], item["task_number"]) for item in page["records"]], [(first, 1)])
        self.assertNotIn("task_order", page["records"][0])
        fourth = self._create(plan_id, revision, "Fourth task")
        following = tasks.list_tasks(plan_id, 1, page["next_cursor"])
        self.assertEqual([item["id"] for item in following["records"]], [second])
        self._move(plan_id, revision, [fourth["id"]])
        self.refused("DENIED_CURSOR_STALE", tasks.list_tasks, plan_id, 1, following["next_cursor"])
        listed = tasks.list_tasks(plan_id, 10)
        self.assertEqual([item["task_number"] for item in listed["records"]], [4, 1, 2, 3])
        page = tasks.list_tasks(plan_id, 1)
        ordering.delete_task(third, {"expected_plan_revision_id": revision})
        self.refused("DENIED_CURSOR_STALE", tasks.list_tasks, plan_id, 1, page["next_cursor"])

    def test_move_refusals(self):
        plan_id, revision = self._plan()
        first, second, third = self._order(plan_id)[1]
        denied = self.refused("DENIED_TASK_NOT_IN_CURRENT_PLAN", self._move, plan_id, revision, [first, "t_unknown"])
        self.assertEqual(denied.fields["task_ids"], ["t_unknown"])
        for task_ids in ([], first, [first, 7], [first, first], [" "]):
            denied = self.refused("DENIED_FIELD_VALUE", self._move, plan_id, revision, task_ids)
            self.assertEqual(denied.fields["field"], "task_ids")
        for after in (first, "t_unknown", "", 7):
            denied = self.refused("DENIED_FIELD_VALUE", self._move, plan_id, revision, [first, second], after)
            self.assertEqual(denied.fields["field"], "after_task_id")
        with self.assertRaises(KaizenDenied) as raised:
            self._move(plan_id, "pr_stale", [first])
        self.assertEqual(raised.exception.code, "DENIED_STALE_REVISION")
        adapt_plan_lifecycle.transition_plan(plan_id, {"expected_revision_id": revision, "reason": "Stopped."},
                                             "abandon")
        with self.assertRaises(KaizenDenied) as raised:
            self._move(plan_id, self._order(plan_id)[0], [third])
        self.assertEqual(raised.exception.code, "DENIED_RECORD_ABANDONED")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation',
        "kaizen_components.scope.tasklist_revision",
        "kaizen_components.adapt.plan_resume",
        "kaizen_components.scope.task_order_records",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
