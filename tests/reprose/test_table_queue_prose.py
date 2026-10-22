"""Only the complete witnessed queue description is exempt from comma overflow."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta
from kaizen_components.reprose_engine.verification.markdown_fidelity import (
    _TABLE_QUEUE_DESCRIPTION_PROSE_RE,
    _malformed_markdown_fidelity_findings,
    _table_overflow_technical_signature,
)


_DESCRIPTION = (
    "Fast, transactionally-safe multi-producer/single-consumer "
    "unbounded concurrent queue."
)
_API = "TTransactionallySafeMpscQueue"


class TableQueueProseTests(unittest.TestCase):
    def _drift(self, source, candidate):
        findings = [
            item for item in _malformed_markdown_fidelity_findings(source, candidate)
            if item.code == "FID_TABLE_TECHNICAL_EXPRESSION_DRIFT"
        ]
        self.assertEqual(len(findings), 1)
        return findings[0]

    def test_witnessed_description_allows_prose_rewrite(self):
        source = f"| {_API} | {_DESCRIPTION} |"
        candidate = (
            f"| {_API} | An unbounded concurrent queue that is fast, "
            "transactionally-safe and multi-producer/single-consumer. |"
        )
        self.assertEqual(_table_overflow_technical_signature(source), ())
        self.assertEqual(_malformed_markdown_fidelity_findings(source, candidate), [])
        self.assertFalse(critical_token_delta(source, candidate)["lost"])

    def test_only_horizontal_whitespace_is_tolerated(self):
        for description in (_DESCRIPTION, _DESCRIPTION.replace(" ", "\t"),
                            "\t " + _DESCRIPTION.replace(" ", " \t ") + " \t"):
            with self.subTest(description=description):
                self.assertEqual(
                    _table_overflow_technical_signature(f"| {_API} | {description} |"), ()
                )
        for separator in ("\n", "\r", "\v", "\f", "\u00a0", "\u2028"):
            with self.subTest(separator=repr(separator)):
                self.assertIsNone(_TABLE_QUEUE_DESCRIPTION_PROSE_RE.fullmatch(
                    _DESCRIPTION.replace("concurrent queue", f"concurrent{separator}queue")
                ))

    def test_complete_raw_right_cell_is_required(self):
        for description in (
            _DESCRIPTION[:-1], _DESCRIPTION + " More prose.",
            _DESCRIPTION + " + Value", _DESCRIPTION + "**",
            _DESCRIPTION.replace("Fast", "fast"),
            _DESCRIPTION.replace("transactionally", "Transactionally"),
            _DESCRIPTION.replace("transactionally-safe", "transactionally - safe"),
            _DESCRIPTION.replace("unbounded", "bounded"),
            _DESCRIPTION.replace("concurrent queue", "concurrent\u00a0queue"),
        ):
            source = f"| MaskA | {description} |"
            with self.subTest(description=description):
                self.assertTrue(_table_overflow_technical_signature(source))
                self._drift(source, source.replace("MaskA", "MaskC"))

    def test_adjacent_queue_cell_does_not_exempt_a_real_expression(self):
        source = f"| MaskA | Fast, transactionally | {_DESCRIPTION} |"
        self.assertEqual(_table_overflow_technical_signature(source), (
            ("comma", "MaskA | Fast, transactionally"),
        ))
        self._drift(source, source.replace("MaskA", "MaskC"))

    def test_real_comma_subtraction_and_keyword_identifiers_remain_guarded(self):
        for expression in (
            "MaskA | MaskB, Result", "MaskA | Fast, transactionally",
            "MaskA | Fast, queue", "MaskA | transactionally, Fast",
            "MaskA | Fast, transactionally-safe",
            "MaskA | Fast, transactionally - safe",
        ):
            source = f"| {expression} |"
            with self.subTest(expression=expression):
                self.assertTrue(_table_overflow_technical_signature(source))
                self._drift(source, source.replace("MaskA", "MaskC"))

    def test_group_and_ternary_guards_are_unchanged(self):
        for expression in ("(MaskA | MaskB)", "Flag ? MaskA | MaskB : Other"):
            source = f"| {expression} | {_DESCRIPTION} |"
            with self.subTest(expression=expression):
                self.assertTrue(_table_overflow_technical_signature(source))
                self._drift(source, source.replace("MaskA", "MaskC"))

    def test_left_api_identity_remains_protected(self):
        source = f"| {_API} | {_DESCRIPTION} |"
        candidate = source.replace(_API, "TAnotherQueue")
        self.assertEqual(_table_overflow_technical_signature(source), ())
        self.assertTrue(critical_token_delta(source, candidate)["lost"])

    def test_quoted_code_and_markup_are_not_normalized_to_prose(self):
        for wrapper in ('"{}"', "'{}'", "`{}`", "**{}**", "<b>{}</b>"):
            cell = wrapper.format(_DESCRIPTION)
            with self.subTest(wrapper=wrapper):
                self.assertIsNone(_TABLE_QUEUE_DESCRIPTION_PROSE_RE.fullmatch(cell))
        for wrapper in ('"{}"', "`{}`", '`"{}"`'):
            source = f"| {_API} | {wrapper.format(_DESCRIPTION)} |"
            candidate = source.replace("Fast", "Quick")
            with self.subTest(literal=wrapper):
                self.assertTrue(critical_token_delta(source, candidate)["lost"])

    def test_count_change_details_include_exact_signatures(self):
        source = "| MaskA | MaskB, Result |"
        finding = self._drift(source, "| MaskA | Unrelated prose. |")
        self.assertEqual(dict(finding.details), {
            "source_count": 1, "candidate_count": 0,
            "source_signature": (("comma", "MaskA | MaskB, Result"),),
            "candidate_signature": (),
        })

    def test_equal_count_change_details_identify_changed_expression(self):
        source = "| MaskA | MaskB, Result |"
        finding = self._drift(source, source.replace("MaskB", "MaskC"))
        self.assertEqual(finding.to_dict()["details"], {
            "source_count": 1, "candidate_count": 1,
            "source_signature": [["comma", "MaskA | MaskB, Result"]],
            "candidate_signature": [["comma", "MaskA | MaskC, Result"]],
        })

    def test_details_preserve_duplicate_entries_and_order(self):
        first = "| MaskA | MaskB, Result |"
        second = "| FlagA | FlagB, Value |"
        source = "\n".join((first, second, first))
        candidate = "\n".join((first, first, second))
        first_entry = ["comma", "MaskA | MaskB, Result"]
        second_entry = ["comma", "FlagA | FlagB, Value"]
        finding = self._drift(source, candidate)
        self.assertEqual(finding.to_dict()["details"], {
            "source_count": 3, "candidate_count": 3,
            "source_signature": [first_entry, second_entry, first_entry],
            "candidate_signature": [first_entry, first_entry, second_entry],
        })


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.markdown_fidelity",
    ],
}


if __name__ == "__main__":
    unittest.main()
