"""Retain pristine simple indices without changing other filler boundaries."""

import unittest
from dataclasses import replace

from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.markdown.document_model import PatchError
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.filler_checks import _filler_text_findings
from kaizen_components.reprose_engine.verification.prose_units import _logical_prose_units
from kaizen_components.reprose_engine.verification.verdicts import VerificationPolicy, _SpanView


CAD_SOURCE = (
    "Index of the 3 vertices of each triangle in the local VertexIndices "
    "i.e. Triangle(a,b,c) use VertexIndices[a], VertexIndices[b], VertexIndices[c]"
)
CAD_REWRITE = (
    "For every triangle, its 3 vertices are indexed locally by VertexIndices; "
    "Triangle(a,b,c) uses VertexIndices"
)
ADJACENCY_CODES = {"FID_REPEATED_WORD_RUN", "FID_REPEATED_PHRASE_CYCLE"}


def filler(unit):
    return _filler_text_findings(
        unit["candidate_prose"], VerificationPolicy(), source=unit["source_prose"],
        span_id=unit["span_ids"][0], span_ids=unit["span_ids"],
        line_index=unit["line_index"], cell_index=unit["cell_index"],
        **({"adjacency_text": unit["filler_text"]} if "filler_text" in unit else {}),
    )


def split_unit(gaps, replacements=None):
    """Source-bound spans isolate gap semantics independently of eligibility."""
    source = ""
    spans = []
    for index in range(len(gaps) + 1):
        text = f"original prose section {index}"
        start = len(source)
        source += text
        spans.append(_SpanView(str(index), "prose", start, len(source), text, 1, None))
        if index < len(gaps):
            source += gaps[index]
    patches = {span.span_id: "echo" for span in spans}
    if replacements is not None:
        patches = dict(zip((span.span_id for span in spans), replacements, strict=True))
    unit, = _logical_prose_units(spans, patches, source)
    return source, spans, patches, unit


class FillerBoundaryTests(unittest.TestCase):
    def test_exact_cad_chain_passes_full_verifier(self):
        source = "| Name | Type | Description |\n| --- | --- | --- |\n| TrianglesVerticesIndex | TArray< int32 > | " + CAD_SOURCE + " |\n"
        document = parse_document(source.encode(), "fixture.md")
        span = next(span for span in document.editable_spans if "Index of the 3" in span.text)
        self.assertTrue(span.text.endswith("use VertexIndices"))
        patches = [{"span_id": span.span_id, "replacement_text": CAD_REWRITE}]
        verdict = verify_candidate(document.raw, document.rel, patches,
                                   source_sha256=document.source_sha256,
                                   required_span_ids=[span.span_id])
        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())
        self.assertIn(b"VertexIndices[a], VertexIndices[b], VertexIndices[c]", verdict.rendered_bytes)

    def test_immutable_visible_subscripts_do_not_manufacture_a_word_run(self):
        _, _, _, unit = split_unit(("[a], ", "[b], "))
        self.assertEqual([row for row in filler(unit) if row.code in ADJACENCY_CODES], [])

    def test_exact_cad_missing_triangle_still_fails_critical_token_guard(self):
        source = "| Name | Description |\n| --- | --- |\n| Mesh | " + CAD_SOURCE + " |\n"
        document = parse_document(source.encode(), "fixture.md")
        span = next(span for span in document.editable_spans if "Index of the 3" in span.text)
        patches = [{"span_id": span.span_id,
                    "replacement_text": CAD_REWRITE.replace("Triangle(a,b,c) uses", "uses")}]
        verdict = verify_candidate(document.raw, document.rel, patches,
                                   source_sha256=document.source_sha256,
                                   required_span_ids=[span.span_id])
        self.assertFalse(verdict.deterministic_ok)
        self.assertTrue(any(finding.code == "FID_CRITICAL_TOKEN_LOST" and "Triangle" in str(finding.details)
                            for finding in verdict.blocking), verdict.to_dict())

    def test_other_immutable_gaps_keep_existing_word_run_checks(self):
        for gap in (" `different` ", "[a+b]", "[a](target)", "[a][reference]",
                    "[a][reference target]", "[a][b]", "`[a]`"):
            with self.subTest(gap=gap):
                _, _, _, unit = split_unit((gap, gap))
                self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(unit)})

    def test_other_immutable_code_keeps_existing_phrase_cycle_checks(self):
        _, _, _, unit = split_unit((" `first` ",), ("fresh explanation", "fresh explanation"))
        self.assertIn("FID_REPEATED_PHRASE_CYCLE", {row.code for row in filler(unit)})

    def test_varied_identifier_and_numeric_indices_remain_visible(self):
        for gaps in (("[i], ", "[j], "), ("[0], ", "[123], "),
                     ("[Row_1], ", "[Column_2], ")):
            with self.subTest(gaps=gaps):
                _, _, _, unit = split_unit(gaps)
                self.assertEqual([row for row in filler(unit) if row.code in ADJACENCY_CODES], [])

    def test_same_word_index_cannot_hide_a_real_visible_run(self):
        _, _, _, unit = split_unit(("[echo]", "[echo]"))
        self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(unit)})

    def test_index_words_participate_in_real_repeated_phrase_cycles(self):
        _, _, _, unit = split_unit(("[explanation] ", "[explanation] "),
                                  ("fresh", "fresh", "fresh"))
        self.assertIn("FID_REPEATED_PHRASE_CYCLE", {row.code for row in filler(unit)})

    def test_punctuation_formatting_tags_and_comments_do_not_hide_word_runs(self):
        for gap in (", ", "**", "_", "<em></em>", "<!-- internal -->", "&nbsp;"):
            with self.subTest(gap=gap):
                _, _, _, unit = split_unit((gap, gap))
                self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(unit)})

    def test_link_destination_and_reference_identity_do_not_hide_word_runs(self):
        for source in (
            "[first prose](target) second prose third prose",
            "[first prose][reference] second prose third prose",
        ):
            pieces = ("first prose", "second prose", "third prose")
            spans = [_SpanView(str(index), "prose", source.index(piece),
                               source.index(piece) + len(piece), piece, 1, None)
                     for index, piece in enumerate(pieces)]
            unit, = _logical_prose_units(spans, {span.span_id: "echo" for span in spans}, source)
            self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(unit)})

    def test_cross_formatting_phrase_cycle_and_shadow_runs_still_block(self):
        for replacements, code in (
            (("fresh explanation", "fresh explanation"), "FID_REPEATED_PHRASE_CYCLE"),
            (("echo-echo", "echo"), "FID_REPEATED_WORD_RUN"),
            (("echo echo", "ehco echo"), "FID_REPEATED_WORD_RUN"),
        ):
            with self.subTest(replacements=replacements):
                _, _, _, unit = split_unit(("<b></b>",), replacements)
                self.assertIn(code, {row.code for row in filler(unit)})

    def test_repetition_after_an_index_still_blocks_with_unit_attribution(self):
        _, _, _, unit = split_unit(("[a]", "**"), ("unique", "echo echo", "echo"))
        finding = next(row for row in filler(unit) if row.code == "FID_REPEATED_WORD_RUN")
        self.assertEqual(finding.span_id, "0")
        self.assertEqual(finding.details["span_ids"], ["0", "1", "2"])

    def test_whole_unit_low_diversity_is_not_split_by_immutable_words(self):
        _, _, _, unit = split_unit(tuple(f"[index{index}] " for index in range(15)))
        findings = filler(unit)
        self.assertIn("FID_LOW_DIVERSITY_FILLER", {row.code for row in findings})
        self.assertEqual([row for row in findings if row.code in ADJACENCY_CODES], [])

    def test_unmatched_span_text_cannot_authorize_boundaries(self):
        source, spans, patches, _ = split_unit(("[a]", "[b]"))
        spans[0] = replace(spans[0], text="not the pristine source")
        unit, = _logical_prose_units(spans, patches, source)
        self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in filler(unit)})

    def test_inputs_and_full_unit_text_are_not_mutated(self):
        source, spans, patches, unit = split_unit(("[a]", "[b]"))
        original_patches = dict(patches)
        self.assertEqual(unit["source_raw"], source)
        self.assertEqual(unit["candidate_raw"], "echo[a]echo[b]echo")
        self.assertEqual(unit["candidate_prose"], "echo echo echo")
        filler(unit)
        self.assertEqual(patches, original_patches)
        self.assertEqual([span.text for span in spans], [f"original prose section {index}" for index in range(3)])

    def test_single_span_model_introduced_repetition_still_blocks(self):
        findings = _filler_text_findings("echo echo echo", VerificationPolicy(),
                                        source="A short source sentence.", span_id="one")
        self.assertIn("FID_REPEATED_WORD_RUN", {row.code for row in findings})

    def test_immutable_index_and_inline_code_remain_unpatchable(self):
        source = "Detailed explanation of VertexIndices[a], followed by `literal words`.\n"
        document = parse_document(source.encode(), "fixture.md")
        for fragment in ("[a]", "`literal words`"):
            start = source.index(fragment)
            spans = [span for span in document.spans
                     if span.start < start + len(fragment) and span.end > start]
            self.assertTrue(spans)
            for span in spans:
                with self.subTest(fragment=fragment, span=span.span_id), self.assertRaises(PatchError):
                    render_document(document, {span.span_id: ""})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.markdown.document_model",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.filler_checks",
        "kaizen_components.reprose_engine.verification.prose_units",
        "kaizen_components.reprose_engine.verification.verdicts",
    ],
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
