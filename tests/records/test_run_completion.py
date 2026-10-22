"""Focused checks for the run check of adapt task complete: a run task on a test module under tests/ completes only on
that module's test_timing row measured at or after the task was created, and every other run task passes unchecked."""

import unittest

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.adapt.task_completion_check import check_completion
from kaizen_components.denials import KaizenDenied

MODULE_FILE = "tests/records/test_draft_verbs.py"
OLDER, NEWER = "2000-01-01T00:00:00+00:00", "2999-01-01T00:00:00+00:00"


class RunCompletionChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, plans, tasks, adapt_task_lifecycle, scope_plan_authoring)
        self.addCleanup(self.fixture.close)

    def timing(self, module, measured_at):
        self.fixture.execute("INSERT INTO test_timing (module, last_seconds, runs, measured_at) VALUES (?, 1.0, 1, ?) "
                             "ON CONFLICT(module) DO UPDATE SET measured_at=excluded.measured_at",
                             (module, measured_at))
        self.fixture.db.commit()

    def run_task(self, target, created_at="2026-10-09T00:00:00+00:00"):
        return {"id": "t_run", "action": "run", "target": target, "created_at": created_at}

    def test_a_test_module_run_needs_a_timing_row_since_the_task(self):
        task = self.run_task(MODULE_FILE)
        with self.assertRaises(KaizenDenied) as missing:
            check_completion(task, self.fixture)
        self.assertEqual((missing.exception.code, missing.exception.fields["module"]),
                         ("DENIED_TASK_RUN_UNRECORDED", "records.test_draft_verbs"))
        self.assertIsNone(missing.exception.fields["measured_at"])
        self.timing("records.test_draft_verbs", OLDER)
        with self.assertRaises(KaizenDenied) as older:
            check_completion(task, self.fixture)
        self.assertEqual(older.exception.fields["measured_at"], OLDER)
        self.assertIn("verify test run", older.exception.fields["required_action"])
        self.timing("records.test_draft_verbs", NEWER)
        self.assertEqual(check_completion(task, self.fixture),
                         {"checked": "run", "target": MODULE_FILE, "module": "records.test_draft_verbs",
                          "measured_at": NEWER})

    def test_a_top_level_test_module_runs_by_its_bare_name(self):
        with self.assertRaises(KaizenDenied) as missing:
            check_completion(self.run_task("tests/test_lane_manifest.py"), self.fixture)
        self.assertEqual(missing.exception.fields["module"], "test_lane_manifest")

    def test_other_run_tasks_pass_unchecked(self):
        # kaizen.py runs a command, lint audits no document, and a work/ script lies in a data folder; a run of any
        # other code file is a lint task, which tests/records/test_lint_record.py covers.
        for target in ("kaizen.py", "README.md", "docs/DB_SCHEMA_KAIZEN.md", "work/run_completion_probe.py"):
            self.assertEqual(check_completion(self.run_task(target), self.fixture),
                             {"checked": "run", "target": target})
        self.assertEqual(check_completion({"id": "t_run", "action": "run", "target": None}, self.fixture),
                         {"checked": "run", "target": None})

    def test_adapt_task_complete_refuses_then_completes_a_run_task(self):
        created = scope_plan_authoring.create_plan({**plan_payload(), "tasks": [
            {"title": "Run the draft tests", "summary": "The draft verb tests pass.", "action": "run",
             "target": MODULE_FILE}]})
        record = plans.inspect_plan(created["id"])["record"]
        [item] = record["tasks"]
        payload = {"expected_revision_id": item["task_revision_id"],
                   "expected_plan_revision_id": record["current_revision_id"]}
        with self.assertRaises(KaizenDenied) as refused:
            adapt_task_lifecycle.transition_task(item["task_id"], dict(payload), "complete")
        self.assertEqual(refused.exception.code, "DENIED_TASK_RUN_UNRECORDED")
        state = self.fixture.execute("SELECT state FROM tasks WHERE id=?", (item["task_id"],)).fetchone()[0]
        self.assertEqual(state, "ready")
        self.timing("records.test_draft_verbs", NEWER)
        completed = adapt_task_lifecycle.transition_task(item["task_id"], dict(payload), "complete")
        self.assertEqual((completed["state"], completed["completion"]["measured_at"]), ("completed", NEWER))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.adapt.task_completion_check", "kaizen_components.adapt.task_lifecycle"],
}


if __name__ == "__main__":
    unittest.main()
