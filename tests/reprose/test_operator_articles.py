"""Protected separator identity survives an article before a technical term."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


def operators(rows):
    return [row["value"] for row in rows if row["kind"] == "operator_symbol"]


class OperatorArticleTests(unittest.TestCase):
    def test_retained_dash_survives_article_insertion_and_removal(self):
        source = " BVTree - Bounding Volumes Tree "
        for article in ("a", "an", "the"):
            candidate = f" BVTree - {article} Bounding Volumes Tree "
            for left, right in ((source, candidate), (candidate, source)):
                with self.subTest(left=left, right=right):
                    delta = critical_token_delta(left, right)
                    self.assertEqual(delta["lost"], [])
                    self.assertEqual(delta["added"], [])

    def test_missing_added_and_duplicated_dash_still_fail(self):
        marked = " BVTree - the Bounding Volumes Tree "
        plain = " BVTree the Bounding Volumes Tree "
        self.assertEqual(operators(critical_token_delta(marked, plain)["lost"]), ["-"])
        self.assertEqual(operators(critical_token_delta(plain, marked)["added"]), ["-"])
        duplicate = marked + " BVTree - the Bounding Volumes Tree "
        self.assertEqual(operators(critical_token_delta(marked, duplicate)["added"]), ["-"])

    def test_arithmetic_and_code_remain_protected(self):
        for source, candidate in (("10 - 2", "10 2"), ("(x) - (y)", "(x) (y)")):
            with self.subTest(source=source):
                self.assertEqual(operators(critical_token_delta(source, candidate)["lost"]), ["-"])
        self.assertTrue(critical_token_delta("`BVTree - the Value`", "`BVTree the Value`")["lost"])

    def test_article_recognition_requires_a_technical_left_token_and_right_term(self):
        for source in ("tree - the Bounding Volumes Tree", "BVTree - the ordinary tree",
                       "BVTree - the\nBounding Volumes Tree", "BVTree - theme Bounding"):
            with self.subTest(source=source):
                self.assertEqual(operators(critical_token_delta(source, source.replace("-", ""))["lost"]), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.critical_tokens"],
}


if __name__ == "__main__":
    unittest.main()
