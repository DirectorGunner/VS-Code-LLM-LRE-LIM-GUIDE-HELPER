"""Complete English abbreviations do not become dotted C++ identifiers."""

import unittest

from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class ProseAbbreviationTests(unittest.TestCase):
    def test_complete_prose_abbreviations_are_editable(self):
        for source, candidate in (
            ("values i.e. entries", "values that is entries"),
            ("values e.g. entries", "values for example entries"),
            ("i.e. after padding", "that is after padding"),
            ("values (i.e. after padding)", "values (that is after padding)"),
            ("values i.e., entries", "values that is entries"),
        ):
            with self.subTest(source=source):
                delta = critical_token_delta(source, candidate)
                self.assertEqual(delta["lost"], [])
                self.assertEqual(delta["added"], [])

    def test_technical_uses_stay_protected(self):
        for source in (
            "field i.e.", "member e.g.", "call i.e.", "identifier e.g.",
            "field i.e. Value", "member e.g. Value", "call i.e. Value",
            "values i.e", "values e.g", "i.e.value", "e.g.value",
            "x + i.e.", "i.e. + x", "Fn(i.e.)", "i.e()", "e.g()",
            "x + i.e. Value", "Fn(i.e. Value)",
            "`i.e.`", '"i.e."', "<code>e.g.</code>",
            "[label](i.e.)", "I.E.", "E.G.",
        ):
            with self.subTest(source=source):
                self.assertTrue(critical_token_delta(source, "values")["lost"])

    def test_exact_cad_candidate_still_loses_real_tokens(self):
        source = (" Index of the 3 vertices of each triangle in the local VertexIndices "
                  "i.e. Triangle(a,b,c) use VertexIndices[a], VertexIndices[b], VertexIndices[c] ")
        candidate = (" For each triangle, indexes for its 3 vertices reside in the local "
                     "VertexIndices[a], VertexIndices[b], VertexIndices[c] ")
        lost = critical_token_delta(source, candidate)["lost"]
        self.assertEqual([token["value"] for token in lost], ["VertexIndices", "Triangle"])

    def test_abbreviation_does_not_hide_following_code_loss(self):
        for abbreviation in ("i.e.", "e.g."):
            delta = critical_token_delta(f"values {abbreviation} InputNode()", "values")
            self.assertIn("InputNode", [token["value"] for token in delta["lost"]])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.verification.critical_tokens"],
}


if __name__ == "__main__":
    unittest.main()
