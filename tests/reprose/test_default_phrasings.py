"""A parenthetical "defaults to X" names a default the way "the default is X" does."""

import unittest

from kaizen_components.reprose_engine.verification.call_context import is_default_clause
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class DefaultPhrasingTests(unittest.TestCase):
    def test_defaults_to_names_a_technical_default(self):
        for argument in ("defaults to Search::IgnoreCase", "Defaults to TPlus<>", "defaults to FDefaultValue"):
            with self.subTest(argument=argument):
                self.assertTrue(is_default_clause(argument))
        for argument in ("defaults to ordinary", "defaults to TPlus<>()", "defaults to Value + Other",
                         'defaults to "Value"', "defaults to\nValue::Name"):
            with self.subTest(argument=argument):
                self.assertFalse(is_default_clause(argument))

    def test_a_default_clause_after_prose_is_no_call(self):
        source = " Indicates whether the search is case sensitive or not (defaults to Search::IgnoreCase) "
        candidate = " Specifies if letter case matters to the search or not (Search::IgnoreCase is the default) "
        for left, right in ((source, candidate), (candidate, source)):
            with self.subTest(left=left):
                delta = critical_token_delta(left, right)
                self.assertEqual((delta["lost"], delta["added"]), ([], []))

    def test_a_changed_default_still_fails(self):
        source = " Whether the search is case sensitive or not (defaults to Search::IgnoreCase) "
        delta = critical_token_delta(source, source.replace("IgnoreCase", "CaseSensitive"))
        self.assertTrue(delta["lost"] and delta["added"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.call_context",
        "kaizen_components.reprose_engine.verification.critical_tokens",
    ],
}


if __name__ == "__main__":
    unittest.main()
