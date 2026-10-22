"""A short uppercase code keeps its version whole, and C++ stays a protected literal."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class GeneralLiteralTests(unittest.TestCase):
    def test_prefixed_versions_are_whole_tokens(self):
        for source, candidate in (
            ("Requires ES3.1 or later.", "Requires ES3.2 or later."),
            ("Targets SM6.6 hardware.", "Targets SM6.5 hardware."),
            ("Built for v1.2 only.", "Built for v1.3 only."),
        ):
            with self.subTest(candidate=candidate):
                delta = critical_token_delta(source, candidate)
                self.assertTrue(delta["lost"] and delta["added"])

    def test_a_prefixed_version_kept_verbatim_passes(self):
        delta = critical_token_delta("Requires ES3.1 or later.", "ES3.1 or a later version is required.")
        self.assertEqual((delta["lost"], delta["added"]), ([], []))

    def test_the_cpp_literal_stays_protected(self):
        self.assertTrue(critical_token_delta("Written in C++ for speed.", "Written in C for speed.")["lost"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.markdown_patterns",
        "kaizen_components.reprose_engine.verification.prose_patterns",
    ],
}


if __name__ == "__main__":
    unittest.main()
