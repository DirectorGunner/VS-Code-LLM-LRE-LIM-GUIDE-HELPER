"""Contrastive preparation regressions across prose, technical expressions and code."""

import unittest
from dataclasses import replace

from kaizen_components.reprose_engine.classification.catalog import active_catalog, using_catalog
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class PreparationGeneralizationTests(unittest.TestCase):
    def test_comparison_annotations_do_not_invent_calls(self):
        for text, name in (
            ("Returns true if value A is equal to value B (A == B).", "B"),
            ("Values A and B are equal (A == B) within tolerance.", "equal"),
            ("The count x is less than count y (x < y).", "y"),
            ("Counts x and y are unequal (x != y).", "unequal"),
        ):
            with self.subTest(text=text):
                tokens = critical_token_delta(text, text)["source"]
                self.assertNotIn(("call_identifier", name), {(t["kind"], t["value"]) for t in tokens})

    def test_coordinate_annotations_do_not_invent_calls(self):
        for text, name in (
            ("Rotates around axis (0,0,1).", "axis"),
            ("The path passes through point (-2,3,4).", "point"),
            ("Translate along direction (1,0,0).", "direction"),
            ("Measure from origin (0.,0.,0.).", "origin"),
        ):
            with self.subTest(text=text):
                tokens = critical_token_delta(text, text)["source"]
                self.assertNotIn(("call_identifier", name), {(t["kind"], t["value"]) for t in tokens})

    def test_annotation_context_preserves_actual_calls_and_corruption(self):
        for text, name in (
            ("Call equal (A == B).", "equal"),
            ("Invoke axis (0,0,1).", "axis"),
            ("The function point (-2,3,4).", "point"),
            ("InputNode (A == B)", "InputNode"),
            ("axis (0,0,1)", "axis"),
            ("A is equal to predicate (A == B).", "predicate"),
            ("A and B are equal to predicate (A == B).", "predicate"),
            ("The method equal (A == B).", "equal"),
            ("Translate along Axis (1,0,0).", "Axis"),
        ):
            with self.subTest(text=text):
                tokens = critical_token_delta(text, text)["source"]
                self.assertIn(("call_identifier", name), {(t["kind"], t["value"]) for t in tokens})
        for source, candidate in (
            ("A and B are equal (A == B).", "A and B are equal (A != B)."),
            ("The count x is less than y (x < y).", "The count x is less than y (x > y)."),
            ("Rotates around axis (0,0,1).", "Rotates around axis (0,1,0)."),
            ("The path passes through point (-2,3,4).", "The path passes through point (2,3,4)."),
        ):
            with self.subTest(source=source):
                delta = critical_token_delta(source, candidate)
                self.assertTrue(delta["lost"] or delta["added"] or delta["order_changed"])

    def test_comparison_expression_bytes_remain_outside_editable_prose(self):
        for source, expression in (
            ("The count x is less than y (x < y).", "x < y"),
            ("Values A and B are equal (A == B).", "A == B"),
        ):
            document = parse_document((source + "\n").encode(), "fixture/comparison.md")
            self.assertEqual(render_document(document, {}), (source + "\n").encode())
            start = source.index(expression)
            self.assertFalse(any(span.start < start + len(expression) and span.end > start
                                 for span in document.editable_spans))

    def test_older_pinned_catalog_keeps_conservative_annotation_behavior(self):
        catalog = active_catalog()
        patterns = {key: value for key, value in catalog.patterns.items()
                    if not key.startswith("common.parenthetical.comparison")
                    and key != "common.parenthetical.coordinate_annotation"}
        with using_catalog(replace(catalog, patterns=patterns)):
            for text, name in (("A is equal to B (A == B).", "B"), ("Rotates around axis (0,0,1).", "axis")):
                tokens = critical_token_delta(text, text)["source"]
                self.assertIn(("call_identifier", name), {(t["kind"], t["value"]) for t in tokens})

    def test_explanatory_lists_and_formulas_do_not_invent_calls(self):
        for text, name in (
            ("The save (Cooking, EditorDomain) completes later.", "save"),
            ("Each package (Client, Server) has a destination.", "package"),
            ("Compute the cross product as (uz*vx - ux*vz).", "as"),
            ("Use the IDE (Visual Studio, Rider) to inspect the result.", "IDE"),
            ("The PackageWriter (.uasset, .uexp, .ubulk) preserves the output.", "PackageWriter"),
        ):
            with self.subTest(text=text):
                tokens = critical_token_delta(text, text)["source"]
                self.assertNotIn(("call_identifier", name), {(t["kind"], t["value"]) for t in tokens})

    def test_real_spaced_invocations_and_expression_corruption_remain_protected(self):
        for source, candidate in (
            ("Call save (Cooking, EditorDomain).", "Keep save with Cooking and EditorDomain."),
            ("Invoke package (Client, Server).", "Use package with Client and Server."),
            ("InputNode (Value)", "InputNode exists with Value"),
            ("Call IDE (Visual Studio, Rider).", "Use the IDE (Visual Studio, Rider)."),
            ("The function save (Client, Server).", "The save (Client, Server)."),
            ("Compute the value as (uz*vx - ux*vz).", "Compute the value as (uz*vx + ux*vz)."),
        ):
            with self.subTest(source=source):
                delta = critical_token_delta(source, candidate)
                self.assertTrue(delta["lost"] or delta["added"] or delta["order_changed"])

    def test_table_quoted_expression_is_owned_as_complete_literals(self):
        for expression in ('"/L10N/" + "*"', '"/assets/" + "*.bin"', '"red" + "blue"'):
            source = f"| Description |\n| --- |\n| Build the path by adding {expression} before lookup. |\n"
            document = parse_document(source.encode(), "fixture/table.md")
            self.assertEqual(render_document(document, {}), source.encode())
            begin = source.index(expression)
            exposed = [span.text for span in document.editable_spans
                       if span.start < begin + len(expression) and span.end > begin]
            self.assertEqual(exposed, [], (expression, exposed))
            self.assertTrue(any("Build the path" in span.text for span in document.editable_spans))

    def test_unfenced_function_body_is_not_authored_as_narrative(self):
        code = ("void Worker::Run()\n {\n Vec Direction = Forward();\n\n"
                "const Vec Start = Position() - Direction * 2;\n HitResult Impact;\n\n"
                "if (!World()->Trace(Impact, Start, End))\n {\n // fallback\n"
                " Impact.Normal = -Direction;\n }\n Worker::Finish();\n }\n")
        source = "# Example Code\n\n" + code + "\n# Details\n\nThe worker keeps the result for later use.\n"
        document = parse_document(source.encode(), "fixture/example.md")
        self.assertEqual(render_document(document, {}), source.encode())
        begin, end = source.index(code), source.index(code) + len(code)
        exposed = [span.text for span in document.editable_spans if span.start < end and span.end > begin]
        self.assertEqual(exposed, [])
        self.assertTrue(any("worker keeps" in span.text for span in document.editable_spans))

    def test_function_ownership_ignores_braces_in_comments_and_literals(self):
        for content in ('const char* value = "}";', '// }', '/* } */',
                        'const char* value = R"tag(} " {)tag";'):
            with self.subTest(content=content):
                code = "void Run() {\n " + content + "\n\n if (Ready()) { Finish(); }\n}\n"
                source = code + "\nThe worker retains its result after the call.\n"
                document = parse_document(source.encode(), "fixture/mixed.md")
                self.assertEqual(render_document(document, {}), source.encode())
                self.assertFalse(any(span.start < len(code) for span in document.editable_spans))
                self.assertTrue(any("worker retains" in span.text for span in document.editable_spans))

    def test_prose_under_an_example_heading_stays_editable(self):
        source = ("# Example Code\n\nThe operator checks the result before continuing.\n\n"
                  "The expression is discussed here without supplying an executable example.\n")
        document = parse_document(source.encode(), "fixture/prose.md")
        self.assertEqual(render_document(document, {}), source.encode())
        self.assertTrue(any("operator checks" in span.text for span in document.editable_spans))
        self.assertTrue(any("expression is discussed" in span.text for span in document.editable_spans))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine"],
}


if __name__ == "__main__":
    unittest.main()
