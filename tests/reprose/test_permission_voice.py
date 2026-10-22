"""A change of voice between "allow X to" and "X is allowed to" keeps the same permission."""

import unittest

from kaizen_components.reprose_engine.verification.prelint import lint_span


def modal_codes(source, candidate):
    return {row["code"] for row in lint_span(source, candidate)["notes"] if row["code"].startswith("MODALITY")}


class PermissionVoiceTests(unittest.TestCase):
    def test_active_and_passive_permissions_match(self):
        for active, passive in (
            ("This method decides whether to allow input modules to initialize.",
             "This method decides if input modules are allowed to initialize."),
            ("The flag permits the caller to skip validation.",
             "With the flag, the caller is permitted to skip validation."),
        ):
            for left, right in ((active, passive), (passive, active)):
                with self.subTest(left=left):
                    self.assertEqual(modal_codes(left, right), set())

    def test_added_or_dropped_permission_is_still_noted(self):
        for source, candidate, code in (
            ("Input modules initialize.", "Input modules are allowed to initialize.", "MODALITY_ADDED"),
            ("Input modules are allowed to initialize.", "Input modules initialize.", "MODALITY_DROPPED"),
            ("This grants access to the file.", "Callers are allowed to read the file.", "MODALITY_ADDED"),
        ):
            with self.subTest(candidate=candidate):
                self.assertIn(code, modal_codes(source, candidate))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.prelint"],
}


if __name__ == "__main__":
    unittest.main()
