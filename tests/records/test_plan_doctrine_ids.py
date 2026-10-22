"""Plan and research records name the published rules and definitions they follow: creation refuses without one,
revision replaces the list through JSON or the flag form, and reads return the stored ids as stored."""

import hashlib
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import FIXTURE_RULE, RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.adapt import plan_resume
from kaizen_components.adapt import service as adapt_service
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components import plan_request_files
from kaizen_components.scope import plan_request_routes, work_initialization
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import BOOLEAN_FLAGS
from kaizen_components.savmi.leaf_inputs import inputs_for
from kaizen_components.adapt.surface import ADAPT
from kaizen_components.scope import service as scope_service
from kaizen_components.scope.surface import SCOPE


STAMP = "2026-02-01T00:00:00+00:00"
DEFINITION = {"display_id": "FXD-001", "entity_id": "definition_records_fixture"}
DRAFT = {"display_id": "FXT-900", "entity_id": "rule_records_draft"}
AREAS = ("plan", "research")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class PlanDoctrineIdChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, plans, scope_plan_authoring, scope_task_creation, plan_resume,
                                      plan_request_routes, work_initialization)
        self.addCleanup(self.fixture.close)
        # Creation and revision read their request files from work folders under a scratch data root.
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.data_root / "work").mkdir()
        for module in (plan_request_files, work_initialization):
            self.enterContext(patch.object(module, "DATA_ROOT", self.data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", self.data_root / "work"))
        self.stamps = itertools.count(1)
        self.item(DEFINITION, "definition", head="published_revision_id")
        self.item(DRAFT, "rule", head="draft_revision_id")
        self.fixture.db.commit()

    def revision(self, item, number, display_id, previous=None):
        """Insert one revision of an item and answer its id."""

        revision_id = f"{item['entity_id']}_r{number}"
        self.fixture.execute(
            "INSERT INTO doctrine_revision (id,entity_id,revision_number,body,term,metadata_json,placement_json,"
            "body_sha256,revision_sha256,previous_revision_id,previous_sha256,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (revision_id, item["entity_id"], number, "Fixture item text.", "", '{"categories":["process"]}',
             json.dumps({"document_id": "records_fixture", "display_id": display_id, "order": number}),
             digest("body" + revision_id), digest(revision_id), previous,
             digest(previous) if previous else None, STAMP))
        return revision_id

    def item(self, item, kind, *, head):
        self.fixture.execute(
            "INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
            (item["entity_id"], "records_fixture", "project", kind, STAMP))
        revision_id = self.revision(item, 1, item["display_id"])
        self.fixture.execute(f"UPDATE doctrine_entity SET {head}=? WHERE id=?", (revision_id, item["entity_id"]))

    def write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")

    def scope(self, area, verb, options=None, payload=None):
        """Run one scope leaf; a create or revise payload is written to the request file the leaf reads."""

        leaf = SimpleNamespace(family="scope", area=area, verb=verb)
        options = dict(options or {})
        if verb == "create":
            answered = work_initialization.initialize_work("doctrine_fixture_case", area)
            folder = self.data_root / answered["work_path"]
            body = dict(payload)
            self.write(folder / "TASKLIST.json", {"tasks": body.pop("tasks", plan_payload()["tasks"])})
            self.write(folder / "PLAN_INITIALIZE.json", body)
            options["--input_json"] = answered["plan_initialize_path"]
        elif verb == "revise" and payload is not None:
            work_path = self.fixture.execute("SELECT work_path FROM plans WHERE id=?",
                                             (options["--id"],)).fetchone()[0]
            name = f"PLAN_REVISION_2026020100{next(self.stamps):04d}.json"
            self.write(self.data_root / work_path / name, payload)
            options["--input_json"] = f"{work_path}/{name}"
        return scope_service.AREA_HANDLERS[area](leaf, verb, options)

    def adapt(self, area, verb, options):
        leaf = SimpleNamespace(family="adapt", area=area, verb=verb)
        return adapt_service.AREA_HANDLERS[area](leaf, verb, options)

    def create(self, area, ids, options=None):
        return self.scope(area, "create", options, {**plan_payload(), "doctrine_ids": ids})

    def stored(self, record_id):
        """The stored value on the head row and on the row of its current revision."""

        head, revision_id = self.fixture.execute(
            "SELECT doctrine_ids,current_revision_id FROM plans WHERE id=?", (record_id,)).fetchone()
        revision = self.fixture.execute(
            "SELECT doctrine_ids FROM plan_revision WHERE id=?", (revision_id,)).fetchone()[0]
        self.assertEqual(head, revision)
        return None if head is None else json.loads(head)

    def shown(self, area, record_id, **flags):
        answer = self.scope(area, "return", {"--id": record_id, **flags})
        self.assertTrue(answer["content_hash_verified"] and answer["links_ok"])
        return answer["record"]["doctrine_ids"]

    def refused(self, code, call, *args, **kwargs):
        rows = [self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("plans", "plan_revision")]
        with self.assertRaises(KaizenDenied) as denied:
            call(*args, **kwargs)
        self.assertEqual(denied.exception.code, code)
        self.assertEqual(rows, [self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                                for table in ("plans", "plan_revision")])
        return denied.exception

    def test_creation_refuses_without_a_published_item(self):
        for area in AREAS:
            with self.subTest(area=area):
                payload = plan_payload()
                del payload["doctrine_ids"]
                missing = self.refused("DENIED_REQUIRED_FIELDS", self.scope, area, "create", None, payload)
                self.assertEqual((missing.fields["fields"], missing.exit_code), (["doctrine_ids"], 2))
                self.assertIn("KAI-001", missing.fields["required_action"])
                self.assertEqual(self.refused("DENIED_REQUIRED_FIELDS", self.create, area, []).exit_code, 2)
                for value in ("FXT-001", ["FXT-001", 7], ["FXT-001", " "], {"FXT-001": 1}):
                    shape = self.refused("DENIED_FIELD_VALUE", self.create, area, value)
                    self.assertEqual((shape.fields["field"], shape.exit_code), ("doctrine_ids", 2))
                for value in ("ZZZ-999", DRAFT["display_id"], FIXTURE_RULE["entity_id"]):
                    unknown = self.refused("DENIED_RECORD_NOT_FOUND", self.create, area, ["FXT-001", value])
                    self.assertEqual((unknown.fields["id"], unknown.fields["table"], unknown.fields["field"],
                                      unknown.exit_code), (value, "doctrine_entity", "doctrine_ids", 1))
                self.refused("DENIED_RECORD_NOT_FOUND", self.create, area, [DRAFT["entity_id"]], {"--permids": True})

    def test_creation_stores_pairs_and_reads_show_the_stored_ids(self):
        for area in AREAS:
            with self.subTest(area=area):
                made = self.create(area, [" FXD-001 ", "FXT-001", "FXD-001"])
                self.assertEqual(self.stored(made["id"]), [DEFINITION, FIXTURE_RULE])
                self.assertEqual(self.shown(area, made["id"]), ["FXD-001", "FXT-001"])
                permanent = [DEFINITION["entity_id"], FIXTURE_RULE["entity_id"]]
                self.assertEqual(self.shown(area, made["id"], **{"--permids": True}), permanent)
                self.assertEqual(self.adapt(area, "return", {"--id": made["id"]})["record"]["doctrine_ids"],
                                 ["FXD-001", "FXT-001"])
                self.assertEqual(
                    self.adapt(area, "return", {"--id": made["id"], "--permids": True})["record"]["doctrine_ids"],
                    permanent)
                named = self.create(area, [FIXTURE_RULE["entity_id"]], {"--permids": True})
                self.assertEqual(self.stored(named["id"]), [FIXTURE_RULE])
                resumed = plan_resume.resume_standalone_plan(made["id"], area)
                self.assertEqual(resumed["plan"]["content_hash"], made["content_hash"])

    def test_revise_replaces_the_list_through_json_and_through_the_flag_form(self):
        for area in AREAS:
            with self.subTest(area=area):
                made = self.create(area, ["FXT-001"])
                target = {"--id": made["id"]}
                kept = self.scope(area, "revise", target,
                                  {"expected_revision_id": made["revision_id"], "summary": "Keeps its list."})
                self.assertEqual(self.stored(made["id"]), [FIXTURE_RULE])
                guard = {"expected_revision_id": kept["revision_id"]}
                self.refused("DENIED_REQUIRED_FIELDS", self.scope, area, "revise", target,
                             {**guard, "doctrine_ids": []})
                self.refused("DENIED_RECORD_NOT_FOUND", self.scope, area, "revise", target,
                             {**guard, "doctrine_ids": ["ZZZ-999"]})
                replaced = self.scope(area, "revise", target, {**guard, "doctrine_ids": ["FXD-001"]})
                self.assertEqual(self.stored(made["id"]), [DEFINITION])
                before = self.scope(area, "return", target)["record"]
                flagged = self.scope(area, "revise", {**target, "--doctrine_ids": "FXT-001, FXD-001"})
                self.assertNotEqual(flagged["revision_id"], replaced["revision_id"])
                self.assertEqual(self.stored(made["id"]), [FIXTURE_RULE, DEFINITION])
                after = self.scope(area, "return", target)["record"]
                for key in ("title", "summary", "body", "executor", "plan_group_id", "tasks"):
                    self.assertEqual(after[key], before[key])
                self.scope(area, "revise", {**target, "--doctrine_ids": DEFINITION["entity_id"], "--permids": True})
                self.assertEqual(self.stored(made["id"]), [DEFINITION])
                for options in ({**target, "--doctrine_ids": "FXT-001", "--input_json": "request.json"},):
                    conflict = self.refused("DENIED_PAYLOAD_CHANNEL_CONFLICT", self.scope, area, "revise", options)
                    self.assertEqual(conflict.exit_code, 2)
                self.refused("DENIED_REQUIRED_FIELDS", self.scope, area, "revise", {**target, "--doctrine_ids": " , "})
                self.refused("DENIED_RECORD_NOT_FOUND", self.scope, area, "revise",
                             {**target, "--doctrine_ids": "ZZZ-999"})
                self.assertEqual(self.shown(area, made["id"]), ["FXD-001"])

    def test_stored_pairs_stay_as_stored_when_the_item_changes(self):
        made = self.create("plan", ["FXD-001"])
        second = self.revision(DEFINITION, 2, "FXD-002", previous=DEFINITION["entity_id"] + "_r1")
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id=? WHERE id=?",
                             (second, DEFINITION["entity_id"]))
        self.fixture.db.commit()
        self.assertEqual(self.stored(made["id"]), [DEFINITION])
        self.assertEqual(self.shown("plan", made["id"]), ["FXD-001"])
        self.refused("DENIED_RECORD_NOT_FOUND", self.create, "plan", ["FXD-001"])
        later = self.create("plan", ["FXD-002"])
        self.assertEqual(self.stored(later["id"]), [{**DEFINITION, "display_id": "FXD-002"}])

    def test_a_record_without_a_stored_list_reads_empty_and_keeps_none(self):
        for area in AREAS:
            with self.subTest(area=area):
                with patch.object(scope_plan_authoring, "stored_pairs", return_value=None):
                    made = self.create(area, ["FXT-001"])
                self.assertIsNone(self.stored(made["id"]))
                self.assertEqual(self.shown(area, made["id"]), [])
                self.assertEqual(self.shown(area, made["id"], **{"--permids": True}), [])
                revised = self.scope(area, "revise", {"--id": made["id"]},
                                     {"expected_revision_id": made["revision_id"], "summary": "Still none."})
                self.assertIsNone(self.stored(made["id"]))
                self.assertEqual(self.shown(area, made["id"]), [])
                self.scope(area, "revise", {"--id": made["id"]},
                           {"expected_revision_id": revised["revision_id"], "doctrine_ids": ["FXT-001"]})
                self.assertEqual(self.stored(made["id"]), [FIXTURE_RULE])

    def test_a_task_creation_keeps_the_plan_revision_and_its_stored_list(self):
        made = self.create("plan", ["FXT-001", "FXD-001"])
        scope_task_creation.create_task({"plan_id": made["id"], "expected_plan_revision_id": made["revision_id"],
                                         "title": "Second task", "summary": "Check the kept list."})
        current = self.fixture.execute("SELECT current_revision_id FROM plans WHERE id=?", (made["id"],)).fetchone()[0]
        self.assertEqual(current, made["revision_id"])
        self.assertEqual(self.stored(made["id"]), [FIXTURE_RULE, DEFINITION])
        self.assertEqual(self.shown("plan", made["id"]), ["FXT-001", "FXD-001"])

    def test_the_leaves_declare_the_field_and_the_flags(self):
        self.assertIn("--permids", BOOLEAN_FLAGS)
        self.assertNotIn("--doctrine_ids", BOOLEAN_FLAGS)
        for area in AREAS:
            with self.subTest(area=area):
                created, revised = inputs_for("scope", area, "create"), inputs_for("scope", area, "revise")
                self.assertIn("doctrine_ids", [key for key, _ in created.required])
                self.assertIn("doctrine_ids", [key for key, _ in revised.optional])
                self.assertEqual(SCOPE[area]["return"].flags, ("--id", "--permids"))
                self.assertEqual(SCOPE[area]["create"].flags, ("--input_json", "--permids", "--initialize"))
                self.assertEqual(SCOPE[area]["revise"].flags, ("--input_json", "--id", "--doctrine_ids", "--permids"))
                self.assertEqual(ADAPT[area]["return"].flags, ("--id", "--permids"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.plan_doctrine_ids',
        'kaizen_components.scope.plan_authoring',
    ],
    "effect": "database",
}
