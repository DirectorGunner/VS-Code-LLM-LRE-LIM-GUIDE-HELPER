"""Advisory delegation verification binds preserved sources, exact results, and checked evidence."""

import hashlib
import json
from unittest.mock import patch

from tests.records.test_delegation import ROOT, PacketFixture, request_payload
from tests.records.delegation_conversion_fixture import convert
from kaizen_components import db, verification_receipts as receipts
from kaizen_components.delegation_review import bind_reviews, cite_reviews
from kaizen_components.paths import stored_path
import kaizen_components.verify.delegation_records as verify_delegation_records
import kaizen_components.verify.source_records as verify_source_records
from kaizen_components.verify import delegation_check as checker
from kaizen_components.adapt import delegation_records as packets
from kaizen_components import delegation_reads as reads
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import task_order_records as ordering
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.delegation_hashes import packet_hash
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash


class DelegationCheckFixture(PacketFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(receipts, "write_tx", side_effect=self.fixture.write))
        self.sequence = 0

    def cite(self, name="evidence.txt", content=b"Focused checks passed."):
        """Write one evidence file and return the {path, sha256} reference a caller cites it by."""
        path = self.root / name
        path.write_bytes(content)
        return {"path": str(path), "sha256": hashlib.sha256(content).hexdigest()}

    def stored(self, review):
        """The review as a receipt stores it, each cited file recorded and named by its artifact id."""
        evidence, files = cite_reviews([review])
        stored = bind_reviews(self.fixture, evidence, files)[0]
        self.fixture.db.commit()
        return stored

    def artifact_id(self, name):
        return self.fixture.execute("SELECT id FROM artifacts WHERE path=?", (stored_path(self.root / name),)).fetchone()[0]

    def pair(self, anchor=None, *, checklist=True, **changes):
        if anchor is None:
            anchor = self.plan()["id"]
        metadata = {"verification": {"required_checks": ["focused-tests"]}} if checklist else {}
        request = packets.prepare_packet(anchor, request_payload(payload_json=metadata, **changes))
        result = packets.accept_packet(request["id"], request_payload())
        return request, result

    def review(self, result, **changes):
        context = checker.check_delegation(result["id"])
        return {**context["binding"], "outputs": [],
                "checks": [{"name": "focused-tests", "outcome": "passed", "evidence": [self.cite()]}],
                "scope_review": "passed", "requirements_review": "passed", **changes}

    def record(self, review, conclusion="VERIFIED_ACCEPTABLE", findings=None, *, extra_evidence=(), evidence_paths=()):
        payload = {"summary": "Delegation review evidence.", "body": "Reviewed the selected result.",
                   "findings": [] if findings is None else findings, "remedies": [],
                   "evidence_paths": list(evidence_paths), "conclusion": conclusion}
        if extra_evidence:
            return receipts.record_receipt(payload, [review, *extra_evidence],
                                           source_command="verify delegation record")
        return verify_delegation_records.record_delegation_review({**payload, "review": review})

    def raw_proof(self, evidence, *, conclusion="VERIFIED_ACCEPTABLE", created="2026-09-20T10:00:00", **changes):
        """Insert deliberately untrusted fixture content without invoking production admission."""
        self.sequence += 1
        payload = {"id": f"qv_fixture_{self.sequence:04}", "conclusion": conclusion,
                   "summary": "Fixture review.", "body": "Fixture evidence.",
                   "evidence": evidence, "findings": [], "remedies": []}
        payload.update(changes)
        self.fixture.execute(
            "INSERT INTO verification_events(id,created_at,conclusion,summary,body,evidence_locations_json,"
            "findings_json,remedies_json,content_hash) VALUES (?,?,?,?,?,?,?,?,?)",
            (payload["id"], created, payload["conclusion"], payload["summary"], payload["body"],
             json.dumps(payload["evidence"]), json.dumps(payload["findings"]), json.dumps(payload["remedies"]),
             utc_text_hash(payload)))
        self.fixture.db.commit()
        return payload["id"]

    def rewrite_packet(self, packet_id, **changes):
        row = {**reads.packet_row(self.fixture, packet_id), **changes}
        columns = [*changes, "content_hash"]
        self.fixture.execute("UPDATE subagent_packets SET " + ",".join(f"{name}=?" for name in columns) + " WHERE id=?",
                             (*[row[name] for name in changes], packet_hash(row), packet_id))
        self.fixture.db.commit()

    def codes(self, result, **options):
        answer = checker.check_delegation(result["id"], **options)
        return answer, {item["code"] for item in answer["findings"]}


class DelegationAdvisoryChecks(DelegationCheckFixture):
    def test_valid_plan_research_task_subset_and_program_reviews_pass(self):
        for kind in ("plan", "research", "task", "subset", "program"):
            with self.subTest(kind=kind):
                plan = self.plan(kind="research" if kind == "research" else "plan",
                                 group="check-program" if kind == "program" else None)
                anchor, fields = plan["id"], {}
                if kind == "task":
                    anchor = self.member_tasks(plan)[0]["task_id"]
                elif kind == "subset":
                    fields["task_ids"] = [self.member_tasks(plan)[1]["task_id"]]
                elif kind == "program":
                    member = self.plan(group="check-program", core="Second member specification.")
                    anchor = member["program_admission"]["program_id"]
                request, result = self.pair(anchor, **fields)
                review = self.review(result)
                proof = self.record(review)
                checked = checker.check_delegation(result["id"])
                self.assertEqual((checked["verdict"], checked["verification_id"], checked["findings"]),
                                 ("passed", proof["id"], []))
                source = self.generated(request["id"])["source_manifest"]
                self.assertEqual(checked["binding"]["source_manifest_hash"], hashlib.sha256(
                    json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest())

    def test_a_move_outside_the_delegated_tasks_keeps_the_check(self):
        plan = self.plan(count=3)
        first, second, third = [item["task_id"] for item in self.member_tasks(plan)]
        revision = plans.inspect_plan(plan["id"])["record"]["current_revision_id"]
        _request, result = self.pair(plan["id"], task_ids=[first, third])
        self.record(self.review(result))
        ordering.reorder_tasks(plan["id"], {"expected_revision_id": revision, "task_ids": [second]})
        checked = checker.check_delegation(result["id"])
        self.assertEqual((checked["verdict"], checked["findings"]), ("passed", []))
        ordering.reorder_tasks(plan["id"], {"expected_revision_id": revision, "task_ids": [third]})
        _answer, codes = self.codes(result)
        self.assertIn("DELEGATION_SOURCE_INTEGRITY", codes)

    def test_missing_checklist_and_proof_cannot_pass(self):
        request, result = self.pair(checklist=False)
        answer, codes = self.codes(result)
        self.assertEqual(answer["verdict"], "needs_review")
        self.assertEqual(codes, {"DELEGATION_CHECKLIST_MISSING", "DELEGATION_PROOF_MISSING"})
        self.record(self.review(result), "NEEDS_HUMAN_DECISION")
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "needs_review")
        with self.assertRaises(KaizenDenied) as denied:
            self.record(self.review(result))
        self.assertEqual(denied.exception.code, "DENIED_DELEGATION_REVIEW_NOT_PASSED")

    def test_missing_reviews_checks_or_evidence_and_skips_need_review(self):
        _request, result = self.pair()
        complete = self.review(result)
        variants = [{"checks": []}, {"scope_review": "skipped"}, {"requirements_review": "not_run"},
                    {"checks": [{"name": "focused-tests", "outcome": "passed", "evidence": []}]},
                    {"checks": [{**complete["checks"][0], "outcome": "skipped"}]}]
        for change in variants:
            with self.subTest(change=change):
                review = {**complete, **change}
                proof = self.record(review, "NEEDS_HUMAN_DECISION")
                self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "needs_review")
                with self.assertRaises(KaizenDenied):
                    self.record(review)
        incomplete = {key: value for key, value in complete.items()
                      if key not in {"checks", "scope_review", "requirements_review"}}
        proof = self.record(incomplete, "EVIDENCE_RECORDED")
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "needs_review")

    def test_failed_checks_reviews_findings_or_conclusions_fail(self):
        _request, result = self.pair()
        complete = self.review(result)
        variants = [({"scope_review": "failed"}, []), ({"requirements_review": "failed"}, []),
                    ({"checks": [{**complete["checks"][0], "outcome": "failed"}]}, []), ({}, ["Unresolved finding."])]
        for change, findings in variants:
            review = {**complete, **change}
            proof = self.record(review, "VERIFICATION_FAILED", findings)
            self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "failed")
            with self.assertRaises(KaizenDenied):
                self.record(review, findings=findings)
        proof = self.record(complete, "VERIFICATION_FAILED")
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "failed")

    def test_newest_negative_review_wins_and_exact_proof_selection_is_explicit(self):
        _request, result = self.pair()
        review = self.stored(self.review(result))
        first = self.raw_proof([review])
        second = self.raw_proof([review], conclusion="VERIFICATION_FAILED")
        checked = checker.check_delegation(result["id"])
        self.assertEqual((checked["verdict"], checked["verification_id"]), ("failed", second))
        self.assertEqual(checker.check_delegation(result["id"], first)["verdict"], "passed")
        third = self.raw_proof([review], created="2026-09-21T10:00:00", conclusion="PROOF_RECORDED")
        self.assertEqual(checker.check_delegation(result["id"])["verification_id"], third)
        self.assertEqual(checker.check_delegation(result["id"], "qv_absent")["verdict"], "needs_review")

    def test_newer_corrupt_proof_never_falls_back_to_older_green(self):
        _request, result = self.pair()
        review = self.stored(self.review(result))
        self.raw_proof([review])
        for evidence in (review, {"wrapped": [review]}, json.dumps([review]), [review]):
            with self.subTest(evidence=evidence):
                proof_id = self.raw_proof([review])
                raw = json.dumps(evidence)
                if isinstance(evidence, list):
                    raw = raw[:-1]
                self.fixture.execute("UPDATE verification_events SET evidence_locations_json=? WHERE id=?", (raw, proof_id))
                self.fixture.db.commit()
                checked = checker.check_delegation(result["id"])
                self.assertEqual((checked["verification_id"], checked["verdict"]), (proof_id, "failed"))

    def test_wrong_result_hash_manifest_or_member_coverage_is_rejected(self):
        _request, result = self.pair()
        original = self.review(result)
        stored = self.stored(original)
        for change in ({"request_id": "sp_other"}, {"request_hash": "0" * 64}, {"result_hash": "1" * 64},
                       {"source_manifest_hash": "2" * 64}, {"plan_ids": ["p_other"]}, {"task_ids": []}):
            with self.subTest(change=change):
                with self.assertRaises(KaizenDenied) as denied:
                    self.record({**original, **change}, "VERIFICATION_FAILED")
                self.assertEqual(denied.exception.code, "DENIED_DELEGATION_REVIEW_BINDING")
                proof_id = self.raw_proof([{**stored, **change}])
                self.assertEqual(checker.check_delegation(result["id"], proof_id)["verdict"], "failed")
        _other_request, other_result = self.pair()
        wrong_proof = self.record(self.review(other_result))
        self.assertEqual(checker.check_delegation(result["id"], wrong_proof["id"])["verdict"], "failed")

    def test_program_review_must_cover_every_pinned_member(self):
        self.plan(group="coverage-program")
        second = self.plan(group="coverage-program", core="Second member.")
        _request, result = self.pair(second["program_admission"]["program_id"])
        review = self.review(result)
        review["plan_ids"] = review["plan_ids"][:1]
        with self.assertRaises(KaizenDenied) as denied:
            self.record(review)
        self.assertEqual(denied.exception.code, "DENIED_DELEGATION_REVIEW_BINDING")

    def test_changed_or_missing_output_and_evidence_bytes_fail(self):
        for missing, output in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(missing=missing, output=output):
                _request, result = self.pair()
                review = self.review(result)
                if output:
                    review["outputs"] = [self.cite("output.txt")]
                proof = self.record(review)
                path = self.root / ("output.txt" if output else "evidence.txt")
                path.unlink() if missing else path.write_bytes(b"Changed bytes.")
                answer, codes = self.codes(result, verification_id=proof["id"])
                self.assertEqual(answer["verdict"], "failed")
                self.assertIn("DELEGATION_ARTIFACT_INTEGRITY", codes)
                with self.assertRaises(KaizenDenied) as denied:
                    self.record(review, "VERIFICATION_FAILED")
                self.assertEqual(denied.exception.code,
                                 "DENIED_EVIDENCE_FILE_MISSING" if missing else "DENIED_EVIDENCE_CHANGED")

    def test_corrupt_packet_proof_specification_and_revision_fail(self):
        request, result = self.pair()
        review = self.review(result)
        proof = self.record(review)
        for table, ident, field, changed in (
            ("subagent_packets", request["id"], "body", "Tampered request."),
            ("subagent_packets", result["id"], "body", "Tampered result."),
            ("verification_events", proof["id"], "summary", "Tampered proof."),
        ):
            original = self.fixture.execute(f"SELECT {field} FROM {table} WHERE id=?", (ident,)).fetchone()[0]
            self.fixture.execute(f"UPDATE {table} SET {field}=? WHERE id=?", (changed, ident))
            self.fixture.db.commit()
            self.assertEqual(checker.check_delegation(result["id"])["verdict"], "failed")
            self.fixture.execute(f"UPDATE {table} SET {field}=? WHERE id=?", (original, ident))
            self.fixture.db.commit()
        manifest = self.generated(request["id"])["source_manifest"]
        core = ROOT / manifest["plans"][0]["specification"]["core_path"]
        data = core.read_bytes()
        core.write_bytes(b"Tampered specification.")
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "failed")
        core.write_bytes(data)
        for ident in (request["id"], result["id"]):
            payload = json.loads(reads.packet_row(self.fixture, ident)["payload_json"])
            payload["delegation"]["source_manifest"]["plans"][0]["tasks"][0]["task_revision_hash"] = "f" * 64
            self.rewrite_packet(ident, payload_json=json.dumps(payload))
        answer, codes = self.codes(result)
        self.assertEqual(answer["verdict"], "failed")
        self.assertIn("DELEGATION_SOURCE_INTEGRITY", codes)

    def test_receipt_evidence_paths_are_rechecked(self):
        _request, result = self.pair()
        path = self.root / "additional.txt"
        self.cite("additional.txt")
        proof = self.record(self.review(result), evidence_paths=[str(path)])
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "passed")
        path.write_bytes(b"Altered additional evidence.")
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "failed")
        path.unlink()
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "failed")

    def test_caller_artifact_ids_are_refused(self):
        _request, result = self.pair()
        review = self.review(result)
        self.record(review)
        reference = {"artifact_id": self.artifact_id("evidence.txt"), "sha256": review["checks"][0]["evidence"][0]["sha256"]}
        before = self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0]
        for extra in ([reference], [{"artifact_id": reference["artifact_id"]}], [{"wrapped": json.dumps([reference])}]):
            with self.subTest(extra=extra), self.assertRaises(KaizenDenied) as denied:
                self.record(review, extra_evidence=extra)
            self.assertEqual(denied.exception.code, "DENIED_EVIDENCE_INVALID")
        with self.assertRaises(KaizenDenied) as denied:
            self.record({**review, "outputs": [reference]})
        self.assertEqual(denied.exception.code, "DENIED_DELEGATION_REVIEW_INVALID")
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0], before)

    def test_registered_artifact_record_hash_is_verified(self):
        _request, result = self.pair()
        proof = self.record(self.review(result))
        self.fixture.execute("UPDATE artifacts SET body=? WHERE id=?", ("Altered registry identity.", self.artifact_id("evidence.txt")))
        self.fixture.db.commit()
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "failed")

    def test_corrupt_recorded_identity_refuses_positive_record(self):
        for placement in ("review", "receipt"):
            with self.subTest(placement=placement):
                _request, result = self.pair()
                name = f"registry-{placement}.txt"
                reference = self.cite(name)
                self.record(self.review(result), evidence_paths=[reference["path"]])
                self.fixture.execute("UPDATE artifacts SET body=? WHERE id=?",
                                     ("Corrupt registered evidence.", self.artifact_id(name)))
                self.fixture.db.commit()
                review = self.review(result)
                if placement == "review":
                    review["checks"][0]["evidence"] = [reference]
                options = {"evidence_paths": [reference["path"]]} if placement == "receipt" else {}
                before = self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0]
                with self.assertRaises(KaizenDenied) as denied:
                    self.record(review, **options)
                self.assertIn("required_action", denied.exception.fields)
                self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM verification_events").fetchone()[0], before)

    def test_later_plan_and_task_heads_do_not_replace_pinned_sources(self):
        plan = self.plan()
        member = self.member_tasks(plan)[0]
        _request, result = self.pair(plan["id"])
        proof = self.record(self.review(result))
        scope_task_revision.revise_task(
            member["task_id"],
            {
            "expected_revision_id": member["task_revision_id"], "expected_plan_revision_id": plan["revision_id"],
            "summary": "Later task content."},
        )
        current = plans.inspect_plan(plan["id"])["record"]["current_revision_id"]
        scope_plan_authoring.revise_plan(
            plan["id"],
            {"expected_revision_id": current, "summary": "Later plan content."},
        )
        self.assertEqual(checker.check_delegation(result["id"], proof["id"])["verdict"], "passed")

    def test_generated_payload_mismatch_and_empty_sources_never_pass(self):
        request, result = self.pair()
        self.record(self.review(result))
        payload = json.loads(reads.packet_row(self.fixture, result["id"])["payload_json"])
        payload["delegation"]["task_ids"] = []
        self.rewrite_packet(result["id"], payload_json=json.dumps(payload))
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "failed")
        payload["delegation"] = {"source_manifest": {"plans": []}, "design_specs": [], "task_ids": []}
        for ident in (request["id"], result["id"]):
            self.rewrite_packet(ident, payload_json=json.dumps(payload))
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "failed")

    def test_historical_sources_cannot_pass_and_wrong_anchor_is_a_denial(self):
        convert(self.fixture)
        result = packets.accept_packet("sp_0", request_payload())
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "needs_review")
        self.assertEqual(checker.check_delegation("sp_1")["verdict"], "needs_review")
        for anchor in ("sp_0", "sp_absent"):
            with self.assertRaises(KaizenDenied):
                checker.check_delegation(anchor)

    def test_check_reads_one_snapshot_without_writes_and_bounds_findings(self):
        _request, result = self.pair()
        review = self.review(result)
        review["checks"] += [{"name": f"optional-{index}", "outcome": "failed", "evidence": []} for index in range(75)]
        self.record(review, "VERIFICATION_FAILED")
        before = "\n".join(self.fixture.db.iterdump())
        execute = self.fixture.execute

        def observe(sql, parameters=()):
            if sql.lstrip().upper().startswith("SELECT"):
                self.assertTrue(self.fixture.db.in_transaction)
            return execute(sql, parameters)

        with patch.object(self.fixture, "execute", side_effect=observe), \
                patch.object(db, "write_tx", side_effect=AssertionError("read attempted a write")):
            checked = checker.check_delegation(result["id"])
        self.assertEqual(checked["verdict"], "failed")
        self.assertEqual(len(checked["findings"]), 50)
        self.assertGreater(checked["finding_count"], 50)
        self.assertEqual("\n".join(self.fixture.db.iterdump()), before)
        self.assertFalse(self.fixture.db.in_transaction)


class DelegationReviewAdmissionChecks(DelegationCheckFixture):
    def test_typed_review_records_without_a_blocker_and_refuses_generic_evidence(self):
        _request, result = self.pair()
        review = self.review(result)
        receipt = self.record(review)
        self.assertEqual(self.fixture.execute("SELECT source_command FROM verification_events WHERE id=?",
                                             (receipt["id"],)).fetchone()[0], "verify delegation record")
        stored = json.loads(self.fixture.execute("SELECT evidence_locations_json FROM verification_events WHERE id=?",
                                                 (receipt["id"],)).fetchone()[0])
        recorded = {"artifact_id": self.artifact_id("evidence.txt"), "sha256": review["checks"][0]["evidence"][0]["sha256"]}
        self.assertEqual((stored[0]["checks"][0]["evidence"], stored[1:]), ([recorded], [recorded]))
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM blocker").fetchone()[0], 0)
        with self.assertRaises(KaizenDenied):
            verify_delegation_records.record_delegation_review({"summary": "Unbound evidence.", "evidence": [review]})
        source = verify_source_records.record_source_conformance({
            "summary": "A different consumer's decision.", "conclusion": "VERIFIED_ACCEPTABLE",
            "candidate_id": "cso_candidate", "object_sha256": "a" * 64,
            "to_store_id": "cs_digest", "object_key": "result.md"})
        checked = checker.check_delegation(result["id"], source["id"])
        self.assertEqual(checked["verdict"], "failed")
        self.assertIn("DELEGATION_REVIEW_BINDING", {item["code"] for item in checked["findings"]})

    def test_malformed_checklist_is_rejected_before_request_write(self):
        plan = self.plan()
        for invalid in (None, [], {}, "focused", [""], ["same", "same"], [1], [" padded "]):
            with self.subTest(invalid=invalid), self.assertRaises(KaizenDenied):
                packets.prepare_packet(plan["id"], request_payload(payload_json={"verification": {"required_checks": invalid}}))
        self.assertEqual(self.packet_count(), 0)

    def test_malformed_review_and_artifact_reference_shapes_are_refused(self):
        _request, result = self.pair()
        complete = self.review(result)
        recorded = self.fixture.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
        for change in ({"format": True}, {"format": 2}, {"extra": True}, {"outputs": ["a_bad"]},
                       {"checks": [{"name": "focused-tests", "outcome": "unknown", "evidence": []}]},
                       {"scope_review": {}}, {"plan_ids": [complete["plan_ids"][0]] * 2}):
            with self.subTest(change=change), self.assertRaises(KaizenDenied) as denied:
                self.record({**complete, **change}, "VERIFICATION_FAILED")
            self.assertEqual(denied.exception.code, "DENIED_DELEGATION_REVIEW_INVALID")
        cited = complete["checks"][0]["evidence"][0]
        for reference, code in (({"artifact_id": "a_missing", "sha256": "a" * 64}, "DENIED_DELEGATION_REVIEW_INVALID"),
                                ({**cited, "sha256": "b" * 64}, "DENIED_EVIDENCE_CHANGED"),
                                ({"path": str(self.root / "absent.txt"), "sha256": "a" * 64}, "DENIED_EVIDENCE_FILE_MISSING")):
            with self.subTest(reference=reference), self.assertRaises(KaizenDenied) as denied:
                self.record({**complete, "outputs": [reference]}, "VERIFICATION_FAILED")
            self.assertEqual(denied.exception.code, code)
        with self.assertRaises(KaizenDenied) as denied:
            self.record({**complete, "outputs": [cited, cited]}, "VERIFICATION_FAILED")
        self.assertEqual(denied.exception.code, "DENIED_DELEGATION_REVIEW_INVALID")
        self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0], recorded)

    def test_generic_proof_and_unhashed_subject_fields_do_not_verify_a_result(self):
        _request, result = self.pair()
        self.raw_proof([{"kind": "generic", "result_id": result["id"]}])
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "needs_review")
        proof = self.record(self.review(result))
        self.fixture.execute("UPDATE verification_events SET task_id=?,proof_id=? WHERE id=?",
                             ("t_unrelated", "sp_unrelated", proof["id"]))
        self.fixture.db.commit()
        self.assertEqual(checker.check_delegation(result["id"])["verdict"], "passed")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.verify.delegation_check", "kaizen_components.delegation_review",
                                  'kaizen_components.verification_receipts', 'kaizen_components.verify.delegation_records', 'kaizen_components.verify.source_records'],
    "effect": "database",
}
