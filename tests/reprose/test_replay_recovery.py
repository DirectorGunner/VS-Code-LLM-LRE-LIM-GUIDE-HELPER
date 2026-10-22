"""Replay finished task rows and retained rejections without hiding current verifier failures."""

from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.reprose import campaign_fixture
from kaizen_components.reprose_engine.analysis import (
    accepted_evidence, rejection_render, rejection_replay, rejection_replay_records, rejection_retention, rejection_summary,
    rejection_text,
)
from kaizen_components.reprose_engine.campaign import configuration, submission
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.database import tasks
from kaizen_components.reprose_engine.database.connection import encode, transaction
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification import prelint
from kaizen_components.reprose_engine.verification.prose_findings import SpanAuthorityError

WORK = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_replay_fixtures"
SOURCE = (
    b"# Fixture\n\nThe worker reads each item from the queue.\n\n"
    b"The queue stores each item until the worker reads it.\n\n```cpp\nint Value;\n```\n"
)
REPLACEMENTS = {
    "The worker reads each item from the queue.": "Each queued item is read by the worker.",
    "The queue stores each item until the worker reads it.":
        "An item stays in the queue until the worker reads it.",
}


class ExactReconstructionTests(unittest.TestCase):
    def prepared(self, text):
        raw = text.encode()
        document = parse_document(raw, "fixture/sample.md")
        return configuration.PreparedSource(document.rel, raw, document.source_sha256,
                                            document, _required_narrative_spans(document))

    def test_changed_list_prefix_is_typed_with_full_source_and_candidate(self):
        source = "- The worker reads each item from the queue.\n"
        candidate = "* The worker reads each queued item.\n"
        with self.assertRaises(accepted_evidence.ReconstructionMismatch) as caught:
            accepted_evidence.reconstruct_patches(self.prepared(source), candidate.encode())
        self.assertEqual(caught.exception.details, {"line_index": 1, "source_line": source,
                         "candidate_line": candidate, "protected_text": "- ", "anchor_index": 0})

    def test_changed_table_prefix_is_typed_not_an_opaque_skip(self):
        source = "| Name | Description |\n| --- | --- |\n| Entry | The worker reads each queued item. |\n"
        candidate = source.replace("| Entry |", "| Other |")
        with self.assertRaises(accepted_evidence.ReconstructionMismatch) as caught:
            accepted_evidence.reconstruct_patches(self.prepared(source), candidate.encode())
        self.assertEqual(caught.exception.details["line_index"], 3)
        self.assertIn("Entry", caught.exception.details["protected_text"])

    def test_removed_inline_code_is_a_proven_fixed_anchor_change(self):
        source = "The worker reads each item from `FIFO` and then removes it from the queue.\n"
        candidate = source.replace("`FIFO`", "`LIFO`")
        with self.assertRaises(accepted_evidence.ReconstructionMismatch) as caught:
            accepted_evidence.reconstruct_patches(self.prepared(source), candidate.encode())
        self.assertIn("`FIFO`", caught.exception.details["protected_text"])

    def test_protected_suffix_period_insertion_is_not_dropped(self):
        source = "The coordinates are X = Rho cos(Alpha) Y = Rho sin(Alpha) Z = Z\n"
        candidate = source.rstrip() + ".\n"
        with self.assertRaises(accepted_evidence.ReconstructionMismatch):
            accepted_evidence.reconstruct_patches(self.prepared(source), candidate.encode())

    def test_source_bom_and_exact_line_endings_are_preserved(self):
        source = "\ufeff- The worker reads each item from the queue.\r\n"
        candidate = "\ufeff- Each queued item is read by the worker.\r\n"
        prepared = self.prepared(source)
        patches = accepted_evidence.reconstruct_patches(prepared, candidate.encode())
        self.assertEqual(render_document(prepared.document,
                         {row["span_id"]: row["replacement_text"] for row in patches}), candidate.encode())
        self.assertEqual(accepted_evidence._lines("a\rb\r\nc\n"), ((0, 2), (2, 5), (5, 7)))
        with self.assertRaisesRegex(configuration.PipelineError, "BOM"):
            accepted_evidence.reconstruct_patches(prepared, candidate.removeprefix("\ufeff").encode())

    def test_ambiguous_fixed_anchor_embeddings_are_not_proven_damage(self):
        document = SimpleNamespace(text="left@right")
        spans = [SimpleNamespace(start=0, end=4, line_index=1), SimpleNamespace(start=5, end=10, line_index=1)]
        with patch.object(accepted_evidence, "_validate_patch_text"), \
             self.assertRaisesRegex(configuration.PipelineError, "ambiguous") as caught:
            accepted_evidence._line_replacements(document, spans, document.text, "a@b@c", 0)
        self.assertNotIsInstance(caught.exception, accepted_evidence.ReconstructionMismatch)

    def test_grammar_refusal_with_intact_anchors_is_not_proven_damage(self):
        document = SimpleNamespace(text="left@right")
        spans = [SimpleNamespace(start=0, end=4, line_index=1), SimpleNamespace(start=5, end=10, line_index=1)]
        with patch.object(accepted_evidence, "_validate_patch_text", side_effect=ValueError("invalid patch")), \
             self.assertRaisesRegex(configuration.PipelineError, "incompatible") as caught:
            accepted_evidence._line_replacements(document, spans, document.text, "a@b", 0)
        self.assertNotIsInstance(caught.exception, accepted_evidence.ReconstructionMismatch)

    def test_reordered_exact_anchors_cannot_be_guessed_into_a_patch(self):
        document = SimpleNamespace(text="a@b#c")
        spans = [SimpleNamespace(start=i, end=i + 1, line_index=1) for i in (0, 2, 4)]
        with self.assertRaises(accepted_evidence.ReconstructionMismatch) as caught:
            accepted_evidence._line_replacements(document, spans, document.text, "a#b@c", 0)
        self.assertEqual(caught.exception.details["protected_text"], "#")

    def test_partial_mismatch_wording_is_replaceable(self):
        with patch.dict(rejection_text.TEXT, {"protected_bytes_changed": "FIXED BYTES {line_index}"}):
            failure = accepted_evidence.ReconstructionMismatch(7, "a", "b", protected_text="a", anchor_index=0)
        self.assertEqual(str(failure), "FIXED BYTES 7")
        self.assertEqual(failure.details["source_line"], "a")


class ReplayRecoveryTests(unittest.TestCase):
    def setUp(self):
        WORK.mkdir(parents=True, exist_ok=True)
        self.fixture = Path(tempfile.mkdtemp(prefix="replay-", dir=WORK)).resolve()
        self.identity = self.fixture.stat()
        self.addCleanup(self.remove_fixture)
        source = self.fixture / "source"
        source.mkdir()
        (source / "sample.md").write_bytes(SOURCE)
        pair, _ = campaign_fixture.initialize(self, self.fixture, source)
        self.root, self.config = pair.work_folder, pair.campaign_folder / "campaign.json"
        self.campaign = configuration.load_campaign(self.config)
        self.rel = "fixture/sample.md"
        self.prepared = submission._prepare_source(self.campaign, self.rel)
        self.assertEqual(len(self.prepared.required_spans), 2)
        self.patches = [{"span_id": span.span_id, "replacement_text": REPLACEMENTS[span.text]}
                        for span in self.prepared.required_spans]
        submitted = self.root / "accepted.json"
        submitted.write_text(json.dumps({"patches": self.patches}), encoding="utf-8", newline="\n")
        completion = submission.integrate_submission(self.campaign, self.rel, submitted, None)
        self.task_id = completion["task_id"]
        self.rendered = self.campaign.root / completion["working_path"]
        self.assertTrue(self.rendered.is_file())

    def remove_fixture(self):
        target = self.fixture.resolve(strict=True)
        self.assertEqual(target.parent, WORK.resolve(strict=True))
        self.assertFalse(target.is_symlink())
        self.assertFalse(target.is_junction())
        current = target.stat()
        self.assertEqual((current.st_dev, current.st_ino), (self.identity.st_dev, self.identity.st_ino))
        shutil.rmtree(target)
        self.assertFalse(target.exists())

    def snapshot(self):
        """Every fixture file outside the database folder, and the finished task row the database holds."""

        files = {path.relative_to(self.fixture).as_posix(): (sha256(path.read_bytes()).hexdigest(),
                                                           path.stat().st_mtime_ns)
                 for path in self.fixture.rglob("*")
                 if path.is_file() and path.relative_to(self.fixture).parts[0] != "db"}
        return files, self.row()

    def row(self):
        found = tasks.get(self.task_id)
        assert found is not None
        return found

    def change_row(self, **columns):
        """Change JSON columns of the finished task row, as a damaged or converted row would hold them."""

        assignments = ", ".join(f"{name} = ?" for name in columns)
        with transaction() as connection:
            connection.execute(f"UPDATE tasks SET {assignments} WHERE task_id = ?",
                               (*(encode(value) for value in columns.values()), self.task_id))

    def change_record(self, **fields):
        self.change_row(result={**self.row().result, **fields})

    def replay(self):
        before = self.snapshot()
        try:
            return rejection_replay.replay_accepted(self.campaign, rels=[self.rel])
        finally:
            self.assertEqual(self.snapshot(), before, "read-only replay changed fixture evidence")

    def historical_patches(self):
        patches = [{**row, "span_id": f"historical-span-{index}"} for index, row in enumerate(self.patches)]
        self.change_row(patches=patches)
        return patches

    def change_rendered(self, original: bytes, replacement: bytes):
        raw = self.rendered.read_bytes()
        self.assertEqual(raw.count(original), 1)
        raw = raw.replace(original, replacement)
        self.rendered.write_bytes(raw)
        self.change_record(rendered_sha256=sha256(raw).hexdigest(), rendered_bytes=len(raw))

    def assert_counts(self, result, *, checked=1, clean=1, errors=0, skipped=0, regressed=0):
        self.assertEqual(result["eligible"], 1)
        self.assertEqual((result["checked"], result["clean"], len(result["errors"]),
                          result["skipped_count"], len(result["regressed"])),
                         (checked, clean, errors, skipped, regressed))

    def test_current_row_patches_replay_without_fallback(self):
        result = self.replay()
        self.assert_counts(result)
        self.assertEqual(result["attempt_fallbacks"], [])
        self.assertEqual(result["reconstructions"], [])
        self.assertEqual(result["evidence_by_source"], {"task-row-patches": 1})

    def test_stale_span_ids_recover_with_exact_row_evidence(self):
        patches = self.historical_patches()
        result = self.replay()
        self.assert_counts(result)
        fallback, = result["attempt_fallbacks"]
        self.assertEqual((fallback["rel"], fallback["task_id"], fallback["evidence"]),
                         (self.rel, self.task_id, "task-row-patches"))
        self.assertEqual(fallback["error_type"], "PrelintAuthorityError")
        self.assertEqual(fallback["error"], "prepared source and patches do not have identical span authority")
        self.assertEqual(fallback["code"], "ACCEPTED_ATTEMPT_SPAN_AUTHORITY_CHANGED")
        self.assertEqual(fallback["details"], {
            "expected_span_ids": [row["span_id"] for row in self.patches],
            "actual_span_ids": ["historical-span-0", "historical-span-1"]})
        self.assertEqual(self.row().patches, patches)
        self.assertEqual(result["evidence_by_source"], {"record-rendered-reconstruction": 1})

    def test_order_only_authority_change_is_explicit(self):
        self.change_row(patches=list(reversed(self.patches)))
        result = self.replay()
        self.assert_counts(result)
        details = result["attempt_fallbacks"][0]["details"]
        self.assertEqual(details["actual_span_ids"], list(reversed(details["expected_span_ids"])))

    def test_a_row_without_patches_is_recovered_from_the_rendered_bytes(self):
        self.change_row(patches=None)
        result = self.replay()
        self.assert_counts(result)
        fallback, = result["attempt_fallbacks"]
        self.assertEqual((fallback["task_id"], fallback["evidence"], fallback["error"]),
                         (self.task_id, "task-row-patches", "finished task row holds no accepted patches"))
        self.assertEqual(result["evidence_by_source"], {"record-rendered-reconstruction": 1})
        reconstruction, = result["reconstructions"]
        self.assertTrue(reconstruction["candidate_digest_match"])

    def test_reconstruction_candidate_digest_change_is_reported(self):
        self.historical_patches()
        self.change_record(patches_sha256="0" * 64)
        result = self.replay()
        self.assert_counts(result)
        reconstruction, = result["reconstructions"]
        self.assertFalse(reconstruction["candidate_digest_match"])
        self.assertEqual(reconstruction["record_candidate_sha256"], "0" * 64)

    def test_generic_prelint_failure_is_not_recovered(self):
        self.historical_patches()
        with patch.object(rejection_replay_records, "_prepared_prelint_findings",
                          side_effect=prelint.PrelintError("unrelated current tooling failure")), \
             patch.object(accepted_evidence, "reconstruct_patches") as reconstruct:
            result = self.replay()
        self.assert_counts(result, checked=0, clean=0, errors=1)
        self.assertEqual(result["errors"][0]["error"], "unrelated current tooling failure")
        self.assertEqual(result["attempt_fallbacks"], [])
        reconstruct.assert_not_called()

    def test_malformed_findings_are_not_recovered(self):
        with patch.object(prelint, "lint_submission", return_value={"warnings": [{"code": ""}]}), \
             patch.object(accepted_evidence, "reconstruct_patches") as reconstruct:
            result = self.replay()
        self.assert_counts(result, checked=0, clean=0, errors=1)
        self.assertIn("invalid code", result["errors"][0]["error"])
        reconstruct.assert_not_called()

    def test_current_findings_remain_raw_regressions_without_fallback(self):
        findings = [{"code": "NEGATION_CHANGED", "detail": "retained raw occurrence"}] * 2
        with patch.object(rejection_replay_records, "_prepared_prelint_findings", return_value=findings), \
             patch.object(accepted_evidence, "reconstruct_patches") as reconstruct:
            result = self.replay()
        self.assert_counts(result, clean=0, regressed=1)
        self.assertEqual(result["regressed"][0]["prelint_findings"], findings)
        reconstruct.assert_not_called()

    def test_verifier_failure_retains_prelint_findings_and_is_not_recovered(self):
        findings = [{"code": "NEGATION_CHANGED", "detail": "retained before failure"}]
        with patch.object(rejection_replay_records, "_prepared_prelint_findings", return_value=findings), \
             patch.object(submission, "_verify_prepared_submission", side_effect=ValueError("verifier failure")), \
             patch.object(accepted_evidence, "reconstruct_patches") as reconstruct:
            result = self.replay()
        self.assert_counts(result, checked=0, clean=0, errors=1)
        self.assertEqual(result["errors"][0]["prelint_findings"], findings)
        self.assertEqual(result["errors"][0]["error_stage"], "verifier")
        reconstruct.assert_not_called()

    def test_unavailable_reconstruction_retains_attempt_failure_and_skip(self):
        self.historical_patches()
        with patch.object(accepted_evidence, "reconstruct_patches",
                          side_effect=configuration.PipelineError("rendered reconstruction is ambiguous")):
            result = self.replay()
        self.assert_counts(result, checked=0, clean=0, skipped=1)
        self.assertEqual(len(result["attempt_fallbacks"]), 1)
        self.assertEqual(result["skipped"][0]["error"], "rendered reconstruction is ambiguous")

    def test_changed_protected_line_is_regression_not_unavailable_evidence(self):
        self.historical_patches()
        self.change_rendered(b"int Value;", b"long Value;")
        result = self.replay()
        self.assert_counts(result, clean=0, regressed=1)
        row, = result["regressed"]
        self.assertTrue(row["reconstruction_mismatch"])
        self.assertEqual(row["prelint_status"], "not-run")
        self.assertEqual(row["verifier_status"], "not-run")
        self.assertIsNone(row["replayed_candidate_sha256"])
        finding, = row["blocking_findings"]
        self.assertEqual(finding["code"], "ACCEPTED_PROTECTED_LINE_CHANGED")
        self.assertEqual(finding["details"], {"line_index": 8,
                         "source_line": "int Value;\n", "candidate_line": "long Value;\n"})
        self.assertEqual(len(result["attempt_fallbacks"]), 1)
        with redirect_stdout(io.StringIO()):
            exit_code = rejection_replay.main(["--campaign", str(self.config),
                                               "--accepted", "--json"])
        self.assertEqual(exit_code, 1)

    def test_changed_line_count_remains_unavailable_not_proven_protected_change(self):
        self.historical_patches()
        self.change_rendered(b"int Value;\n", b"int Value;\n\n")
        result = self.replay()
        self.assert_counts(result, checked=0, clean=0, skipped=1)
        self.assertIn("changed the line count", result["skipped"][0]["error"])

    def test_tampered_rendered_bytes_are_never_used_as_fallback(self):
        self.historical_patches()
        self.rendered.write_bytes(self.rendered.read_bytes() + b"tampered")
        with patch.object(accepted_evidence, "reconstruct_patches") as reconstruct:
            with self.assertRaisesRegex(configuration.PipelineError, "rendered binding drifted"):
                self.replay()
        reconstruct.assert_not_called()

    def test_malformed_patch_rows_never_become_authority_fallbacks(self):
        cases = [
            [{"span_id": "historical", "replacement_text": 12}],
            [{"span_id": "historical", "replacement_text": ""}],
            [{"span_id": "historical", "replacement_text": "text", "extra": True}],
            ["not an object"],
            [{"span_id": "repeated", "replacement_text": "text"}] * 2,
            [{**row, "replacement_text": None} for row in self.patches],
            "not a list",
        ]
        for rows in cases:
            with self.subTest(rows=rows):
                self.change_row(patches=rows)
                result = self.replay()
                self.assert_counts(result, checked=0, clean=0, errors=1)
                self.assertEqual(result["attempt_fallbacks"], [])
                self.assertEqual(result["reconstructions"], [])
                self.assertEqual(result["errors"][0]["task_id"], self.task_id)

    def test_invalid_prepared_authority_is_not_a_historical_span_error(self):
        for prepared in (replace(self.prepared, document=None),
                         replace(self.prepared, required_spans=(self.prepared.required_spans[0],) * 2)):
            with self.subTest(prepared=prepared):
                with self.assertRaises(prelint.PrelintError) as caught:
                    prelint.lint_submission(prepared, self.patches)
                self.assertNotIsInstance(caught.exception, prelint.PrelintAuthorityError)

    def test_typed_authority_failure_is_compatible_with_prelint_error_handlers(self):
        with self.assertRaises(prelint.PrelintError) as caught:
            prelint.lint_submission(self.prepared, list(reversed(self.patches)))
        self.assertIsInstance(caught.exception, prelint.PrelintAuthorityError)
        self.assertIsInstance(caught.exception.__cause__, SpanAuthorityError)

    def retain_rejected(self, *, legacy=False, malformed=False):
        patches = [{**row, "span_id": f"historical-span-{index}"}
                   for index, row in enumerate(self.patches)]
        findings = [{"code": "FID_CRITICAL_TOKEN_LOST", "category": "FID", "blocking": True,
                     "message": "exact retained occurrence", "span_id": patches[0]["span_id"],
                     "details": {"tokens": [{"kind": "identifier", "value": "FExample"}]}}] * 2
        path = rejection_retention.retain(
            self.campaign, rel=self.rel, patches=patches,
            spans=[{"span_id": row["span_id"], "text": span.text}
                   for row, span in zip(patches, self.prepared.required_spans)],
            stage="verifier", findings=findings,
        )
        if legacy or malformed:
            value = json.loads(path.read_bytes())
            value.update(schema_version=1, rendered=[])
            if malformed:
                value["patches"][0]["replacement_text"] = None
            path.write_text(json.dumps(value), encoding="utf-8", newline="\n")
        return path, findings

    def rejected_replay(self):
        before = self.snapshot()
        try:
            return rejection_replay_records.replay_rejected(self.campaign, rels=[self.rel])
        finally:
            self.assertEqual(self.snapshot(), before, "rejected replay changed fixture evidence")

    def test_rejected_stale_authority_is_unreplayable_with_full_evidence(self):
        path, findings = self.retain_rejected()
        raw = path.read_bytes()
        with patch.object(rejection_replay_records, "_verifier_findings") as verifier, \
             patch.object(accepted_evidence, "reconstruct_patches") as reconstruct:
            result = self.rejected_replay()
        self.assertEqual((result["eligible"], result["replayed"], result["unreplayable"], result["errors"]), (1, 0, 1, 0))
        row, = result["rows"]
        self.assertEqual(row["replay_status"], "unreplayable")
        self.assertEqual(row["unreplayable_reason"], "span-authority-changed")
        self.assertEqual(row["error_type"], "PrelintAuthorityError")
        self.assertEqual(row["error"], "prepared source and patches do not have identical span authority")
        self.assertEqual(row["record_file_sha256"], sha256(raw).hexdigest())
        self.assertEqual(row["recorded_candidate_sha256"], json.loads(raw)["candidate_sha256"])
        self.assertEqual(row["recorded_findings"], findings)
        self.assertTrue(row["authenticated_evidence"])
        self.assertEqual(row["details"], {"expected_span_ids": [patch["span_id"] for patch in self.patches],
                         "actual_span_ids": ["historical-span-0", "historical-span-1"]})
        self.assertEqual(row["replay_tool_hashes"], dict(self.campaign.tool_hashes))
        self.assertFalse(row.get("would_accept", False))
        self.assertFalse(row["comparison_available"])
        self.assertEqual(row["cleared_findings"], [])
        self.assertEqual(row["new_findings"], [])
        verifier.assert_not_called()
        reconstruct.assert_not_called()
        self.assertEqual(path.read_bytes(), raw)

    def test_legacy_unreplayable_does_not_invent_authentication(self):
        self.retain_rejected(legacy=True)
        result = self.rejected_replay()
        self.assertEqual((result["unreplayable"], result["errors"]), (1, 0))
        row, = result["rows"]
        self.assertEqual(row["evidence_status"], "legacy-v1-unauthenticated")
        self.assertFalse(row["record_authenticated"])
        self.assertFalse(row["authenticated_evidence"])
        self.assertFalse(row["comparison_available"])

    def test_same_error_string_without_typed_authority_stays_error(self):
        self.retain_rejected()
        with patch.object(rejection_replay_records, "_prelint_findings", side_effect=prelint.PrelintError(
                "prepared source and patches do not have identical span authority")):
            result = self.rejected_replay()
        self.assertEqual((result["replayed"], result["unreplayable"], result["errors"]), (0, 0, 1))
        self.assertNotEqual(result["rows"][0].get("replay_status"), "unreplayable")

    def test_malformed_rejected_patch_stays_error(self):
        self.retain_rejected(malformed=True)
        result = self.rejected_replay()
        self.assertEqual((result["unreplayable"], result["errors"]), (0, 1))

    def test_missing_retained_record_does_not_claim_typed_coverage(self):
        path, _ = self.retain_rejected()
        record, = rejection_retention.read_records(self.campaign, rels=[self.rel])
        path.unlink()
        row = rejection_replay_records.replay_record(self.campaign, record)
        self.assertIn("error", row)
        self.assertNotEqual(row.get("replay_status"), "unreplayable")

    def test_retained_record_changed_after_read_stays_error(self):
        path, _ = self.retain_rejected()
        record, = rejection_retention.read_records(self.campaign, rels=[self.rel])
        value = json.loads(path.read_bytes())
        value["findings"][0]["message"] = "changed occurrence"
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")
        row = rejection_replay_records.replay_record(self.campaign, record)
        self.assertIn("error", row)
        self.assertNotEqual(row.get("replay_status"), "unreplayable")

    def test_summary_separates_replayed_unreplayable_and_errors(self):
        base = {"evidence_status": "legacy-v1-unauthenticated", "tool_evidence_status": "configured"}
        rows = [{**base, "would_accept": True},
                {**base, "error": "authority", "replay_status": "unreplayable"},
                {**base, "error": "actual tooling failure"}]
        result = rejection_summary.summarise_rejection_rows(rows, record_issue_count=1)
        self.assertEqual((result["records"], result["eligible"], result["replayed"],
                          result["unreplayable"], result["errors"]), (3, 3, 1, 1, 2))
        self.assertEqual(result["would_accept"], 1)

    def test_unreplayable_json_and_text_are_non_success(self):
        self.retain_rejected()
        for json_output in (True, False):
            args = ["--campaign", str(self.config)]
            if json_output:
                args.append("--json")
            output = io.StringIO()
            with redirect_stdout(output):
                code = rejection_replay.main(args)
            self.assertEqual(code, 1)
            if json_output:
                payload = json.loads(output.getvalue())["rejected"]
                self.assertEqual((payload["errors"], payload["unreplayable"]), (0, 1))
            else:
                for text in ("eligible 1", "replayed 0", "unreplayable 1", "errors 0", "UNREPLAYABLE"):
                    self.assertIn(text, output.getvalue())
                self.assertNotIn("REPLAY ERROR", output.getvalue())

    def test_unreplayable_rendering_is_bounded_and_control_safe(self):
        row = {"rel": "fixture/unsafe\x1b.md", "record_path": "record.json",
               "error": "long\n" + "x" * 1000, "replay_status": "unreplayable",
               "unreplayable_reason": "span-authority-changed"}
        text = rejection_render.render_text({"rows": [row] * 23, "unreplayable": 23}, None)
        self.assertEqual(text.count("UNREPLAYABLE "), rejection_render.ITEM_LIMIT)
        self.assertIn("3 additional unreplayable records omitted", text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("REPLAY ERROR", text)

    def test_accepted_error_and_fallback_lines_name_their_finished_task(self):
        errors = [{"rel": "fixture/one.md", "evidence": "task-row-patches", "task_id": 7, "error": "bad"},
                  {"rel": "fixture/two.md", "evidence": "task-row-patches", "error": "worse"}]
        fallbacks = [{"rel": "fixture/one.md", "evidence": "task-row-patches", "task_id": 7, "error": "stale"}]
        text = rejection_render.render_text({"rows": []}, {"errors": errors, "attempt_fallbacks": fallbacks})
        self.assertIn("ACCEPTED ERROR fixture/one.md [task-row-patches] task 7: bad", text)
        self.assertIn("ACCEPTED ERROR fixture/two.md [task-row-patches]: worse", text)
        self.assertIn("ATTEMPT FALLBACK fixture/one.md [task-row-patches] task 7: stale", text)

    def test_coverage_presentation_is_replaceable_without_machine_field_changes(self):
        self.retain_rejected()
        wording = {"coverage_summary": "COVERAGE {eligible}/{replayed}/{unreplayable}/{errors}",
                   "unreplayable_heading": "HELD RECORDS", "unreplayable_group": "held records",
                   "unreplayable_row": "HELD {rel} {reason}",
                   "span_authority_comparison": "DIFFERENT ASSIGNMENT"}
        with patch.dict(rejection_text.TEXT, wording):
            result = self.rejected_replay()
            rendered = rejection_render.render_text(result, None)
        self.assertIn("COVERAGE 1/0/1/0", rendered)
        self.assertIn("HELD RECORDS", rendered)
        self.assertIn("HELD fixture/sample.md span-authority-changed", rendered)
        row, = result["rows"]
        self.assertEqual(row["comparison_reason"], "DIFFERENT ASSIGNMENT")
        self.assertEqual(row["replay_status"], "unreplayable")
        self.assertEqual(row["unreplayable_reason"], "span-authority-changed")
        self.assertEqual(row["error_stage"], "prelint")
        self.assertEqual(row["error_type"], "PrelintAuthorityError")

    def test_new_retained_evidence_refusal_wording_is_replaceable(self):
        self.retain_rejected()
        record, = rejection_retention.read_records(self.campaign, rels=[self.rel])
        record.pop("record_path")
        with patch.dict(rejection_text.TEXT, {"record_path_missing": "MISSING EVIDENCE LOCATION"}):
            row = rejection_replay_records.replay_record(self.campaign, record)
        self.assertEqual(row["error"], "MISSING EVIDENCE LOCATION")
        self.assertEqual(row["error_stage"], "retained-evidence")
        self.assertNotEqual(row.get("replay_status"), "unreplayable")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.accepted_evidence",
        "kaizen_components.reprose_engine.analysis.rejection_render",
        "kaizen_components.reprose_engine.analysis.rejection_replay",
        "kaizen_components.reprose_engine.analysis.rejection_replay_records",
        "kaizen_components.reprose_engine.analysis.rejection_retention",
        "kaizen_components.reprose_engine.analysis.rejection_summary",
        "kaizen_components.reprose_engine.analysis.rejection_text",
        "kaizen_components.reprose_engine.campaign.completion_catalog",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.campaign.submission",
        "kaizen_components.reprose_engine.database.tasks",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.prelint",
        "kaizen_components.reprose_engine.verification.prose_findings",
    ],
}


if __name__ == "__main__":
    existed = WORK.exists()
    try:
        outcome = unittest.main(exit=False)
    finally:
        if not existed and WORK.exists() and not any(WORK.iterdir()):
            WORK.rmdir()
    raise SystemExit(0 if outcome.result.wasSuccessful() else 1)
