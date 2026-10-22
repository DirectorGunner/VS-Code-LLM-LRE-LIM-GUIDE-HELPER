"""Focused checks for scope plan draft_promote: a new plan is created from its draft in promote order with the owner's
approval recorded, a plan's draft inserts each line's task after its anchor, promote refuses an empty draft, a draft
with problems and a new plan without approval or its initialize file, and a refused line stops the promote with the
draft holding exactly the lines still to promote."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import plan_request_files
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.scope import (
    draft_check, draft_file, draft_promote, draft_verbs, plan_authoring, plan_qa_records, plan_request_routes,
    task_creation, task_order_records, work_binding, work_initialization,
)

APPROVAL = "Approved, promote the draft."
PLAN = {key: value for key, value in plan_payload().items() if key != "tasks"}


def read(number):
    return {"title": f"Read {number}", "summary": f"Read file {number}.", "action": "read", "target": "README.md"}


class DraftPromoteChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(draft_verbs, draft_promote, plan_authoring, plan_request_routes,
                                      work_initialization, work_binding, task_creation, task_order_records,
                                      plan_qa_records)
        self.addCleanup(self.fixture.close)
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="draft-")))
        work_root = self.data_root / "work"
        work_root.mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization, work_binding):
            if hasattr(module, "DATA_ROOT"):
                self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", work_root))
        self.enterContext(patch.object(draft_file, "DATA_ROOT", self.data_root))
        self.allocated = work_initialization.initialize_work("draft_promote_folder", "plan")
        self.id = self.allocated["allocation_id"]
        self.folder = self.data_root / self.allocated["work_path"]
        self.path = self.folder / draft_file.DRAFT

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        return denied.exception

    def initialize_file(self, payload=None):
        (self.folder / "PLAN_INITIALIZE.json").write_text(json.dumps(PLAN if payload is None else payload),
                                                         encoding="utf-8", newline="\n")

    def titles(self, plan_id):
        draft = draft_file.locate(self.fixture, plan_id)
        return [row["title"] for row in draft_check.plan_tasks(self.fixture, draft)]

    def existing_plan(self):
        """A plan holding the draft folder, created with two tasks by the route scope plan create takes."""

        self.initialize_file()
        (self.folder / "TASKLIST.json").write_text(json.dumps({"tasks": [read(1), read(2)]}), encoding="utf-8",
                                                   newline="\n")
        made = plan_request_routes.create_from_files(self.allocated["plan_initialize_path"],
                                                     LEAVES[("scope", "plan", "create")], "plan", permids=False)
        return made["id"], draft_check.plan_tasks(self.fixture, draft_file.locate(self.fixture, made["id"]))

    def test_a_new_plan_is_created_in_promote_order_with_its_approval(self):
        self.initialize_file()
        draft_verbs.add(self.id, read(1))
        draft_verbs.add(self.id, {**read(2), "after": draft_file.FIRST}, insert=True)
        promoted = draft_promote.promote(self.id, {"approval": APPROVAL})
        self.assertEqual(promoted["promoted_tasks"], 2)
        self.assertEqual(self.titles(promoted["plan_id"]), ["Read 2", "Read 1"])
        self.assertFalse(self.path.exists())
        kept = self.data_root / promoted["promoted"]
        self.assertTrue(kept.name.startswith("DRAFT_PROMOTED_"))
        self.assertEqual(len(kept.read_text(encoding="utf-8").splitlines()), 2)
        status, answer = self.fixture.execute("SELECT status, answer FROM plan_qa WHERE id=?",
                                              (promoted["question_id"],)).fetchone()
        self.assertEqual((status, answer), ("answered", APPROVAL))

    def test_a_new_plan_needs_approval_and_its_initialize_file(self):
        draft_verbs.add(self.id, read(1))
        self.refused("DENIED_DRAFT_INITIALIZE_MISSING", draft_promote.promote, self.id, {"approval": APPROVAL})
        self.initialize_file()
        self.refused("DENIED_REQUIRED_FIELDS", draft_promote.promote, self.id, {})
        (self.folder / "TASKLIST.json").write_text("{}", encoding="utf-8", newline="\n")
        self.refused("DENIED_DRAFT_TASKLIST_PRESENT", draft_promote.promote, self.id, {"approval": APPROVAL})
        self.assertTrue(self.path.exists())

    def test_a_refused_create_leaves_no_task_list(self):
        self.initialize_file({"title": "No doctrine"})
        draft_verbs.add(self.id, read(1))
        with self.assertRaises(KaizenDenied):
            draft_promote.promote(self.id, {"approval": APPROVAL})
        self.assertFalse((self.folder / "TASKLIST.json").exists())
        self.assertTrue(self.path.exists())

    def test_an_empty_draft_and_a_draft_with_problems_are_refused(self):
        self.refused("DENIED_DRAFT_EMPTY", draft_promote.promote, self.id, {"approval": APPROVAL})
        draft_verbs.add(self.id, {"title": "No action", "summary": "Nothing."})
        denied = self.refused("DENIED_DRAFT_PROBLEMS", draft_promote.promote, self.id, {"approval": APPROVAL})
        self.assertEqual([item["rule"] for item in denied.fields["problem_list"]], ["required"])
        self.refused("DENIED_PAYLOAD_FIELDS", draft_promote.promote, self.id, {"approved": APPROVAL})

    def test_a_plan_draft_inserts_each_task_after_its_anchor(self):
        plan_id, rows = self.existing_plan()
        draft_verbs.add(plan_id, read(3))
        draft_verbs.add(plan_id, {**read(4), "after": rows[0]["id"]}, insert=True)
        draft_verbs.add(plan_id, {**read(5), "after": draft_file.FIRST}, insert=True)
        draft_verbs.add(plan_id, read(6))
        promoted = draft_promote.promote(plan_id, {})
        self.assertNotIn("question_id", promoted)
        # A line without after follows the line before it, so Read 6 follows Read 5.
        self.assertEqual(self.titles(plan_id), ["Read 5", "Read 6", "Read 1", "Read 4", "Read 2", "Read 3"])
        self.assertEqual([item["key"] for item in promoted["results"]], ["d3", "d4", "d2", "d1"])
        self.assertFalse(self.path.exists())

    def test_a_refused_line_stops_with_the_rest_still_drafted(self):
        plan_id, _rows = self.existing_plan()
        draft_verbs.add(plan_id, read(3))
        draft_verbs.add(plan_id, read(4))
        create = task_creation.create_task
        calls = []

        def refuse_second(payload):
            calls.append(payload["title"])
            if len(calls) == 2:
                raise KaizenDenied("DENIED_STALE_REVISION", {"required_action": "return the plan"}, exit_code=2)
            return create(payload)

        with patch.object(task_creation, "create_task", refuse_second):
            denied = self.refused("DENIED_DRAFT_STOPPED", draft_promote.promote, plan_id, {})
        self.assertEqual((denied.fields["key"], denied.fields["remaining"]), ("d2", 1))
        self.assertEqual(denied.fields["refusal"]["code"], "DENIED_STALE_REVISION")
        self.assertEqual([line["key"] for line in map(json.loads, self.path.read_text(encoding="utf-8").splitlines())],
                         ["d2"])
        self.assertEqual(self.titles(plan_id), ["Read 1", "Read 2", "Read 3"])
        resumed = draft_promote.promote(plan_id, {"approval": APPROVAL})
        self.assertEqual(resumed["promoted_tasks"], 1)
        self.assertEqual(self.titles(plan_id), ["Read 1", "Read 2", "Read 3", "Read 4"])
        self.assertIn("question_id", resumed)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.scope.draft_promote", "kaizen_components.scope.draft_verbs",
                 "kaizen_components.scope.draft_file"],
}


if __name__ == "__main__":
    unittest.main()
