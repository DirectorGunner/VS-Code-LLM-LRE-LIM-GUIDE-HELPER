"""Focused checks for --batch on adapt task abandon and scope task revise: an abandon batch abandons each line's task
with its reason and stops at a refused line, and a revise batch is read once from a TASK_REVISION_<stamp>.jsonl file
directly in the work folder of the plan that holds every line's task, refused for tasks of two plans, a used file, or
a file in another folder, while a batch refused at its first line leaves its file unused."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_request_files
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
from kaizen_components.adapt import service as adapt_service
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.scope import (
    plan_authoring, plan_request_routes, service as scope_service, task_revision, work_binding, work_initialization,
)

ABANDON = LEAVES[("adapt", "task", "abandon")]
REVISE = LEAVES[("scope", "task", "revise")]
PLAN = {key: value for key, value in plan_payload().items() if key != "tasks"}
LISTED = [{"title": f"Task {number}", "summary": f"Task {number} runs."} for number in range(1, 4)]


class BatchAbandonReviseChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, plans, tasks, adapt_task_lifecycle, plan_authoring, plan_request_routes,
                                      work_initialization, work_binding, task_revision)
        self.addCleanup(self.fixture.close)
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="batch-")))
        work_root = self.data_root / "work"
        work_root.mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization, work_binding):
            if hasattr(module, "DATA_ROOT"):
                self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", work_root))

    def plan(self, words):
        """A plan created from its work folder with three tasks: its id, folder, revision and (task id, revision)s."""

        allocated = work_initialization.initialize_work(words, "plan")
        folder = self.data_root / allocated["work_path"]
        (folder / "PLAN_INITIALIZE.json").write_text(json.dumps(PLAN), encoding="utf-8", newline="\n")
        (folder / "TASKLIST.json").write_text(json.dumps({"tasks": LISTED}), encoding="utf-8", newline="\n")
        made = plan_request_routes.create_from_files(allocated["plan_initialize_path"],
                                                     LEAVES[("scope", "plan", "create")], "plan", permids=False)
        record = plans.inspect_plan(made["id"])["record"]
        return (made["id"], folder, record["current_revision_id"],
                [(item["task_id"], item["task_revision_id"]) for item in record["tasks"]])

    def write(self, path, lines):
        path.write_bytes("".join(json.dumps(line) + "\n" for line in lines).encode("utf-8"))
        return str(path)

    def refused(self, code, call, *args):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args)
        self.assertEqual(denied.exception.code, code)
        return denied.exception

    def row(self, task_id):
        return self.fixture.execute("SELECT state, title, abandon_reason FROM tasks WHERE id=?", (task_id,)).fetchone()

    def test_an_abandon_batch_abandons_each_task_with_its_reason(self):
        _plan_id, folder, revision, listed = self.plan("abandon_batch_folder")
        lines = [{"task_id": task_id, "expected_revision_id": task_revision, "expected_plan_revision_id": revision,
                  "reason": f"Not needed {index}."} for index, (task_id, task_revision) in enumerate(listed[:2])]
        answer = adapt_service.execute(ABANDON, {"--batch": self.write(folder / "abandon.jsonl", lines)})
        self.assertEqual((answer["lines"], answer["written"]), (2, 2))
        self.assertEqual([self.row(task_id)[0::2] for task_id, _ in listed],
                         [("abandoned", "Not needed 0."), ("abandoned", "Not needed 1."), ("ready", None)])

    def test_an_abandon_batch_stops_at_a_refused_line(self):
        _plan_id, folder, revision, listed = self.plan("abandon_stop_folder")
        lines = [{"task_id": task_id, "expected_revision_id": task_revision, "expected_plan_revision_id": revision,
                  "reason": "Not needed."} for task_id, task_revision in listed]
        lines[1]["expected_revision_id"] = "tr_stale"
        denied = self.refused("DENIED_BATCH_STOPPED", adapt_service.execute, ABANDON,
                              {"--batch": self.write(folder / "abandon.jsonl", lines)})
        self.assertEqual((denied.fields["line"], denied.fields["written"]), (2, 1))
        self.assertEqual(denied.fields["not_attempted"], [{"line": 3, "request": lines[2]}])
        self.assertEqual([self.row(task_id)[0] for task_id, _ in listed], ["abandoned", "ready", "ready"])

    def revise_lines(self, revision, listed, count=2):
        return [{"task_id": task_id, "expected_revision_id": task_revision, "expected_plan_revision_id": revision,
                 "title": f"Revised {index}"} for index, (task_id, task_revision) in enumerate(listed[:count])]

    def test_a_revise_batch_revises_each_task_and_uses_its_file_once(self):
        _plan_id, folder, revision, listed = self.plan("revise_batch_folder")
        path = self.write(folder / "TASK_REVISION_20261009000001.jsonl", self.revise_lines(revision, listed))
        answer = scope_service.execute(REVISE, {"--batch": path})
        self.assertEqual(answer["written"], 2)
        self.assertEqual([self.row(task_id)[1] for task_id, _ in listed], ["Revised 0", "Revised 1", "Task 3"])
        used = self.refused("DENIED_REQUEST_FILE_USED", scope_service.execute, REVISE, {"--batch": path})
        self.assertTrue(used.fields["next_name"].endswith(".jsonl"))

    def test_a_revise_batch_naming_two_plans_is_refused(self):
        _first, folder, revision, listed = self.plan("revise_first_folder")
        _second, _other, other_revision, other_listed = self.plan("revise_second_folder")
        lines = [*self.revise_lines(revision, listed, 1), *self.revise_lines(other_revision, other_listed, 1)]
        denied = self.refused("DENIED_BATCH_PLANS_MIXED", scope_service.execute, REVISE,
                              {"--batch": self.write(folder / "TASK_REVISION_20261009000002.jsonl", lines)})
        self.assertEqual(len(denied.fields["plans"]), 2)
        self.assertEqual(self.row(listed[0][0])[1], "Task 1")

    def test_a_revise_batch_outside_its_plan_folder_or_misnamed_is_refused(self):
        _plan_id, folder, revision, listed = self.plan("revise_folder_folder")
        _other_id, other_folder, _other_revision, _other_listed = self.plan("revise_elsewhere_folder")
        lines = self.revise_lines(revision, listed)
        self.refused("DENIED_REQUEST_FOLDER_MISMATCH", scope_service.execute, REVISE,
                     {"--batch": self.write(other_folder / "TASK_REVISION_20261009000003.jsonl", lines)})
        self.refused("DENIED_REQUEST_FILE_NAME", scope_service.execute, REVISE,
                     {"--batch": self.write(folder / "revise.jsonl", lines)})
        self.assertEqual(self.row(listed[0][0])[1], "Task 1")

    def test_a_batch_refused_at_its_first_line_leaves_its_file_unused(self):
        _plan_id, folder, revision, listed = self.plan("revise_first_line_folder")
        lines = self.revise_lines(revision, listed)
        lines[0]["expected_revision_id"] = "tr_stale"
        path = folder / "TASK_REVISION_20261009000004.jsonl"
        self.refused("DENIED_BATCH_STOPPED", scope_service.execute, REVISE, {"--batch": self.write(path, lines)})
        answer = scope_service.execute(REVISE, {"--batch": self.write(path, self.revise_lines(revision, listed))})
        self.assertEqual(answer["written"], 2)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.savmi.batch", "kaizen_components.scope.plan_request_routes",
                 "kaizen_components.adapt.service", "kaizen_components.scope.service"],
}


if __name__ == "__main__":
    unittest.main()
