"""Recognize complete value-description clauses without waiving table code."""

import unittest

from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.verification import markdown_fidelity as fidelity
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


SOURCE = "DepthOfFieldFocalDistance at 0 now disables DOF instead of DepthOfFieldFstop at 0."
CANDIDATE = "DepthOfFieldFocalDistance, at 0, now causes DOF to disable rather than DepthOfFieldFstop at 0."


class TableValueClauseTests(unittest.TestCase):
    def signature(self, cell, left="FocalDistanceDisablesDOF"):
        return fidelity._table_overflow_technical_signature(f"| {left} | {cell} |")

    def pattern(self):
        pattern = getattr(fidelity, "_TABLE_VALUE_CLAUSE_PROSE_RE", None)
        self.assertIsNotNone(pattern)
        return pattern

    def test_exact_retained_clause_has_no_overflow_signature(self):
        self.assertEqual(self.signature(SOURCE), ())
        self.assertEqual(self.signature(CANDIDATE), ())
        self.assertEqual(fidelity._malformed_markdown_fidelity_findings(
            f"| FocalDistanceDisablesDOF | {SOURCE} |",
            f"| FocalDistanceDisablesDOF | {CANDIDATE} |",
        ), [])

    def test_exact_retained_rewrite_passes_canonical_verifier(self):
        source = f"| Name | Description |\n| --- | --- |\n| FocalDistanceDisablesDOF | {SOURCE} |\n"
        document = parse_document(source.encode(), "fixture.md")
        span = next(span for span in document.editable_spans if span.text == SOURCE)
        verdict = verify_candidate(
            document.raw, document.rel,
            [{"span_id": span.span_id, "replacement_text": CANDIDATE}],
            source_sha256=document.source_sha256, required_span_ids=[span.span_id],
        )
        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())

    def test_identifiers_numbers_and_lowercase_verb_are_parameterized(self):
        for cell in (
            "FocusDistance, at -1.25, now causes BlurEffect to stop rather than ApertureScale at +2.",
            "render_scale, at 25, now causes ACTIVE_MODE to begin rather than otherSetting at 1.5.",
        ):
            with self.subTest(cell=cell):
                self.assertEqual(self.signature(cell, "DifferentSetting"), ())

    def test_horizontal_whitespace_only(self):
        self.assertEqual(self.signature("\t" + CANDIDATE.replace(" ", "\t ") + "\t"), ())
        for separator in ("\n", "\r", "\v", "\f", "\u00a0", "\u2028"):
            with self.subTest(separator=repr(separator)):
                self.assertIsNone(self.pattern().fullmatch(CANDIDATE.replace(" ", separator, 1)))

    def test_complete_cell_and_exact_grammatical_joiners_are_required(self):
        for cell in (
            CANDIDATE[:-1], CANDIDATE + " More prose.", CANDIDATE + " + Value",
            CANDIDATE.replace(", at", ", At"), CANDIDATE.replace("now causes", "now calls"),
            CANDIDATE.replace(" to disable ", " to Disable "),
            CANDIDATE.replace("rather than", "instead of"),
            CANDIDATE.replace("0, now", "0 + Value, now"),
        ):
            with self.subTest(cell=cell):
                self.assertTrue(self.signature(cell))

    def test_simple_lowercase_words_do_not_gain_technical_clause_exemption(self):
        for name in ("DepthOfFieldFocalDistance", "DOF", "DepthOfFieldFstop"):
            with self.subTest(name=name):
                self.assertTrue(self.signature(CANDIDATE.replace(name, "ordinary")))

    def test_at_named_cpp_operands_and_calls_stay_guarded(self):
        for cell in ("Value, at", "Value, at + 0", "Value, at(0)", "Value, Result",
                     "DepthOfFieldFocalDistance, at 0", "DepthOfFieldFocalDistance, at 0, now"):
            with self.subTest(cell=cell):
                self.assertTrue(self.signature(cell, "MaskA"))
                findings = fidelity._malformed_markdown_fidelity_findings(
                    f"| MaskA | {cell} |", f"| MaskB | {cell} |",
                )
                self.assertIn("FID_TABLE_TECHNICAL_EXPRESSION_DRIFT", {row.code for row in findings})

    def test_neighboring_qualifying_cell_does_not_exempt_real_expression(self):
        source = f"| MaskA | Value, at | {CANDIDATE} |"
        self.assertEqual(fidelity._table_overflow_technical_signature(source),
                         (("comma", "MaskA | Value, at"),))

    def test_group_and_ternary_expression_families_are_unchanged(self):
        for expression in ("(MaskA | MaskB)", "Flag ? MaskA | MaskB : Other"):
            source = f"| {expression} | {CANDIDATE} |"
            with self.subTest(expression=expression):
                self.assertTrue(fidelity._table_overflow_technical_signature(source))
                findings = fidelity._malformed_markdown_fidelity_findings(source, source.replace("MaskA", "MaskC"))
                self.assertIn("FID_TABLE_TECHNICAL_EXPRESSION_DRIFT", {row.code for row in findings})

    def test_quotes_code_and_markup_are_not_normalized_into_prose(self):
        for wrapper in ('"{}"', "'{}'", "`{}`", "**{}**", "<b>{}</b>"):
            with self.subTest(wrapper=wrapper):
                self.assertIsNone(self.pattern().fullmatch(wrapper.format(CANDIDATE)))
        for value in (CANDIDATE.replace("DOF", "`DOF`"), CANDIDATE.replace("DOF", "**DOF**"),
                      CANDIDATE.replace("DOF", "[DOF](target)"), CANDIDATE.replace("DOF", "DOF()")):
            self.assertIsNone(self.pattern().fullmatch(value))

    def test_token_and_numeric_changes_remain_rejected_independently(self):
        source = f"| Name | Description |\n| --- | --- |\n| FocalDistanceDisablesDOF | {SOURCE} |\n"
        document = parse_document(source.encode(), "fixture.md")
        span = next(span for span in document.editable_spans if span.text == SOURCE)
        for candidate in (CANDIDATE.replace("DepthOfFieldFocalDistance", "FocusDistance"),
                          CANDIDATE.replace("DOF", "BlurEffect"),
                          CANDIDATE.replace("DepthOfFieldFstop", "ApertureScale"),
                          CANDIDATE.replace("at 0,", "at 1,")):
            with self.subTest(candidate=candidate):
                self.assertEqual(self.signature(candidate), ())
                delta = critical_token_delta(SOURCE, candidate)
                self.assertTrue(delta["lost"] or delta["added"])
                verdict = verify_candidate(
                    document.raw, document.rel,
                    [{"span_id": span.span_id, "replacement_text": candidate}],
                    source_sha256=document.source_sha256, required_span_ids=[span.span_id],
                )
                self.assertFalse(verdict.deterministic_ok, verdict.to_dict())

    def test_left_api_identity_remains_protected(self):
        source = f"| FocalDistanceDisablesDOF | {SOURCE} |"
        candidate = f"| DifferentSetting | {CANDIDATE} |"
        self.assertEqual(fidelity._table_overflow_technical_signature(candidate), ())
        self.assertTrue(critical_token_delta(source, candidate)["lost"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.markdown_fidelity",
    ],
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
