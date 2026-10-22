"""Typed receipts record cited evidence files, keep private evidence, and hold consumer boundaries."""

from pathlib import Path
from datetime import datetime, timezone
import json
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, ROOT
from tests.records.test_delegation_check import DelegationCheckFixture
from kaizen_components import db, artifact_records as artifacts, verification_receipts as receipts
import kaizen_components.verify.delegation_records as verify_delegation_records
import kaizen_components.verify.source_records as verify_source_records
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256, utc_text_hash
from kaizen_components.paths import stored_path
from kaizen_components.savmi import parser
from kaizen_components.verify import service as verify_service


class EvidenceReceiptChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           artifacts,
                           receipts,
                           verify_delegation_records,
                           verify_source_records,
                       )
        self.addCleanup(self.fixture.close)
        allocation = ROOT / "work" / (datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_receipt_evidence_test_fixtures")
        allocation.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: allocation.rmdir() if allocation.exists() and not any(allocation.iterdir()) else None)
        self.temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="case-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def record(self, **values):
        evidence = values.pop("evidence", [])
        return receipts.record_receipt({"summary": "Verification evidence.", **values}, evidence,
                                       source_command="verify research record")

    def evidence_file(self):
        path = self.root / "evidence.txt"
        path.write_text("Measured evidence.", encoding="utf-8")
        return path

    def recorded(self, path):
        """The reference a receipt stores for the file at path as it reads now."""
        row = self.fixture.execute("SELECT id FROM artifacts WHERE path=? AND sha256=?",
                                   (stored_path(path), file_sha256(path))).fetchone()
        return {"artifact_id": row[0], "sha256": file_sha256(path)}

    def count(self, table):
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_missing_or_invalid_references_never_write_a_receipt(self):
        for values in ({}, {"evidence": []}, {"evidence": [""]}, {"evidence": [{}]}, {"evidence": [False]},
                       {"evidence_paths": [{}]}, {"evidence_paths": [str(self.root / "missing.txt")]},
                       {"evidence": [{"artifact_id": "missing"}]}, {"artifact_ids": ["a_any"]}):
            with self.subTest(values=values), self.assertRaises(KaizenDenied):
                self.record(**values)
        self.assertEqual((self.count("verification_events"), self.count("artifacts")), (0, 0))

    def test_cited_paths_record_the_bytes_they_hold_and_a_missing_file_refuses(self):
        path = self.evidence_file()
        first = self.record(evidence_paths=[str(path)])
        path.write_text("Changed bytes.", encoding="utf-8")
        second = self.record(evidence_paths=[stored_path(path)])
        cited = [json.loads(self.fixture.execute("SELECT artifact_ids_json FROM verification_events WHERE id=?",
                                                 (receipt["id"],)).fetchone()[0]) for receipt in (first, second)]
        self.assertEqual([len(ids) for ids in cited], [1, 1])
        self.assertNotEqual(cited[0], cited[1])
        self.assertEqual(self.receipt_content(second["id"])["evidence"], [self.recorded(path)])
        path.unlink()
        with self.assertRaises(KaizenDenied) as denied:
            self.record(evidence_paths=[str(path)])
        self.assertEqual(denied.exception.code, "DENIED_EVIDENCE_FILE_MISSING")
        self.assertEqual(self.count("verification_events"), 2)

    def receipt_content(self, identifier):
        columns = ("id", "conclusion", "summary", "body", "evidence_locations_json", "findings_json", "remedies_json")
        row = self.fixture.execute(f"SELECT {','.join(columns)} FROM verification_events WHERE id=?", (identifier,)).fetchone()
        content = dict(zip(columns[:4], row[:4]))
        content.update(zip(("evidence", "findings", "remedies"), (json.loads(value) for value in row[4:])))
        return content

    def test_path_only_receipt_hash_pins_measurement_after_recorded_ids_change(self):
        from kaizen_components.delegation_review import proof_artifact_findings

        path = self.evidence_file()
        receipt = self.record(evidence_paths=[str(path)])
        content = self.receipt_content(receipt["id"])
        reference = self.recorded(path)
        self.assertEqual(content["evidence"], [reference])
        self.assertEqual(utc_text_hash(content), receipt["content_hash"])
        self.fixture.execute("UPDATE verification_events SET artifact_ids_json='[]' WHERE id=?", (receipt["id"],))
        self.fixture.db.commit()
        self.assertEqual(self.receipt_content(receipt["id"]), content)
        changed = {**content, "evidence": [{**reference, "sha256": "0" * 64}]}
        self.assertNotEqual(utc_text_hash(changed), receipt["content_hash"])
        path.write_text("Changed measurement.", encoding="utf-8")
        self.assertEqual(proof_artifact_findings(self.fixture, content["evidence"], [])[0]["artifact_id"],
                         reference["artifact_id"])

    def test_artifact_ids_anywhere_in_supplied_evidence_never_write(self):
        path = self.evidence_file()
        self.record(evidence_paths=[str(path)])
        reference = self.recorded(path)
        for cited in ({"artifact_id": "a_missing"}, {"artifact_id": reference["artifact_id"]}, reference,
                      {"artifact_id": []}):
            for supplied in (cited, {"measurement": cited}, {"measurements": [cited]},
                             {"measurement": json.dumps([cited])}, json.dumps({"measurement": cited}),
                             json.dumps(json.dumps({"measurement": cited}))):
                with self.subTest(supplied=supplied), self.assertRaises(KaizenDenied) as denied:
                    self.record(evidence=[supplied], evidence_paths=[str(path)])
                self.assertEqual(denied.exception.code, "DENIED_EVIDENCE_INVALID")
        self.assertEqual(self.count("verification_events"), 1)

    def test_one_file_is_recorded_once_and_a_repeated_path_refuses(self):
        path = self.evidence_file()
        for paths in ([str(path), str(path)], [str(path), stored_path(path)]):
            with self.subTest(paths=paths), self.assertRaises(KaizenDenied) as denied:
                self.record(evidence_paths=paths)
            self.assertEqual(denied.exception.code, "DENIED_EVIDENCE_REPEATED")
        first = self.record(evidence=["Measured in the focused run."], evidence_paths=[str(path)])
        second = self.record(evidence_paths=[stored_path(path)])
        reference = self.recorded(path)
        self.assertEqual(self.receipt_content(first["id"])["evidence"], ["Measured in the focused run.", reference])
        self.assertEqual(self.receipt_content(second["id"])["evidence"], [reference])
        self.assertEqual(self.count("artifacts"), 1)

    def test_source_conformance_acceptance_keeps_its_exact_binding_with_cited_files(self):
        from kaizen_components.manage.intake_operations import _verified_candidate

        path = self.evidence_file()
        receipt = verify_source_records.record_source_conformance({**self.source(), "conclusion": "VERIFIED_ACCEPTABLE",
                                                                   "evidence_paths": [str(path)]})
        _verified_candidate(self.fixture, receipt["id"],
                            {"id": "cso_candidate", "object_sha256": "a" * 64, "object_key": "result.md"}, "cs_digest")
        self.assertEqual(self.receipt_content(receipt["id"])["evidence"][-1], self.recorded(path))

    def test_private_research_references_remain_recordable(self):
        result = self.record(evidence=["Source reference: document section 3."], conclusion="NEEDS_HUMAN_DECISION")
        self.assertEqual(result["status"], "OK")

    def test_default_receipt_is_not_a_positive_verdict_and_writes_no_blocker(self):
        from kaizen_components.manage.intake_operations import _verified_candidate

        result = verify_source_records.record_source_conformance(self.source())
        row = self.fixture.execute("SELECT conclusion,source_command FROM verification_events WHERE id=?",
                                   (result["id"],)).fetchone()
        self.assertEqual(row, ("EVIDENCE_RECORDED", "verify source record"))
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM blocker").fetchone()[0], 0)
        with self.assertRaises(KaizenDenied) as denied:
            _verified_candidate(self.fixture, result["id"],
                                {"id": "cso_candidate", "object_sha256": "a" * 64, "object_key": "result.md"},
                                "cs_digest")
        self.assertEqual(denied.exception.code, "DENIED_ADMIT_WITHOUT_VERIFY_RECEIPT")

    @staticmethod
    def source():
        return {"summary": "Reviewed this candidate.", "candidate_id": "cso_candidate",
                "object_sha256": "a" * 64, "to_store_id": "cs_digest", "object_key": "result.md"}

    def test_typed_writers_refuse_cross_kind_and_unbound_payloads(self):
        source = self.source()
        for values in ({**source, "review": {}}, {**source, "evidence": ["generic"]},
                       {**source, "kind": "delegation-review"}, {**source, "object_sha256": "a"},
                       {**source, "object_sha256": "A" * 64}, {**source, "candidate_id": ""}):
            with self.subTest(values=values), self.assertRaises(KaizenDenied):
                verify_source_records.record_source_conformance(values)
        with self.assertRaises(KaizenDenied):
            verify_delegation_records.record_delegation_review({"summary": "Wrong subject.", "review": {"kind": "source-conformance"}})
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0], 0)

    def test_owner_validation_runs_inside_transaction_and_refusal_writes_nothing(self):
        def validate(conn):
            self.assertTrue(conn.db.in_transaction)
            raise KaizenDenied("DENIED_TEST_SUBJECT", {"required_action": "supply the owned subject"})

        with self.assertRaises(KaizenDenied):
            receipts.record_receipt({"summary": "Subject validation."}, ["Citation."],
                                    source_command="verify research record", validate=validate)
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0], 0)

    def test_delegation_public_leaf_routes_optional_receipt_and_renders_human_verdict(self):
        from kaizen_components.verify import delegation_check

        invocation = parser.parse(["verify", "delegation", "check", "--id", "sp_result"])
        answer = {"status": "OK", "verdict": "needs_review", "result_id": "sp_result", "findings": []}
        with patch.object(delegation_check, 'check_delegation', return_value=dict(answer)) as handler:
            result = verify_service.execute(invocation.leaf, invocation.options)
        handler.assert_called_once_with("sp_result", None)
        self.assertEqual(result["message"], "sp_result: needs_review")
        invocation = parser.parse(["verify", "delegation", "check", "--id", "sp_result", "--output_json",
                                   "--input_json", "selection.json"])
        with patch.object(verify_service, '_payload', return_value={"verification_id": "qv_proof"}):
            with patch.object(delegation_check, 'check_delegation', return_value=dict(answer)) as handler:
                result = verify_service.execute(invocation.leaf, invocation.options)
        handler.assert_called_once_with("sp_result", "qv_proof")
        self.assertNotIn("message", result)


class ReceiptDelegationChecks(DelegationCheckFixture):
    def test_clearing_recorded_ids_cannot_hide_changed_delegation_artifacts(self):
        _request, result = self.pair()
        review = self.review(result)
        supplemental = self.cite("supplement.txt")
        receipt = self.record(review, evidence_paths=[supplemental["path"]])
        answer, _codes = self.codes(result, verification_id=receipt["id"])
        self.assertEqual(answer["verdict"], "passed")
        self.fixture.execute("UPDATE verification_events SET artifact_ids_json='[]' WHERE id=?", (receipt["id"],))
        self.fixture.db.commit()
        (self.root / "supplement.txt").write_text("Changed supplemental measurement.", encoding="utf-8")
        answer, codes = self.codes(result, verification_id=receipt["id"])
        self.assertEqual(answer["verdict"], "failed")
        self.assertIn("DELEGATION_ARTIFACT_INTEGRITY", codes)


if __name__ == "__main__":
    unittest.main()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ['kaizen_components.verification_receipts', 'kaizen_components.verify.delegation_records', 'kaizen_components.verify.source_records'],
    "effect": "database",
}
