"""`scope task delete`: a ready task leaves the tasks table with its revisions and the tasks after it move up one place,
each keeping its number, while the plan keeps its revision; a completed or abandoned task is refused toward `adapt task abandon`, and a
task a blocker names keeps its rows."""

import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.scope import task_order_records as ordering
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt.plan_resume import resume_standalone_plan
from kaizen_components.savmi import help_text
from kaizen_components.savmi import parser
from kaizen_components.scope import service as scope_service

LISTED = (
    {"title": "First task", "summary": "Runs first."},
    {"title": "Second task", "summary": "Runs second."},
    {"title": "Third task", "summary": "Runs third."},
)


class TaskDeleteChecks(unittest.TestCase):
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
                           ordering,
                       )
        self.addCleanup(self.fixture.close)
        created = scope_plan_authoring.create_plan({**plan_payload(), "tasks": [dict(item) for item in LISTED]})
        self.plan_id, self.revision = created["id"], created["revision_id"]
        self.first, self.second, self.third = self._order()[1]

    def _order(self):
        record = plans.inspect_plan(self.plan_id)["record"]
        return record["current_revision_id"], [item["task_id"] for item in record["tasks"]]

    def _rows(self):
        return self.fixture.execute(
            "SELECT task_order, title FROM tasks WHERE plan_id=? ORDER BY task_order", (self.plan_id,)).fetchall()

    def _revisions(self):
        return dict(self.fixture.execute(
            "SELECT id, current_revision_id FROM tasks WHERE plan_id=?", (self.plan_id,)).fetchall())

    def _delete(self, task_id, revision=None):
        return ordering.delete_task(task_id, {"expected_plan_revision_id": revision or self._order()[0]})

    def _create(self, title):
        return scope_task_creation.create_task({"plan_id": self.plan_id,
                                  "expected_plan_revision_id": self._order()[0], "title": title,
                                  "summary": f"{title} runs."})

    def _close(self, task_id, action, **extra):
        return (scope_task_revision.revise_task(
                   task_id,
                   {
            "expected_revision_id": self._revisions()[task_id], "expected_plan_revision_id": self._order()[0],
            **extra},
               ) if action == "revise" else adapt_task_lifecycle.transition_task(
                   task_id,
                   {
            "expected_revision_id": self._revisions()[task_id], "expected_plan_revision_id": self._order()[0],
            **extra},
                   action,
               ))

    def test_delete_removes_the_task_and_moves_the_tasks_after_it_up(self):
        revisions = self._revisions()
        result = self._delete(self.second)
        self.assertEqual((result["plan_revision_id"], result["task_number"], result["moved_task_count"],
                          result["deleted_task_revision_count"]), (self.revision, 2, 1, 1))
        self.assertNotIn("tasks", result)
        self.assertEqual(self._order(), (self.revision, [self.first, self.third]))
        inspected = plans.inspect_plan(self.plan_id)
        self.assertEqual(
            [(item["task_number"], item["task_id"], item["task_revision_id"]) for item in inspected["record"]["tasks"]],
            [(1, self.first, revisions[self.first]), (3, self.third, revisions[self.third])])
        self.assertTrue(inspected["links_ok"])
        self.assertEqual(self._rows(), [(1, "First task"), (2, "Third task")])
        self.assertEqual(self._revisions(), {self.first: revisions[self.first], self.third: revisions[self.third]})
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM plan_revision WHERE plan_id=?",
                                              (self.plan_id,)).fetchone(), (1,))

    def test_the_deleted_task_leaves_no_row(self):
        self._delete(self.second)
        with self.assertRaises(KaizenDenied) as missing:
            tasks.inspect_task(self.second)
        self.assertEqual(missing.exception.code, "DENIED_RECORD_NOT_FOUND")
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM task_revision WHERE task_id=?",
                                              (self.second,)).fetchone(), (0,))
        listed = {item["id"]: item["state"] for item in tasks.list_tasks(self.plan_id)["records"]}
        self.assertEqual(listed, {self.first: "ready", self.third: "ready"})
        resumed = resume_standalone_plan(self.plan_id)
        self.assertEqual((resumed["task_count"], resumed["current"]["task_revision"]["task_id"]), (2, self.first))
        with self.assertRaises(KaizenDenied) as denied:
            self._delete(self.second)
        self.assertEqual(denied.exception.code, "DENIED_RECORD_NOT_FOUND")

    def test_a_task_a_blocker_names_keeps_its_rows(self):
        self.fixture.execute(
            "INSERT INTO blocker (id, task_revision_id, created_at, updated_at, category, state, title, summary, body, "
            "current_event_id, content_hash, model_execution_id, machine_id_hash, creator_kind) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("blk_1", self._revisions()[self.second], "2026-09-01T00:00:00+00:00", "2026-09-01T00:00:00+00:00",
             "dependency", "open", "Blocked", "Summary.", "Body.", "ble_1", "a" * 64, None, "a" * 64, "model"))
        self.fixture.db.commit()
        with self.assertRaises(KaizenDenied) as denied:
            self._delete(self.second)
        self.assertEqual((denied.exception.code, denied.exception.fields["references"]),
                         ("DENIED_TASK_REFERENCED", [{"table": "blocker", "column": "task_revision_id", "count": 1}]))
        self.assertIn("adapt task abandon", denied.exception.fields["required_action"])
        self.assertEqual(self._order()[1], [self.first, self.second, self.third])

    def test_tasks_created_after_a_delete_take_the_next_position(self):
        self._delete(self.second)
        for title in ("Fourth task", "Fifth task", "Sixth task"):
            self._create(title)
        names = ["First task", "Third task", "Fourth task", "Fifth task", "Sixth task"]
        titles = dict(self.fixture.execute("SELECT id, title FROM tasks WHERE plan_id=?", (self.plan_id,)).fetchall())
        self.assertEqual([titles[task_id] for task_id in self._order()[1]], names)
        self.assertEqual(self._rows(), list(enumerate(names, start=1)))
        self.assertEqual(resume_standalone_plan(self.plan_id)["task_count"], 5)

    def test_a_completed_or_abandoned_task_is_refused_toward_abandon(self):
        self._close(self.first, "abandon", reason="Dropped.")
        with self.assertRaises(KaizenDenied) as denied:
            self._delete(self.first)
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_TASK_HAS_WORK", "abandoned"))
        self.assertIn("adapt task abandon", denied.exception.fields["required_action"])
        self._close(self.third, "complete")
        with self.assertRaises(KaizenDenied) as denied:
            self._delete(self.third)
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_TASK_HAS_WORK", "completed"))
        self.assertIn("adapt task abandon", denied.exception.fields["required_action"])
        self.assertEqual(self._order()[1], [self.first, self.second, self.third])

    def test_delete_refusals_carry_a_required_action(self):
        with self.assertRaises(KaizenDenied) as denied:
            self._delete(self.second, "pr_stale")
        self.assertEqual(denied.exception.code, "DENIED_STALE_PLAN_REVISION")
        self.assertIn("required_action", denied.exception.fields)
        with self.assertRaises(KaizenDenied) as denied:
            ordering.delete_task(self.second, {"expected_plan_revision_id": self.revision,
                                               "expected_revision_id": "tr_x"})
        self.assertEqual((denied.exception.code, denied.exception.fields["unknown_fields"]),
                         ("DENIED_PAYLOAD_FIELDS", ["expected_revision_id"]))
        adapt_plan_lifecycle.transition_plan(
            self.plan_id,
            {"expected_revision_id": self.revision,
                                          "reason": "Stopped."},
            "abandon",
        )
        with self.assertRaises(KaizenDenied) as denied:
            self._delete(self.second)
        self.assertEqual((denied.exception.code, denied.exception.fields["abandon_reason"]),
                         ("DENIED_RECORD_ABANDONED", "Stopped."))
        self.assertIn("revise the abandoned plan", denied.exception.fields["required_action"])

    def test_the_leaf_parses_and_its_help_names_abandon(self):
        invocation = parser.parse(["scope", "task", "delete", "--id", self.second])
        payload = {"expected_plan_revision_id": self.revision}
        with patch.object(scope_service, '_payload', return_value=payload):
            result = scope_service.execute(invocation.leaf, invocation.options)
        self.assertEqual(self._order(), (result["plan_revision_id"], [self.first, self.third]))
        help_page = " ".join(help_text.render_leaf("scope", "task", "delete").split())
        self.assertIn("neither completed nor abandoned", help_page)
        self.assertIn("adapt task abandon", help_page)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        "kaizen_components.adapt.plan_resume",
        "kaizen_components.savmi.help_text",
        "kaizen_components.savmi.parser",
        'kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.request', 'kaizen_components.savmi.service_errors', 'kaizen_components.scope.service',
        "kaizen_components.scope.task_order_records",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
