"""Exact source selections retain research ownership without assigning semantic verdicts."""

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import plan_payload
from tests.records.test_intake import IntakeFixture
from kaizen_components import intake_records as intake, intake_evidence
import kaizen_components.adapt.source_evidence as adapt_source_evidence
import kaizen_components.manage.intake_records as manage_intake_records
import kaizen_components.adapt.source_records as adapt_source_records
from kaizen_components import research_evidence as research
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import plan_qa_records as qa
import kaizen_components.adapt.source_evidence as adapt_source_evidence_2
import kaizen_components.verify.research_records as verify_research_records
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash


class IntakeEvidenceChecks(IntakeFixture, unittest.TestCase):
    extra_modules = (adapt_source_evidence, intake_evidence, adapt_source_evidence_2, research, verify_research_records, adapt_completion_authority, adapt_plan_lifecycle, plans, scope_plan_authoring, qa,)

    def setUp(self):
        super().setUp()
        self.staged = manage_intake_records.stage_object(self.stage)
        self.research = scope_plan_authoring.create_plan(plan_payload(), plan_type="research")
        self.other = scope_plan_authoring.create_plan(plan_payload(), plan_type="research")
        self.task = self.fixture.execute("SELECT id FROM tasks WHERE plan_id=?", (self.research["id"],)).fetchone()[0]
        self.other_task = self.fixture.execute("SELECT id FROM tasks WHERE plan_id=?", (self.other["id"],)).fetchone()[0]
        self.question = self.ask(self.research)
        self.other_question = self.ask(self.other)
        self.payload = {**self.selection(self.staged), "research_revision_id": self.research["revision_id"],
                        "statement": "The selected frame supplies context.", "relation": "context",
                        "rationale": "The original frame and captions are retained as separate evidence units.",
                        "unit_keys": ["caption/0", "frame/0"]}

    def ask(self, record):
        return qa.add_question(SimpleNamespace(id=record["id"], body="What does the selected frame establish?",
            body_file=None, expected_record_revision_id=record["revision_id"]))

    def count(self):
        return self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0]

    def receipt(self, identifier):
        columns = ("id", "conclusion", "summary", "body", "evidence_locations_json", "findings_json",
                   "remedies_json", "content_hash", "source_command")
        row = self.fixture.execute("SELECT " + ",".join(columns) + " FROM verification_events WHERE id=?", (identifier,)).fetchone()
        result = dict(zip(columns, row))
        evidence = json.loads(result["evidence_locations_json"])
        return result, evidence

    def test_exact_units_task_question_and_research_revision_are_hashed(self):
        result = adapt_source_records.submit_candidate({**self.payload, "task_id": self.task, "question_id": self.question["id"]})
        row, evidence = self.receipt(result["id"])
        self.assertEqual(row["conclusion"], "EVIDENCE_RECORDED")
        self.assertEqual(row["source_command"], "adapt source submit")
        self.assertEqual(evidence[0], {"kind": "research-evidence", "research_id": self.research["id"],
                                     "research_revision_id": self.research["revision_id"],
                                     "research_revision_hash": self.research["content_hash"]})
        selected = evidence[1]
        self.assertEqual(selected["kind"], "source-selection")
        self.assertEqual(selected["candidate_id"], self.staged["id"])
        self.assertEqual(selected["object_sha256"], self.staged["object_sha256"])
        self.assertEqual(selected["statement"], self.payload["statement"])
        self.assertEqual(selected["relation"], "context")
        self.assertEqual(selected["task_id"], self.task)
        task_revision = self.fixture.execute("SELECT current_revision_id,content_hash FROM tasks WHERE id=?", (self.task,)).fetchone()
        self.assertEqual((selected["task_revision_id"], selected["task_revision_hash"]), task_revision)
        self.assertEqual(selected["question"]["id"], self.question["id"])
        self.assertEqual(selected["question"]["content_hash"], self.question["content_hash"])
        self.assertEqual(selected["question"]["asked_at_revision_id"], self.research["revision_id"])
        originals = {unit["unit_key"]: unit for unit in adapt_source_records.conform_read(self.selection(self.staged))["units"]}
        for reference in selected["units"]:
            self.assertEqual(reference, {key: originals[reference["unit_key"]][key]
                                        for key in ("unit_key", "unit_hash", "source_pointer", "asset_sha256")})
        content = {key: row[key] for key in ("id", "conclusion", "summary", "body")}
        content.update(evidence=evidence, findings=[], remedies=[])
        self.assertEqual(utc_text_hash(content), row["content_hash"])
        self.assert_sources_unchanged()

    def test_cross_research_task_and_question_ownership_is_refused_without_receipt(self):
        for field, value in (("task_id", self.other_task), ("question_id", self.other_question["id"]),
                             ("task_id", "t_missing"), ("question_id", "pqa_missing")):
            with self.subTest(field=field, value=value), self.assertRaises(KaizenDenied) as denied:
                adapt_source_records.submit_candidate({**self.payload, field: value})
            self.assertEqual(denied.exception.code, "DENIED_INTAKE_OWNERSHIP")
        self.assertEqual(self.count(), 0)

    def test_one_package_can_supply_independently_owned_research_statements(self):
        first = adapt_source_records.submit_candidate(self.payload)
        second = adapt_source_records.submit_candidate({**self.payload, "research_revision_id": self.other["revision_id"],
                                         "task_id": self.other_task, "question_id": self.other_question["id"],
                                         "statement": "This separate study uses the same frame."})
        _, first_evidence = self.receipt(first["id"])
        _, second_evidence = self.receipt(second["id"])
        self.assertNotEqual(first_evidence[0]["research_id"], second_evidence[0]["research_id"])
        self.assertEqual(first_evidence[1]["candidate_id"], second_evidence[1]["candidate_id"])
        self.assertEqual(first_evidence[1]["units"], second_evidence[1]["units"])

    def test_ordinary_or_missing_research_revision_is_refused(self):
        ordinary = scope_plan_authoring.create_plan(plan_payload())
        for revision in (ordinary["revision_id"], "pr_missing"):
            with self.subTest(revision=revision), self.assertRaises(KaizenDenied) as denied:
                adapt_source_records.submit_candidate({**self.payload, "research_revision_id": revision})
            self.assertEqual(denied.exception.code, "DENIED_RESEARCH_EVIDENCE_BINDING")
        self.assertEqual(self.count(), 0)

    def test_empty_duplicate_unknown_or_invalid_selection_is_refused(self):
        for field, value in (("unit_keys", []), ("unit_keys", ["caption/0", "caption/0"]),
                             ("unit_keys", ["frame/99"]), ("relation", "verified"),
                             ("statement", ""), ("rationale", "")):
            with self.subTest(field=field, value=value), self.assertRaises(KaizenDenied):
                adapt_source_records.submit_candidate({**self.payload, field: value})
        self.assertEqual(self.count(), 0)

    def test_authored_statement_does_not_authorize_admission(self):
        receipt = adapt_source_records.submit_candidate({**self.payload, "relation": "support"})
        with self.assertRaises(KaizenDenied) as denied:
            manage_intake_records.admit_object({"from_store_id": self.ingest, "to_store_id": self.digest,
                "object_key": self.staged["object_key"], "generation": 1, "verification_id": receipt["id"],
                "request_id": "authored-receipt-admit"})
        self.assertEqual(denied.exception.code, "DENIED_ADMIT_WITHOUT_VERIFY_RECEIPT")
        self.assertFalse((self.root / self.digest_location).exists())

    def test_direct_or_nested_forged_source_selection_is_refused(self):
        forged = {"kind": "source-selection", "candidate_id": self.staged["id"]}
        for evidence in ([forged], [{"nested": forged}], [json.dumps(forged)]):
            with self.subTest(evidence=evidence), self.assertRaises(KaizenDenied) as denied:
                verify_research_records.record_research_evidence({"research_revision_id": self.research["revision_id"],
                    "summary": "Caller supplied source ownership.", "evidence": evidence})
            self.assertEqual(denied.exception.code, "DENIED_RESEARCH_EVIDENCE_DOMAIN")
        self.assertEqual(self.count(), 0)

    def test_changed_asset_before_receipt_commit_is_refused(self):
        original = adapt_source_evidence_2.record_receipt
        def changed(*args, **kwargs):
            self.image.write_bytes(b"changed after source selection")
            return original(*args, **kwargs)
        with patch.object(adapt_source_evidence_2, 'record_receipt', side_effect=changed), self.assertRaises(KaizenDenied) as denied:
            adapt_source_records.submit_candidate(self.payload)
        self.assertEqual(denied.exception.code, "DENIED_SOURCE_HASH_DRIFT")
        self.assertEqual(self.count(), 0)

    def test_changed_question_binding_before_receipt_commit_is_refused(self):
        original = adapt_source_evidence_2.record_receipt
        def changed(*args, **kwargs):
            self.fixture.execute("UPDATE plan_qa SET content_hash=? WHERE id=?", ("f" * 64, self.question["id"]))
            self.fixture.db.commit()
            return original(*args, **kwargs)
        with patch.object(adapt_source_evidence_2, 'record_receipt', side_effect=changed), self.assertRaises(KaizenDenied) as denied:
            adapt_source_records.submit_candidate({**self.payload, "question_id": self.question["id"]})
        self.assertEqual(denied.exception.code, "DENIED_INTAKE_OWNERSHIP")
        self.assertEqual(self.count(), 0)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ['kaizen_components.adapt.source_evidence', 'kaizen_components.intake_evidence', 'kaizen_components.adapt.source_evidence', 'kaizen_components.research_evidence', 'kaizen_components.verify.research_records',
                                  'kaizen_components.adapt.source_records', 'kaizen_components.intake_records', 'kaizen_components.manage.intake_records', 'kaizen_components.verify.source_checks', 'kaizen_components.verification_receipts', 'kaizen_components.verify.delegation_records', 'kaizen_components.verify.source_records'],
    "effect": "database",
}
