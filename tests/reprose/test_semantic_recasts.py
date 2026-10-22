"""Guard bounded semantic recasts against loss of constraints."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kaizen_components.reprose_engine.verification.meaning_checks import _prose_only
from kaizen_components.reprose_engine.verification.meaning_words import words
from kaizen_components.reprose_engine.verification.prelint import lint_span
from kaizen_components.reprose_engine.verification.semantic_scope import coordinated_text
from kaizen_components.reprose_engine.verification.text_signatures import _modal_synonym_pairs, _semantic_recasts

MODAL_STRENGTH = words().modal_strength


def codes(source, candidate):
    """Every code of the span lint: a negation or modality difference is a note, never a warning."""

    found = lint_span(source, candidate, include_fidelity=False)
    return {row["code"] for row in found["warnings"] + found["notes"]}


class SemanticRecastTests(unittest.TestCase):
    def test_synonyms_pair_with_their_action_not_another_modal(self):
        source = "being movable out of FConfigFiles, this struct might outlive its"
        candidate = "can be moved out of FConfigFiles, this struct may outlive its"
        pairs = _modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only)
        self.assertEqual([(row["source"]["word"], row["candidate"]["word"], row["source"]["action"])
                          for row in pairs], [("might", "may", "outlive")])
        added = [row["detail"] for row in lint_span(source, candidate, include_fidelity=False)["notes"]
                 if row["code"] == "MODALITY_ADDED"]
        self.assertEqual(len(added), 1)
        self.assertIn("'can'", added[0])

    def test_synonym_pairing_preserves_counts_for_repeated_relations(self):
        source = "You may read `input`; you may read `input`."
        candidate = "You can read `input`; you may read `input`."
        pairs = _modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only)
        self.assertEqual(len(pairs), 1)
        self.assertFalse(codes(source, candidate) & {"MODALITY_ADDED", "MODALITY_DROPPED"})
        self.assertIn("MODALITY_DROPPED", codes(source, "You can read `input`."))
        self.assertIn("MODALITY_ADDED", codes("You can read `input`.", source))

    def test_synonym_pairing_requires_exact_actor_action_object_and_negation(self):
        source = "The caller may read the input buffer."
        for candidate in ("The worker can read the input buffer.",
                          "The caller can write the input buffer.",
                          "The caller can read the output buffer.",
                          "The caller can not read the input buffer."):
            with self.subTest(candidate=candidate):
                self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_synonym_pairing_keeps_code_atoms_and_marker_eligibility(self):
        for literal in ("`Buffer::Input`", "`input,buffer`", "`input;buffer`"):
            with self.subTest(literal=literal):
                self.assertFalse(codes(f"The caller may read {literal}.",
                                       f"The caller can read {literal}.") & {"MODALITY_ADDED", "MODALITY_DROPPED"})
        source = "`The caller may read input`. The caller may write output."
        candidate = "`The caller can read input`. The caller writes output."
        self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
        self.assertIn("MODALITY_DROPPED", codes(source, candidate))
        self.assertEqual(_modal_synonym_pairs("The caller MAY read input.",
                         "The caller CAN read input.", MODAL_STRENGTH, _prose_only), [])

    def test_equal_strength_does_not_make_obligation_frequency_synonyms(self):
        for source_word, candidate_word in (("must", "always"), ("should", "intended"), ("required", "never")):
            with self.subTest(source_word=source_word):
                source = f"The caller {source_word} read the input buffer."
                candidate = f"The caller {candidate_word} read the input buffer."
                self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
                self.assertTrue(codes(source, candidate) & {"MODALITY_ADDED", "MODALITY_DROPPED", "MODALITY_SWAPPED"})

    def test_synonym_occurrence_must_survive_canonical_clause_projection(self):
        source = "The caller may not read input."
        candidate = "The caller can not read input; the caller can write output."
        self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
        self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_synonym_pairing_retains_adjacent_conditions_and_timing(self):
        for source, candidate in (
            ("If ready, the caller may read input.", "If blocked, the caller can read input."),
            ("The caller may read input, unless blocked.", "The caller can read input, unless ready."),
            ("During initialization, the caller may read input.", "After initialization, the caller can read input."),
            ("If ready, the caller may read input.", "The caller can read input."),
        ):
            with self.subTest(source=source):
                self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))
        source = "If ready, the caller may read input."
        candidate = "If ready, the caller can read input."
        self.assertEqual(len(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only)), 1)

    def test_synonym_pairing_retains_all_adjuncts_without_a_keyword_allowlist(self):
        for left, right in (("On Tuesday", "On Wednesday"), ("For the reader", "For the writer"),
                            ("With owner approval", "With reviewer approval"),
                            ("At startup", "At shutdown"), ("Under a read lock", "Under a write lock")):
            with self.subTest(left=left):
                source = f"{left}, it can open input. The writer can close output."
                candidate = f"{right}, it may open input. The writer can close output."
                self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
                self.assertTrue(codes(source, candidate) & {"MODALITY_ADDED", "MODALITY_DROPPED"})
        source = "The reader can open input. The writer can close output."
        candidate = "The reader may open input, only on Tuesday. The writer can close output."
        self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
        self.assertTrue(codes(source, candidate) & {"MODALITY_ADDED", "MODALITY_DROPPED"})

    def test_paired_movable_recast_requires_exact_surrounding_actor_property_and_complement(self):
        source_prefix = "being movable out of FConfigFiles"
        for left, right in (
            (source_prefix, "can be moved out of OtherFiles"),
            ("the reader " + source_prefix, "the writer can be moved out of FConfigFiles"),
            ("being immovable out of FConfigFiles", "can be moved out of FConfigFiles"),
            ("not " + source_prefix, "can be moved out of FConfigFiles"),
            (source_prefix + " only if ready", "can be moved out of FConfigFiles"),
            (source_prefix, "can be moved out of FConfigFiles only if ready"),
            ("With owner approval, " + source_prefix, "With reviewer approval, can be moved out of FConfigFiles"),
            ("`" + source_prefix + "`", "`can be moved out of FConfigFiles`"),
            ("pre" + source_prefix, "precan be moved out of FConfigFiles"),
        ):
            with self.subTest(left=left, right=right):
                source, candidate = f"{left}, this struct might outlive its", f"{right}, this struct may outlive its"
                self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
                self.assertIn("MODALITY_ADDED", codes(source, candidate))

    def test_intended_call_timing_retains_semicolon_suffixes_and_decimal_phase_identity(self):
        source, candidate = "Intended to be called as part of initialization/setup process.", "Call it during initialization/setup."
        for left, right in ((source[:-1] + "; only if ready.", candidate),
                            (source, candidate[:-1] + "; only if ready."),
                            ("Intended to be called as part of phase 1.2 process.", "Call it during phase 1.3.")):
            with self.subTest(source=left, candidate=right):
                self.assertEqual(_semantic_recasts(left, right)["intended_imperative"], 0)
                self.assertIn("MODALITY_DROPPED", codes(left, right))

    def test_existing_fragment_obligation_swaps_remain_blocked(self):
        pairs = (("You must read ", "You may read "), ("; you may write ", "; you must write "))
        for source, candidate in pairs:
            with self.subTest(source=source):
                self.assertEqual(_modal_synonym_pairs(source, candidate, MODAL_STRENGTH, _prose_only), [])
                self.assertIn("MODALITY_SWAPPED", codes(source, candidate))

    def test_indirect_whether_passive_recast_preserves_the_use_object(self):
        source = "Set whether we should use resource lock count. clears all existing locks."
        candidate = "Configures whether resource lock count is used, and clears all existing locks."
        self.assertEqual(_semantic_recasts(source, candidate)["whether_should"], 1)
        self.assertNotIn("MODALITY_DROPPED", codes(source, candidate))
        for candidate in ("Configures whether resource lock count is invoked.",
                          "Configures whether resource lock flags are used.",
                          "Configures whether resource lock count is used by the worker.",
                          "Configures whether resource lock count was used.",
                          "Configures whether resource lock count is not used."):
            with self.subTest(candidate=candidate):
                self.assertEqual(_semantic_recasts(source, candidate)["whether_should"], 0)
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_intended_call_timing_recast_preserves_temporal_complement(self):
        source = ("Note that this function does not do any pathfollowing state transfer. "
                  "Intended to be called as part of initialization/setup process")
        candidate = "This function performs no pathfollowing state transfer. Call it during initialization/setup."
        self.assertEqual(_semantic_recasts(source, candidate)["intended_imperative"], 1)
        self.assertNotIn("MODALITY_DROPPED", codes(source, candidate))

    def test_intended_call_timing_does_not_erase_actor_action_phase_or_conditions(self):
        source = "Intended to be called as part of initialization/setup process."
        for candidate in ("Call the worker during initialization/setup.", "Invoke it during initialization/setup.",
                          "Call it during shutdown/setup.", "Call it after initialization/setup.",
                          "Call it during initialization/setup only if ready.", "Do not call it during initialization/setup."):
            with self.subTest(candidate=candidate):
                self.assertEqual(_semantic_recasts(source, candidate)["intended_imperative"], 0)
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))
        for source in ("Intended to be called as part of initialization/setup process, if ready.",
                       "The worker is intended to be called as part of initialization/setup process."):
            with self.subTest(source=source):
                self.assertEqual(_semantic_recasts(source, "Call it during initialization/setup.")["intended_imperative"], 0)

    def test_retained_should_recasts_do_not_add_modality(self):
        pairs = (
            ("Whether we should run CCD (swept collision) or not.",
             "Whether or not we should run CCD (swept collision)."),
            (" Whether we should run CCD (swept collision) or not. ",
             " Whether CCD (swept collision) should run or not. "),
            ("Return value in collision visitors to indicate whether we should continue visiting for stop.",
             "Return value used by collision visitors to signal whether visiting should continue or stop."),
            (" Return value in collision visitors to indicate whether we should continue visiting for stop. ",
             " A collision visitor return value indicating whether visitation should continue or stop. "),
        )
        for source, candidate in pairs:
            with self.subTest(candidate=candidate):
                self.assertFalse(codes(source, candidate) & {
                    "MODALITY_ADDED", "MODALITY_DROPPED", "MODALITY_SWAPPED"})

    def test_retained_should_is_counted_with_its_matched_action(self):
        source = "Whether we should run CCD (swept collision) or not."
        for candidate in ("Whether or not we should run CCD (swept collision).",
                          "Whether CCD (swept collision) should run or not."):
            with self.subTest(candidate=candidate):
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (1, 1))

    def test_retained_intended_is_counted_with_its_matched_action(self):
        source = ("This class extends the inherited context (see private members for what the inherited "
                  "context is) to cover async execution. Is intended to be used as a base class, "
                  "if the inherited context is compiled out it takes 0 space")
        candidate = ("Async execution is covered by this class as it extends the inherited context "
                     "(the private members show what that inherited context is). Use as a base class "
                     "is intended, and 0 space is taken if the inherited context is compiled out")
        recasts = _semantic_recasts(source, candidate)
        self.assertEqual((recasts["intended_imperative"], recasts["intended_imperative_candidate"]), (1, 1))
        self.assertFalse(codes(source, candidate) & {
            "MODALITY_ADDED", "MODALITY_DROPPED", "MODALITY_SWAPPED"})

    def test_unretained_markers_require_the_same_action_and_scope(self):
        pairs = (
            ("Whether we should read the input buffer.", "Whether to read the input buffer.",
             "whether_should", "whether_should_candidate"),
            ("It is intended to be used as a base class.", "Use as a base class.",
             "intended_imperative", "intended_imperative_candidate"),
        )
        for source, candidate, source_key, candidate_key in pairs:
            with self.subTest(source=source):
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts[source_key], recasts[candidate_key]), (1, 0))
                self.assertNotIn("MODALITY_DROPPED", codes(source, candidate))

    def test_should_exemption_does_not_match_another_action_or_object(self):
        source = "Whether we should read the cached input buffer."
        for candidate in (
            "Whether to read the cached output buffer.",
            "Whether to write the cached input buffer before we read the output.",
            "Whether to read the input cached buffer.",
        ):
            with self.subTest(candidate=candidate):
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (0, 0))
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_should_exemption_preserves_identifiers_numbers_and_scope_order(self):
        for left, right in (("Input_Buffer", "Output_Buffer"), ("Buffer1", "Buffer2"),
                            ("1.5 units", "1.6 units"), ("input before output", "output before input")):
            with self.subTest(left=left):
                source, candidate = f"Whether we should read {left}.", f"Whether to read {right}."
                self.assertEqual(_semantic_recasts(source, candidate)["whether_should"], 0)
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_shifted_should_is_not_used_as_the_retained_occurrence(self):
        source = "Whether we should read the input buffer."
        for candidate in ("Whether to read the input buffer; we should write the output.",
                          "Whether to read the input buffer, but we should write the output."):
            with self.subTest(candidate=candidate):
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (1, 0))
                self.assertIn("MODALITY_ADDED", codes(source, candidate))
        candidate = "Whether to read the input buffer and we should write the output."
        self.assertEqual(_semantic_recasts(source, candidate)["whether_should"], 0)

    def test_intended_exemption_does_not_match_changed_or_shifted_scope(self):
        source = "It is intended to be used as a base class."
        for candidate in ("Use as a derived class.", "Invoke as a base class.",
                          "Use the intended base class."):
            with self.subTest(candidate=candidate):
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts["intended_imperative"], recasts["intended_imperative_candidate"]), (0, 0))
        candidate = "Use as a base class; logging is intended."
        recasts = _semantic_recasts(source, candidate)
        self.assertEqual((recasts["intended_imperative"], recasts["intended_imperative_candidate"]), (1, 0))
        self.assertIn("MODALITY_ADDED", codes(source, candidate))

    def test_mixed_recast_clauses_keep_unmatched_modality(self):
        source = "Whether we should read the input buffer; whether we should write the output buffer."
        candidate = "Whether we should read the input buffer; whether to write the cached buffer."
        recasts = _semantic_recasts(source, candidate)
        self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (1, 1))
        self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_recast_pairing_does_not_hide_real_modal_swaps_or_extra_markers(self):
        source = "Whether we should read the input buffer."
        self.assertIn("MODALITY_SWAPPED", codes(source, "Whether we must read the input buffer."))
        self.assertIn("MODALITY_ADDED", codes(
            source, "Whether we should read the input buffer; we should write the output."))
        intended = "It is intended to be used as a base class."
        self.assertIn("MODALITY_SWAPPED", codes(intended, "Use as a base class is required."))

    def test_intended_recast_preserves_role_preposition(self):
        source, candidate = "It is intended to be used as a base class.", "Use a base class."
        self.assertEqual(_semantic_recasts(source, candidate)["intended_imperative"], 0)
        self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_code_markers_cannot_discount_visible_modal_loss(self):
        for quoted in ("`Whether we should read the input buffer`.",
                       "``Whether we should read the input buffer``."):
            with self.subTest(quoted=quoted):
                source = quoted + " The caller should write the output."
                candidate = quoted + " The caller writes the output."
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (0, 0))
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))

    def test_candidate_code_markers_cannot_receive_retained_coupons(self):
        source = "Whether we should read the input buffer."
        for candidate in (
            "Whether we `should read the input buffer`. The caller should write the output.",
            "`Whether we should read the input buffer`. The caller should write the output.",
        ):
            with self.subTest(candidate=candidate):
                recasts = _semantic_recasts(source, candidate)
                self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (0, 0))
        intended = "It is intended to be used as a base class."
        recasts = _semantic_recasts(intended, "`Example. Use as a base class` is intended.")
        self.assertEqual((recasts["intended_imperative"], recasts["intended_imperative_candidate"]), (0, 0))

    def test_identifier_markers_cannot_discount_visible_modality(self):
        for marker in ("INTENDED", "InTended", "Type::intended"):
            with self.subTest(marker=marker):
                source = f"{marker} to be used as a base class. The behavior is intended."
                candidate = "Use as a base class. The behavior is documented."
                self.assertEqual(_semantic_recasts(source, candidate)["intended_imperative"], 0)
                self.assertIn("MODALITY_DROPPED", codes(source, candidate))
        source = "It is intended to be used as a base class."
        recasts = _semantic_recasts(source, "Use as a base class is INTENDED. Logging is intended.")
        self.assertEqual((recasts["intended_imperative"], recasts["intended_imperative_candidate"]), (0, 0))

    def test_code_scope_identifiers_and_prose_emphasis_remain_supported(self):
        source = "Whether we SHOULD read the `InputBuffer` object."
        candidate = "Whether or not we SHOULD read the `InputBuffer` object."
        recasts = _semantic_recasts(source, candidate)
        self.assertEqual((recasts["whether_should"], recasts["whether_should_candidate"]), (1, 1))
        self.assertNotIn("MODALITY_ADDED", codes(source, candidate))

    def test_coordinated_negation_permutation(self):
        self.assertNotIn("NEGATION_CHANGED", codes(
            "do not invent or paraphrase API names or signatures",
            "do not paraphrase or invent API names or signatures"))

    def test_negated_actions_do_not_become_positive(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "do not invent or paraphrase API names or signatures",
            "invent or paraphrase API names or signatures"))

    def test_moved_negation_still_blocks(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "Do not read the buffer; write the result.",
            "Read the buffer; do not write the result."))

    def test_coordination_is_not_a_general_word_bag(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "Do not read and write the buffer.",
            "Do not write and read the buffer."))

    def test_permuted_actions_must_keep_the_same_object(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "Do not read or write the buffer; read and write the file.",
            "Do not write or read the file; read and write the buffer."))

    def test_sentence_boundary_does_not_create_coordination(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "Do not read. Or write the buffer.",
            "Do not write. Or read the buffer."))

    def test_permuted_actions_keep_protected_object_identity(self):
        for left, right in (("InputBuffer", "OutputBuffer"), ("`input`", "`output`"),
                            ("Buffers::Input", "Buffers::Output")):
            with self.subTest(left=left):
                self.assertIn("NEGATION_CHANGED", codes(
                    f"Do not read or write {left}; access {right}.",
                    f"Access {left}; do not write or read {right}."))
                self.assertNotIn("NEGATION_CHANGED", codes(
                    f"Do not read or write {left}; access {right}.",
                    f"Do not write or read {left}; access {right}."))

    def test_permuted_actions_keep_prohibited_subject(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "Reader must not read or write the buffer; Writer may access it.",
            "Reader may access it; Writer must not write or read the buffer."))

    def test_compound_action_prefixes_are_not_bare_action_permutations(self):
        for separator in ("-", "\u2010", "\u2011", "\u2019"):
            with self.subTest(separator=separator):
                self.assertIn("NEGATION_CHANGED", codes(
                    f"Do not read or write{separator}back the cache.",
                    f"Do not write or read{separator}back the cache."))

    def test_apostrophe_continuation_does_not_receive_permutation_exception(self):
        self.assertNotEqual(
            coordinated_text("Do not read or write'back the cache."),
            coordinated_text("Do not write or read'back the cache."))

    def test_permission_recasts(self):
        source = "Answers the question if given priority is allowed to use this resource."
        candidate = "Reports whether the supplied priority may use this resource."
        for left, right in ((source, candidate), (candidate, source)):
            with self.subTest(left=left):
                self.assertFalse(codes(left, right) & {
                    "MODALITY_ADDED", "MODALITY_DROPPED", "MODALITY_SWAPPED"})

    def test_permission_does_not_clear_obligation_weakening(self):
        self.assertIn("MODALITY_SWAPPED", codes(
            "The caller must retain the buffer.",
            "The caller is permitted to retain the buffer."))

    def test_permission_does_not_clear_prohibition_loss(self):
        self.assertIn("NEGATION_CHANGED", codes(
            "The caller is not allowed to retain the buffer.",
            "The caller may retain the buffer."))

    def test_negated_permission_recast_keeps_its_action_anchor(self):
        self.assertFalse(codes(
            "The caller is not allowed to retain the buffer.",
            "The caller may not retain the buffer.") & {
                "NEGATION_CHANGED", "MODALITY_ADDED", "MODALITY_DROPPED"})

    def test_contracted_permission_keeps_the_same_prohibition(self):
        for source in ("The caller isn't allowed to retain the buffer.",
                       "The callers aren't permitted to retain the buffer."):
            with self.subTest(source=source):
                self.assertFalse(codes(source, "The caller may not retain the buffer.") & {
                    "NEGATION_CHANGED", "MODALITY_ADDED", "MODALITY_DROPPED"})
                self.assertIn("NEGATION_CHANGED", codes(source, "The caller may retain the buffer."))

    def test_permission_count_is_preserved(self):
        self.assertIn("MODALITY_DROPPED", codes(
            "The caller may read the buffer and is allowed to write the result.",
            "The caller may read the buffer and writes the result."))

    def test_modal_contractions_preserve_obligation(self):
        for modal in ("should", "must", "could", "would"):
            left = f"The caller {modal}n't reuse the buffer."
            right = f"The caller {modal} not reuse the buffer."
            with self.subTest(modal=modal):
                for source, candidate in ((left, right), (right, left)):
                    self.assertFalse(codes(source, candidate) & {
                        "NEGATION_CHANGED", "MODALITY_ADDED", "MODALITY_DROPPED",
                        "MODALITY_SWAPPED"})
                self.assertIn("NEGATION_CHANGED", codes(left, f"The caller {modal} reuse the buffer."))

    def test_contracted_modality_drift_still_blocks(self):
        self.assertIn("MODALITY_SWAPPED", codes(
            "The caller shouldn't reuse the buffer.",
            "The caller must not reuse the buffer."))
        self.assertIn("MODALITY_DROPPED", codes(
            "The caller mustn't reuse the buffer.",
            "The caller does not reuse the buffer."))

    def test_formula_operators_and_numbers_do_not_create_repetition(self):
        for text in ("= X + (1/6)X^3 + (3/40)X^5 + ...", "x1 x2 x3", "x + x + x"):
            with self.subTest(text=text):
                self.assertNotIn("REPEATED_WORD", codes(text, text))

    def test_actual_adjacent_repetition_still_blocks(self):
        for text in ("word word word", "Word\tword\nWORD", "Read the the the value"):
            with self.subTest(text=text):
                self.assertIn("REPEATED_WORD", codes("Read the value", text))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.verification.meaning_checks",
        "kaizen_components.reprose_engine.verification.meaning_words",
        "kaizen_components.reprose_engine.verification.prelint",
        "kaizen_components.reprose_engine.verification.semantic_scope",
        "kaizen_components.reprose_engine.verification.text_signatures",
    ],
}


if __name__ == "__main__":
    unittest.main()
