"""Prose closing-parenthesis checks preserve technical atoms and visible label framing."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kaizen_components.reprose_engine.verification.prose_punctuation import prose_parenthesis_delta


class ProsePunctuationTests(unittest.TestCase):
    def assert_clean(self, source, candidate):
        result = prose_parenthesis_delta(source, candidate)
        self.assertTrue(result["assessed"], result)
        self.assertFalse(result["blocking"], result)
        self.assertEqual(result["new_unmatched_closings"], [])

    def assert_blocked(self, source, candidate, offsets):
        result = prose_parenthesis_delta(source, candidate)
        self.assertTrue(result["assessed"], result)
        self.assertTrue(result["blocking"], result)
        self.assertEqual(result["new_unmatched_closings"], offsets, result)
        self.assertEqual(result["reason"], "new_unmatched_closing")
        self.assertTrue(all(candidate[offset] == ")" for offset in offsets))

    def test_retained_dangling_close_after_complete_link(self):
        source = "FNames are written as uint64 name table IDs (same as [FChaosVDMemoryWriter](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Chaos/FChaosVDMemoryWriter))."
        candidate = "Writes FNames as uint64 name-table IDs, matching [FChaosVDMemoryWriter](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Chaos/FChaosVDMemoryWriter))."
        self.assert_blocked(source, candidate, [candidate.rindex(")")])

    def test_generic_link_frame_has_no_identifier_exception(self):
        source = "Stores values (as does [OtherWriter](https://example.test/a_(b)))."
        candidate = "Stores values as does [OtherWriter](https://example.test/a_(b)))."
        self.assert_blocked(source, candidate, [candidate.rindex(")")])

    def test_new_stray_close_and_multiple_offsets(self):
        self.assert_blocked("The value is cached.", "The cached value).", [16])
        source, candidate = "A buffer is cached.", "A buffer) is cached)."
        self.assert_blocked(source, candidate, [candidate.index(")"), candidate.rindex(")")])

    def test_offsets_are_raw_unicode_character_positions(self):
        source, candidate = "Réécriture 🙂 correcte.", "Réécriture 🙂 correcte)."
        self.assert_blocked(source, candidate, [candidate.index(")")])

    def test_parenthetical_recasts_and_nested_groups(self):
        for source, candidate in (
            ("Uses the cache (when available).", "Uses the cache when available."),
            ("Use (if needed) the cache.", "If needed, use the cache."),
            ("Computes a value when asked.", "Computes a value (when asked)."),
            ("Uses a value (including nested (optional) parts).", "Uses a value, including nested optional parts."),
            ("It isn't cached.", "It isn't cached (yet)."),
        ):
            with self.subTest(candidate=candidate):
                self.assert_clean(source, candidate)

    def test_complete_atoms_do_not_hide_adjacent_damage(self):
        atoms = (
            '`F(")")`', '``text ` )``', '"("', "')'", 'R"tag())tag"',
            '<code>)</code>', '<span title=")">value</span>', "&#41;", "\\)",
            "$[0, 1)$", r"\([0, 1)\)", r"\[[0, 1)\]", "[Begin, End)", "(0, 1]",
            "[API](https://example.test/a_(b))", "[name][target]", "[name][]", "[API]",
            '[name](https://example.test/a "title ) here")',
            "<https://example.test/a)>", "<mailto:name@example.test>",
        )
        for atom in atoms:
            with self.subTest(atom=atom):
                source = f"Use {atom} now."
                candidate = f"Now use {atom}."
                self.assert_clean(source, candidate)
                damaged = candidate[:-1] + ")."
                self.assert_blocked(source, damaged, [len(damaged) - 2])

    def test_plain_code_and_lambda_strings_do_not_supply_prose_delimiters(self):
        for code in ('void Run() { auto callback = []() { return ")"; }; }',
                     '[] (int count) { return count; }', 'Call(First(), Second())'):
            with self.subTest(code=code):
                source, candidate = f"Use {code} now.", f"Now use {code}."
                self.assert_clean(source, candidate)
                self.assert_blocked(source, candidate[:-1] + ").", [len(candidate) - 1])

    def test_link_label_can_balance_parenthesis_in_adjacent_prose(self):
        self.assert_clean("Read [note (optional](https://example.test)).",
                          "Read [details (optional](https://example.test)).")
        source = "Read [note (optional](https://example.test))."
        candidate = "Read [details optional](https://example.test))."
        self.assert_blocked(source, candidate, [candidate.rindex(")")])

    def test_atom_framing_opener_removal_is_detected(self):
        for atom in ("`cache`", '"cache"', "[cache](https://example.test)", "$x + y$",
                     "<https://example.test/a)>"):
            with self.subTest(atom=atom):
                source, candidate = f"Use (the {atom}) now.", f"Use the {atom}) now."
                self.assert_blocked(source, candidate, [candidate.rindex(")")])

    def test_soft_wrapped_prose_is_one_unit(self):
        source = "Use the cache (when\r\navailable) for data."
        self.assert_clean(source, "Use the cache when\r\navailable for data.")
        candidate = "Use the cache when\r\navailable) for data."
        self.assert_blocked(source, candidate, [candidate.index(")")])

    def test_multiline_link_and_inline_code_remain_atomic(self):
        for source, candidate in (
            ("Use (`a\n)b`) now.", "Use `a\n)b` now."),
            ("Use ([API](https://example.test/\na_(b))) now.", "Use [API](https://example.test/\na_(b)) now."),
        ):
            self.assert_clean(source, candidate)

    def test_escaped_backslash_does_not_escape_following_closing(self):
        source, candidate = "Use a backslash \\\\.", "Use a backslash \\\\)."
        self.assert_blocked(source, candidate, [candidate.index(")")])

    def test_interval_and_list_label_proposal_counterexamples_are_assessed(self):
        pairs = (
            ("The range starts at 0 inclusive and ends at 1 exclusive.", "The range is [0, 1)."),
            ("The range starts at Begin inclusive and ends at End exclusive.", "The range is [Begin, End)."),
            ("Cases 1 and 2 are the first and second cases.", "Cases: 1) the first; 2) the second."),
            ("Options A and B are the first and second options.", "Options: A) first; B) second."),
            ("The first option is selected.", "1) the first option is selected."),
            ("Select the first option.", "i) select the first option."),
        )
        for source, candidate in pairs:
            with self.subTest(candidate=candidate):
                self.assert_clean(source, candidate)
                self.assert_blocked(source, candidate[:-1] + ").", [len(candidate) - 1])

    def test_parenthetical_numbers_are_not_mistaken_for_enumerators(self):
        self.assert_clean("The first case is optional.", "The case (number 1) is optional.")

    def test_already_unbalanced_sources_are_not_assessed(self):
        for source in ("A continued (explanation", "A continued explanation)"):
            result = prose_parenthesis_delta(source, "An explanation).")
            self.assertFalse(result["assessed"])
            self.assertEqual(result["reason"], "source_unbalanced")
            self.assertFalse(result["blocking"])

    def test_ambiguous_notation_is_explicit_not_a_clean_claim(self):
        for candidate in ("Use [Begin + offset, End).", "Options include A) first and B) second.",
                          "Use ) as the closing delimiter.", "Use `unfinished now).",
                          "Use [label](unfinished now.", 'Use "unfinished now).', r"Use \(unfinished now)."):
            with self.subTest(candidate=candidate):
                result = prose_parenthesis_delta("Use the value.", candidate)
                self.assertFalse(result["assessed"], result)
                self.assertFalse(result["blocking"])
                self.assertEqual(result["reason"], "candidate_ambiguous_notation")
                self.assertTrue(result["candidate"]["ambiguities"])

    def test_new_opening_without_unmatched_close_is_outside_this_check(self):
        result = prose_parenthesis_delta("Use the cache.", "Use (the cache.")
        self.assertTrue(result["assessed"])
        self.assertFalse(result["blocking"])
        self.assertEqual(result["candidate"]["unclosed_openings"], [4])

    def test_input_types_are_not_coerced(self):
        for value in (None, b"text", [], 1):
            with self.assertRaises(TypeError):
                prose_parenthesis_delta(value, "text")
            with self.assertRaises(TypeError):
                prose_parenthesis_delta("text", value)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.prose_punctuation"],
}


if __name__ == "__main__":
    unittest.main()
