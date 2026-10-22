"""Canonical content refusals retain exact span targets before full-file assessment."""

from copy import deepcopy
import json
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.coordination.patch_validation import (
    assess_patch_content, validate_patches,
)
from kaizen_components.reprose_engine.runners import file_assessment
from tests.reprose import test_file_assessment as fixture


class ContentRepairTargetTests(fixture.FileAssessmentTests):
    def test_four_noops_among_240_patches_do_not_expand_repair_scope(self):
        source = "The queue supplies readers with stored entries."
        self.prepare("\n\n".join([source] * 240) + "\n")
        packet = self.packet()
        candidate = self.patches(*(["Readers receive stored entries from the queue."] * 240))
        bad_indexes = (1, 75, 150, 238)
        for index in bad_indexes:
            candidate[index]["replacement_text"] = packet["spans"][index]["text"]
        saved = deepcopy((packet, candidate))
        assessment = file_assessment.FileAssessment(self.root, packet)
        with patch.object(file_assessment.prelint, "lint_submission",
                          wraps=file_assessment.prelint.lint_submission) as lint, \
                patch.object(file_assessment.submission, "_verify_prepared_submission",
                             wraps=file_assessment.submission._verify_prepared_submission) as verify:
            rows = assessment.check(candidate)
        self.assertEqual([row["span"]["span_id"] for row in rows],
                         [candidate[index]["span_id"] for index in bad_indexes])
        self.assertEqual(assessment.document_findings, [])
        for row, index in zip(rows, bad_indexes, strict=True):
            finding = next(item for item in row["findings"] if item["code"] == "RUNNER_PATCH_NOOP")
            self.assertEqual(finding["patch_index"], index)
            self.assertEqual(finding["span_id"], candidate[index]["span_id"])
            self.assertEqual(row["previous_replacement"], candidate[index]["replacement_text"])
            self.assertTrue(row["local_assessment"])
        lint.assert_not_called()
        verify.assert_not_called()
        self.assertEqual((packet, candidate), saved)

    def test_empty_whitespace_and_unicode_findings_keep_raw_text_and_target(self):
        values = ("", " leading edge", "trailing edge ", "embedded\nline", "tab\tinside", "new\u03a9token")
        for replacement in values:
            with self.subTest(replacement=repr(replacement)):
                packet = self.packet()
                candidate = self.patches(replacement, fixture.PROPERTY_TAIL)
                saved = deepcopy(candidate)
                _, expected = assess_patch_content(candidate, packet["spans"], error=ValueError)
                assessment = file_assessment.FileAssessment(self.root, packet)
                with patch.object(file_assessment.prelint, "lint_submission",
                                  wraps=file_assessment.prelint.lint_submission) as lint, \
                        patch.object(file_assessment.submission, "_verify_prepared_submission",
                                     wraps=file_assessment.submission._verify_prepared_submission) as verify:
                    rows = assessment.check(candidate)
                self.assertEqual([row["span"]["span_id"] for row in rows], [candidate[0]["span_id"]])
                self.assertEqual(rows[0]["previous_replacement"], replacement)
                self.assertTrue(all(finding in rows[0]["findings"] for finding in expected))
                self.assertEqual(assessment.document_findings, [])
                self.assertEqual(candidate, saved)
                lint.assert_not_called()
                verify.assert_not_called()
                with self.assertRaises(ValueError):
                    validate_patches(candidate, packet["spans"], error=ValueError)

    def test_malformed_complete_shape_refuses_before_content_repair(self):
        valid = self.patches("", fixture.PROPERTY_TAIL)
        variants = []
        for mutate in (
            lambda patch: patch.update(extra="untrusted"),
            lambda patch: patch.pop("replacement_text"),
            lambda patch: patch.update(replacement_text=7),
        ):
            candidate = deepcopy(valid)
            mutate(candidate[1])
            variants.append(candidate)
        assessment = file_assessment.FileAssessment(self.root, self.packet())
        for candidate in variants:
            with self.subTest(candidate=candidate):
                with patch.object(file_assessment.prelint, "lint_submission") as lint, \
                        patch.object(file_assessment.submission, "_verify_prepared_submission") as verify:
                    with self.assertRaises(ValueError):
                        assessment.check(candidate)
                lint.assert_not_called()
                verify.assert_not_called()
                self.assertEqual(assessment.document_findings, [])

    def test_unattributed_canonical_error_retains_whole_file_fallback(self):
        assessment = file_assessment.FileAssessment(self.root, self.packet())
        candidate = self.patches(fixture.PROPERTY_PREFIX, fixture.PROPERTY_TAIL)
        with patch.object(file_assessment.prelint, "lint_submission",
                          side_effect=file_assessment.prelint.PrelintError("unattributed failure")):
            rows = assessment.check(candidate)
        self.assertEqual([row["span"]["span_id"] for row in rows],
                         [row["span_id"] for row in candidate])
        self.assertEqual(assessment.document_findings,
                         [{"code": "LOCAL_SUBMISSION_INVALID", "message": "unattributed failure"}])

    def test_file_loop_repairs_only_noop_then_runs_both_canonical_checks(self):
        self.prepare(fixture.PROPERTY_SOURCE + "\nThe cache remains available while readers request another item.\n")
        packet = self.packet()
        fixed = self.patches(fixture.PROPERTY_PREFIX, fixture.PROPERTY_TAIL,
                             "Readers retrieve further items from the available cache.")
        candidate = deepcopy(fixed)
        candidate[0]["replacement_text"] = packet["spans"][0]["text"]
        saved = deepcopy((packet, candidate, fixed))
        runner = self.runner()
        runner._call = Mock(side_effect=[(deepcopy(candidate), {}), ([deepcopy(fixed[0])], {})])
        report = Mock()
        with patch.object(file_assessment.prelint, "lint_submission",
                          wraps=file_assessment.prelint.lint_submission) as lint, \
                patch.object(file_assessment.submission, "_verify_prepared_submission",
                             wraps=file_assessment.submission._verify_prepared_submission) as verify:
            result, totals = runner._solve_by_file(packet, "fixture", report)
        self.assertEqual(result, fixed)
        self.assertEqual(totals["unresolved_spans"], 0)
        self.assertEqual(runner._call.call_count, 2)
        self.assertEqual([call.args[0] for call in report.call_args_list], [2, 3])
        lint.assert_called_once()
        verify.assert_called_once()
        self.assertEqual(lint.call_args.args[1], fixed)
        self.assertEqual(verify.call_args.args[2], fixed)
        repair_prompt = runner._call.call_args_list[1].args[0]
        self.assertIn("RUNNER_PATCH_NOOP", repair_prompt)
        self.assertNotIn("WHOLE-FILE REPAIR FALLBACK", repair_prompt)
        for clean in fixed[1:]:
            self.assertNotIn(clean["span_id"], repair_prompt)
        encode = lambda rows: json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertEqual(encode(result[1:]), encode(saved[1][1:]))
        self.assertEqual((packet, candidate, fixed), saved)

    def test_unrepaired_content_never_becomes_locally_accepted(self):
        packet = self.packet()
        candidate = self.patches(packet["spans"][0]["text"], fixture.PROPERTY_TAIL)
        runner = self.runner()
        runner.args.max_repairs = 0
        runner._call = Mock(return_value=(deepcopy(candidate), {}))
        with patch.object(file_assessment.prelint, "lint_submission") as lint, \
                patch.object(file_assessment.submission, "_verify_prepared_submission") as verify:
            result, totals = runner._solve_by_file(packet, "fixture", Mock())
        self.assertEqual(totals["unresolved_spans"], 1)
        lint.assert_not_called()
        verify.assert_not_called()
        with self.assertRaises(ValueError):
            validate_patches(result, packet["spans"], error=ValueError)


def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(
        ContentRepairTargetTests(name) for name in ContentRepairTargetTests.__dict__
        if name.startswith("test_")
    )


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.patch_validation",
        "kaizen_components.reprose_engine.runners.file_assessment",
    ],
}
