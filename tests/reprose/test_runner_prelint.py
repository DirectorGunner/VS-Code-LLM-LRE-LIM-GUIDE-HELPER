"""Local repair checks and the managed gate leave meaning to the whole-file verifier's review findings."""

import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.coordination.claim_allocation import _prelint_evidence
from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine import authoring
from kaizen_components.reprose_engine.runners.authoring_contract import defects, page_run_words
from kaizen_components.reprose_engine.verification import meaning_checks
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate


class RunnerPrelintTests(unittest.TestCase):
    def test_local_fragment_does_not_run_incomplete_negation_comparison(self):
        span = {"span_id": "example", "text": "Do not read or write the input."}
        patches = [{"span_id": "example", "replacement_text": "Do not write or read the input."}]
        with patch.object(meaning_checks, "negation_findings", wraps=meaning_checks.negation_findings) as checker:
            defects([span], patches)
        self.assertEqual(checker.call_count, 0)

    def test_managed_gate_leaves_a_negation_loss_to_the_verifier_as_a_review_finding(self):
        document = parse_document(b"Do not read the buffer.\n", "fixture.md")
        required = _required_narrative_spans(document)
        self.assertEqual(len(required), 1)
        prepared = PreparedSource(document.rel, document.raw, document.source_sha256, document, required)
        patches = [{"span_id": required[0].span_id, "replacement_text": "Read the buffer."}]
        self.assertEqual(_prelint_evidence(prepared, patches), ([], []))
        result = verify_candidate(prepared.source_raw, prepared.rel, patches, source_sha256=prepared.source_sha256,
                                  document=document, required_span_ids=[required[0].span_id])
        self.assertTrue(result.deterministic_ok)
        self.assertIn("NEGATION_CHANGED", [item.code for item in result.review])

    def test_local_shape_checks_stay_and_modality_is_left_to_review(self):
        span = {"span_id": "example", "text": "You must read the buffer."}
        rows = defects([span], [{"span_id": "example", "replacement_text": ""}])
        self.assertIn("LOCAL_EMPTY", {row["code"] for item in rows for row in item["findings"]})
        self.assertEqual(defects([span], [{"span_id": "example", "replacement_text": "Try the buffer."}]), [])

    def test_the_local_run_is_measured_at_the_page_limit_from_the_contract(self):
        limit = authoring.author_contract()["thresholds"]["verbatim_run_words"]
        self.assertEqual(page_run_words(), limit)
        words = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet",
                 "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango"][:limit]
        span = {"span_id": "example", "text": "Only " + " ".join(words) + " stay valid."}
        shared = [{"span_id": "example", "replacement_text": "Keep " + " ".join(words) + " valid."}]
        self.assertIn("VERBATIM_RUN", {row["code"] for item in defects([span], shared) for row in item["findings"]})
        shorter = [{"span_id": "example", "replacement_text": "Keep " + " ".join(words[:-1]) + " ready."}]
        self.assertEqual(defects([span], shorter), [])
        with patch.object(authoring, "author_contract", return_value={"thresholds": {}}):
            with self.assertRaises(authoring.ParameterError):
                page_run_words()

    def test_two_spans_of_one_unit_count_as_one_run_across_punctuation_alone(self):
        limit = page_run_words()
        words = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet",
                 "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango"][:limit]
        head, tail = " ".join(words[:7]), " ".join(words[7:])
        spans = [{"span_id": "s1", "text": head}, {"span_id": "s2", "text": tail}]
        patches = [{"span_id": "s1", "replacement_text": "Keep " + head},
                   {"span_id": "s2", "replacement_text": tail + " now"}]
        def unit(gap):
            return [{"unit_id": "unit-0-1", "parts": [
                {"kind": "editable", "span_id": "s1", "text": head, "allow_unchanged": False},
                {"kind": "immutable", "text": gap},
                {"kind": "editable", "span_id": "s2", "text": tail, "allow_unchanged": False}]}]
        joined = {row["code"] for item in defects(spans, patches, unit(", ")) for row in item["findings"]}
        self.assertIn("VERBATIM_RUN", joined)
        self.assertEqual(defects(spans, patches, unit(" `INDEX_NONE` is kept ")), [])
        self.assertEqual(defects(spans, patches), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.authoring",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.coordination.claim_allocation",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.runners.authoring_contract",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.meaning_checks",
    ],
}


if __name__ == "__main__":
    unittest.main()
