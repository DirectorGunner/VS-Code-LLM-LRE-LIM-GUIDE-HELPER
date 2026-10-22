"""The "whether or not" idiom carries no negation; a real negation change is still noted for review."""

import unittest

from kaizen_components.reprose_engine.verification.prelint import lint_span


def negation_codes(source, candidate):
    return {row["code"] for row in lint_span(source, candidate)["notes"] if row["code"] == "NEGATION_CHANGED"}


class NegationIdiomTests(unittest.TestCase):
    def test_whether_or_not_is_no_negation(self):
        for source, candidate in (
            ("Defines whether or not the expression parser can evaluate complex expressions.",
             "Specifies whether or not complex expressions can be evaluated by the expression parser."),
            ("Reports whether or not the copy is valid.", "Reports whether the copy is valid."),
        ):
            for left, right in ((source, candidate), (candidate, source)):
                with self.subTest(left=left):
                    self.assertEqual(negation_codes(left, right), set())

    def test_real_negation_changes_are_still_noted(self):
        for source, candidate in (
            ("Reports whether or not the copy is valid.", "Reports whether the copy is not valid."),
            ("The copy is not valid.", "The copy is valid."),
        ):
            with self.subTest(candidate=candidate):
                self.assertEqual(negation_codes(source, candidate), {"NEGATION_CHANGED"})
                self.assertEqual(lint_span(source, candidate)["warnings"], [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.prelint"],
}


if __name__ == "__main__":
    unittest.main()
