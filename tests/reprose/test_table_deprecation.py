"""Explicit deprecation notices are prose; table-spanning C++ remains protected."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta
from kaizen_components.reprose_engine.verification.markdown_fidelity import (
    _malformed_markdown_fidelity_findings, _table_overflow_technical_signature,
)


class TableDeprecationTests(unittest.TestCase):
    def test_retained_english_notices_do_not_form_comma_expressions(self):
        for cell in ("DEPRECATED, will be removed with GetPathActionType function.",
                     "DEPRECATED, please use EPathFollowingResultDetails instead."):
            source = f"| EPathFollowingAction::Type | {cell} |"
            candidate = source.replace("DEPRECATED,", "DEPRECATED;")
            with self.subTest(cell=cell):
                self.assertEqual(_table_overflow_technical_signature(source), ())
                self.assertEqual(_malformed_markdown_fidelity_findings(source, candidate), [])

    def test_real_comma_expressions_and_keyword_named_identifiers_remain_guarded(self):
        for expression in ("MaskA | MaskB, Result", "MaskA | DEPRECATED, will",
                           "MaskA | DEPRECATED, please", "MaskA | DEPRECATED, will + be",
                           "MaskA | DEPRECATED, please(use)"):
            source = f"| {expression} |"
            candidate = source.replace("MaskA", "MaskC")
            with self.subTest(expression=expression):
                self.assertTrue(_table_overflow_technical_signature(source))
                self.assertIn("FID_TABLE_TECHNICAL_EXPRESSION_DRIFT",
                              [item.code for item in _malformed_markdown_fidelity_findings(source, candidate)])

    def test_exception_is_not_a_general_comma_or_deprecated_exemption(self):
        for following in ("OTHER, will be removed", "DEPRECATED, will remain",
                          "DEPRECATED, please call Replacement", "DEPRECATED, please use"):
            with self.subTest(following=following):
                self.assertTrue(_table_overflow_technical_signature(f"| MaskA | {following} |"))

    def test_qualifier_and_replacement_api_remain_protected(self):
        source = "DEPRECATED, please use ReplacementAPI instead."
        for candidate in ("Please use ReplacementAPI instead.",
                          "DEPRECATED, please use DifferentAPI instead."):
            with self.subTest(candidate=candidate):
                self.assertTrue(critical_token_delta(source, candidate)["lost"])

    def test_code_literals_are_not_exempted(self):
        source = "`DEPRECATED, please use ReplacementAPI`"
        self.assertTrue(critical_token_delta(source, source.replace("please", "must"))["lost"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.markdown_fidelity",
    ],
}


if __name__ == "__main__":
    unittest.main()
