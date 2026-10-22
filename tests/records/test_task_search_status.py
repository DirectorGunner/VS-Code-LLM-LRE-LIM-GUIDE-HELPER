"""Focused checks for adapt task search --status: a plan's tasks of one state come back in their order, the limit
counts only tasks of that state, a Spanish state word selects the same tasks, and a state outside the domain is
refused."""

import unittest

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.adapt import service
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.savmi.request import prepare_options

SEARCH = LEAVES[("adapt", "task", "search")]
LISTED = [{"title": f"Task {number}", "summary": f"Task {number} runs."} for number in range(1, 7)]


class TaskSearchStatusChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, plans, tasks, adapt_task_lifecycle, scope_plan_authoring)
        self.addCleanup(self.fixture.close)
        created = scope_plan_authoring.create_plan({**plan_payload(), "tasks": [dict(item) for item in LISTED]})
        self.plan_id = created["id"]
        record = plans.inspect_plan(self.plan_id)["record"]
        revision = record["current_revision_id"]
        listed = [(item["task_id"], item["task_revision_id"]) for item in record["tasks"]]
        for index in (0, 2):
            adapt_task_lifecycle.transition_task(listed[index][0], {
                "expected_revision_id": listed[index][1], "expected_plan_revision_id": revision}, "complete")
        adapt_task_lifecycle.transition_task(listed[4][0], {
            "expected_revision_id": listed[4][1], "expected_plan_revision_id": revision, "reason": "Not needed."},
            "abandon")

    def search(self, **options):
        return service.execute(SEARCH, {"--plan": self.plan_id, **options})

    def numbers(self, answer):
        return [row["task_number"] for row in answer["records"]]

    def test_each_state_lists_its_tasks_in_order(self):
        self.assertEqual(self.numbers(self.search(**{"--status": "ready"})), [2, 4, 6])
        self.assertEqual(self.numbers(self.search(**{"--status": "completed"})), [1, 3])
        self.assertEqual(self.numbers(self.search(**{"--status": "abandoned"})), [5])
        self.assertEqual(self.numbers(self.search()), [1, 2, 3, 4, 5, 6])

    def test_the_limit_counts_only_tasks_of_the_state(self):
        answer = self.search(**{"--status": "ready", "--limit": "2"})
        self.assertEqual(self.numbers(answer), [2, 4])
        self.assertTrue(answer["has_more"])

    def test_a_spanish_state_word_selects_the_same_tasks(self):
        with catalogue.using_language("spanish"):
            options = prepare_options(SEARCH, {"--plan": self.plan_id, "--status": "listo"})
            answer = service.execute(SEARCH, options)
        self.assertEqual(self.numbers(answer), [2, 4, 6])

    def test_a_state_outside_the_domain_is_refused(self):
        with self.assertRaises(KaizenDenied) as denied:
            prepare_options(SEARCH, {"--plan": self.plan_id, "--status": "progressing"})
        self.assertEqual(denied.exception.code, "DENIED_FLAG_VALUE_INVALID")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.plan_owned_task_records", "kaizen_components.adapt.service",
                 "kaizen_components.savmi.choice_contract"],
}


if __name__ == "__main__":
    unittest.main()
