"""List keys are no units, and a spelling kept verbatim survives a move of the words around it."""

import re
import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


LEGEND = ("Format codes: d - Day, 01-31 D - Day of the Year, 001-366 m - Month, 01-12 H - 24h Hour, "
          "00-23 M - Minute, 00-59 S - Second, 00-60 s - Millisecond, 000-999")


def clean(left, right):
    delta = critical_token_delta(left, right)
    return delta["lost"] == [] and delta["added"] == []


class ListKeyTests(unittest.TestCase):
    def test_list_keys_after_numbers_are_not_units(self):
        for joiner in ("; ", ", with ", ", then "):
            candidate = re.sub(r"(\d) ([A-Za-z]) - ", rf"\1{joiner}\2 - ", LEGEND)
            for left, right in ((LEGEND, candidate), (candidate, LEGEND)):
                with self.subTest(left=left, right=right):
                    self.assertTrue(clean(left, right))

    def test_units_ranges_and_changed_values_stay_protected(self):
        for source, candidate in (
            ("Wait 5 s before retrying.", "Wait 5 ms before retrying."),
            ("Wait 5 s before retrying.", "Wait 5 before retrying."),
            ("Wait 5 s - then retry.", "Wait 5 ms - then retry."),
            ("A range of 5 m - 10 m.", "A range of 5 km - 10 m."),
            ("A range of 5 m - 10 m.", "A range of 5 m to 10 km."),
            (LEGEND, LEGEND.replace("001-366", "001-365")),
        ):
            with self.subTest(source=source, candidate=candidate):
                delta = critical_token_delta(source, candidate)
                self.assertTrue(delta["lost"] or delta["added"])


class ContextFormTests(unittest.TestCase):
    def test_a_kept_abbreviation_keeps_a_cue_protected_spelling(self):
        source = "Compares against an error name in namespace e.g. MyError Err = Errors::NotFound();"
        candidate = "An error name inside a namespace also works for comparison, e.g. MyError Err = Errors::NotFound();"
        for left, right in ((source, candidate), (candidate, source)):
            with self.subTest(left=left):
                self.assertTrue(clean(left, right))

    def test_a_kept_spaced_dash_keeps_a_neighbour_protected_dash(self):
        source = " The manager to use - NULL will use &Registry::Get() "
        candidate = " Manager for the operation - passing NULL falls back to &Registry::Get() "
        for left, right in ((source, candidate), (candidate, source)):
            with self.subTest(left=left):
                self.assertTrue(clean(left, right))

    def test_dropped_or_changed_spellings_still_fail(self):
        for source, candidate in (
            ("a member e.g. Value", "a member, for example Value"),
            ("a member e.g. Value", "a member, i.e. Value"),
            (" The manager to use - NULL picks the default ", " The manager to use, NULL picks the default "),
            (" BVTree - the Bounding Volumes Tree ", " BVTree, the well-known Bounding Volumes Tree "),
        ):
            with self.subTest(candidate=candidate):
                self.assertTrue(critical_token_delta(source, candidate)["lost"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.markdown_patterns",
    ],
}


if __name__ == "__main__":
    unittest.main()
