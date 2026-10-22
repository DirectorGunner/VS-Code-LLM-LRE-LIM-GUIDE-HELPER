"""Semantic unit checks retain protected identity and classification scope."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification import meaning_checks, prelint
from kaizen_components.reprose_engine.verification.semantic_scope import equivalent_coordinated_scope


SOURCE = (
    "Treat every identifier (class/struct/enum/function/macro name, template parameter, "
    "namespace, header path, UPROPERTY/UFUNCTION specifier) as an exact reference fact"
    " - do not invent or paraphrase API names or signatures."
)
CANDIDATES = (
    "Regard each identifier (header path, namespace, template parameter, "
    "class/struct/enum/function/macro name, UPROPERTY/UFUNCTION specifier) is an exact "
    "reference fact, so do not paraphrase or invent API names or signatures.",
    "An identifier of any kind (a class/struct/enum/function/macro name, a template parameter, "
    "a namespace, a header path, a UPROPERTY/UFUNCTION specifier) qualifies as an exact "
    "reference fact, so do not paraphrase or invent API names or signatures.",
)


def codes(source, candidate):
    """Every code of the span lint: a negation difference is a note, never a warning."""

    found = prelint.lint_span(source, candidate, include_fidelity=False)
    return {row["code"] for row in found["warnings"] + found["notes"]}


def submission(source, candidate):
    document = parse_document(source.encode(), "fixture.md")
    candidate_document = parse_document(candidate.encode(), "fixture.md")
    required = _required_narrative_spans(document)
    candidate_spans = _required_narrative_spans(candidate_document)
    if len(required) != len(candidate_spans):
        raise AssertionError("fixture changed source ownership")
    patches = [{"span_id": left.span_id, "replacement_text": right.text}
               for left, right in zip(required, candidate_spans, strict=True)]
    rendered = render_document(document, {row["span_id"]: row["replacement_text"] for row in patches})
    if rendered != candidate.encode():
        raise AssertionError(f"fixture must preserve every immutable source atom: {rendered!r} != {candidate.encode()!r}")
    prepared = PreparedSource(document.rel, document.raw, document.source_sha256, document, required)
    return prepared, patches


class SemanticUnitTests(unittest.TestCase):
    def test_both_classification_recasts_preserve_prohibition(self):
        for candidate in CANDIDATES:
            with self.subTest(candidate=candidate):
                self.assertTrue(equivalent_coordinated_scope(SOURCE, candidate))
                self.assertNotIn("NEGATION_CHANGED", codes(SOURCE, candidate))

    def test_classification_is_not_specific_to_reference_identifiers(self):
        source = "Treat each connection (a socket, a stream) as an opaque handle - do not close or reset it."
        candidate = "A connection of any kind (stream, socket) qualifies as an opaque handle, so do not reset or close it."
        self.assertTrue(equivalent_coordinated_scope(source, candidate))
        self.assertNotIn("NEGATION_CHANGED", codes(source, candidate))

    def test_classification_recast_requires_all_members_and_same_property(self):
        for candidate in (
            CANDIDATES[0].replace("identifier", "parameter", 1),
            CANDIDATES[0].replace("exact reference fact", "approximate reference fact"),
            CANDIDATES[0].replace("header path, ", ""),
            CANDIDATES[0].replace("header path", "folder path"),
            CANDIDATES[0].replace("namespace,", "namespace, namespace,"),
            CANDIDATES[0].replace("each identifier", "some identifier"),
        ):
            with self.subTest(candidate=candidate):
                self.assertFalse(equivalent_coordinated_scope(SOURCE, candidate))
                self.assertIn("NEGATION_CHANGED", codes(SOURCE, candidate))

    def test_changed_prohibited_object_or_subject_is_not_an_equivalent_scope(self):
        for candidate in (
            CANDIDATES[0].replace("API names or signatures", "API aliases or signatures"),
            CANDIDATES[0].replace("API names", "Api names"),
            CANDIDATES[0].replace("so do not", "so writers do not"),
            CANDIDATES[0].replace("so do not", "so you may not"),
            "For readers, " + CANDIDATES[0],
            "If configured, " + CANDIDATES[0],
        ):
            with self.subTest(candidate=candidate):
                self.assertFalse(equivalent_coordinated_scope(SOURCE, candidate))
                self.assertIn("NEGATION_CHANGED", codes(SOURCE, candidate))

    def test_context_conditions_and_addressees_are_not_ignored(self):
        for source, candidate in (
            ("If stale - do not read or write the buffer.", "If fresh, so do not write or read the buffer."),
            ("For readers - do not read or write the buffer.", "For writers, so do not write or read the buffer."),
            ("The buffer is shared - do not read or write it.", "The buffer is private, so do not write or read it."),
        ):
            with self.subTest(source=source):
                self.assertFalse(equivalent_coordinated_scope(source, candidate))
                self.assertIn("NEGATION_CHANGED", codes(source, candidate))

    def test_classification_does_not_clear_action_compounds_or_negation_loss(self):
        for separator in ("-", "'", "\u2019", "\u2010", "\u2011"):
            source = SOURCE.replace("paraphrase API", "paraphrase" + separator + "back API")
            candidate = CANDIDATES[0].replace("invent API", "invent" + separator + "back API")
            with self.subTest(separator=separator):
                self.assertFalse(equivalent_coordinated_scope(source, candidate))
        self.assertIn("NEGATION_CHANGED", codes(SOURCE, CANDIDATES[0].replace("do not", "do")))

    def test_submission_compares_full_classification_once_across_protected_atoms(self):
        source = ("Treat each connection (a local socket, a remote stream) as an opaque handle"
                  " - do not close or reset `state`; preserve the output.")
        candidate = ("A connection of any kind (a remote stream, a local socket) qualifies as an opaque handle"
                     ", so do not reset or close `state`; preserve the output.")
        prepared, patches = submission(source + "\n", candidate + "\n")
        self.assertGreater(len(patches), 1)
        with patch.object(meaning_checks, "negation_findings", wraps=meaning_checks.negation_findings) as checker:
            result = prelint.lint_submission(prepared, patches)
        self.assertEqual(checker.call_count, 1)
        self.assertEqual(checker.call_args.args, (source, candidate))
        self.assertNotIn("NEGATION_CHANGED", {row["code"] for row in result["warnings"] + result["notes"]})

    def test_gotcha_classification_recasts_use_actual_source_owned_units(self):
        for candidate in CANDIDATES:
            with self.subTest(candidate=candidate):
                prepared, patches = submission("- " + SOURCE + "\n", "- " + candidate + "\n")
                self.assertGreater(len(patches), 1)
                with patch.object(meaning_checks, "negation_findings",
                                  wraps=meaning_checks.negation_findings) as checker:
                    result = prelint.lint_submission(prepared, patches)
                self.assertEqual(checker.call_args.args, (SOURCE, candidate))
                self.assertEqual(checker.call_count, 1)
                self.assertNotIn("NEGATION_CHANGED", {row["code"] for row in result["warnings"] + result["notes"]})

    def test_submission_retains_raw_unit_evidence_and_protected_object_scope(self):
        source = "Do not read or write from `input`; always access `output`.\n"
        candidate = "Always access `input`; do not write or read from `output`.\n"
        prepared, patches = submission(source, candidate)
        found = prelint.lint_submission(prepared, patches)
        self.assertEqual([row for row in found["warnings"] if row["code"].startswith("NEGATION")], [])
        rows = [row for row in found["notes"] if row["code"] == "NEGATION_CHANGED"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_raw"], source.rstrip("\n"))
        self.assertEqual(rows[0]["candidate_raw"], candidate.rstrip("\n"))
        self.assertEqual(set(rows[0]["span_ids"]), {span.span_id for span in prepared.required_spans})

    def test_paragraph_and_table_cell_boundaries_do_not_cancel_negation_loss(self):
        for source, candidate in (
            ("Do not read the buffer.\n\nWrite the output.\n", "Read the buffer.\n\nDo not write the output.\n"),
            ("| Name | Description |\n| --- | --- |\n| Read | Do not read the buffer. |\n| Write | Write the output. |\n",
             "| Name | Description |\n| --- | --- |\n| Read | Read the buffer. |\n| Write | Do not write the output. |\n"),
        ):
            prepared, patches = submission(source, candidate)
            notes = prelint.lint_submission(prepared, patches)["notes"]
            self.assertEqual(sum(row["code"] == "NEGATION_CHANGED" for row in notes), 2)

    def test_missing_patch_authority_still_refuses(self):
        prepared, patches = submission("Do not read the buffer.\n", "Do not access the buffer.\n")
        with self.assertRaises(prelint.PrelintAuthorityError):
            prelint.lint_submission(prepared, patches[:-1])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.meaning_checks",
        "kaizen_components.reprose_engine.verification.prelint",
        "kaizen_components.reprose_engine.verification.semantic_scope",
    ],
}


if __name__ == "__main__":
    unittest.main()
