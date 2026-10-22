"""Repetition the source already holds is not candidate filler; added copies still are."""

import unittest

from kaizen_components.reprose_engine.verification.filler_checks import _filler_text_findings
from kaizen_components.reprose_engine.verification.verdicts import VerificationPolicy


REPEATS = {"FID_REPEATED_WORD_RUN", "FID_REPEATED_PHRASE_CYCLE"}
DIGITS = 'Formatted as 32 digits, for example "00000000000000000000000000000000".'
GROUPED = "Digits separated by hyphens, for example 00000000-0000-0000-0000-000000000000."
EXPRESSION = "An inverse is the conjugate, which reflects about the axis: Conj(A + Bi) == A - Bi"


def repeats(candidate, source, adjacency=False):
    findings = _filler_text_findings(
        candidate, VerificationPolicy(), source=source, span_id="one",
        **({"adjacency_text": (source, candidate)} if adjacency else {}),
    )
    return {finding.code for finding in findings} & REPEATS


class PreservedRepetitionTests(unittest.TestCase):
    def test_preserved_literals_and_expressions_are_not_filler(self):
        for source, candidate in (
            (DIGITS, 'Written as 32 digits, such as "00000000000000000000000000000000".'),
            (GROUPED, "Hyphen-delimited digits, such as 00000000-0000-0000-0000-000000000000."),
            (EXPRESSION, "The inverse is the conjugate, a reflection about the axis, as in Conj(A + Bi) == A - Bi"),
        ):
            for adjacency in (False, True):
                with self.subTest(candidate=candidate, adjacency=adjacency):
                    self.assertEqual(repeats(candidate, source, adjacency), set())

    def test_added_copies_of_preserved_text_still_block(self):
        for source, candidate, code in (
            (DIGITS, 'Such as "00000000000000000000000000000000" or "00000000000000000000000000000000".',
             "FID_REPEATED_WORD_RUN"),
            (EXPRESSION, "As in Conj(A + Bi) == A - Bi, so Conj(A + Bi) == A - Bi", "FID_REPEATED_PHRASE_CYCLE"),
        ):
            for adjacency in (False, True):
                with self.subTest(candidate=candidate, adjacency=adjacency):
                    self.assertIn(code, repeats(candidate, source, adjacency))

    def test_candidate_made_repetition_beside_preserved_text_still_blocks(self):
        candidate = 'Written as as as 32 digits, such as "00000000000000000000000000000000".'
        for adjacency in (False, True):
            with self.subTest(adjacency=adjacency):
                self.assertIn("FID_REPEATED_WORD_RUN", repeats(candidate, DIGITS, adjacency))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.filler_checks",
        "kaizen_components.reprose_engine.verification.verdicts",
    ],
}


if __name__ == "__main__":
    unittest.main()
