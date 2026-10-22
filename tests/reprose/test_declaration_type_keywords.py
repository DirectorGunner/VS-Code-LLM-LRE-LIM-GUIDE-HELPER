"""Operator keywords are not declaration types; their genuine code uses stay protected."""

import re
import unittest

from kaizen_components.reprose_engine.markdown.cpp_patterns import _CPP_FRAGMENT_TYPE_PATTERN
from kaizen_components.reprose_engine.markdown.declaration_syntax import (
    embedded_declaration_ranges, is_operator_signature, is_standalone_function_declaration,
)
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.text_signatures import (
    _embedded_functional_statement_signature,
)


KEYWORDS = ("and", "and_eq", "bitand", "bitor", "compl", "not", "not_eq", "or", "or_eq", "xor", "xor_eq")
SOURCE = "To use FCommandChange you must implement Apply() and Revert()Revert() is called to"
CANDIDATE = "With FCommandChange, you must implement Apply() and Revert(); a call to Revert() is made for"


class DeclarationTypeKeywordTests(unittest.TestCase):
    def assert_protected(self, code):
        document = parse_document((code + "\n").encode(), "fixture.md")
        self.assertFalse(document.editable_spans, code)
        span = document.immutable_spans[0]
        verdict = verify_candidate(
            document.raw, document.rel,
            [{"span_id": span.span_id, "replacement_text": "Changed " + span.text}],
            source_sha256=document.source_sha256,
        )
        self.assertFalse(verdict.deterministic_ok)
        self.assertIn("FID_IMMUTABLE_SPAN_PATCH", verdict.blocking_codes)

    def test_all_alternative_operators_are_refused_only_at_base_type_position(self):
        for keyword in KEYWORDS:
            for prefix in ("", "const ", "typename ", "typename const "):
                for suffix in ("", "*", "&"):
                    base = prefix + keyword + suffix
                    with self.subTest(base=base):
                        self.assertIsNone(re.fullmatch(_CPP_FRAGMENT_TYPE_PATTERN, base))
                        declaration = base + " Revert();"
                        self.assertFalse(is_standalone_function_declaration(declaration))
                        self.assertEqual(embedded_declaration_ranges(declaration), [])

    def test_retained_source_and_candidate_have_no_synthetic_functional_signature(self):
        for text in (SOURCE, CANDIDATE):
            with self.subTest(text=text):
                self.assertEqual(embedded_declaration_ranges(text), [])
                self.assertEqual(_embedded_functional_statement_signature(text), ())
                document = parse_document((text + "\n").encode(), "fixture.md")
                self.assertTrue(any("Apply() and Revert()" in span.text for span in document.editable_spans))

    def test_retained_rewrite_passes_canonical_parser_render_and_verifier(self):
        document = parse_document((SOURCE + "\n").encode(), "fixture.md")
        spans = [span for span in document.editable_spans if span.text == SOURCE]
        self.assertEqual(len(spans), 1)
        patches = [{"span_id": spans[0].span_id, "replacement_text": CANDIDATE}]
        rendered = render_document(document, {spans[0].span_id: CANDIDATE})
        self.assertEqual(rendered, (CANDIDATE + "\n").encode())
        verdict = verify_candidate(
            document.raw, document.rel, patches, source_sha256=document.source_sha256,
            required_span_ids=[spans[0].span_id],
        )
        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())
        self.assertNotIn("FID_FUNCTIONAL_CODE_PATCH", verdict.blocking_codes)

    def test_legitimate_types_and_keyword_prefix_aliases_remain_protected(self):
        types = ("void", "result", "ns::result", "const ns::result&", "typename T::result")
        types += tuple(f"{keyword}_type" for keyword in KEYWORDS)
        types += ("andType", "notable", "orange", "ns::and_type", "const ns::or_type*")
        for base in types:
            code = base + " Revert();"
            with self.subTest(code=code):
                self.assertTrue(is_standalone_function_declaration(code))
                self.assertEqual(embedded_declaration_ranges(code), [(0, len(code))])
                self.assert_protected(code)

    def test_actual_alternative_operator_declarations_remain_protected(self):
        for keyword in KEYWORDS:
            parameters = "" if keyword in {"not", "compl"} else "const FThing& Other"
            code = f"operator {keyword}({parameters}) const;"
            with self.subTest(code=code):
                self.assertTrue(is_operator_signature(code))
                self.assert_protected(code)

    def test_template_default_and_body_boolean_expressions_remain_protected(self):
        declarations = (
            "TEnableIf<(Ready and Enabled), int> Revert();",
            "TEnableIf<(Ready or not Enabled), int> Revert();",
            "Result Revert(bool enabled = Ready and Enabled);",
            "Result Revert(bool enabled = Ready or not Enabled);",
            "Result Revert(int mask = Mask bitand Other);",
            "bool Revert() { return Ready and Enabled; }",
        )
        for code in declarations:
            with self.subTest(code=code):
                self.assertEqual(embedded_declaration_ranges(code), [(0, len(code))])
                self.assertIn(code, _embedded_functional_statement_signature(code))
                self.assert_protected(code)
        for code in ("operator bool() requires Valid<T> and (sizeof(T) > 4)",
                     "operator bool() requires Valid<T> or ns::Ready<T>"):
            with self.subTest(code=code):
                self.assertTrue(is_operator_signature(code))
                self.assert_protected(code)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.cpp_patterns",
        "kaizen_components.reprose_engine.markdown.declaration_syntax",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.text_signatures",
    ],
}


if __name__ == "__main__":
    unittest.main()
