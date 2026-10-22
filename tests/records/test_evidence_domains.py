"""Retained evidence stays readable while research receipts enforce exact domain ownership."""

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, ROOT, plan_payload
from kaizen_components import db
from kaizen_components.manage import evidence_history as history
from kaizen_components import research_evidence as research
import kaizen_components.adapt.source_evidence as adapt_source_evidence
import kaizen_components.verify.research_records as verify_research_records
from kaizen_components import artifact_records as artifacts, verification_receipts as receipts
import kaizen_components.verify.delegation_records as verify_delegation_records
import kaizen_components.verify.source_records as verify_source_records
from kaizen_components import plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.paths import stored_path


class EvidenceHistoryChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, history)
        self.addCleanup(self.fixture.close)
        self.rows = {
            "qv_receipt": {"id": "qv_receipt", "created_at": "2026-09-20T00:00:03", "task_id": "t_absent",
                           "proof_id": "caller-label", "conclusion": "PROOF_RECORDED",
                           "evidence_locations_json": '[ "Historical citation." ]', "findings_json": "[]",
                           "remedies_json": "[]", "summary": "Literal 100%_ marker.", "body": "Preserved bytes.",
                           "artifact_ids_json": '[ "a_absent" ]', "content_hash": "historical-receipt-hash",
                           "source_command": "verify proof record"},
            "qe_case": {"id": "qe_case", "created_at": "2026-09-20T00:00:02", "category": "fixture",
                        "scope": "historic", "status": "retired", "title": "Recorded case", "summary": "Case summary.",
                        "body": "Find this body token.", "fixture_path": "moved/file.txt", "expected_json": '{ "ok": true }',
                        "content_hash": "historical-case-hash"},
            "qr_orphan": {"id": "qr_orphan", "created_at": "2026-09-20T00:00:04", "eval_case_id": "qe_missing",
                          "status": "recorded", "summary": "Orphan run.", "body": "No surviving case.",
                          "artifact_ids_json": "[]", "content_hash": "historical-run-hash", "verdict": "no",
                          "priority": "high"},
            "qr_unbound": {"id": "qr_unbound", "created_at": "2026-09-20T00:00:01", "eval_case_id": None,
                           "status": "recorded", "summary": "Unbound run.", "body": "No case was supplied.",
                           "artifact_ids_json": "[]", "content_hash": "unbound-run-hash", "verdict": None,
                           "priority": None},
        }
        for identifier, row in self.rows.items():
            table = {"qv": "verification_events", "qe": "eval_cases", "qr": "eval_runs"}[identifier[:2]]
            columns = ",".join(row)
            placeholders = ",".join("?" for _ in row)
            self.fixture.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(row.values()))
        self.fixture.db.commit()

    def test_exact_readback_keeps_old_ids_hashes_json_and_orphan_runs_without_writes(self):
        before = "\n".join(self.fixture.db.iterdump())
        for identifier, expected in self.rows.items():
            with self.subTest(identifier=identifier):
                result = history.read_evidence(identifier)
                self.assertEqual(result["kind"], {"qv": "receipt", "qe": "case", "qr": "run"}[identifier[:2]])
                self.assertEqual({key: result["record"][key] for key in expected}, expected)
        self.assertEqual(history.search_evidence()["count"], 4)
        self.assertEqual("\n".join(self.fixture.db.iterdump()), before)

    def test_inventory_combines_kinds_before_applying_newest_first_global_limit(self):
        result = history.search_evidence(limit=2)
        self.assertEqual([row["id"] for row in result["records"]], ["qr_orphan", "qv_receipt"])
        self.assertEqual(result["count"], 2)
        runs = history.search_evidence(kind="run", limit=1000)
        self.assertEqual([row["id"] for row in runs["records"]], ["qr_orphan", "qr_unbound"])
        self.assertEqual(history.search_evidence(kind="case")["records"][0]["id"], "qe_case")

    def test_query_matches_body_and_treats_wildcards_as_literal_text(self):
        self.assertEqual([row["id"] for row in history.search_evidence(query="100%_")["records"]], ["qv_receipt"])
        self.assertEqual([row["id"] for row in history.search_evidence(query="BODY TOKEN")["records"]], ["qe_case"])
        self.assertEqual(history.search_evidence(query="' OR 1=1 --")["records"], [])
        self.assertEqual(history.search_evidence(query="absent")["count"], 0)

    def test_invalid_selectors_and_limits_are_denied_without_mutating_history(self):
        before = "\n".join(self.fixture.db.iterdump())
        for kind in ("verification_events", "receipt;DROP TABLE eval_cases", "", "RECEIPT"):
            with self.subTest(kind=kind), self.assertRaises(KaizenDenied) as denied:
                history.search_evidence(kind=kind)
            self.assertEqual(denied.exception.code, "DENIED_EVIDENCE_KIND")
        for limit in (True, False, 0, -1, 1001, 1.5, "2", None):
            with self.subTest(limit=limit), self.assertRaises(KaizenDenied) as denied:
                history.search_evidence(limit=limit)
            self.assertEqual(denied.exception.code, "DENIED_LIMIT_INVALID")
        for identifier in ("p_not-evidence", "qv_missing", "qe_' OR 1=1 --", "qr_missing"):
            with self.subTest(identifier=identifier), self.assertRaises(KaizenDenied):
                history.read_evidence(identifier)
        self.assertEqual("\n".join(self.fixture.db.iterdump()), before)


class ResearchEvidenceChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           history,
                           adapt_source_evidence,
                           research,
                           verify_research_records,
                           receipts,
                           verify_delegation_records,
                           verify_source_records,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           artifacts,
                       )
        self.addCleanup(self.fixture.close)
        allocation = ROOT / "work" / (datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_research_evidence_test_fixtures")
        allocation.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: allocation.rmdir() if allocation.exists() and not any(allocation.iterdir()) else None)
        temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="case-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.research = scope_plan_authoring.create_plan(plan_payload(), plan_type="research")

    def record(self, **changes):
        return verify_research_records.record_research_evidence({
            "research_revision_id": self.research["revision_id"], "summary": "Evidence for the research.",
            "evidence": ["Published source, section 3."], **changes})

    def count(self):
        return self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0]

    def evidence_file(self):
        path = self.root / "evidence.txt"
        path.write_text("Recorded measurement.\n", encoding="utf-8")
        return path

    def recorded(self):
        return [tuple(row) for row in self.fixture.execute("SELECT id, kind, path FROM artifacts ORDER BY created_at, id")]

    def test_receipt_hash_binds_the_exact_research_revision_and_keeps_it_after_revision(self):
        receipt = self.record()
        row = history.read_evidence(receipt["id"])["record"]
        evidence = json.loads(row["evidence_locations_json"])
        self.assertEqual(evidence[0], {
            "kind": "research-evidence", "research_id": self.research["id"],
            "research_revision_id": self.research["revision_id"],
            "research_revision_hash": self.research["content_hash"]})
        content = {key: row[key] for key in ("id", "conclusion", "summary", "body")}
        content.update(evidence=evidence, findings=json.loads(row["findings_json"]), remedies=json.loads(row["remedies_json"]))
        self.assertEqual(utc_text_hash(content), row["content_hash"])
        self.assertEqual(row["source_command"], "verify research record")
        revised = scope_plan_authoring.revise_plan(
                      self.research["id"],
                      {
            "expected_revision_id": self.research["revision_id"], "summary": "Later research scope."},
                      "research",
                  )
        self.assertNotEqual(revised["revision_id"], self.research["revision_id"])
        self.assertEqual(history.read_evidence(receipt["id"])["record"], row)
        old_revision_receipt = self.record()
        self.assertEqual(json.loads(history.read_evidence(old_revision_receipt["id"])["record"]["evidence_locations_json"])[0],
                         evidence[0])
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM blocker").fetchone()[0], 0)

    def test_ordinary_missing_or_unbound_research_is_refused(self):
        ordinary = scope_plan_authoring.create_plan(plan_payload())
        for revision in (ordinary["revision_id"], "pr_missing"):
            with self.subTest(revision=revision), self.assertRaises(KaizenDenied) as denied:
                self.record(research_revision_id=revision)
            self.assertEqual(denied.exception.code, "DENIED_RESEARCH_EVIDENCE_BINDING")
        with self.assertRaises(KaizenDenied):
            self.record(evidence=[])
        self.assertEqual(self.count(), 0)

    def test_cross_domain_and_duplicate_ownership_entries_are_refused(self):
        for kind in ("delegation-review", "source-conformance", "research-evidence"):
            shapes = ([{"kind": kind}], [{"nested": {"kind": kind}}], [{"nested": [{"kind": kind}]}],
                      [json.dumps({"kind": kind})], [{"nested": json.dumps([{"kind": kind}])}])
            for evidence in shapes:
                with self.subTest(kind=kind, evidence=evidence), self.assertRaises(KaizenDenied):
                    self.record(evidence=evidence)
        self.assertEqual(self.count(), 0)

    def test_evidence_paths_are_recorded_once_and_artifact_ids_are_refused(self):
        path = self.evidence_file()
        receipts_written = [self.record(evidence=[], evidence_paths=[str(path)]), self.record(evidence_paths=[str(path)])]
        self.assertEqual([row[1:] for row in self.recorded()], [("evidence", stored_path(path))])
        artifact_id = self.recorded()[0][0]
        for receipt in receipts_written:
            self.assertEqual(json.loads(history.read_evidence(receipt["id"])["record"]["artifact_ids_json"]), [artifact_id])
        for evidence in ([{"artifact_id": artifact_id}], [{"artifact_id": artifact_id, "sha256": "0" * 64}]):
            with self.subTest(evidence=evidence), self.assertRaises(KaizenDenied) as denied:
                self.record(evidence=evidence)
            self.assertEqual(denied.exception.code, "DENIED_EVIDENCE_INVALID")
        for paths, code in (([str(path), str(path)], "DENIED_EVIDENCE_REPEATED"),
                            ([str(self.root / "absent.txt")], "DENIED_EVIDENCE_FILE_MISSING")):
            with self.subTest(paths=paths), self.assertRaises(KaizenDenied) as denied:
                self.record(evidence_paths=paths)
            self.assertEqual(denied.exception.code, code)
        self.assertEqual(self.count(), 2)
        path.write_text("Changed measurement.\n", encoding="utf-8")
        self.record(evidence_paths=[str(path)])
        self.assertEqual(len(self.recorded()), 2)
        self.assertEqual(self.count(), 3)

    def test_research_identity_changed_between_reads_cannot_write_a_receipt(self):
        original = verify_research_records.record_receipt

        def changed(*args, **kwargs):
            self.fixture.execute("DROP TRIGGER trg_plan_revision_no_update")
            self.fixture.execute("UPDATE plan_revision SET summary='Changed after the initial read.' WHERE id=?",
                                 (self.research["revision_id"],))
            self.fixture.db.commit()
            return original(*args, **kwargs)

        with patch.object(verify_research_records, 'record_receipt', side_effect=changed), self.assertRaises(KaizenDenied) as denied:
            self.record()
        self.assertEqual(denied.exception.code, "DENIED_RESEARCH_EVIDENCE_BINDING")
        self.assertEqual(self.count(), 0)

    def test_corrupt_ordinary_revision_cannot_claim_research_ownership(self):
        ordinary = scope_plan_authoring.create_plan(plan_payload())
        self.fixture.execute("DROP TRIGGER trg_plan_revision_no_update")
        self.fixture.execute("UPDATE plan_revision SET plan_type='research' WHERE id=?", (ordinary["revision_id"],))
        self.fixture.db.commit()
        with self.assertRaises(KaizenDenied) as denied:
            self.record(research_revision_id=ordinary["revision_id"])
        self.assertEqual(denied.exception.code, "DENIED_RESEARCH_EVIDENCE_BINDING")
        self.assertEqual(self.count(), 0)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.manage.evidence_history", 'kaizen_components.adapt.source_evidence', 'kaizen_components.research_evidence', 'kaizen_components.verify.research_records'],
    "effect": "database",
}
