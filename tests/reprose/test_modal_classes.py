"""An active permission answers a "may", and one noun's need keeps its meaning between "required"
and "needed"; a real modality change is still noted for review, never as a warning."""

import unittest

from kaizen_components.reprose_engine.verification.prelint import lint_span


def modal_codes(source, candidate):
    return {row["code"] for row in lint_span(source, candidate)["notes"] if row["code"].startswith("MODALITY")}


class ModalClassTests(unittest.TestCase):
    def test_equivalent_modal_wording_passes(self):
        for source, candidate in (
            ("A structure allowing the size to be smaller than the script name.",
             "A structure whose size may be smaller than the script name."),
            ("The minimum amount of data required to reconstruct a name.",
             "The smallest set of data needed to rebuild a name."),
            ("Machinery required for operator mapping.", "Support machinery needed by operator mapping."),
        ):
            for left, right in ((source, candidate), (candidate, source)):
                with self.subTest(left=left):
                    self.assertEqual(modal_codes(left, right), set())

    def test_changed_modality_is_still_noted(self):
        for source, candidate, code in (
            ("The directory is per-user.", "The directory may be per-user.", "MODALITY_ADDED"),
            ("The directory may be per-user.", "The directory is per-user.", "MODALITY_DROPPED"),
            ("Callers are required to hold the lock.", "Callers hold the lock.", "MODALITY_DROPPED"),
            ("The data required to rebuild a name.", "The data used to rebuild a name.", "MODALITY_DROPPED"),
            ("Options that can be supplied to the call.", "Settings a caller may pass to the call.", "MODALITY_ADDED"),
            ("Values can be cached.", "Values must be cached.", "MODALITY_SWAPPED"),
        ):
            with self.subTest(candidate=candidate):
                self.assertIn(code, modal_codes(source, candidate))
                self.assertEqual([row for row in lint_span(source, candidate)["warnings"]
                                  if row["code"].startswith("MODALITY")], [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.prelint"],
}


if __name__ == "__main__":
    unittest.main()
