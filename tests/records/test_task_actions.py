"""Structured task actions: the seven actions and their targets, the target walk, the baselines, the completion check,
the refreshed baselines of later tasks, and the recycle move of a delete task."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components.adapt import plan_resume, task_completion_check, task_lifecycle, task_recycle
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import stored_path
from kaizen_components.project_selection import select
from kaizen_components.plan_task_support import _task_definition
from kaizen_components.scope import plan_authoring
from kaizen_components.scope.task_target_walk import walk_targets

ACTIONS = ("create", "edit", "move", "read", "query", "run", "delete")


class TaskActionChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(plan_authoring, task_lifecycle)
        self.addCleanup(self.fixture.close)
        self.enterContext(patch.object(db, "read_retry", lambda fn, **kwargs: fn(self.fixture)))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(task_recycle, "SELECTION", SimpleNamespace(kind="project")))
        for name in ("DATA_ROOT", "SOURCE_ROOT"):
            self.enterContext(patch.object(task_recycle, name, self.root))

    def file(self, relative, text="text\n"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        return denied.exception

    def plan(self, tasks, work_path="work/202610060000_scratch_plan_folder"):
        payload = copy.deepcopy(plan_payload())
        payload["tasks"] = tasks
        made = plan_authoring.create_plan(payload)
        self.fixture.execute("UPDATE plans SET work_path=? WHERE id=?", (work_path, made["id"]))
        self.fixture.db.commit()
        rows = self.fixture.execute("SELECT id, current_revision_id FROM tasks WHERE plan_id=? ORDER BY task_order",
                                    (made["id"],)).fetchall()
        return made, rows

    def complete(self, made, row):
        head = self.fixture.execute("SELECT current_revision_id FROM plans WHERE id=?", (made["id"],)).fetchone()[0]
        return task_lifecycle.transition_task(row[0], {"expected_revision_id": row[1],
                                                       "expected_plan_revision_id": head}, "complete")

    def task(self, made, row):
        return self.fixture.execute("SELECT state, file2edit_sha256, file2move_sha256 FROM tasks WHERE id=?",
                                    (row[0],)).fetchone()

    def test_the_seven_actions_and_their_target_forms(self):
        target = self.file("src/kept.py")
        for action in ACTIONS:
            with self.subTest(action=action):
                fields = {"title": "T", "summary": "S.", "action": action, "target": str(target)}
                if action == "move":
                    fields["destination"] = str(self.root / "src" / "moved.py")
                defined = _task_definition(fields)
                expected = "free text" if action == "query" else stored_path(target)
                if action == "query":
                    defined = _task_definition({**fields, "target": "free text"})
                self.assertEqual((defined["action"], defined["target"]), (action, expected))
                self.assertEqual(defined["destination"] is not None, action == "move")
        self.refused("DENIED_FIELD_VALUE", _task_definition,
                     {"title": "T", "summary": "S.", "action": "remove", "target": str(target)})
        self.refused("DENIED_FIELD_VALUE", _task_definition,
                     {"title": "T", "summary": "S.", "action": "edit", "target": str(target),
                      "destination": str(target)})
        self.refused("DENIED_REQUIRED_FIELDS", _task_definition,
                     {"title": "T", "summary": "S.", "action": "move", "target": str(target)})
        self.assertIsNone(_task_definition({"title": "T", "summary": "S."})["action"])

    def test_the_walk_refuses_impossible_targets_in_list_order(self):
        existing = stored_path(self.file("src/existing.py"))
        script = stored_path(self.root / "work" / "rename.py")
        missing = stored_path(self.root / "src" / "pathz.py")
        self.refused("DENIED_TARGET_EXISTS", walk_targets,
                     [{"task_number": 1, "title": "T", "action": "create", "target": existing}])
        self.refused("DENIED_TARGET_MISSING", walk_targets,
                     [{"task_number": 1, "title": "T", "action": "edit", "target": missing}])
        walk_targets([{"task_number": 1, "title": "Write", "action": "create", "target": script},
                      {"task_number": 2, "title": "Run", "action": "run", "target": script}])

    def test_baselines_are_written_at_creation_and_resume_serves_the_plan(self):
        edited, moving = self.file("src/edited.py", "edit\n"), self.file("src/moving.py", "move\n")
        made, rows = self.plan([
            {"title": "Edit", "summary": "Edit.", "action": "edit", "target": str(edited)},
            {"title": "Move", "summary": "Move.", "action": "move", "target": str(moving),
             "destination": str(self.root / "src" / "moved.py")},
            {"title": "Ask", "summary": "Ask.", "action": "query", "target": "how many plans are progressing"}])
        self.assertEqual(self.task(made, rows[0])[1], file_sha256(edited))
        self.assertEqual(self.task(made, rows[1])[2], file_sha256(moving))
        resumed = plan_resume.resume_standalone_plan(made["id"])
        self.assertEqual((resumed["status"], resumed["current"]["task_number"]), ("OK", 1))

    def test_completion_checks_the_edit_and_refreshes_later_baselines(self):
        target = self.file("src/twice.py", "zero\n")
        made, rows = self.plan([{"title": f"Edit {n}", "summary": f"Edit {n}.", "action": "edit",
                                 "target": str(target)} for n in (1, 2)])
        denied = self.refused("DENIED_TASK_ACTION_UNMET", self.complete, made, rows[0])
        self.assertEqual(denied.fields["found"], "unchanged")
        self.assertEqual(self.task(made, rows[0])[0], "ready")
        target.write_text("one\n", encoding="utf-8")
        first = self.complete(made, rows[0])
        self.assertEqual((first["completion"]["sha256"], first["rebaselined"]), (file_sha256(target), [rows[1][0]]))
        self.assertEqual(self.task(made, rows[1])[1], file_sha256(target))
        self.refused("DENIED_TASK_ACTION_UNMET", self.complete, made, rows[1])
        target.write_text("two\n", encoding="utf-8")
        self.assertEqual(self.complete(made, rows[1])["state"], "completed")

    def test_baseline_refresh_does_not_read_unrelated_tasks_or_cross_plans(self):
        target = self.file("src/shared.py", "zero\n")
        edits = [{"title": f"Edit {n}", "summary": "Refresh this target only.", "action": "edit",
                  "target": str(target)} for n in (1, 2)]
        unrelated = [{"title": f"Read {n}", "summary": "Read an unrelated reference.", "action": "read",
                      "target": str(self.file(f"references/{n}.md"))} for n in range(60)]
        moving = {"title": "Move after editing", "summary": "Move the written target after editing.",
                  "action": "move", "target": str(target), "destination": str(self.root / "src/moved.py")}
        made, rows = self.plan([edits[0], *unrelated, edits[1], moving])
        other_plan, other_rows = self.plan([edits[0]])
        other_baseline = self.task(other_plan, other_rows[0])[1]
        target.write_text("changed\n", encoding="utf-8")
        read_task = task_lifecycle._task_row
        with patch.object(task_lifecycle, "_task_row", wraps=read_task) as fetched:
            completed = self.complete(made, rows[0])
        self.assertEqual([call.args[1] for call in fetched.call_args_list], [rows[0][0]])
        self.assertEqual(completed["rebaselined"], [rows[-2][0], rows[-1][0]])
        self.assertEqual(self.task(made, rows[-2])[1], file_sha256(target))
        self.assertEqual(self.task(made, rows[-1])[2], file_sha256(target))
        self.assertEqual(self.task(other_plan, other_rows[0])[1], other_baseline)

    def test_a_move_is_checked_by_hash(self):
        source, destination = self.file("src/from.py", "moved\n"), self.root / "src" / "to.py"
        task = {"id": "t_move", "action": "move", "target": stored_path(source),
                "destination": stored_path(destination), "file2edit_sha256": None,
                "file2move_sha256": file_sha256(source)}
        self.assertEqual(self.refused("DENIED_TASK_ACTION_UNMET", task_completion_check.check_completion,
                                      task, None).fields["found"], "source_present")
        source.replace(destination)
        self.assertEqual(task_completion_check.check_completion(task, None)["sha256"], file_sha256(destination))
        destination.write_text("changed\n", encoding="utf-8")
        self.assertEqual(self.refused("DENIED_TASK_ACTION_UNMET", task_completion_check.check_completion,
                                      task, None).fields["found"], "hash_mismatch")

    def test_a_task_without_an_action_completes_without_a_check(self):
        made, rows = self.plan([{"title": "Old", "summary": "Old."}])
        answer = self.complete(made, rows[0])
        self.assertEqual((answer["state"], answer["completion"]), ("completed", {"checked": None, "target": None}))

    def recycle(self, target, task_id="t_recycle", work_path="work/202610060000_scratch_plan_folder"):
        return task_recycle.recycle_target({"id": task_id, "target": stored_path(target)},
                                           {"id": "p_scratch", "work_path": work_path})

    def test_delete_recycles_a_file_and_a_nested_folder_with_ordered_logs(self):
        recycle = self.root / "work" / "202610060000_scratch_plan_folder" / "recycle"
        single = self.file("src/alone.py", "alone\n")
        original_replace = os.replace

        def replace(source, destination):
            # The log is written before the file moves.
            self.assertTrue(Path(str(destination) + ".log.json").is_file())
            original_replace(source, destination)

        with patch.object(task_recycle.os, "replace", replace):
            self.recycle(single, "t_single")
        log = json.loads((recycle / "t_single_alone.py.log.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(log), task_recycle.LOG_KEYS)
        self.assertEqual((log["original_path"], log["task_id"]), (stored_path(single), "t_single"))
        self.assertFalse(single.exists())
        self.file("src/tree/same.py", "top\n")
        self.file("src/tree/sub/same.py", "sub\n")
        self.file("src/tree/sub/deeper/leaf.py", "leaf\n")
        answer = self.recycle(self.root / "src" / "tree", "t_folder")
        self.assertEqual(sorted(entry["recycled_name"] for entry in answer["recycled"]),
                         ["t_folder_leaf.py", "t_folder_same.py", "t_folder_same.py_1"])
        self.assertFalse((self.root / "src" / "tree").exists())
        self.assertEqual(self.recycle(self.root / "src" / "tree", "t_folder"), answer)

    def test_an_interrupted_completion_reruns_with_the_existing_logs(self):
        target = self.file("src/gone.py", "gone\n")
        made, rows = self.plan([{"title": "Delete", "summary": "Delete.", "action": "delete",
                                 "target": str(target)}])
        task_recycle.recycle_target({"id": rows[0][0], "target": stored_path(target)},
                                    {"id": made["id"], "work_path": "work/202610060000_scratch_plan_folder"})
        answer = self.complete(made, rows[0])
        self.assertEqual(answer["state"], "completed")
        self.assertEqual(answer["recycle"]["recycled"][0]["original_path"], stored_path(target))

    def test_kaizen_invocation_completes_external_deletes_into_the_plan_recycle(self):
        tool = self.root / "kaizen"
        (tool / "work").mkdir(parents=True)
        for index, cwd in enumerate((tool, tool / "work")):
            with self.subTest(cwd=cwd):
                selected = select(cwd, {"KAIZEN": str(tool)})
                target = self.file(f"skills/skill/reference-{index}.md", "reference bytes\n")
                before = target.read_bytes()
                with patch.multiple(task_recycle, SELECTION=selected, SOURCE_ROOT=tool, DATA_ROOT=tool):
                    made, rows = self.plan([{"title": "Delete external reference", "summary": "Recycle reference.",
                                            "action": "delete", "target": str(target)}])
                    result = self.complete(made, rows[0])
                recycled = result["recycle"]["recycled"][0]
                folder = tool / "work/202610060000_scratch_plan_folder/recycle"
                self.assertEqual(result["state"], "completed")
                self.assertFalse(target.exists())
                self.assertEqual((folder / recycled["recycled_name"]).read_bytes(), before)
                log = json.loads((folder / recycled["log"]).read_text(encoding="utf-8"))
                self.assertEqual(log["sha256"], file_sha256(folder / recycled["recycled_name"]))
                self.assertEqual(log["original_path"], stored_path(target))

    def test_project_invocation_refuses_external_targets_without_moving_them(self):
        tool, project = self.root / "kaizen", self.root / "project"
        tool.mkdir()
        project.mkdir()
        selected = select(project, {"KAIZEN": str(tool), "DEVROOT": str(self.root)})
        target = self.file("skills/skill/reference.md", "keep bytes\n")
        with patch.multiple(task_recycle, SELECTION=selected, SOURCE_ROOT=project, DATA_ROOT=selected.data_root):
            self.refused("DENIED_RECYCLE_TARGET_OUTSIDE", self.recycle, target)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep bytes\n")
        self.assertFalse(selected.data_root.exists())

    def test_kaizen_invocation_retains_protected_target_guards(self):
        with patch.object(task_recycle, "SELECTION", select(self.root, {"KAIZEN": str(self.root)})):
            for relative in ("db/kept.db", "runtime/kept.json", "work/other/recycle/kept.md"):
                with self.subTest(relative=relative):
                    target = self.file(relative, "keep bytes\n")
                    self.refused("DENIED_RECYCLE_TARGET_OUTSIDE", self.recycle, target)
                    self.assertEqual(target.read_text(encoding="utf-8"), "keep bytes\n")
            self.refused("DENIED_RECYCLE_TARGET_OUTSIDE", self.recycle, self.root)
            filesystem_root = Path(self.root.anchor)
            self.refused("DENIED_RECYCLE_TARGET_OUTSIDE", task_recycle._check_location,
                         {"id": "t_root", "target": str(filesystem_root)}, filesystem_root,
                         self.root / "work/recycle")
            linked = self.file("src/link.md", "keep link\n")
            with patch.object(task_recycle, "_is_link", return_value=True):
                self.refused("DENIED_RECYCLE_TARGET_OUTSIDE", self.recycle, linked)
            self.assertTrue(linked.exists())

    def test_failed_moves_and_refused_targets_change_nothing(self):
        recycle = self.root / "work" / "202610060000_scratch_plan_folder" / "recycle"
        held = self.file("src/held.py")

        def held_open(_source, _destination):
            raise PermissionError("held by another process")

        with patch.object(task_recycle.os, "replace", held_open):
            denied = self.refused("DENIED_RECYCLE_FAILED", self.recycle, held, "t_held")
        self.assertEqual(denied.fields["failed_path"], stored_path(held))
        self.assertTrue(held.exists())
        self.assertEqual(list(recycle.glob("t_held_*")), [])
        self.refused("DENIED_RECYCLE_TARGET_MISSING", self.recycle, self.root / "src" / "never.py", "t_never")
        with patch.object(task_recycle, "NAME_LIMIT", 20):
            self.refused("DENIED_RECYCLE_NAME_LENGTH", self.recycle, held, "t_long")
        for relative in ("db/control.py", "runtime/state.py", "work/202610060000_scratch_plan_folder/recycle/kept.py"):
            with self.subTest(relative=relative):
                guarded = self.file(relative)
                self.refused("DENIED_RECYCLE_TARGET_OUTSIDE", self.recycle, guarded, "t_guarded")
                self.assertTrue(guarded.exists())
        self.refused("DENIED_PLAN_UNBOUND", self.recycle, held, "t_unbound", None)

    def test_a_file_appearing_during_the_move_stops_the_folder_removal(self):
        folder = self.root / "src" / "busy"
        self.file("src/busy/first.py")
        self.file("src/busy/second.py")
        original = task_recycle._move_one

        def move_then_appear(*args):
            original(*args)
            (folder / "late.py").write_text("late\n", encoding="utf-8")

        with patch.object(task_recycle, "_move_one", move_then_appear):
            denied = self.refused("DENIED_RECYCLE_FOLDER_CHANGED", self.recycle, folder, "t_busy")
        self.assertEqual(denied.fields["path"], stored_path(folder / "late.py"))
        self.assertTrue((folder / "late.py").exists())
        self.assertFalse((folder / "first.py").exists())

    def test_unlistable_and_unremovable_folders_refuse_typed(self):
        listing, removal = os.scandir, Path.rmdir

        def denied(target):
            def scandir(path="."):
                if Path(path).resolve() == target.resolve():
                    raise PermissionError(13, "Access is denied", os.fspath(path))
                return listing(path)
            return scandir

        folder = self.root / "src" / "guarded"
        files = (self.file("src/guarded/top.py"), self.file("src/guarded/inner/kept.py"))
        with patch.object(os, "scandir", denied(folder / "inner")):
            refusal = self.refused("DENIED_RECYCLE_FAILED", self.recycle, folder, "t_unlisted")
        self.assertEqual((refusal.fields["failed_path"], refusal.fields["moved"]), (stored_path(folder / "inner"), []))
        self.assertTrue(all(path.exists() for path in files))
        # A target that cannot itself be listed shows no file and goes when the system removes it.
        hidden = self.root / "src" / "hidden"
        hidden.mkdir(parents=True)
        with patch.object(os, "scandir", denied(hidden)):
            self.assertEqual(self.recycle(hidden, "t_hidden")["recycled"], [])
        self.assertFalse(hidden.exists())
        stuck = self.root / "src" / "stuck"
        stuck.mkdir(parents=True)

        def refused_removal(path):
            if path.resolve() == stuck.resolve():
                raise PermissionError(13, "Access is denied", os.fspath(path))
            removal(path)

        with patch.object(Path, "rmdir", refused_removal):
            refusal = self.refused("DENIED_RECYCLE_FAILED", self.recycle, stuck, "t_stuck")
        self.assertEqual(refusal.fields["failed_path"], stored_path(stuck))
        self.assertTrue(stuck.is_dir())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.plan_task_support",
        "kaizen_components.scope.task_target_walk",
        "kaizen_components.adapt.task_completion_check",
        "kaizen_components.adapt.task_recycle",
        "kaizen_components.adapt.task_lifecycle",
    ],
    "effect": "filesystem",
}
