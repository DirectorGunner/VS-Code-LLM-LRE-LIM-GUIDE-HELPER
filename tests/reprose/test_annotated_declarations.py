"""Annotated qualified definitions own their code bytes without consuming surrounding prose."""

import unittest

from kaizen_components.reprose_engine.markdown.declaration_syntax import embedded_declaration_ranges
from kaizen_components.reprose_engine.markdown.code_detection import (
    _cpp_statement_ranges, _is_functional_line,
)
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.text_signatures import (
    _embedded_functional_statement_signature,
)


FUNCTION = (
    "void FORCENOINLINE UE_DEBUG_SECTION FDebug::CheckVerifyFailed( const ANSICHAR* Expr, "
    "const ANSICHAR* File, int32 Line, void* ProgramCounter, const FmtType& Format, Types... Args) "
    "{ static_assert([TIsArrayOrRefOfTypeByPredicate::Value]"
    "(https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Core/TIsArrayOrRefOfTypeByPredicate_1), "
    '"Formatting string must be a TCHAR array."); static_assert(TIsValidVariadicFunctionArg::Value && ...), '
    '"Invalid argument(s) passed to CheckVerifyFailed()"); return CheckVerifyFailedImpl(Expr, File, Line, '
    "ProgramCounter, (const TCHAR*)Format, Args...); }"
)
BEFORE = ('"check" expressions are only evaluated if enabled. "verify" expressions are always evaluated, '
          "but only cause an error if enabled. template  ")
AFTER = (" MSVC (v19.00.24215.1 at time of writing) ignores no-inline attributes on lambdas. "
         "This can be worked around by calling the lambda from inside this templated "
         "(and correctly non-inlined) function.")


class AnnotatedDeclarationTests(unittest.TestCase):
    def document(self):
        return parse_document((BEFORE + FUNCTION + AFTER + "\n").encode(), "fixture.md")

    def test_exact_retained_function_is_immutable_and_surrounding_prose_is_editable(self):
        source = BEFORE + FUNCTION + AFTER
        start, end = len(BEFORE), len(BEFORE) + len(FUNCTION)
        self.assertEqual(embedded_declaration_ranges(source), [(start, end)])
        self.assertIn(FUNCTION, _embedded_functional_statement_signature(source))
        document = self.document()
        self.assertTrue(any(span.end <= start for span in document.editable_spans))
        self.assertTrue(any(span.start >= end for span in document.editable_spans))
        self.assertFalse(any(span.start < end and start < span.end for span in document.editable_spans))
        immutable = b"".join(document.raw[max(span.start, start):min(span.end, end)]
                             for span in document.immutable_spans if span.start < end and start < span.end)
        self.assertEqual(immutable, FUNCTION.encode())

    def test_surrounding_rewrite_preserves_function_bytes_through_canonical_verifier(self):
        document = self.document()
        for old, new in (
            ("expressions are only evaluated if enabled.", "evaluation happens only if enabled."),
            (AFTER.split(") ", 1)[1],
             "does not respect no-inline annotations for lambdas. To work around this behavior, "
             "invoke the lambda within this template function, which correctly prevents inlining."),
        ):
            with self.subTest(old=old):
                span = next(span for span in document.editable_spans if old in span.text)
                replacement = span.text.replace(old, new)
                patches = [{"span_id": span.span_id, "replacement_text": replacement}]
                rendered = render_document(document, {span.span_id: replacement})
                self.assertEqual(rendered, document.raw.replace(old.encode(), new.encode(), 1))
                self.assertIn(FUNCTION.encode(), rendered)
                verdict = verify_candidate(document.raw, document.rel, patches,
                                           source_sha256=document.source_sha256, required_span_ids=[span.span_id])
                self.assertTrue(verdict.deterministic_ok, verdict.to_dict())

    def test_version_aside_is_immutable_when_embedded_in_prose(self):
        prefix = "MSVC (v19.00.24215.1 at time of writing)"
        source = BEFORE + FUNCTION + AFTER
        start = source.index(prefix)
        self.assertIn((start, start + len(prefix)), _cpp_statement_ranges(source))
        document = self.document()
        self.assertFalse(any(span.start < start + len(prefix) and start < span.end
                             for span in document.editable_spans))
        span = next(span for span in document.immutable_spans if prefix in span.text)
        verdict = verify_candidate(document.raw, document.rel, [{
            "span_id": span.span_id, "replacement_text": span.text.replace("v19.00", "v20.00"),
        }], source_sha256=document.source_sha256)
        self.assertIn("FID_IMMUTABLE_SPAN_PATCH", verdict.blocking_codes)

    def test_version_aside_does_not_release_macros_or_functional_tails(self):
        for code in (
            "CHECK(x > 0);",
            "TOOL (v1.2 at time of writing) + Value;",
            "TOOL (v1.2 at time of writing) ignores these attributes on lambdas",
        ):
            with self.subTest(code=code):
                self.assertTrue(_is_functional_line(code))
                self.assertFalse(parse_document((code + "\n").encode(), "fixture.md").editable_spans)

    def test_version_metadata_preserves_any_acronym_and_keeps_sentence_editable(self):
        for name in ("META_FIELD", "DECLARE_EVENT", "TOOL"):
            prefix = name + " (v1.2 at time of writing)"
            tail = " ignores these attributes on nested lambdas even when the enclosing function has explicit annotations.\n"
            document = parse_document((prefix + tail).encode(), "fixture.md")
            self.assertTrue(any(prefix in span.text for span in document.immutable_spans))
            self.assertTrue(any("ignores these attributes" in span.text for span in document.editable_spans))

    def test_function_literal_identifier_and_body_edits_are_rejected(self):
        document = self.document()
        mutations = (
            ("Formatting string must be a TCHAR array.", "A TCHAR array is required for the Formatting string."),
            ("FDebug::CheckVerifyFailed", "FDebug :: CheckVerifyFailed"),
            ("return CheckVerifyFailedImpl", "return OtherCheckImpl"),
        )
        for original, replacement in mutations:
            with self.subTest(original=original):
                span = next(span for span in document.immutable_spans if original in span.text)
                verdict = verify_candidate(document.raw, document.rel, [{
                    "span_id": span.span_id, "replacement_text": span.text.replace(original, replacement),
                }], source_sha256=document.source_sha256)
                self.assertFalse(verdict.deterministic_ok)
                self.assertIn("FID_IMMUTABLE_SPAN_PATCH", verdict.blocking_codes)

    def test_annotations_are_position_bounded_and_not_name_whitelisted(self):
        declarations = (
            "void ATTRIBUTE SECTION ns::Run(int Value) { return; }",
            "int _ANNOTATION ns::Run() { return 1; }",
            "result ATTRIBUTE ns::Run(value item);",
            "TArray<int> ATTRIBUTE ns::Run();",
            "const ns::Result& SECTION ns::Get() const;",
            "void ns::Run(int Value);",
            "bool SECTION ns::Thing::operator()(int Value) const { return Value != 0; }",
        )
        for code in declarations:
            with self.subTest(code=code):
                self.assertEqual(embedded_declaration_ranges(code), [(0, len(code))])
                self.assertIn(code, _embedded_functional_statement_signature(code))
                document = parse_document((code + "\n").encode(), "fixture.md")
                self.assertFalse(document.editable_spans)

    def test_annotation_words_do_not_supply_missing_type_or_parameter_evidence(self):
        for prose in (
            "Use ATTRIBUTE ns::Run() to inspect the current state.",
            "Call SOME_MACRO FDebug::Run(Value) to inspect the current state.",
            "The type SOME_MACRO FDebug::Run() explains this operation.",
            "Use FDebug::Run() to inspect the current state.",
            "and Revert(); a call to Revert() is made for this operation.",
            "void ATTRIBUTE ns::Run(the current state) { return; }",
        ):
            with self.subTest(prose=prose):
                self.assertEqual(embedded_declaration_ranges(prose), [])

    def test_unbalanced_definition_or_literal_does_not_gain_complete_ownership(self):
        for code in (
            "void ATTRIBUTE ns::Run(int Value { return; }",
            "void ATTRIBUTE ns::Run(int Value) { return;",
            'void ATTRIBUTE ns::Run(int Value) { static_assert(true, "unterminated); }',
        ):
            with self.subTest(code=code):
                self.assertEqual(embedded_declaration_ranges(code), [])

    def test_complete_documentation_link_is_atomic_without_losing_body_offsets(self):
        code = 'void ATTRIBUTE ns::Run() { static_assert([Ready](https://example.test/}), "message"); }'
        source = "Surrounding prose. " + code + " More surrounding prose."
        start = source.index(code)
        self.assertEqual(embedded_declaration_ranges(source), [(start, start + len(code))])
        self.assertIn(code, _embedded_functional_statement_signature(source))

    def test_link_handling_does_not_hide_real_comments_raw_urls_or_incomplete_syntax(self):
        for body in (
            "{ // [Ready](https://example.test/) }",
            "{ https://example.test/ }",
            "{ [Ready](https://example.test/ }",
            "{ [Ready(https://example.test/) }",
            "{ [Ready](https://example.test/})",
            "{ [Ready](https://example.test/) // real comment }",
            "{ [Ready](https://example.test/\npath) }",
        ):
            with self.subTest(body=body):
                self.assertEqual(embedded_declaration_ranges("void ATTRIBUTE ns::Run() " + body), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.code_detection",
        "kaizen_components.reprose_engine.markdown.declaration_syntax",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.text_signatures",
    ],
}


if __name__ == "__main__":
    unittest.main()
