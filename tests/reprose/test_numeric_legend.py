"""Numeric explanatory legends do not create synthetic function calls."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class NumericLegendTests(unittest.TestCase):
    def test_retained_numeric_legend_survives_colon(self):
        source = " Currently processed test (-1 = generator) "
        candidate = " Identification of the currently processed test: (-1 = generator) "
        for left, right in ((source, candidate), (candidate, source)):
            delta = critical_token_delta(left, right)
            self.assertEqual(delta["lost"], [])
            self.assertEqual(delta["added"], [])

    def test_other_numeric_legends_are_not_calls(self):
        for text in ("Currently processed capacity (0 = unlimited)",
                     "currently processed index (+1 = first)"):
            self.assertFalse(any(row["kind"] == "call_identifier"
                                 for row in critical_token_delta(text, text)["source"]))

    def test_calls_and_technical_cues_remain_protected(self):
        for text in (
            "test(-1 = generator)", "test (-1 = generator)", "Call test (-1 = generator)",
            "Invoke test (-1 = generator)", "function test (-1 = generator)",
            "TestValue (-1 = generator)", "test_value (-1 = generator)",
            "TEST (-1 = generator)", "Call currently processed test (-1 = generator)",
            "function currently processed test (-1 = generator)",
            "Currently processed test (\n-1 = generator\n)",
            "test (value = -1)", "test (-1 == generator)", "test (-1 != generator)",
            "test (-1 = generator + other)", "test (-1 = generator, value)",
            "test (-1 = generator())", 'test ("-1 = generator")',
            "test (-1 = generator /* explanation */)", "test (-1 = [generator](url))",
        ):
            with self.subTest(text=text):
                tokens = critical_token_delta(text, text)["source"]
                self.assertTrue(any(row["kind"] == "call_identifier" for row in tokens))

    def test_qualified_and_member_names_remain_protected(self):
        for text in ("ns::test (-1 = generator)", "object.test (-1 = generator)",
                     "object->test (-1 = generator)"):
            with self.subTest(text=text):
                self.assertTrue(critical_token_delta(text, text.replace("test", "other"))["lost"])

    def test_numeric_and_operator_changes_still_fail(self):
        source = "Currently processed test (-1 = generator)"
        for candidate in (
            source.replace("-1", "-2"), source.replace("=", "=="),
            source.replace("=", ">"), source.replace("=", ""),
        ):
            with self.subTest(candidate=candidate):
                delta = critical_token_delta(source, candidate)
                self.assertTrue(delta["lost"] or delta["added"])

    def test_inline_code_is_preserved_exactly(self):
        source = "`test (-1 = generator)`"
        self.assertTrue(critical_token_delta(source, source.replace("test", "item"))["lost"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.critical_tokens"],
}


if __name__ == "__main__":
    unittest.main()
