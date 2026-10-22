"""The plan revision archive authenticates its rows, keeps archived hashes and chains verifying, and guards its purge."""

import itertools
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.adapt import plan_resume
from kaizen_components import research_evidence as research
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.adapt.source_evidence as adapt_source_evidence
import kaizen_components.verify.research_records as verify_research_records
from kaizen_components import plan_revision_archive as archive, verification_receipts as receipts
import kaizen_components.verify.delegation_records as verify_delegation_records
import kaizen_components.verify.source_records as verify_source_records
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.json_text import json_text
from kaizen_components.scope import service as scope_service
from kaizen_components import plan_request_files
from kaizen_components.scope import plan_request_routes, work_initialization
from kaizen_components.savmi.leaf_inputs import inputs_for


STAMP = "2026-09-21T00:00:00+00:00"
EXTRA = {"rule_categories": '["database"]', "rule_ids": '["KAI-101"]', "doctrine_sync_id": "ds_saved"}


def rows(fixture, table):
    cursor = fixture.execute(f"SELECT * FROM {table} ORDER BY id")
    return [dict(zip((item[0] for item in cursor.description), row, strict=True)) for row in cursor]


def archived_tables(fixture):
    """Write what the column archive left: rows hashed with the archived fields, stored without them, and the receipt.

    The tables are rebuilt from their own definitions with the rows inserted before their append-only triggers return.
    """
    for kind in ("plan", "research"):
        made = scope_plan_authoring.create_plan({**plan_payload(), "executor": "model"}, kind)
        scope_plan_authoring.revise_plan(
            made["id"],
            {"expected_revision_id": made["revision_id"],
                                      "body": "Exact evidence.\r\nCafé."},
            kind,
        )
    original = {table: rows(fixture, table) for table in ("plans", "plan_revision")}
    hashes = {}
    for row in sorted(original["plan_revision"], key=lambda item: (item["plan_id"], item["revision_number"])):
        old = row["content_hash"]
        row.update(EXTRA if row["plan_type"] == "plan" else dict.fromkeys(EXTRA))
        row["previous_hash"] = hashes.get(row["previous_hash"], row["previous_hash"])
        row["owner_explicit"] = int(row["plan_type"] == "research")
        row["doctrine_ids"] = None
        payload = {key: row[key] for key in (*archive.ARCHIVED_PLAN_FIELDS, *EXTRA, "created_at", "previous_hash",
                                            "model_execution_id",
                                            "machine_id_hash", "creator_kind")}
        payload.update(kind="plan_revision", plan_id=row["plan_id"], revision_id=row["id"],
                       revision_number=row["revision_number"])
        if payload["design_spec_json"] is None:
            del payload["design_spec_json"]
        if row["owner_explicit"]:
            payload["owner_explicit"] = 1
        row["content_hash"] = hashes[old] = utc_text_hash(payload)
    by_id = {row["id"]: row for row in original["plan_revision"]}
    for row in original["plans"]:
        revision = by_id[row["current_revision_id"]]
        row.update({key: revision[key] for key in (*EXTRA, "owner_explicit", "content_hash", "doctrine_ids")})
    for table, content in original.items():
        physical = "test_" + table
        sql = fixture.db.execute("SELECT sql FROM sqlite_master WHERE name=?", (physical,)).fetchone()[0]
        triggers = fixture.db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?",
                                      (physical,)).fetchall()
        fixture.execute(f"DROP TABLE {table}")
        fixture.execute(sql)
        for row in content:
            kept = {key: value for key, value in row.items() if key not in EXTRA}
            fixture.execute(f"INSERT INTO {table} ({','.join(kept)}) VALUES ({','.join('?' for _ in kept)})",
                            tuple(kept.values()))
        for (statement,) in triggers:
            fixture.execute(statement)
    digest = utc_text_hash(original)
    fixture.execute(
        "INSERT INTO operation_receipt (request_id,operation,action,state,payload_hash,result_hash,"
        "reconciliation_facts,created_at,updated_at) VALUES (?,?,?,'completed',?,?,?,?,?)",
        (archive.RECEIPT_ID, archive._OPERATION, "reconcile", digest, digest,
         json_text(original, sort_keys=True, separators=(",", ":")), STAMP, STAMP),
    )
    fixture.db.commit()
    return original


class PlanRevisionArchiveChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           adapt_source_evidence,
                           research,
                           verify_research_records,
                           receipts,
                           verify_delegation_records,
                           verify_source_records,
                           plan_request_routes,
                           work_initialization,
                       )
        self.addCleanup(self.fixture.close)

    def test_archived_hashes_chains_and_resume_verify_then_revisions_carry_no_metadata(self):
        self.assertIsNone(archive.archived_rows(self.fixture))
        original = archived_tables(self.fixture)
        self.assertEqual(archive.archived_rows(self.fixture), original)
        for head in original["plans"]:
            resumed = plan_resume.resume_standalone_plan(head["id"], head["plan_type"])
            self.assertEqual(resumed["plan"]["content_hash"], head["content_hash"])
            visible = plans.inspect_plan(head["id"], head["plan_type"])["record"]
            self.assertFalse(set(EXTRA).intersection(visible))
            self.assertEqual(visible["executor"], "model")
            updated = scope_plan_authoring.revise_plan(
                          head["id"],
                          {"expected_revision_id": head["current_revision_id"],
                                                     "summary": "Current content."},
                          head["plan_type"],
                      )
            resumed = plan_resume.resume_standalone_plan(head["id"], head["plan_type"])
            self.assertEqual(resumed["plan"]["content_hash"], updated["content_hash"])
            last = next(row for row in rows(self.fixture, "plan_revision") if row["id"] == updated["revision_id"])
            self.assertEqual(last["previous_hash"], head["content_hash"])
            self.assertEqual(archive.archived_rows(self.fixture), original)

    def test_research_evidence_keeps_historical_hash_and_new_revision_has_current_hash(self):
        original = archived_tables(self.fixture)
        head = next(row for row in original["plans"] if row["plan_type"] == "research")
        made = verify_research_records.record_research_evidence({
            "research_revision_id": head["current_revision_id"], "summary": "Verified historical source.",
            "body": "Recorded evidence.", "conclusion": "EVIDENCE_RECORDED", "evidence": ["source:fixture"],
        })
        stored = self.fixture.execute("SELECT evidence_locations_json FROM verification_events WHERE id=?",
                                      (made["id"],)).fetchone()[0]
        self.assertEqual(json.loads(stored)[0]["research_revision_hash"], head["content_hash"])

    def test_archived_row_hashed_with_its_task_manifest_still_verifies(self):
        row = {"plan_id": "p_fixture", "id": "pr_fixture", "revision_number": 1, "created_at": STAMP,
               "previous_hash": None, "owner_explicit": 0, "model_execution_id": None, "machine_id_hash": None,
               "creator_kind": "model", "plan_type": "plan", "plan_group_id": None, "title": "Owner",
               "summary": "Café.", "body": "Exact evidence.", "executor": "model", "design_spec_json": None, **EXTRA}
        payload = {key: value for key, value in row.items() if key not in ("id", "owner_explicit")}
        payload.update(kind="plan_revision", revision_id=row["id"])
        del payload["design_spec_json"]
        without = utc_text_hash(payload)
        with_manifest = utc_text_hash({**payload, "task_manifest_hash": "a" * 64})
        self.assertEqual(archive._original_hash(row), without)
        self.assertEqual(archive._original_hash({**row, "task_manifest_hash": "a" * 64}), with_manifest)
        self.assertNotEqual(without, with_manifest)

    def test_receipt_tampering_is_rejected_without_weakening_stored_guards(self):
        archived_tables(self.fixture)
        evidence = archive.archived_rows(self.fixture)
        evidence["plan_revision"][0]["rule_ids"] = '["changed"]'
        digest = utc_text_hash(evidence)
        execute = self.fixture.execute

        def tampered_read(sql, parameters=()):
            if sql.startswith("SELECT operation,action,state,payload_hash,result_hash,reconciliation_facts"):
                return self.fixture.db.execute("SELECT ?,?,?,?,?,?", (
                    "plan_revision_archive", "reconcile", "completed", digest, digest, json.dumps(evidence)))
            return execute(sql, parameters)

        with patch.object(self.fixture, "execute", side_effect=tampered_read), self.assertRaises(KaizenDenied):
            archive.archived_rows(self.fixture)
        self.assertIsNotNone(archive.archived_rows(self.fixture))

    def test_receipt_purge_requires_removing_all_dependent_history(self):
        original = archived_tables(self.fixture)
        selected = {"operation_receipt": {(archive.RECEIPT_ID,): {"request_id": archive.RECEIPT_ID}}}
        with self.assertRaises(KaizenDenied):
            archive.protect_archive(self.fixture, selected)
        selected.update({table: {(row["id"],): row for row in content} for table, content in original.items()})
        archive.protect_archive(self.fixture, selected)
        selected["plan_revision"].pop(next(iter(selected["plan_revision"])))
        with self.assertRaises(KaizenDenied):
            archive.protect_archive(self.fixture, selected)

    def test_all_four_authoring_leaves_reject_fields_and_preserve_executor(self):
        # Plan and research create and revise read their request files from work folders under a scratch data root.
        data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (data_root / "work").mkdir()
        for module in (plan_request_files, plan_request_routes, work_initialization):
            self.enterContext(patch.object(module, "DATA_ROOT", data_root))
            self.enterContext(patch.object(module, "WORK_ROOT", data_root / "work"))
        stamps = itertools.count(1)

        def write(path, value):
            path.write_text(json.dumps(value), encoding="utf-8", newline="\n")

        def request(kind, verb, payload, plan_id=None):
            """Run `scope <kind> <verb>` through its service handler with payload as its request file."""

            if verb == "create":
                answered = work_initialization.initialize_work("plan_archive_case", kind)
                folder = data_root / answered["work_path"]
                body = dict(payload)
                write(folder / "TASKLIST.json", {"tasks": body.pop("tasks", plan_payload()["tasks"])})
                write(folder / "PLAN_INITIALIZE.json", body)
                options = {"--input_json": answered["plan_initialize_path"]}
            else:
                work_path = self.fixture.execute("SELECT work_path FROM plans WHERE id=?", (plan_id,)).fetchone()[0]
                name = f"PLAN_REVISION_2026100600{next(stamps):04d}.json"
                write(data_root / work_path / name, payload)
                options = {"--id": plan_id, "--input_json": f"{work_path}/{name}"}
            leaf = SimpleNamespace(family="scope", area=kind, verb=verb)
            return getattr(scope_service, "_" + kind)(leaf, verb, options)

        for kind in ("plan", "research"):
            made = request(kind, "create", {**plan_payload(), "executor": "either"})
            for verb in ("create", "revise"):
                declared = inputs_for("scope", kind, verb)
                self.assertFalse(set(EXTRA).intersection(key for key, _ in (*declared.required, *declared.optional)))
                for field, value in EXTRA.items():
                    payload = ({**plan_payload(), field: value} if verb == "create" else
                               {"expected_revision_id": made["revision_id"], field: value})
                    with self.assertRaises(KaizenDenied) as refused:
                        request(kind, verb, payload, made["id"])
                    self.assertEqual(refused.exception.code, "DENIED_PAYLOAD_FIELDS")
            self.assertEqual(plans.inspect_plan(made["id"])["record"]["executor"], "either")

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.plan_revision_archive',
        'kaizen_components.scope.plan_authoring',
    ],
    "effect": "database",
}
