"""Focused checks for plan types through their leaves: `scope research` creates, revises, searches and returns
a research record and `adapt research` completes, abandons and resumes it; each area admits only records of its own
type; no payload names a type; a state move keeps the record's revision, and a revision returns a completed record
to progressing."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import RecordsFixture, owner_completes, plan_payload
from kaizen_components import configuration_settings
from kaizen_components import db
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.adapt import plan_resume
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.scope import plan_qa_records as questions
from kaizen_components.scope import task_order_records as ordering
from kaizen_components import plan_request_files
from kaizen_components.scope import plan_request_routes, work_initialization
from kaizen_components.denials import KaizenDenied
from kaizen_components.adapt import service as adapt_service
from kaizen_components.scope import service as scope_service
from test_approvals import approve


class PlanTypeChecks(unittest.TestCase):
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
                           questions,
                           ordering,
                           plan_resume,
                           plan_request_routes,
                           work_initialization,
                       )
        self.addCleanup(self.fixture.close)
        # Plan and research create and revise read their request files from work folders under a scratch data root.
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.data_root / "work").mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization):
            self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", self.data_root / "work"))
        self.stamps = itertools.count(1)

    def _write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")

    def _scope(self, area, verb, options=None, payload=None):
        """Run a scope leaf through its service handler: plan and research create write PLAN_INITIALIZE.json and
        TASKLIST.json in a new work folder, revise writes a PLAN_REVISION file in the record's folder, and every
        other leaf takes payload as its --input_json body."""

        leaf = SimpleNamespace(family="scope", area=area, verb=verb)
        options, body = dict(options or {}), dict(payload or {})
        if area in ("plan", "research") and verb == "create":
            answered = work_initialization.initialize_work("plan_type_case", area)
            folder = self.data_root / answered["work_path"]
            self._write(folder / "TASKLIST.json", {"tasks": body.pop("tasks", plan_payload()["tasks"])})
            self._write(folder / "PLAN_INITIALIZE.json", body)
            options["--input_json"] = answered["plan_initialize_path"]
            return scope_service.AREA_HANDLERS[area](leaf, verb, options)
        if area in ("plan", "research") and verb == "revise":
            work_path = self.fixture.execute("SELECT work_path FROM plans WHERE id=?",
                                             (options["--id"],)).fetchone()[0]
            name = f"PLAN_REVISION_2026100600{next(self.stamps):04d}.json"
            self._write(self.data_root / work_path / name, body)
            options["--input_json"] = f"{work_path}/{name}"
            return scope_service.AREA_HANDLERS[area](leaf, verb, options)
        with patch.object(scope_service, '_payload', return_value=body):
            return scope_service.AREA_HANDLERS[area](leaf, verb, options)

    def _adapt(self, area, verb, options=None, payload=None):
        leaf = SimpleNamespace(family="adapt", area=area, verb=verb)
        with patch.object(adapt_service, '_payload', return_value=dict(payload or {})):
            return adapt_service.AREA_HANDLERS[area](leaf, verb, options or {})

    def _move(self, area, record, action, **extra):
        return self._adapt(area, action, {"--id": record["id"]},
                           {"expected_revision_id": record["revision_id"], **extra})

    def _complete_task(self, record):
        task = plans.inspect_plan(record["id"])["record"]["tasks"][0]
        return adapt_task_lifecycle.transition_task(
                   task["task_id"],
                   {"expected_revision_id": task["task_revision_id"],
                                                    "expected_plan_revision_id": record["revision_id"]},
                   "complete",
               )

    def test_plan_body_boundary_on_create_and_revise_preserves_rejected_revision(self):
        limit = configuration_settings.integer("record_text.plan_body_character_limit")
        body = "s" * limit
        revised_body = "r" * limit
        for area in ("plan", "research"):
            with self.subTest(area=area):
                count = self.fixture.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
                with self.assertRaises(KaizenDenied) as denied:
                    self._scope(area, "create", payload={**plan_payload(), "body": body + " excess"})
                self.assertEqual((denied.exception.code, denied.exception.fields["limit"],
                                  denied.exception.fields["characters"]), ("DENIED_FIELD_CHARACTER_LIMIT", limit, limit + 7))
                self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM plans").fetchone()[0], count)
                created = self._scope(area, "create", payload={**plan_payload(), "body": body})
                original = self._scope(area, "return", {"--id": created["id"]})["record"]
                self.assertEqual(original["body"], body)
                with self.assertRaises(KaizenDenied) as denied:
                    self._scope(area, "revise", {"--id": created["id"]},
                                {"expected_revision_id": created["revision_id"], "body": revised_body + " excess"})
                self.assertEqual((denied.exception.fields["field"], denied.exception.fields["limit"]),
                                 ("plan.body", limit))
                self.assertEqual(self._scope(area, "return", {"--id": created["id"]})["record"], original)
                revised = self._scope(area, "revise", {"--id": created["id"]},
                                      {"expected_revision_id": created["revision_id"], "body": revised_body})
                self.assertEqual(revised["revision_number"], 2)
                self.assertEqual(self._scope(area, "return", {"--id": created["id"]})["record"]["body"],
                                 revised_body)
                self.assertEqual(self.fixture.execute(
                    "SELECT body FROM plan_revision WHERE id=?", (created["revision_id"],)).fetchone()[0], body)

    def test_plan_body_limit_uses_the_configured_value(self):
        values = {**configuration_settings.snapshot(), "record_text.plan_body_character_limit": 7}
        with patch.object(configuration_settings, "snapshot", return_value=values):
            for area in ("plan", "research"):
                body = "bounded"
                created = self._scope(area, "create", payload={**plan_payload(), "body": body})
                self.assertEqual(created["status"], "OK")
                with self.assertRaises(KaizenDenied) as denied:
                    self._scope(area, "revise", {"--id": created["id"]},
                                {"expected_revision_id": created["revision_id"], "body": body + "s"})
                self.assertEqual((denied.exception.fields["characters"], denied.exception.fields["limit"]), (8, 7))

    def test_plan_body_override_preserves_task_and_summary_bounds(self):
        plan_limit, task_limit, summary_limit = (configuration_settings.integer(f"record_text.{key}_character_limit")
                                                 for key in ("plan_body", "task_body", "summary"))
        payload = {**plan_payload(), "body": "s" * plan_limit,
                   "tasks": [{"title": "Task", "summary": "A task.", "body": "t" * task_limit}]}
        self.assertEqual(self._scope("plan", "create", payload=payload)["status"], "OK")
        with self.assertRaises(KaizenDenied) as denied:
            self._scope("plan", "create", payload={**payload, "tasks": [
                {**payload["tasks"][0], "body": payload["tasks"][0]["body"] + "t"}]})
        self.assertEqual((denied.exception.fields["field"], denied.exception.fields["limit"]),
                         ("tasks[0].body", task_limit))
        for area in ("plan", "research"):
            with self.assertRaises(KaizenDenied) as denied:
                self._scope(area, "create", payload={**payload, "summary": "w" * (summary_limit + 1)})
            self.assertEqual((denied.exception.fields["field"], denied.exception.fields["limit"]),
                             ("plan.summary", summary_limit))

    def test_the_research_leaves_create_and_complete_a_research_record(self):
        created = self._scope("research", "create", payload=plan_payload())
        self.assertEqual((created["status"], created["state"]), ("OK", "ready"))
        returned = self._scope("research", "return", {"--id": created["id"]})["record"]
        self.assertEqual((returned["plan_type"], returned["state"]), ("research", "ready"))
        task_id = returned["tasks"][0]["task_id"]
        resumed = self._adapt("research", "resume", {"--id": created["id"]})
        self.assertEqual((resumed["resume_state"], resumed["current"]["task_revision"]["task_id"]), ("task", task_id))
        listed = self._adapt("research", "search", {})
        self.assertEqual([row["id"] for row in listed["records"]], [created["id"]])
        with self.assertRaises(KaizenDenied) as denied:
            self._move("research", created, "complete")
        self.assertEqual(denied.exception.code, "DENIED_RECORD_NOT_IMPLEMENTED")
        self._complete_task(created)
        # A state move changes what the record is doing, not what it says, so it writes no revision: the head
        # row carries the state and the revision keeps the content it was authored with.
        implemented = self._scope("research", "return", {"--id": created["id"]})["record"]
        self.assertEqual((implemented["state"], implemented["current_revision_id"]),
                         ("implemented", created["revision_id"]))
        with self.assertRaises(KaizenDenied) as denied:
            self._adapt("research", "resume", {"--id": created["id"]})
        self.assertEqual((denied.exception.code, denied.exception.fields["state"]),
                         ("DENIED_STANDALONE_PLAN_NOT_EXECUTABLE", "implemented"))
        with owner_completes(research=True):
            with self.assertRaises(KaizenDenied) as denied:
                self._move("research", created, "complete")
            self.assertEqual(denied.exception.code, "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED")
            self.assertIn("owner_completes", denied.exception.fields["required_action"])
            approve(created["id"], created["revision_id"])
            completed = self._move("research", created, "complete")
        self.assertEqual((completed["state"], completed["revision_id"]), ("completed", created["revision_id"]))
        self.assertEqual(self.fixture.execute(
            "SELECT state, plan_type, current_revision_id FROM plans WHERE id=?",
            (created["id"],)).fetchone(), ("completed", "research", created["revision_id"]))
        self.assertTrue(self._move("research", created, "complete")["unchanged"])
        with self.assertRaises(KaizenDenied) as denied:
            self._move("research", created, "abandon", reason="Late.")
        self.assertEqual(denied.exception.code, "DENIED_RECORD_COMPLETED")
        revised = self._scope("research", "revise", {"--id": created["id"]},
                              {"expected_revision_id": created["revision_id"], "title": "Research, revised"})
        self.assertEqual((revised["state"], revised["revision_number"]), ("progressing", 2))
        self.assertNotIn("returned_task_ids", revised)
        self.assertEqual(self._scope("research", "return", {"--id": created["id"]})["record"]["state"],
                         "progressing")

    def test_abandoning_a_research_record_abandons_its_ready_tasks(self):
        created = self._scope("research", "create", payload=plan_payload())
        abandoned = self._move("research", created, "abandon", reason="Superseded.")
        self.assertEqual(abandoned["state"], "abandoned")
        self.assertEqual(self.fixture.execute("SELECT state FROM tasks WHERE plan_id=?", (created["id"],)).fetchall(),
                         [("abandoned",)])
        with self.assertRaises(KaizenDenied) as denied:
            self._adapt("research", "resume", {"--id": created["id"]})
        self.assertEqual(denied.exception.code, "DENIED_STANDALONE_PLAN_NOT_EXECUTABLE")
        self.assertIn("research", denied.exception.fields["required_action"])

    def test_each_area_admits_only_records_of_its_own_type(self):
        research = self._scope("research", "create", payload=plan_payload())
        plan = self._scope("plan", "create", payload=plan_payload())
        cases = (
            ("scope", "plan", "return", research, "research"), ("scope", "research", "return", plan, "plan"),
            ("scope", "plan", "revise", research, "research"), ("scope", "research", "revise", plan, "plan"),
            ("adapt", "plan", "resume", research, "research"), ("adapt", "research", "resume", plan, "plan"),
            ("adapt", "plan", "return", research, "research"), ("adapt", "research", "return", plan, "plan"),
            ("adapt", "plan", "complete", research, "research"), ("adapt", "research", "complete", plan, "plan"),
        )
        for family, area, verb, record, actual in cases:
            with self.subTest(family=family, area=area, verb=verb):
                run = self._scope if family == "scope" else self._adapt
                with self.assertRaises(KaizenDenied) as denied:
                    run(area, verb, {"--id": record["id"]}, {"expected_revision_id": record["revision_id"]})
                self.assertEqual((denied.exception.code, denied.exception.fields["expected"]),
                                 ("DENIED_RECORD_TYPE", area))
                self.assertEqual(denied.exception.fields["plan_type"], actual)
                self.assertIn(f"`{actual}` area", denied.exception.fields["required_action"])
        for area, record in (("plan", plan), ("research", research)):
            self.assertEqual([row["id"] for row in self._scope(area, "search", {})["records"]], [record["id"]])
            self.assertEqual([row["id"] for row in self._adapt(area, "search", {})["records"]], [record["id"]])
        self.assertEqual({row["plan_type"] for row in plans.list_plans()["records"]}, {"plan", "research"})

    def test_task_reorder_orders_the_tasks_of_a_research_record(self):
        created = self._scope("research", "create", payload={
            **plan_payload(), "tasks": [{"title": "First", "summary": "One."}, {"title": "Second", "summary": "Two."}]})
        ordered = [task["task_id"] for task in plans.inspect_plan(created["id"])["record"]["tasks"]]
        reordered = self._scope("plan", "task_reorder", {"--id": created["id"]},
                                {"expected_revision_id": created["revision_id"], "task_ids": ordered[::-1]})
        self.assertEqual((reordered["revision_id"], reordered["moved_task_count"]), (created["revision_id"], 2))
        record = plans.inspect_plan(created["id"])["record"]
        self.assertEqual((record["plan_type"], record["current_revision_id"]), ("research", reordered["revision_id"]))
        self.assertEqual([task["task_id"] for task in record["tasks"]], ordered[::-1])

    def test_a_plan_completes_the_same_way(self):
        created = self._scope("plan", "create", payload=plan_payload())
        self._complete_task(created)
        with owner_completes(plan=False):
            self._move("plan", created, "complete")
        record = plans.inspect_plan(created["id"])["record"]
        self.assertEqual((record["plan_type"], record["state"], record["current_revision_id"]),
                         ("plan", "completed", created["revision_id"]))

    def test_no_payload_names_a_type(self):
        for area in ("plan", "research"):
            for field in ("type", "plan_type", "lifecycle_state", "state", "completed", "abandoned"):
                with self.assertRaises(KaizenDenied) as denied:
                    self._scope(area, "create", payload={**plan_payload(), field: "research"})
                self.assertEqual((denied.exception.code, denied.exception.fields["unknown_fields"]),
                                 ("DENIED_PAYLOAD_FIELDS", [field]), (area, field))
        created = self._scope("plan", "create", payload=plan_payload())
        with self.assertRaises(KaizenDenied) as denied:
            self._scope("plan", "revise", {"--id": created["id"]},
                        {"expected_revision_id": created["revision_id"], "type": "research"})
        self.assertEqual(denied.exception.code, "DENIED_PAYLOAD_FIELDS")
        with self.assertRaises(KaizenDenied) as denied:
            self._move("plan", created, "complete", reason="No.")
        self.assertEqual(denied.exception.code, "DENIED_PAYLOAD_FIELDS")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.configuration_settings",
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        "kaizen_components.scope.plan_qa_records",
        "kaizen_components.adapt.plan_resume",
        "kaizen_components.plan_task_support",
        'kaizen_components.adapt.service', 'kaizen_components.savmi.lifecycle_reads', 'kaizen_components.savmi.request',
        'kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.request', 'kaizen_components.savmi.service_errors', 'kaizen_components.scope.service',
        "kaizen_components.scope.task_order_records",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
