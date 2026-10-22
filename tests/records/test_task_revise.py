"""`scope task revise` then `adapt task complete`: the completion closes the revised task without a revision, a
revision of a completed or abandoned task returns it to ready, and a stale task or plan revision is refused without
a write."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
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
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt import service as adapt_service
from kaizen_components.savmi import parser
from kaizen_components import plan_request_files
from kaizen_components.scope import plan_request_routes, work_initialization
from kaizen_components.scope import service as scope_service


class ReviseThenComplete(unittest.TestCase):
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
                           plan_request_routes,
                           work_initialization,
                       )
        self.addCleanup(self.fixture.close)
        # The plan is created from its work folder under a scratch data root, where its revision files are written.
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.data_root / "work").mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization):
            self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", self.data_root / "work"))
        self.stamps = itertools.count(1)
        answered = work_initialization.initialize_work("task_revise_case", "plan")
        self.work_path = answered["work_path"]
        body = plan_payload()
        self._write(self.data_root / self.work_path / "TASKLIST.json", {"tasks": body.pop("tasks")})
        self._write(self.data_root / self.work_path / "PLAN_INITIALIZE.json", body)
        created = scope_service._plan(SimpleNamespace(family="scope", area="plan", verb="create"), "create",
                                      {"--input_json": answered["plan_initialize_path"]})
        task = plans.inspect_plan(created["id"])["record"]["tasks"][0]
        self.task_id = task["task_id"]
        self.first = {"expected_revision_id": task["task_revision_id"],
                      "expected_plan_revision_id": created["revision_id"]}

    def _write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")

    def adapt(self, verb, payload):
        invocation = parser.parse(["adapt", "task", verb, "--id", self.task_id])
        with patch.object(adapt_service, '_payload', return_value=payload):
            return adapt_service.execute(invocation.leaf, invocation.options)

    def revise(self, payload):
        """Run `scope task revise` on a new TASK_REVISION file in the plan's work folder."""

        name = f"TASK_REVISION_2026100600{next(self.stamps):04d}.json"
        self._write(self.data_root / self.work_path / name, payload)
        invocation = parser.parse(["scope", "task", "revise", "--id", self.task_id,
                                   "--input_json", f"{self.work_path}/{name}"])
        return scope_service.execute(invocation.leaf, invocation.options)

    @staticmethod
    def at(answer):
        """The expected revisions the answer of a revise or state change names."""

        return {"expected_revision_id": answer["revision_id"],
                "expected_plan_revision_id": answer["plan_revision_id"]}

    def test_the_revised_task_completes(self):
        revised = self.revise({**self.first, "summary": "Revised."})
        result = self.adapt("complete", self.at(revised))
        # A completion moves the task's head row and writes no revision: the task keeps the revision it had.
        self.assertEqual((result["state"], result["revision_id"]), ("completed", revised["revision_id"]))
        record = tasks.inspect_task(self.task_id)
        self.assertEqual([item["revision_number"] for item in record["revisions"]], [1, 2])
        self.assertEqual(record["revisions"][1]["id"], revised["revision_id"])
        self.assertEqual((record["record"]["state"], record["record"]["current_revision_id"]),
                         ("completed", revised["revision_id"]))
        self.assertTrue(record["links_ok"])

    def test_a_revision_returns_a_completed_or_abandoned_task_to_ready(self):
        completed = self.adapt("complete", self.at(self.revise({**self.first, "summary": "Revised."})))
        self.assertEqual((completed["state"], completed["plan_state"]), ("completed", "implemented"))
        returned = self.revise({**self.at(completed), "summary": "Revised again."})
        self.assertEqual((returned["state"], returned["revision_number"], returned["abandon_reason"],
                          returned["plan_state"]), ("ready", 3, None, "progressing"))
        abandoned = self.adapt("abandon", {**self.at(returned), "reason": "Dropped."})
        self.assertEqual((abandoned["state"], abandoned["abandon_reason"], abandoned["revision_id"]),
                         ("abandoned", "Dropped.", returned["revision_id"]))
        # The plan's only task is abandoned, so the plan is abandoned too and refuses the completion first.
        with self.assertRaises(KaizenDenied) as denied:
            self.adapt("complete", self.at(abandoned))
        self.assertEqual((denied.exception.code, denied.exception.fields["abandon_reason"]),
                         ("DENIED_RECORD_ABANDONED", "every task abandoned"))
        returned = self.revise({**self.at(abandoned), "title": "Returned task"})
        self.assertEqual((returned["state"], returned["abandon_reason"], returned["revision_number"]),
                         ("ready", None, 4))
        inspected = tasks.inspect_task(self.task_id)
        self.assertEqual((inspected["record"]["state"], inspected["record"]["abandon_reason"],
                          inspected["record"]["abandoned_by"]), ("ready", None, None))
        self.assertEqual([row["revision_number"] for row in inspected["revisions"]], [1, 2, 3, 4])
        self.assertTrue(inspected["links_ok"])
        completed = self.adapt("complete", self.at(returned))
        self.assertEqual((completed["state"], completed["revision_id"], completed["content_hash"]),
                         ("completed", returned["revision_id"], returned["content_hash"]))
        self.assertEqual(len(tasks.inspect_task(self.task_id)["revisions"]), 4)
        plan = plans.inspect_plan(returned["plan_id"])["record"]
        self.assertEqual((plan["current_revision_id"], plan["state"], plan["tasks"][0]["task_revision_id"]),
                         (self.first["expected_plan_revision_id"], "implemented", returned["revision_id"]))

    def test_completion_names_the_revision_the_revise_answered(self):
        revised = self.revise({**self.first, "summary": "Revised."})
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            self.adapt("complete", {**self.first, "expected_plan_revision_id": revised["plan_revision_id"]})
        self.assertEqual(denied.exception.code, "DENIED_STALE_REVISION")
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_a_stale_task_or_plan_revision_is_refused_without_writes(self):
        revised = self.revise({**self.first, "summary": "Current task revision."})
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            self.revise({**self.first, "summary": "Stale task revision."})
        self.assertEqual(denied.exception.code, "DENIED_STALE_REVISION")
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        plan = scope_plan_authoring.revise_plan(revised["plan_id"], {
            "expected_revision_id": revised["plan_revision_id"], "summary": "Current owning plan revision."})
        before = list(self.fixture.db.iterdump())
        with self.assertRaises(KaizenDenied) as denied:
            self.revise({**self.at(revised), "summary": "Stale owning plan revision."})
        self.assertEqual(denied.exception.code, "DENIED_STALE_PLAN_REVISION")
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        accepted = self.revise({**self.at(revised), "expected_plan_revision_id": plan["revision_id"],
                                "summary": "Both revision anchors are current."})
        self.assertEqual((accepted["plan_id"], accepted["plan_revision_id"], accepted["revision_number"]),
                         (revised["plan_id"], plan["revision_id"], 3))
        self.assertTrue(tasks.inspect_task(self.task_id)["links_ok"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation',
        'kaizen_components.adapt.service', 'kaizen_components.savmi.lifecycle_reads', 'kaizen_components.savmi.request',
        "kaizen_components.savmi.parser",
        "kaizen_components.scope.service",
        "kaizen_components.scope.plan_request_routes",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
