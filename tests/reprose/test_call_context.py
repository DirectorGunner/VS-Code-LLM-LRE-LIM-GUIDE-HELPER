"""Contextual critical-token false alarms and genuine invocation protection."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class CallContextTests(unittest.TestCase):
    def tokens(self, text):
        return {(row["kind"], row["value"]) for row in critical_token_delta(text, text)["source"]}

    def test_explanations_keep_identifier_without_inventing_invocation(self):
        for explanation in (
            "can be NULL", "and we don't have to compare the values", "and loads it",
            "physics-thread shape instance data", "indexed by order in which entries occur",
            "for dynamic particles only", "see GetConvexFeature()", "same as previous values",
            "aside from another call to Update()", "or Collisions", "see ConstraintPool initialization",
            "should be null", "one for each type", "FEvolutionResimCache by default",
            "invoked from AdvanceClustering", "treating each vector as a 128 bit field",
            "aka no vertices are independent", "e.g. VirtualAlloc() seems to have 64KB pages",
            "i.e. after padding", "so noted in comments", "debug use only",
            'with "debug"', "for 2 workers",
            "except when you call it on the cached instance", "otherwise modify how Scope::Value is handled",
            "distinct from whether we *should* spawn it", "likewise, A = B^T",
            "i.e., an empty range is one where Begin==End", "Value * Dt, because these are corrections",
            "one linear, one nonlinear", "applying when you pass a data range via Options",
            "same as [Other](https://example.test/reference)",
        ):
            with self.subTest(explanation=explanation):
                tokens = self.tokens(f"InputNode ({explanation})")
                self.assertIn(("identifier", "InputNode"), tokens)
                self.assertNotIn(("call_identifier", "InputNode"), tokens)

    def test_genuine_expression_arguments_remain_invocations(self):
        for argument in (
            "", "Value", "0", "a and b", "a or b", "not flag", "new Widget",
            "sizeof (Value)", "throw Error{}", "co_await task", "static_cast<T>(value)",
            '"for the worker"', 'R"tag(for the worker)tag"', "see", "see()",
            "with", "A, B", "Namespace::Value", 'Check("can be anything")',
            "in + Offset", "from * Scale", "with == Value", "as < Limit",
            "in and Offset", "from or Mask", "with bitand Flags", "as xor Mask",
            "otherwise + Offset", "except == Value", "distinct * Value", "because && these",
            "when and Value", '"one linear, one nonlinear"', '"when you call it"',
            "in<Limit> Value", "same<Limit> as", "same [as](Value)",
        ):
            with self.subTest(argument=argument):
                self.assertIn(("call_identifier", "InputNode"), self.tokens(f"InputNode ({argument})"))

    def test_direct_invocation_cues_win(self):
        for prefix in ("Call", "Invoke", "Do not call"):
            self.assertIn(("call_identifier", "InputNode"), self.tokens(f"{prefix} InputNode (the default)"))

    def test_noun_tuple_is_not_an_invocation(self):
        self.assertNotIn(("call_identifier", "boundary"), self.tokens("A default boundary (0., 1., 0., 1.)"))
        for text, name in (
            ("Call boundary (0., 1., 0., 1.)", "boundary"),
            ("The DefaultBoundary (0., 1., 0., 1.)", "DefaultBoundary"),
            ("the function compute (0)", "compute"),
        ):
            self.assertIn(("call_identifier", name), self.tokens(text))

    def test_explanation_does_not_waive_identifier_or_call_changes(self):
        for source, candidate in (
            ("InputNode (can be NULL)", "OutputNode (can be NULL)"),
            ("InputNode (Value)", "InputNode exists with Value"),
            ("InputNode (Value)", "OtherNode (Value)"),
            ("InputNode (in<Limit> Value)", "InputNode handles (in<Limit> Value)"),
            ("InputNode (same [as](Value))", "InputNode handles (same [as](Value))"),
        ):
            delta = critical_token_delta(source, candidate)
            self.assertTrue(delta["lost"] or delta["added"])

    def test_comments_and_lambda_bodies_cannot_supply_an_english_exemption(self):
        for argument in (
            "Value /* because these are corrections */",
            "Value /* one linear, one nonlinear */",
            "Value // when you call it",
            "[] { because these; return these; }()",
            "[&] { /* otherwise modify the value */ return Value; }()",
            "Value /* same as [Other](https://example.test/reference) */",
        ):
            with self.subTest(argument=argument):
                self.assertIn(("call_identifier", "InputNode"), self.tokens(f"InputNode ({argument})"))
                delta = critical_token_delta(f"InputNode ({argument})", f"InputNode handles ({argument})")
                self.assertTrue(delta["lost"] or delta["added"])


class DefaultConceptTests(unittest.TestCase):
    def defaults(self, source, candidate):
        return critical_token_delta(source, candidate)["default_concepts"]

    def test_inflections_preserve_default_concept(self):
        for candidate in ("default", "defaults", "defaulted", "defaulting", "by default"):
            self.assertFalse(self.defaults("default", candidate)["changed"])

    def test_otherwise_fallback_is_one_concept(self):
        delta = self.defaults("Otherwise, defaults to logging to the normal channels.",
                              "Otherwise it logs to the normal channels.")
        self.assertEqual(delta, {"source_count": 1, "candidate_count": 1, "changed": False})

    def test_unrelated_otherwise_paraphrases_do_not_gain_a_new_gate(self):
        self.assertFalse(self.defaults("Otherwise it logs.", "If that fails it logs.")["changed"])

    def test_fallback_recast_requires_same_action_object_and_subject(self):
        source = "Otherwise, defaults to logging to the normal channels."
        for candidate in (
            "Otherwise it writes to the normal channels.",
            "Otherwise it logs to the error channels.",
            "Otherwise they log to the normal channels.",
            "It logs to the normal channels.",
        ):
            self.assertTrue(self.defaults(source, candidate)["changed"])

    def test_fallback_payload_does_not_end_inside_numeric_or_member_tokens(self):
        source = "Otherwise, defaults to logging to target.part."
        self.assertTrue(self.defaults(source, "Otherwise it logs to target.other.")["changed"])
        source = "Otherwise, defaults to logging to channel 0.0."
        self.assertTrue(self.defaults(source, "Otherwise it logs to channel 0.1.")["changed"])
        self.assertFalse(self.defaults(source, "Otherwise it logs to channel 0.0.")["changed"])

    def test_default_removal_and_multiplicity_still_block(self):
        for source, candidate in (
            ("Uses zeros by default.", "Uses zeros."),
            ("The defaults include two default settings.", "The settings include two defaults."),
            ("This defaults to zero; otherwise another default applies.", "Otherwise another default applies."),
        ):
            self.assertTrue(self.defaults(source, candidate)["changed"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.critical_tokens"],
}


if __name__ == "__main__":
    unittest.main()
