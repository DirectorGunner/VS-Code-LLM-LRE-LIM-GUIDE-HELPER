"""Preserved colon numeric shapes are not repetition; corrupted prose still is."""

import unittest

from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.critical_tokens import _critical_text_findings
from kaizen_components.reprose_engine.verification.filler_checks import (
    _filler_text_findings, _mask_source_preserved_numeric_shapes,
)
from kaizen_components.reprose_engine.verification.verdicts import VerificationPolicy


SOURCE = "Date and time between 0001-01-01 00:00:00.0000000 and 9999-12-31 23:59:59.9999999."
CANDIDATE = ("A date and time falls within a range beginning at 0001-01-01 00:00:00.0000000 "
             "and ending at 9999-12-31 23:59:59.9999999.")


def filler(candidate, source=SOURCE, adjacency=False):
    return _filler_text_findings(candidate, VerificationPolicy(), source=source, span_id="one",
                                 **({"adjacency_text": (source, candidate)} if adjacency else {}))


class TimestampFillerTests(unittest.TestCase):
    def test_exact_retained_timestamp_rewrite_passes_canonical_verification(self):
        document = parse_document((SOURCE + "\n").encode(), "fixture.md")
        span, = document.editable_spans
        verdict = verify_candidate(document.raw, document.rel, [{
            "span_id": span.span_id, "replacement_text": CANDIDATE,
        }], source_sha256=document.source_sha256, required_span_ids=[span.span_id])
        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())

    def test_preserved_timestamps_do_not_create_filler_in_either_projection(self):
        for adjacency in (False, True):
            self.assertEqual(filler(CANDIDATE, adjacency=adjacency), [])

    def test_colon_numeric_shapes_are_generic_and_count_limited(self):
        for token in ("11:11:11", "00:00:00.000000000000", "123:123:123.123123123"):
            with self.subTest(token=token):
                self.assertEqual(_mask_source_preserved_numeric_shapes(token, token), " " * len(token))
                self.assertEqual(_mask_source_preserved_numeric_shapes(token, token + " " + token),
                                 " " * (len(token) + 1) + token)

    def test_bare_numeric_and_boundary_obscured_runs_are_not_masked(self):
        for text in ("00 00 00", "00-00-00", "echo-echo-echo", "echo_echo_echo"):
            with self.subTest(text=text):
                self.assertEqual(_mask_source_preserved_numeric_shapes(text, text), text)
        for text in ("00 00 00", "echo-echo-echo", "echo_echo_echo"):
            for adjacency in (False, True):
                self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(text, adjacency=adjacency)})

    def test_numeric_connector_corruption_remains_critically_rejected(self):
        findings = _critical_text_findings("The three fields contain 00 00 00.",
                                           "The three fields contain 00-00-00.", span_id="one")
        self.assertTrue(findings)

    def test_changed_or_added_timestamp_tokens_remain_critically_rejected(self):
        candidates = (
            CANDIDATE.replace("0001-01-01", "0002-01-01"),
            CANDIDATE.replace("00:00:00", "01:00:00"),
            CANDIDATE.replace(".0000000", ".0000001"),
            CANDIDATE + " Another boundary is 0001-01-01 00:00:00.0000000.",
        )
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                self.assertTrue(_critical_text_findings(SOURCE, candidate, span_id="one"))

    def test_unpreserved_and_duplicate_zero_timestamps_still_trigger_filler(self):
        for source, candidate in (
            ("A distinct source statement.", "00:00:00.0000000"),
            ("00:00:00.0000000", "00:00:00.0000000 00:00:00.0000000"),
        ):
            for adjacency in (False, True):
                self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(candidate, source, adjacency)})

    def test_coordinate_preservation_and_duplicate_guard_are_unchanged(self):
        token = "(0, 0, 0)"
        self.assertEqual(_mask_source_preserved_numeric_shapes(token, token), " " * len(token))
        self.assertEqual(_mask_source_preserved_numeric_shapes(token, token + " " + token),
                         " " * (len(token) + 1) + token)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.filler_checks",
        "kaizen_components.reprose_engine.verification.verdicts",
    ],
}


if __name__ == "__main__":
    unittest.main()
