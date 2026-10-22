"""Full-unit punctuation rejection reaches prelint and final verification."""

import unittest

from kaizen_components.reprose_engine.analysis.accepted_evidence import reconstruct_patches
from kaizen_components.reprose_engine.analysis.rejection_retention import rejection_envelope
from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification import prelint
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate


LINK = "[MemoryWriter](https://example.test/api)"


def check(source, candidate):
    document = parse_document(source.encode(), "fixture.md")
    required = _required_narrative_spans(document)
    prepared = PreparedSource(document.rel, document.raw, document.source_sha256, document, required)
    patches = reconstruct_patches(prepared, candidate.encode())
    assert render_document(document, {row["span_id"]: row["replacement_text"] for row in patches}) == candidate.encode()
    lint = prelint.lint_submission(prepared, patches)
    verified = verify_candidate(document.raw, document.rel, patches,
                                source_sha256=document.source_sha256,
                                required_span_ids=[span.span_id for span in required])
    return lint, verified


class PunctuationSubmissionTests(unittest.TestCase):
    def test_punctuation_repair_receives_structural_guidance(self):
        finding = {"code": "UNMATCHED_PROSE_PARENTHESIS", "candidate_offsets": [24]}
        envelope = rejection_envelope(stage="prelint", patches=[], findings=[finding])
        self.assertEqual(envelope["findings"], [finding])
        self.assertEqual([row["family"] for row in envelope["guidance"]], ["structure"])

    def test_removed_opening_before_link_rejects_at_both_gates(self):
        source = f"Names are written as table identifiers (same as {LINK}).\n"
        candidate = f"Writes names as table identifiers, matching {LINK}).\n"
        lint, verified = check(source, candidate)
        rows = [row for row in lint["warnings"] if row["code"] == "UNMATCHED_PROSE_PARENTHESIS"]
        self.assertEqual(len(rows), 1, lint)
        self.assertEqual(rows[0]["source_raw"], source.rstrip("\n"))
        self.assertEqual(rows[0]["candidate_raw"], candidate.rstrip("\n"))
        self.assertIn("MD_UNMATCHED_PROSE_PARENTHESIS", verified.blocking_codes)
        expected_offsets = [candidate.rindex(")")]
        self.assertEqual(rows[0]["new_unmatched_closings"], expected_offsets)
        final = next(row for row in verified.blocking if row.code == "MD_UNMATCHED_PROSE_PARENTHESIS")
        self.assertEqual(final.details["punctuation"]["new_unmatched_closings"], expected_offsets)
        self.assertEqual(final.details["candidate_raw"], candidate.rstrip("\n"))

    def test_unassessed_punctuation_is_retained_without_waiving_semantic_review(self):
        source = "The cached value (continued explanation.\n"
        candidate = "A cached value (continued explanation.\n"
        lint, verified = check(source, candidate)
        notes = [row for row in lint["notes"] if row["code"] == "PUNCTUATION_UNASSESSED"]
        self.assertEqual(len(notes), 1, lint)
        self.assertFalse(notes[0]["assessed"])
        self.assertEqual(notes[0]["reason"], "source_unbalanced")
        final = [row for row in verified.review if row.code == "MD_PUNCTUATION_UNASSESSED"]
        self.assertEqual(len(final), 1, verified.to_dict())
        self.assertFalse(final[0].blocking)
        self.assertEqual(final[0].details["punctuation"], {
            key: value for key, value in notes[0].items()
            if key in ("assessed", "reason", "blocking", "new_unmatched_closings", "source", "candidate")
        })
        self.assertIn("SEM_REVIEW_REQUIRED", {row.code for row in verified.review})
        self.assertTrue(verified.requires_semantic_review)

    def test_balanced_rephrase_does_not_receive_punctuation_rejection(self):
        source = f"Names are written as table identifiers (same as {LINK}).\n"
        candidate = f"Writes names as table identifiers (matching {LINK}).\n"
        lint, verified = check(source, candidate)
        self.assertNotIn("UNMATCHED_PROSE_PARENTHESIS", {row["code"] for row in lint["warnings"]})
        self.assertNotIn("MD_UNMATCHED_PROSE_PARENTHESIS", verified.blocking_codes)

    def test_identical_optional_patch_does_not_create_review_requirement(self):
        source = b"The cached value (continued explanation.\n"
        document = parse_document(source, "fixture.md")
        patches = [{"span_id": span.span_id, "replacement_text": span.text}
                   for span in document.spans if span.kind == "prose"]
        self.assertTrue(patches)
        unchanged = verify_candidate(source, document.rel, [],
                                     source_sha256=document.source_sha256)
        patched = verify_candidate(source, document.rel, patches,
                                   source_sha256=document.source_sha256)
        self.assertEqual(patched.rendered_bytes, unchanged.rendered_bytes)
        self.assertEqual(patched.changed_span_ids, ())
        self.assertEqual(patched.verdict, unchanged.verdict)
        self.assertFalse(patched.requires_semantic_review)

    def test_link_label_can_close_parenthesis_opened_in_prose(self):
        source = "Read the description (see [the topic)](https://example.test/api).\n"
        candidate = "Consult the description (see [the topic)](https://example.test/api).\n"
        lint, verified = check(source, candidate)
        self.assertNotIn("UNMATCHED_PROSE_PARENTHESIS", {row["code"] for row in lint["warnings"]})
        self.assertNotIn("MD_UNMATCHED_PROSE_PARENTHESIS", verified.blocking_codes)

    def test_separate_paragraph_does_not_supply_missing_opening(self):
        source = "The reader (when active) loads the item.\n\nThe writer stores each item.\n"
        candidate = "The active reader) loads the item.\n\n(The writer stores every item.\n"
        lint, verified = check(source, candidate)
        self.assertIn("UNMATCHED_PROSE_PARENTHESIS", {row["code"] for row in lint["warnings"]})
        self.assertIn("MD_UNMATCHED_PROSE_PARENTHESIS", verified.blocking_codes)

    def test_literal_close_in_inline_code_is_not_prose_damage(self):
        source = "The closing token is `)` and is emitted at the end.\n"
        candidate = "Emit the closing token `)` at the end.\n"
        lint, verified = check(source, candidate)
        self.assertNotIn("UNMATCHED_PROSE_PARENTHESIS", {row["code"] for row in lint["warnings"]})
        self.assertNotIn("MD_UNMATCHED_PROSE_PARENTHESIS", verified.blocking_codes)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.accepted_evidence",
        "kaizen_components.reprose_engine.analysis.rejection_retention",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.prelint",
    ],
}


if __name__ == "__main__":
    unittest.main()
