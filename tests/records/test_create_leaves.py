"""Focused checks that each scope create leaf requires exactly the fields its help marks required, accepts
every field its help declares, and answers each caller error with a typed denial naming its required_action."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, goal_records, plan_aggregate_records as plans, program_records, skill_bindings
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle
import kaizen_components.scope.goal_authoring as scope_goal_authoring
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.scope import task_order_records as ordering
from kaizen_components import plan_request_files
from kaizen_components.scope import plan_request_routes, work_initialization
from kaizen_components.denials import KaizenDenied
from kaizen_components.scope import service as scope_service
from kaizen_components.savmi.leaf_inputs import inputs_for

BINDING = {"skill": "git", "path": "git/SKILL.md", "content_sha256": "a" * 64, "reason": "Commit rules."}
HANDLERS = {"goal": scope_service._goal, "plan": scope_service._plan, "research": scope_service._research,
            "program": scope_service._program, "task": scope_service._task}
GOAL = {"title": "Goal", "summary": "A goal.", "goal_text": "Intent."}
PROGRAM = {"plan_group_id": "group-e", "title": "Program", "summary": "A program."}


class CreateLeafChecks(unittest.TestCase):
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
                           scope_task_revision,
                           adapt_goal_lifecycle,
                           goal_records,
                           scope_goal_authoring,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           skill_bindings,
                           ordering,
                           plan_request_routes,
                           work_initialization,
                       )
        self.addCleanup(self.fixture.close)
        # Plan, research, and task creation read their request files from work folders under a scratch data root.
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.data_root / "work").mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization):
            self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", self.data_root / "work"))
        self.stamps = itertools.count(1)

    def _write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")

    def _create(self, area, payload):
        """Run `scope <area> create` through its service handler with payload as its request: PLAN_INITIALIZE.json
        and TASKLIST.json in a new work folder for a plan or research record, a TASK_CREATE file in the named plan's
        folder for a task, and the --input_json body otherwise."""

        leaf = SimpleNamespace(family="scope", area=area, verb="create")
        body = dict(payload)
        if area in ("plan", "research"):
            answered = work_initialization.initialize_work("create_leaf_case", area)
            folder = self.data_root / answered["work_path"]
            self._write(folder / "TASKLIST.json", {"tasks": body.pop("tasks", plan_payload()["tasks"])})
            self._write(folder / "PLAN_INITIALIZE.json", body)
            return HANDLERS[area](leaf, "create", {"--input_json": answered["plan_initialize_path"]})
        if area == "task":
            row = self.fixture.execute("SELECT work_path FROM plans WHERE id=?", (self.owner_id,)).fetchone()
            name = f"TASK_CREATE_2026100600{next(self.stamps):04d}.json"
            self._write(self.data_root / row[0] / name, body)
            return HANDLERS[area](leaf, "create", {"--input_json": f"{row[0]}/{name}"})
        with patch.object(scope_service, '_payload', return_value=body):
            return HANDLERS[area](leaf, "create", {})

    def _owner(self):
        """A plan created from its work folder, which a task create file names and is written into."""

        owner = self._create("plan", plan_payload())
        self.owner_id = owner["id"]
        return owner

    def _refused(self, area, payload):
        with self.assertRaises(KaizenDenied) as denied:
            self._create(area, payload)
        self.assertIn("required_action", denied.exception.fields, denied.exception.code)
        return denied.exception

    def _stored(self, sql, *parameters):
        return self.fixture.execute(sql, parameters).fetchone()

    def _member(self, group):
        """A plan created into a group: the second one admits the group's program."""

        return scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": group})

    def _minimal(self):
        """Per leaf, a payload of exactly the fields its help marks required."""

        owner = self._owner()
        return {
            "goal": {**GOAL},
            "plan": {"title": "Plan", "summary": "A plan.", "doctrine_ids": ["FXT-001"]},
            "research": {"title": "Research", "summary": "A research record.", "doctrine_ids": ["FXT-001"]},
            "program": {**PROGRAM},
            "task": {"plan_id": owner["id"],
                     "expected_plan_revision_id": owner["revision_id"], "title": "Task", "summary": "A task."},
        }

    def _full(self):
        """Per leaf, payloads that together carry every field its help declares."""

        member = self._member("group-c")
        owner = self._owner()
        moving = self.data_root / "move_me.txt"
        moving.write_text("move\n", encoding="utf-8")
        return {
            "goal": [{**GOAL, "scope_text": "The fixture.", "assumptions": "The fixture is isolated.",
                      "acceptance_criteria": "Every leaf accepts its fields.", "work_ids": [member["id"]]}],
            "plan": [
                {"title": "Plan", "summary": "A plan.", "body": "Plan text.", "plan_group_id": "group-a",
                 "executor": "model", "doctrine_ids": ["FXT-001"],
                 "skill_bindings": [BINDING], "design_spec_path": None},
            ],
            "research": [
                {"title": "Research", "summary": "A research record.", "body": "Research text.",
                 "plan_group_id": "group-b", "executor": "model", "doctrine_ids": ["FXT-001"],
                 "skill_bindings": [BINDING], "design_spec_path": None},
            ],
            "program": [
                {"plan_group_id": "group-c", "title": "Program", "summary": "A program.", "body": "Program text.",
                 "members": [{"plan_id": member["id"], "plan_revision_id": member["revision_id"]}]},
            ],
            "task": [{"plan_id": owner["id"],
                      "expected_plan_revision_id": owner["revision_id"], "title": "Task", "summary": "A task.",
                      "body": "Task text.", "skill_bindings": [BINDING], "action": "move",
                      "target": str(moving), "destination": str(self.data_root / "moved.txt")}],
        }

    def test_the_required_fields_alone_create_each_record(self):
        for area, payload in self._minimal().items():
            required = [name for name, _ in inputs_for("scope", area, "create").required]
            self.assertEqual(sorted(payload), sorted(required), area)
            created = self._create(area, payload)
            self.assertEqual((created["status"], created["state"]), ("OK", "ready"), area)

    def test_each_required_field_is_refused_when_missing(self):
        for area, payload in self._minimal().items():
            for field in payload:
                with self.subTest(area=area, field=field):
                    self._refused(area, {key: value for key, value in payload.items() if key != field})

    def test_every_declared_field_is_accepted(self):
        for area, payloads in self._full().items():
            declared = inputs_for("scope", area, "create")
            self.assertEqual(set().union(*payloads), {name for name, _ in (*declared.required, *declared.optional)},
                             area)
            for payload in payloads:
                with self.subTest(area=area):
                    self.assertEqual(self._create(area, payload)["status"], "OK")
        self.assertEqual(self._stored("SELECT COUNT(*) FROM skill_binding")[0], 3)
        self.assertEqual(self._stored("SELECT plan_type FROM plans WHERE plan_group_id='group-b'"), ("research",))

    def test_a_plan_group_holds_one_program_and_scope_program_authors_it(self):
        self._member("group-p")
        admitted = self._member("group-p")["program_admission"]
        self.assertEqual(admitted["action"], "created")
        count = ("SELECT (SELECT COUNT(*) FROM plans WHERE plan_group_id='group-p'), "
                 "(SELECT COUNT(*) FROM programs WHERE plan_group_id='group-p')")
        self.assertEqual(self._stored(count), (2, 1))
        again = {"plan_group_id": "group-p", "title": "Program", "summary": "A program."}
        denied = self._refused("program", {**again})
        self.assertEqual((denied.code, denied.fields["program_id"]),
                         ("DENIED_GROUP_PROGRAM_EXISTS", admitted["program_id"]))
        self.assertIn(admitted["program_id"], denied.fields["required_action"])
        # No create payload names a type: each leaf authors its own record type.
        for area in ("plan", "research", "program"):
            denied = self._refused(area, {**again, "type": area})
            self.assertEqual((denied.code, denied.fields["unknown_fields"]), ("DENIED_PAYLOAD_FIELDS", ["type"]), area)
        self.assertEqual(self._stored(count), (2, 1))

    def test_a_missing_field_is_named_alone(self):
        owner = self._owner()
        denied = self._refused("task", {"plan_id": owner["id"],
                                        "expected_plan_revision_id": owner["revision_id"], "title": "Task"})
        self.assertEqual((denied.code, denied.fields["fields"]), ("DENIED_REQUIRED_FIELDS", ["summary"]))
        denied = self._refused("plan", {**plan_payload(), "tasks": [{"title": "Task"}]})
        self.assertEqual(denied.fields["fields"], ["tasks[0].summary"])

    def test_caller_errors_name_their_required_action(self):
        owner = self._owner()
        task = {"plan_id": owner["id"], "expected_plan_revision_id": owner["revision_id"],
                "title": "Task", "summary": "A task."}
        self._create("task", task)
        pin = {"plan_id": owner["id"], "plan_revision_id": owner["revision_id"]}
        cases = (
            ("task", {**task, "task_order": 2}, "DENIED_PAYLOAD_FIELDS"),
            ("task", {**task, "expected_plan_revision_id": "pr_stale"}, "DENIED_STALE_REVISION"),
            ("task", {**task, "body": 7}, "DENIED_FIELD_TYPE"),
            ("task", {**task, "skill_bindings": [BINDING] * 33},
             "DENIED_SKILL_BINDING_BOUND"),
            ("task", {**task, "skill_bindings": [{**BINDING, "reason": "x" * 600}]},
             "DENIED_SKILL_BINDING_BOUND"),
            ("task", {**task, "plan_id": "p_missing"}, "DENIED_RECORD_NOT_FOUND"),
            ("plan", {**plan_payload(), "lifecycle_state": "active"}, "DENIED_PAYLOAD_FIELDS"),
            ("plan", {**plan_payload(), "state": "ready"}, "DENIED_PAYLOAD_FIELDS"),
            ("plan", {**plan_payload(), "type": "subplan"}, "DENIED_PAYLOAD_FIELDS"),
            ("plan", {**plan_payload(), "executor": "anyone"}, "DENIED_FIELD_VALUE"),
            ("research", {**plan_payload(), "type": "research"}, "DENIED_PAYLOAD_FIELDS"),
            ("research", {**plan_payload(), "executor": "anyone"}, "DENIED_FIELD_VALUE"),
            ("research", {**plan_payload(), "members": []}, "DENIED_PAYLOAD_FIELDS"),
            ("plan", {**plan_payload(), "plan_group_id": " "}, "DENIED_FIELD_VALUE"),
            ("plan", {**plan_payload(), "plan_group_id": "group-e", "execution_order": 1}, "DENIED_PAYLOAD_FIELDS"),
            ("plan", {**plan_payload(), "members": []}, "DENIED_PAYLOAD_FIELDS"),
            ("program", {**PROGRAM, "members": [{"execution_order": 1, **pin}]}, "DENIED_PAYLOAD_FIELDS"),
            ("program", {**PROGRAM, "members": [pin, dict(pin)]}, "DENIED_DUPLICATE_REFERENCE"),
            ("program", {**PROGRAM, "members": [pin]}, "DENIED_PROGRAM_MEMBER_REVISION_INVALID"),
            ("program", {**PROGRAM, "tasks": [{"title": "Task", "summary": "A task."}]}, "DENIED_PAYLOAD_FIELDS"),
            ("goal", {**GOAL, "work_ids": ["p_missing"]}, "DENIED_RECORD_NOT_FOUND"),
            ("goal", {**GOAL, "work_ids": [owner["id"], owner["id"]]}, "DENIED_DUPLICATE_REFERENCE"),
            ("goal", {**GOAL, "work_ids": owner["id"]}, "DENIED_FIELD_VALUE"),
            ("goal", {**GOAL, "work_ids": [" "]}, "DENIED_FIELD_VALUE"),
            ("goal", {**GOAL, "state": "ready"}, "DENIED_PAYLOAD_FIELDS"),
        )
        for index, (area, payload, code) in enumerate(cases):
            with self.subTest(index=index, code=code):
                self.assertEqual(self._refused(area, payload).code, code)
        with self.assertRaises(KaizenDenied) as stale:
            ordering.reorder_tasks(owner["id"], {
                                                  "expected_revision_id": "pr_stale", "task_ids": ["t_any"]})
        self.assertEqual(stale.exception.code, "DENIED_STALE_REVISION")
        self.assertIn("required_action", stale.exception.fields)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        "kaizen_components.doctrine.bindings",
        'kaizen_components.adapt.goal_lifecycle', 'kaizen_components.goal_records', 'kaizen_components.scope.goal_authoring',
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.program_support",
        "kaizen_components.savmi.leaf_inputs",
        'kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.request', 'kaizen_components.savmi.service_errors', 'kaizen_components.scope.service',
        "kaizen_components.skill_bindings",
        "kaizen_components.scope.task_order_records",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
