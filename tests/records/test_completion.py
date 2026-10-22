"""Atomic completion and rollback checks."""

import copy
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt import service as adapt_service
from kaizen_components.savmi import parser


def open_task():
    created = scope_plan_authoring.create_plan(plan_payload())
    task = plans.inspect_plan(created["id"])["record"]["tasks"][0]
    return task["task_id"], {"expected_revision_id": task["task_revision_id"],
                             "expected_plan_revision_id": created["revision_id"]}


class CompletionChecks(unittest.TestCase):
    def test_every_write_failure_rolls_back_entire_command(self):
        observed_success = False
        for fail_after in range(1, 65):
            with self.subTest(fail_after=fail_after):
                fixture = RecordsFixture(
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
                try:
                    task_id, payload = open_task()
                    before = list(fixture.db.iterdump())
                    execute = fixture.execute
                    writes = 0

                    def injecting(sql, parameters=()):
                        nonlocal writes
                        result = execute(sql, parameters)
                        if sql.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
                            writes += 1
                            if writes == fail_after:
                                raise RuntimeError("injected after write")
                        return result

                    with patch.object(fixture, "execute", injecting):
                        try:
                            result = adapt_task_lifecycle.transition_task(task_id, payload, "complete")
                        except RuntimeError as error:
                            self.assertEqual(str(error), "injected after write")
                            self.assertEqual(list(fixture.db.iterdump()), before)
                        else:
                            # The task head, the plan head, and the plan's derived state: a completion writes no
                            # revision.
                            self.assertEqual(writes, 3)
                            self.assertEqual(result["state"], "completed")
                            observed_success = True
                            break
                finally:
                    fixture.close()
        self.assertTrue(observed_success)

    def test_cli_completion_leaves_its_input_unchanged(self):
        fixture = RecordsFixture(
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
        self.addCleanup(fixture.close)
        task_id, payload = open_task()
        original = copy.deepcopy(payload)
        invocation = parser.parse(["adapt", "task", "complete", "--id", task_id])
        with patch.object(adapt_service, '_payload', return_value=payload):
            result = adapt_service.execute(invocation.leaf, invocation.options)
        self.assertEqual(payload, original)
        self.assertEqual(result["state"], "completed")

    def test_another_plans_revision_leaves_both_records_unchanged(self):
        fixture = RecordsFixture(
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
        self.addCleanup(fixture.close)
        task_id, payload = open_task()
        other = scope_plan_authoring.create_plan(plan_payload())
        other_task = plans.inspect_plan(other["id"])["record"]["tasks"][0]
        wrong = {**payload, "expected_plan_revision_id": other["revision_id"]}
        before = list(fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            adapt_task_lifecycle.transition_task(task_id, wrong, "complete")
        self.assertEqual(denied.exception.code, "DENIED_STALE_PLAN_REVISION")
        with self.assertRaises(KaizenDenied) as denied:
            adapt_task_lifecycle.transition_task(other_task["task_id"], payload, "complete")
        self.assertEqual(denied.exception.code, "DENIED_STALE_REVISION")
        self.assertEqual(list(fixture.db.iterdump()), before)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        'kaizen_components.adapt.service', 'kaizen_components.savmi.lifecycle_reads', 'kaizen_components.savmi.request',
        "kaizen_components.savmi.parser",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main(verbosity=2)
