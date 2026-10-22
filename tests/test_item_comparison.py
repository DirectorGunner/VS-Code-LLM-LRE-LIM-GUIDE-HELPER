"""Near-copy findings preserve negation, numeric, URL, code and scope differences."""

import unittest

from kaizen_components.doctrine.item_comparison import compare_bodies


class ItemComparisonChecks(unittest.TestCase):
    body = "Models must preserve exact source content including links and code before writing approved output to the destination."

    def test_negation_is_visible_without_equivalence_verdict(self):
        right = self.body.replace("must preserve", "must not preserve")
        result = compare_bodies(self.body, right)
        self.assertTrue(result["matches"])
        self.assertEqual(result["matches"][0]["candidate_text"], right)
        self.assertIn("must not preserve", "".join(result["matches"][0]["differences"]))
        self.assertNotIn("equivalent", result)

    def test_link_number_and_code_changes_are_not_normalized_away(self):
        left = self.body + " Use 12 and `path/a` with [guide](https://example.invalid/a)."
        right = left.replace("12", "13").replace("path/a", "path/b").replace("invalid/a", "invalid/b")
        match = compare_bodies(left, right)["matches"][0]
        self.assertIn("13", match["candidate_text"])
        self.assertIn("path/b", "".join(match["differences"]))
        self.assertIn("invalid/b", "".join(match["differences"]))

    def test_copied_paragraphs_are_located_inside_different_entries(self):
        left = "Unrelated introduction.\n\n" + self.body
        right = self.body + "\n\nDifferent ending."
        matches = compare_bodies(left, right)["matches"]
        self.assertTrue(any(match["selected_span"][0] == len("Unrelated introduction.\n\n") for match in matches))
        for match in matches:
            start, end = match["selected_span"]
            self.assertEqual(left[start:end], match["selected_text"])

    def test_short_or_unrelated_text_has_no_near_copy_finding(self):
        self.assertEqual(compare_bodies("Do it now", "Do not do it now")["matches"], [])
        self.assertEqual(compare_bodies(self.body, "Different material entirely " * 10)["matches"], [])

    def test_configurable_thresholds_and_truncation_are_explicit(self):
        changed = self.body.replace("must preserve", "must not preserve")
        self.assertEqual(compare_bodies(self.body, changed, min_percent=100)["matches"], [])
        self.assertTrue(compare_bodies("word " * 4000, "other " * 4000)["truncated"])
        with self.assertRaises(ValueError):
            compare_bodies(self.body, changed, min_words=0)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.item_comparison"],
}
