"""Focused checks for the draft check: every rule names its line, key and fix, a clean draft answers no problem, every
target that cannot be right is named in promote order against the plan's ready tasks, and an English pack file asks
for its Spanish partner."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import plan_request_files
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.scope import (
    draft_file, draft_verbs, plan_authoring, plan_request_routes, work_binding, work_initialization,
)

EDIT = {"title": "Edit the launcher", "summary": "The launcher reads its flag.", "action": "edit",
        "target": "kaizen.py"}
ABSENT = "tests/records/draft_probe_absent.py"
CREATE = {"title": "Create the probe", "summary": "The probe exists.", "action": "create", "target": ABSENT}
ENGLISH = "kaizen_components/scope/languages/english/english_draft.py"
SPANISH = "kaizen_components/scope/languages/spanish/spanish_draft.py"


class DraftCheckRules(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(draft_verbs, plan_authoring, plan_request_routes, work_initialization,
                                      work_binding)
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
        self.allocated = work_initialization.initialize_work("draft_check_folder", "plan")
        self.id = self.allocated["allocation_id"]
        self.folder = self.data_root / self.allocated["work_path"]
        self.path = self.folder / draft_file.DRAFT

    def write(self, *lines):
        self.path.write_bytes(b"".join((line if isinstance(line, bytes) else json.dumps(line).encode("utf-8"))
                                       + b"\n" for line in lines))

    def problems(self):
        return draft_verbs.check_draft(self.id)["problem_list"]

    def rules(self):
        return [(item["line"], item["rule"]) for item in self.problems()]

    def plan(self, tasks):
        """Create the plan that holds the draft's folder, with the given tasks, and answer its task ids."""

        payload = {key: value for key, value in plan_payload().items() if key != "tasks"}
        (self.folder / "PLAN_INITIALIZE.json").write_text(json.dumps(payload), encoding="utf-8", newline="\n")
        (self.folder / "TASKLIST.json").write_text(json.dumps({"tasks": tasks}), encoding="utf-8", newline="\n")
        made = plan_request_routes.create_from_files(self.allocated["plan_initialize_path"],
                                                     LEAVES[("scope", "plan", "create")], "plan", permids=False)
        return [row[0] for row in self.fixture.execute(
            "SELECT id FROM tasks WHERE plan_id=? ORDER BY task_order", (made["id"],)).fetchall()]

    def test_a_clean_draft_answers_no_problem(self):
        self.write({"key": "d1", **EDIT}, {"key": "d2", **CREATE})
        checked = draft_verbs.check_draft(self.id)
        self.assertEqual((checked["problem_list"], checked["tasks"], checked["next_problem_line"]), ([], 2, None))

    def test_every_problem_names_its_line_key_and_fix(self):
        self.write({"key": "d1", **EDIT, "titel": "Typo"})
        [problem] = self.problems()
        self.assertEqual((problem["line"], problem["key"], problem["rule"], problem["nearest"]),
                         (1, "d1", "field_unknown", "title"))
        self.assertTrue(problem["fix"])

    def test_bytes_rules(self):
        self.path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"key": "d1", **EDIT}).encode("utf-8") + b"\r\n"
                              + b'{"key": "d2", "title": "\xff"}\n' + b'{"key": "d3",\n')
        self.assertEqual(self.rules(), [(1, "bom"), (1, "line_ending"), (2, "encoding"), (3, "json")])

    def test_field_rules(self):
        self.write({"key": "d1", **EDIT, "zzzz": "x"}, {"key": "d2", **EDIT, "title": 5},
                   {"key": "d3", "title": "No action", "summary": "Nothing."})
        found = self.problems()
        self.assertEqual([(item["line"], item["rule"]) for item in found],
                         [(1, "field_unknown"), (2, "value_type"), (3, "required")])
        self.assertIsNone(found[0]["nearest"])
        self.assertEqual(found[2]["fields"], ["action", "target"])

    def test_key_rules(self):
        self.write(dict(EDIT), {"key": "k1", **CREATE}, {"key": "d3", "title": "One", "summary": "One.",
                                                          "action": "read", "target": "kaizen.py"},
                   {"key": "d3", "title": "Two", "summary": "Two.", "action": "read", "target": "README.md"})
        self.assertEqual(self.rules(), [(1, "key_missing"), (2, "key_form"), (4, "key_duplicate")])

    def test_task_and_path_rules(self):
        self.write({"key": "d1", **EDIT, "summary": ""},
                   {"key": "d2", **EDIT, "action": "build"},
                   {"key": "d3", **CREATE, "target": "$NOPE/probe.txt"},
                   {"key": "d4", **CREATE, "target": "tests\\records\\probe.py"})
        self.assertEqual([rule for _line, rule in self.rules()][:3], ["task", "task", "path_root"])
        self.assertIn((4, "path_form"), self.rules())

    def test_text_rules(self):
        self.write({"key": "d1", **EDIT, "title": "Edit \u2014 the launcher"},
                   {"key": "d2", **CREATE, "summary": "Range 1\u20132."},
                   {"key": "d3", **CREATE, "target": "tests/one_probe.py, tests/two_probe.py"})
        found = self.problems()
        self.assertEqual([(item["line"], item["rule"]) for item in found if item["rule"] != "target_exists"],
                         [(1, "dash"), (2, "dash"), (3, "one_target")])
        self.assertEqual([item["field"] for item in found[:2]], ["title", "summary"])

    def test_anchor_rules(self):
        self.write({"key": "d1", **EDIT, "after": "d9"},
                   {"key": "d2", **CREATE, "after": "d3"},
                   {"key": "d3", "title": "Read", "summary": "Read it.", "action": "read", "target": "README.md",
                    "after": "d2"})
        self.assertEqual(self.rules(), [(1, "anchor_unknown"), (2, "anchor_unplaced"), (3, "anchor_unplaced")])

    def test_targets_walk_in_promote_order(self):
        self.write({"key": "d1", **CREATE}, {"key": "d2", **CREATE, "title": "Again"},
                   {"key": "d3", **EDIT, "target": "tests/records/draft_probe_other.py"})
        self.assertEqual(self.rules(), [(2, "target_exists"), (3, "target_missing")])
        self.write({"key": "d1", **EDIT, "target": ABSENT}, {"key": "d2", **CREATE, "after": draft_file.FIRST})
        self.assertEqual(self.rules(), [])

    def test_a_plan_task_refused_by_a_draft_line_is_named_by_its_number(self):
        [first] = self.plan([{"title": "Create the probe", "summary": "The probe exists.", "action": "create",
                              "target": ABSENT}])
        self.write({"key": "d1", **EDIT, "target": ABSENT, "after": first})
        self.assertEqual(self.rules(), [])
        self.write({"key": "d1", **CREATE, "after": draft_file.FIRST})
        [problem] = self.problems()
        self.assertEqual((problem["line"], problem["rule"], problem["task"]), (None, "target_exists", "task 1"))
        self.assertIsNone(draft_verbs.check_draft(self.id)["next_problem_line"])
        self.write({"key": "d1", **EDIT, "after": "t_absent"})
        self.assertEqual(self.rules(), [(1, "anchor_unknown")])

    def test_an_english_pack_file_asks_for_its_spanish_partner(self):
        self.write({"key": "d1", **EDIT, "target": ENGLISH})
        [problem] = self.problems()
        self.assertEqual((problem["rule"], problem["partner"]), ("spanish_partner", SPANISH))
        self.write({"key": "d1", **EDIT, "target": ENGLISH}, {"key": "d2", **EDIT, "target": SPANISH})
        self.assertEqual(self.problems(), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.scope.draft_check", "kaizen_components.scope.draft_file"],
}


if __name__ == "__main__":
    unittest.main()
