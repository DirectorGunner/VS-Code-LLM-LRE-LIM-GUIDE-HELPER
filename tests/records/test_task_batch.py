"""Focused checks for adapt task complete --batch: every line of a batch file is checked before any is applied, each
line completes its task through the same code a single completion runs, the batch stops at the first refused line and
answers what was written, the refusal and the lines not attempted in the form they were written, a repeated line
answers unchanged, and a Spanish line and answer translate."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.adapt import service
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.savmi.contract import LEAVES

LEAF = LEAVES[("adapt", "task", "complete")]
LISTED = tuple({"title": f"Task {number}", "summary": f"Task {number} runs."} for number in range(1, 5))


class TaskBatchChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, plans, tasks, adapt_task_lifecycle, scope_plan_authoring)
        self.addCleanup(self.fixture.close)
        folder = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="batch-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        created = scope_plan_authoring.create_plan({**plan_payload(), "tasks": [dict(item) for item in LISTED]})
        record = plans.inspect_plan(created["id"])["record"]
        self.plan_revision = record["current_revision_id"]
        self.tasks = [(item["task_id"], item["task_revision_id"]) for item in record["tasks"]]

    def _line(self, index, **override):
        task_id, revision = self.tasks[index]
        return {"task_id": task_id, "expected_revision_id": revision,
                "expected_plan_revision_id": self.plan_revision, **override}

    def _write(self, lines, name):
        path = self.folder / name
        text = "\n".join(line if isinstance(line, str) else json.dumps(line, ensure_ascii=False) for line in lines)
        path.write_bytes((text + "\n").encode("utf-8"))
        return path

    def _batch(self, lines, name="batch.jsonl", **options):
        return service.execute(LEAF, {"--batch": str(self._write(lines, name)), **options})

    def _refused(self, lines, name="batch.jsonl", **options):
        with self.assertRaises(KaizenDenied) as caught:
            self._batch(lines, name, **options)
        return caught.exception

    def _states(self):
        return [self.fixture.execute("SELECT state FROM tasks WHERE id=?", (task_id,)).fetchone()[0]
                for task_id, _ in self.tasks]

    def test_a_clean_batch_completes_every_line_in_order(self):
        answer = self._batch([self._line(index) for index in range(4)])

        self.assertEqual(answer["status"], "OK")
        self.assertEqual((answer["lines"], answer["written"], answer["unchanged"]), (4, 4, 0))
        self.assertEqual([result["line"] for result in answer["results"]], [1, 2, 3, 4])
        self.assertEqual([result["id"] for result in answer["results"]], [task_id for task_id, _ in self.tasks])
        self.assertNotIn("status", answer["results"][0])
        self.assertEqual(self._states(), ["completed"] * 4)
        self.assertEqual(answer["summary"], catalogue.word("runtime.savmi.batch.done", written=4, unchanged=0, lines=4))

    def test_a_refused_line_stops_the_batch_and_names_what_was_not_tried(self):
        lines = [self._line(0), self._line(1, expected_revision_id="tr_stale"), self._line(2), self._line(3)]

        denied = self._refused(lines)

        self.assertEqual(denied.code, "DENIED_BATCH_STOPPED")
        fields = denied.fields
        self.assertEqual((fields["line"], fields["written"], fields["unchanged"]), (2, 1, 0))
        self.assertEqual(fields["refusal"]["code"], "DENIED_STALE_REVISION")
        self.assertEqual(fields["request"], lines[1])
        self.assertEqual([result["line"] for result in fields["results"]], [1])
        self.assertEqual(fields["not_attempted"], [{"line": 3, "request": lines[2]}, {"line": 4, "request": lines[3]}])
        self.assertEqual(denied.exit_code, 2)
        self.assertEqual(self._states(), ["completed", "ready", "ready", "ready"])

        again = self._batch([self._line(1), *(item["request"] for item in fields["not_attempted"])], "again.jsonl")

        self.assertEqual(again["written"], 3)
        self.assertEqual(self._states(), ["completed"] * 4)

    def test_a_repeated_line_answers_unchanged(self):
        self._batch([self._line(0)])

        answer = self._batch([self._line(0), self._line(1)], "retry.jsonl")

        self.assertTrue(answer["results"][0]["unchanged"])
        self.assertEqual((answer["written"], answer["unchanged"]), (1, 1))

    def test_invalid_lines_refuse_the_whole_batch_before_any_write(self):
        missing_id = {key: value for key, value in self._line(1).items() if key != "task_id"}
        missing_revision = {key: value for key, value in self._line(3).items() if key != "expected_revision_id"}
        lines = [self._line(0), "{not json", missing_id, self._line(2, color="blue"), missing_revision]

        denied = self._refused(lines)

        self.assertEqual(denied.code, "DENIED_BATCH_LINES_INVALID")
        self.assertEqual([(problem["line"], problem["problem"]) for problem in denied.fields["lines"]],
                         [(2, "json"), (3, "id"), (4, "fields"), (5, "required")])
        self.assertEqual(denied.fields["lines"][2]["fields"], ["color"])
        self.assertEqual(self._states(), ["ready"] * 4)

    def test_batch_beside_a_single_call_flag_is_refused(self):
        request = self.folder / "single.json"
        request.write_bytes(json.dumps(self._line(0)).encode("utf-8"))
        for extra in ({"--id": self.tasks[0][0]}, {"--input_json": str(request)}, {"--set": ("a=b",)}):
            with self.subTest(flag=next(iter(extra))):
                denied = self._refused([self._line(0)], **extra)
                self.assertEqual(denied.code, "DENIED_PAYLOAD_CHANNEL_CONFLICT")
                self.assertEqual(denied.fields["flags"], ["--batch", next(iter(extra))])
        self.assertEqual(self._states(), ["ready"] * 4)

    def test_a_batch_of_blank_lines_is_refused_as_empty(self):
        denied = self._refused(["", "   ", ""])

        self.assertEqual(denied.code, "DENIED_BATCH_EMPTY")

    def test_a_spanish_line_completes_and_answers_in_spanish(self):
        with catalogue.using_language("spanish"):
            task_id, revision = self.tasks[0]
            line = {catalogue.surface("field", "task_id"): task_id,
                    catalogue.surface("field", "expected_revision_id"): revision,
                    catalogue.surface("field", "expected_plan_revision_id"): self.plan_revision}
            answer = self._batch([line])
            expected = catalogue.word("runtime.savmi.batch.done", written=1, unchanged=0, lines=1)

        self.assertIn("id_de_tarea", line)
        self.assertEqual(answer["summary"], expected)
        self.assertNotEqual(expected, catalogue.word("runtime.savmi.batch.done", written=1, unchanged=0, lines=1))
        self.assertEqual(self._states(), ["completed", "ready", "ready", "ready"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        "kaizen_components.planning_support",
        "kaizen_components.savmi.batch",
        "kaizen_components.savmi.input_translation",
        "kaizen_components.adapt.service",
        "kaizen_components.adapt.task_lifecycle",
        "kaizen_components.plan_aggregate_records",
        "kaizen_components.plan_owned_task_records",
        "kaizen_components.scope.plan_authoring",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
