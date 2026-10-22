"""Explicit negative prefixes retain their complements and spelling equivalence."""

import unittest

from kaizen_components.reprose_engine.verification.meaning_checks import _prose_only
from kaizen_components.reprose_engine.verification.prelint import lint_span


def notes(source, candidate):
    return {row["code"] for row in lint_span(source, candidate, include_fidelity=False)["notes"]}


class NegativeCompoundTests(unittest.TestCase):
    def test_hyphenation_does_not_add_or_remove_negation(self):
        source = "Non editable properties are holding data"
        candidate = "Non-editable properties hold data."
        for left, right in ((source, candidate), (candidate, source)):
            with self.subTest(source=left):
                self.assertNotIn("NEGATION_CHANGED", notes(left, right))

    def test_negative_prefix_does_not_discard_its_complement(self):
        self.assertEqual(_prose_only("non-leaf"), "not leaf")
        self.assertEqual(_prose_only("non leaf"), "not leaf")
        self.assertEqual(_prose_only("non-editable"), "not editable")

    def test_postposed_negative_property_keeps_its_scope(self):
        source = "A non-leaf node stores child nodes."
        candidate = "A node that is non-leaf stores child nodes."
        self.assertNotIn("NEGATION_CHANGED", notes(source, candidate))

    def test_actual_negative_prefix_loss_is_still_noted(self):
        for source in ("Non editable properties hold data.", "Non-editable properties hold data."):
            with self.subTest(source=source):
                self.assertIn("NEGATION_CHANGED", notes(source, "Editable properties hold data."))

    def test_unrelated_word_is_not_a_negative_prefix(self):
        self.assertEqual(_prose_only("nonetheless"), "nonetheless")
        self.assertEqual(_prose_only("nonlinear"), "nonlinear")

    def test_closed_negative_compound_spellings_keep_the_same_property(self):
        pairs = (("Get combined, non overlapping grid by index",
                  "Returns combined, nonoverlapping grid by index"),
                 ("Get number of combined, non overlapping grids",
                  "Returns number of combined, nonoverlapping grids"),
                 ("All its edges are non manifold", "All its edges are nonmanifold."),
                 ("Has at least one non manifold edge", "Has at least one nonmanifold edge."))
        for left, right in pairs:
            for source, candidate in ((left, right), (right, left)):
                with self.subTest(source=source):
                    self.assertNotIn("NEGATION_CHANGED", notes(source, candidate))

    def test_closed_compound_property_loss_is_still_noted(self):
        for property_word in ("manifold", "overlapping"):
            with self.subTest(property_word=property_word):
                self.assertIn("NEGATION_CHANGED", notes(
                    f"The result is non{property_word}.", f"The result is {property_word}."))
                self.assertEqual(_prose_only(f"non{property_word}Suffix"), f"non{property_word}Suffix")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.meaning_checks",
        "kaizen_components.reprose_engine.verification.prelint",
    ],
}


if __name__ == "__main__":
    unittest.main()
