"""A plan read verifies its tasks from the tasks table: the read builds one member per task and no history of task
sets, and a task whose stored digest no longer matches its revision is not hidden by a valid plan head."""

import unittest
import weakref
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
from kaizen_components.scope import plan_authoring, task_creation


class PlanReadMemoryChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, plans, plan_authoring, task_creation)
        self.addCleanup(self.fixture.close)
        payload = plan_payload()
        payload["tasks"] = [
            {"title": f"Bounded file outcome {index}",
             "summary": "Verify this isolated fixture file outcome."}
            for index in range(80)
        ]
        created = plan_authoring.create_plan(payload)
        self.plan_id = created["id"]
        for number in range(8):
            revision = self.fixture.execute(
                "SELECT current_revision_id FROM plans WHERE id=?",
                (self.plan_id,),
            ).fetchone()[0]
            task_creation.create_task({
                "plan_id": self.plan_id,
                "expected_plan_revision_id": revision,
                "title": f"Additional isolated outcome {number}",
                "summary": "Verify this additional isolated fixture outcome.",
            })

    def test_a_read_builds_one_member_per_task_and_keeps_none(self):
        counts = {"live": 0, "peak": 0, "created": 0}
        references = []

        def released(_reference):
            counts["live"] -= 1

        class TrackedDictionary(dict):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                if {"task_number", "task_id", "task_revision_id", "task_revision_hash"} <= self.keys():
                    counts["created"] += 1
                    counts["live"] += 1
                    counts["peak"] = max(counts["peak"], counts["live"])
                    references.append(weakref.ref(self, released))

        with patch.object(plans, "dict", TrackedDictionary, create=True):
            result = plans.inspect_plan(self.plan_id)
        self.assertTrue(result["content_hash_verified"])
        self.assertTrue(result["links_ok"])
        self.assertEqual(len(result["record"]["tasks"]), 88)
        self.assertLessEqual(counts["peak"], 88)
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM plan_revision WHERE plan_id=?",
                                              (self.plan_id,)).fetchone(), (1,))
        del result
        self.assertEqual(counts["live"], 0)

    def test_a_corrupt_task_digest_is_not_hidden_by_a_valid_plan_head(self):
        self.fixture.execute(
            "UPDATE tasks SET content_hash=? WHERE plan_id=? AND task_order=1", ("0" * 64, self.plan_id),
        )
        self.fixture.db.commit()
        result = plans.inspect_plan(self.plan_id)
        self.assertTrue(result["links_ok"])
        self.assertFalse(result["content_hash_verified"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.plan_aggregate_records",
        "kaizen_components.scope.plan_authoring",
        "kaizen_components.scope.task_creation",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
