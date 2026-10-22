"""Plan work folders: initialization allocates the folder and its row, and every plan, task list, and task request is
read from a fixed-name file inside the plan's folder, checked, used once, and recorded in the ledger."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import plan_request_files
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.scope import (
    plan_authoring,
    plan_request_routes,
    task_creation,
    task_order_records,
    task_revision,
    tasklist_revision,
    work_binding,
    work_initialization,
)

PLAN = {key: value for key, value in plan_payload().items() if key != "tasks"}


class PlanWorkFileChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(plan_authoring, plan_request_routes, work_initialization, work_binding,
                                      tasklist_revision, task_order_records, task_revision, task_creation)
        self.addCleanup(self.fixture.close)
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.work_root = self.data_root / "work"
        self.work_root.mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization, work_binding):
            if hasattr(module, "DATA_ROOT"):
                self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", self.work_root))
        self.stamps = itertools.count(1)

    def write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")
        return path

    def stamped(self, prefix):
        return f"{prefix}2026100600{next(self.stamps):04d}.json"

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        return denied.exception

    def initialize(self, words="scratch_plan_folder"):
        return work_initialization.initialize_work(words, "plan")

    def create(self, tasks=None):
        """Initialize a folder, write its two files, and create the plan from them."""

        answered = self.initialize()
        folder = self.data_root / answered["work_path"]
        self.write(folder / "PLAN_INITIALIZE.json", PLAN)
        self.write(folder / "TASKLIST.json", {"tasks": tasks or [{"title": "One", "summary": "One."}]})
        made = plan_request_routes.create_from_files(answered["plan_initialize_path"],
                                                     LEAVES[("scope", "plan", "create")], "plan", permids=False)
        return made, answered

    def plan_head(self, plan_id):
        return self.fixture.execute("SELECT current_revision_id FROM plans WHERE id=?", (plan_id,)).fetchone()[0]

    def task_rows(self, plan_id):
        return self.fixture.execute("SELECT id, current_revision_id FROM tasks WHERE plan_id=? ORDER BY task_order",
                                    (plan_id,)).fetchall()

    def revise_plan_file(self, plan_id, work_path, name, payload):
        self.write(self.data_root / work_path / name, payload)
        return plan_request_routes.revise_from_file(plan_id, f"{work_path}/{name}",
                                                    LEAVES[("scope", "plan", "revise")], "plan", permids=False)

    def test_initialize_allocates_the_folder_and_its_row(self):
        answered = self.initialize()
        self.assertTrue((self.data_root / answered["work_path"]).is_dir())
        self.assertEqual(answered["plan_initialize_path"], answered["work_path"] + "/PLAN_INITIALIZE.json")
        self.assertEqual(answered["tasklist_path"], answered["work_path"] + "/TASKLIST.json")
        row = self.fixture.execute("SELECT id, words FROM work_allocation WHERE work_path=?",
                                   (answered["work_path"],)).fetchone()
        self.assertEqual(row, (answered["allocation_id"], "scratch_plan_folder"))
        for words in ("Bad Words", "two_words", "a_b_c_d_e"):
            self.refused("DENIED_WORK_WORDS_INVALID", work_initialization.initialize_work, words, "plan")

    def test_each_request_file_denial(self):
        made, answered = self.create()
        loose = self.data_root / "loose"
        loose.mkdir()
        self.write(loose / "PLAN_INITIALIZE.json", PLAN)

        def resolve(raw, name="PLAN_INITIALIZE.json", bound_to=None):
            return plan_request_routes.read_retry(lambda conn: plan_request_files.resolve_request_file(
                conn, raw, name, bound_to=bound_to))

        self.refused("DENIED_REQUEST_PATH_OUTSIDE_WORK", resolve, "loose/PLAN_INITIALIZE.json")
        self.write(self.data_root / answered["work_path"] / "plan.json", PLAN)
        self.refused("DENIED_REQUEST_FILE_NAME", resolve, answered["work_path"] + "/plan.json")
        stray = self.work_root / "202610060000_stray_scratch_folder"
        stray.mkdir()
        self.write(stray / "PLAN_INITIALIZE.json", PLAN)
        self.refused("DENIED_ALLOCATION_UNKNOWN", resolve, f"work/{stray.name}/PLAN_INITIALIZE.json")
        self.refused("DENIED_ALLOCATION_BOUND", resolve, answered["plan_initialize_path"])
        other = self.initialize("other_scratch_folder")
        elsewhere = self.write(self.data_root / other["work_path"] / self.stamped("PLAN_REVISION_"), PLAN)
        self.refused("DENIED_REQUEST_FOLDER_MISMATCH", resolve, f"{other['work_path']}/{elsewhere.name}",
                     plan_request_routes.PLAN_REVISION, made["id"])

    def test_creation_binds_the_folder_once_and_records_both_files(self):
        made, answered = self.create()
        self.assertEqual((made["work_path"], made["task_count"]), (answered["work_path"], 1))
        stored = self.fixture.execute("SELECT work_path FROM plans WHERE id=?", (made["id"],)).fetchone()[0]
        self.assertEqual(stored, answered["work_path"])
        ledger = self.fixture.execute("SELECT file_name, revision_id FROM plan_request_file WHERE plan_id=? "
                                      "ORDER BY file_name", (made["id"],)).fetchall()
        self.assertEqual(ledger, [("PLAN_INITIALIZE.json", made["revision_id"]),
                                  ("TASKLIST.json", made["revision_id"])])
        self.refused("DENIED_ALLOCATION_BOUND", plan_request_routes.create_from_files,
                     answered["plan_initialize_path"], LEAVES[("scope", "plan", "create")], "plan", permids=False)

    def test_each_stamped_name_is_accepted_once(self):
        made, answered = self.create()
        work_path, folder = answered["work_path"], self.data_root / answered["work_path"]
        name = self.stamped("PLAN_REVISION_")
        revised = self.revise_plan_file(made["id"], work_path, name, {"expected_revision_id": made["revision_id"],
                                                                     "title": "Revised"})
        self.refused("DENIED_REQUEST_FILE_USED", self.revise_plan_file, made["id"], work_path, name,
                     {"expected_revision_id": revised["revision_id"], "title": "Again"})
        task_id, task_head = self.task_rows(made["id"])[0]
        name = self.stamped("TASKLIST_REVISION_")
        listed = self.revise_plan_file(made["id"], work_path, name, {
            "expected_revision_id": revised["revision_id"], "tasks": [{"id": task_id}, {"title": "Two",
                                                                                        "summary": "Two."}]})
        self.refused("DENIED_REQUEST_FILE_USED", self.revise_plan_file, made["id"], work_path, name,
                     {"expected_revision_id": listed["revision_id"], "tasks": [{"id": task_id}]})
        name = self.stamped("TASK_REVISION_")
        self.write(folder / name, {"expected_revision_id": task_head,
                                   "expected_plan_revision_id": listed["revision_id"], "title": "Renamed"})
        task_answer = plan_request_routes.revise_task_from_file(task_id, f"{work_path}/{name}",
                                                                LEAVES[("scope", "task", "revise")])
        self.refused("DENIED_REQUEST_FILE_USED", plan_request_routes.revise_task_from_file, task_id,
                     f"{work_path}/{name}", LEAVES[("scope", "task", "revise")])
        ledger = self.fixture.execute("SELECT revision_id FROM plan_request_file WHERE plan_id=? AND file_name=?",
                                      (made["id"], name)).fetchone()[0]
        self.assertEqual(ledger, task_answer["revision_id"])
        name = self.stamped("TASK_CREATE_")
        self.write(folder / name, {"plan_id": made["id"], "expected_plan_revision_id": self.plan_head(made["id"]),
                                   "title": "Three", "summary": "Three."})
        plan_request_routes.create_task_from_file(f"{work_path}/{name}", LEAVES[("scope", "task", "create")])
        self.refused("DENIED_REQUEST_FILE_USED", plan_request_routes.create_task_from_file, f"{work_path}/{name}",
                     LEAVES[("scope", "task", "create")])
        self.assertEqual(len(self.task_rows(made["id"])), 3)

    def test_one_tasklist_revision_adds_revises_deletes_and_reorders(self):
        made, answered = self.create([{"title": f"Task {n}", "summary": f"Task {n}."} for n in (1, 2, 3)])
        ids = [row[0] for row in self.task_rows(made["id"])]
        answer = self.revise_plan_file(made["id"], answered["work_path"], self.stamped("TASKLIST_REVISION_"), {
            "expected_revision_id": made["revision_id"],
            "tasks": [{"id": ids[2]}, {"id": ids[0], "title": "Task 1 revised"}, {"title": "New", "summary": "New."}]})
        self.assertEqual(answer["revised_task_ids"], [ids[0]])
        self.assertEqual(answer["deleted_task_ids"], [ids[1]])
        self.assertEqual(len(answer["added_task_ids"]), 1)
        self.assertEqual(set(answer["moved_task_ids"]), {ids[0], ids[2]})
        self.refused("DENIED_TASKLIST_EMPTY", self.revise_plan_file, made["id"], answered["work_path"],
                     self.stamped("TASKLIST_REVISION_"), {"expected_revision_id": answer["revision_id"], "tasks": []})

    def test_a_request_file_elsewhere_is_refused(self):
        made, _answered = self.create()
        other = self.initialize("other_scratch_folder")
        name = self.stamped("PLAN_REVISION_")
        self.refused("DENIED_REQUEST_FOLDER_MISMATCH", self.revise_plan_file, made["id"], other["work_path"], name,
                     {"expected_revision_id": made["revision_id"], "title": "Elsewhere"})
        loose = self.data_root / "loose"
        loose.mkdir()
        self.write(loose / name, {"expected_revision_id": made["revision_id"], "title": "Elsewhere"})
        self.refused("DENIED_REQUEST_PATH_OUTSIDE_WORK", plan_request_routes.revise_from_file, made["id"],
                     f"loose/{name}", LEAVES[("scope", "plan", "revise")], "plan", permids=False)

    def test_plan_bind_binds_an_unbound_plan_once_and_two_plans_may_share_a_folder(self):
        first, second = plan_authoring.create_plan(plan_payload()), plan_authoring.create_plan(plan_payload())
        folder = self.work_root / "202601010000_older_plan_folder"
        folder.mkdir()
        work_path = f"work/{folder.name}"
        self.refused("DENIED_PLAN_UNBOUND", plan_request_routes.revise_from_file, first["id"],
                     f"{work_path}/{self.stamped('PLAN_REVISION_')}", LEAVES[("scope", "plan", "revise")], "plan",
                     permids=False)
        for plan in (first, second):
            bound = self.revise_plan_file(plan["id"], work_path, self.stamped("PLAN_BIND_"),
                                          {"expected_revision_id": plan["revision_id"], "work_path": work_path})
            self.assertEqual(bound["work_path"], work_path)
        self.refused("DENIED_WORK_PATH_SET", self.revise_plan_file, first["id"], work_path,
                     self.stamped("PLAN_BIND_"), {"expected_revision_id": first["revision_id"], "work_path": work_path})
        allocations = self.fixture.execute("SELECT COUNT(*) FROM work_allocation WHERE work_path=?",
                                           (work_path,)).fetchone()[0]
        self.assertEqual(allocations, 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.scope.work_initialization",
        "kaizen_components.plan_request_files",
        "kaizen_components.scope.plan_request_routes",
        "kaizen_components.scope.work_binding",
        "kaizen_components.scope.tasklist_revision",
    ],
    "effect": "filesystem",
}
