"""Focused checks for the scope plan draft_ verbs: they are leaves of the plan area and no draft area exists, add
appends a keyed line and the same fields sent again keep one line, insert places a line after its anchor, revise,
remove and move change one line by its key, task text past its limit is refused before the draft is written, a broken hand-written line survives every rewrite, show writes the review
page in promote order, fix repairs carriage returns, a byte order mark and missing keys, and every answer ends with
the draft's state line."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components import configuration_settings, plan_request_files
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.scope import draft_file, draft_verbs, plan_request_routes, work_binding, work_initialization

EDIT = {"title": "Edit the launcher", "summary": "The launcher reads its flag.", "action": "edit",
        "target": "kaizen.py"}
CREATE = {"title": "Create the probe", "summary": "The probe exists.", "action": "create",
          "target": "tests/records/draft_probe_absent.py"}


class DraftVerbChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(draft_verbs, work_initialization, work_binding, plan_request_routes)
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
        allocated = work_initialization.initialize_work("draft_verb_folder", "plan")
        self.id = allocated["allocation_id"]
        self.path = self.data_root / allocated["work_path"] / draft_file.DRAFT

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        return denied.exception

    def lines(self):
        return [json.loads(text) for text in self.path.read_text(encoding="utf-8").splitlines() if text.strip()]

    def test_add_appends_a_keyed_line_and_answers_the_state(self):
        answered = draft_verbs.add(self.id, dict(EDIT))
        self.assertEqual((answered["key"], answered["line"], answered["tasks"], answered["problems"]), ("d1", 1, 1, 0))
        self.assertIsNone(answered["next_problem_line"])
        self.assertEqual(self.lines(), [{"key": "d1", **EDIT}])
        self.assertNotIn(b"\r", self.path.read_bytes())

    def test_the_same_fields_sent_again_keep_one_line(self):
        draft_verbs.add(self.id, dict(EDIT))
        again = draft_verbs.add(self.id, dict(EDIT))
        self.assertTrue(again["unchanged"])
        self.assertEqual((again["key"], again["tasks"]), ("d1", 1))
        self.assertEqual(len(self.lines()), 1)

    def test_a_key_held_by_other_fields_is_refused(self):
        draft_verbs.add(self.id, dict(EDIT))
        denied = self.refused("DENIED_DRAFT_KEY_EXISTS", draft_verbs.add, self.id, {**CREATE, "key": "d1"})
        self.assertEqual(denied.fields["line"], 1)

    def test_insert_places_a_line_after_its_anchor(self):
        draft_verbs.add(self.id, dict(EDIT))
        self.refused("DENIED_REQUIRED_FIELDS", draft_verbs.add, self.id, dict(CREATE), insert=True)
        draft_verbs.add(self.id, {**CREATE, "after": draft_file.FIRST}, insert=True)
        self.assertEqual(self.lines()[1]["after"], draft_file.FIRST)
        lines, _raw = draft_file.read_lines(self.path)
        sequence, unplaced = draft_file.placed(lines, [])
        self.assertEqual([item.key for _kind, item in sequence], ["d2", "d1"])
        self.assertEqual(unplaced, {})

    def test_revise_changes_named_fields_and_an_empty_body_removes_it(self):
        draft_verbs.add(self.id, {**EDIT, "body": "Read the flag first."})
        draft_verbs.revise(self.id, {"key": "d1", "title": "Edit the launcher flag", "body": ""})
        self.assertEqual(self.lines(), [{"key": "d1", **EDIT, "title": "Edit the launcher flag"}])
        self.refused("DENIED_DRAFT_KEY_UNKNOWN", draft_verbs.revise, self.id, {"key": "d9", "title": "None"})
        self.refused("DENIED_REQUIRED_FIELDS", draft_verbs.revise, self.id, {"title": "No key"})

    def test_task_text_past_its_limit_is_refused_and_the_draft_is_left_as_it_was(self):
        title = configuration_settings.integer("record_text.task_title_character_limit")
        target = configuration_settings.integer("record_text.task_target_character_limit")
        before = self.path.read_bytes() if self.path.exists() else None
        denied = self.refused("DENIED_FIELD_CHARACTER_LIMIT", draft_verbs.add, self.id, {**EDIT, "title": "t" * (title + 1)})
        self.assertEqual((denied.fields["field"], denied.fields["limit"]), ("title", title))
        self.assertEqual(self.path.read_bytes() if self.path.exists() else None, before)
        draft_verbs.add(self.id, dict(EDIT))
        before = self.path.read_bytes()
        denied = self.refused("DENIED_FIELD_CHARACTER_LIMIT", draft_verbs.revise, self.id,
                              {"key": "d1", "target": "q" * (target + 1)})
        self.assertEqual((denied.fields["field"], denied.fields["limit"]), ("target", target))
        self.assertEqual(self.path.read_bytes(), before)

    def test_remove_and_move_change_one_line_by_its_key(self):
        draft_verbs.add(self.id, dict(EDIT))
        draft_verbs.add(self.id, dict(CREATE))
        moved = draft_verbs.move(self.id, {"key": "d2", "after": draft_file.FIRST})
        self.assertEqual(moved["after"], draft_file.FIRST)
        self.refused("DENIED_FIELD_VALUE", draft_verbs.move, self.id, {"key": "d2", "after": "d2"})
        removed = draft_verbs.remove(self.id, {"key": "d1"})
        self.assertTrue(removed["removed"])
        self.assertEqual([line["key"] for line in self.lines()], ["d2"])
        self.refused("DENIED_DRAFT_KEY_UNKNOWN", draft_verbs.remove, self.id, {"key": "d1"})

    def test_a_broken_hand_written_line_survives_a_rewrite(self):
        self.path.write_bytes(b'{"title": "Half written",\n')
        answered = draft_verbs.add(self.id, dict(EDIT))
        self.assertEqual(answered["key"], "d1")
        self.assertEqual(self.path.read_bytes().split(b"\n")[0], b'{"title": "Half written",')
        self.assertEqual((answered["tasks"], answered["problems"], answered["next_problem_line"]), (2, 1, 1))
        checked = draft_verbs.check_draft(self.id)
        self.assertEqual([(item["line"], item["rule"]) for item in checked["problem_list"]], [(1, "json")])

    def test_show_writes_the_review_page_in_promote_order(self):
        draft_verbs.add(self.id, dict(EDIT))
        draft_verbs.add(self.id, {**CREATE, "after": draft_file.FIRST}, insert=True)
        shown = draft_verbs.show(self.id)
        page = (self.path.parent / draft_file.REVIEW).read_text(encoding="utf-8")
        self.assertTrue(shown["review"].endswith(draft_file.REVIEW))
        self.assertLess(page.index(f"1. {CREATE['title']}"), page.index(f"2. {EDIT['title']}"))
        self.assertNotIn("\r", page)

    def test_fix_repairs_line_endings_the_mark_and_missing_keys(self):
        first = json.dumps(EDIT).encode("utf-8")
        second = json.dumps({"key": "d4", **CREATE}).encode("utf-8")
        self.path.write_bytes(b"\xef\xbb\xbf" + first + b"\r\n" + second + b"\r\n")
        before = draft_verbs.check_draft(self.id)
        self.assertEqual(sorted({item["rule"] for item in before["problem_list"]}),
                         ["bom", "key_missing", "line_ending"])
        fixed = draft_verbs.fix(self.id)
        self.assertEqual((fixed["line_endings"], fixed["byte_order_mark"], fixed["keys_assigned"]), (2, 1, 1))
        self.assertEqual(fixed["problems"], 0)
        data = self.path.read_bytes()
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", data)
        self.assertEqual([line["key"] for line in self.lines()], ["d5", "d4"])
        again = draft_verbs.fix(self.id)
        self.assertEqual((again["line_endings"], again["byte_order_mark"], again["keys_assigned"]), (0, 0, 0))

    def test_the_state_line_names_the_first_problem_line(self):
        draft_verbs.add(self.id, dict(EDIT))
        answered = draft_verbs.add(self.id, {"title": "No action", "summary": "Nothing to do."})
        self.assertEqual((answered["problems"], answered["next_problem_line"]), (1, 2))
        self.assertIn("2", answered["state"])

    def test_the_draft_verbs_are_plan_area_leaves(self):
        verbs = ("add", "insert", "revise", "remove", "move", "check", "show", "fix", "promote")
        for verb in verbs:
            self.assertIn(("scope", "plan", f"draft_{verb}"), LEAVES)
        self.assertFalse([key for key in LEAVES if key[:2] == ("scope", "draft")])

    def test_an_unknown_id_is_refused_with_the_initialize_command(self):
        denied = self.refused("DENIED_DRAFT_UNKNOWN", draft_verbs.add, "wa_absent", dict(EDIT))
        self.assertIn("required_action", denied.fields)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.scope.draft_file", "kaizen_components.scope.draft_verbs",
                 "kaizen_components.scope.draft_check", "kaizen_components.plan_task_support"],
}


if __name__ == "__main__":
    unittest.main()
