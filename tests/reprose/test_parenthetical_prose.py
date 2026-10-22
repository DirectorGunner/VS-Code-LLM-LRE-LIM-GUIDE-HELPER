"""Parenthetical prose stays editable without weakening C++ source protection."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.reprose.parenthetical_prose_support import DESCRIPTIONS, REWRITES, ParentheticalProseFixture
from kaizen_components.reprose_engine.markdown.code_detection import _is_formula, _is_functional_line
from kaizen_components.reprose_engine.markdown.declaration_syntax import (
    embedded_declaration_ranges,
    is_function_head_fragment,
    is_operator_signature,
    is_standalone_function_declaration,
)
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta
from kaizen_components.reprose_engine.verification.markdown_fidelity import _malformed_markdown_fidelity_findings
from kaizen_components.reprose_engine.verification.text_signatures import (
    _embedded_functional_statement_signature,
    _is_flattened_functional_code,
)
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans


class ParentheticalProseTests(ParentheticalProseFixture):
    def test_parenthetical_descriptions_are_not_declarations(self):
        for description in DESCRIPTIONS:
            with self.subTest(description=description):
                self.assertFalse(_is_functional_line(description))
                self.assertFalse(_is_flattened_functional_code(description))

    def test_paragraph_rewrites_pass_full_verifier(self):
        for description, replacements in zip(DESCRIPTIONS, REWRITES, strict=True):
            with self.subTest(description=description):
                self.assert_rewrite_passes(description + "\n", replacements)

    def test_table_description_rewrites_pass_full_verifier(self):
        for description, replacements in zip(DESCRIPTIONS, REWRITES, strict=True):
            with self.subTest(description=description):
                source = "| Name | Description |\n| --- | --- |\n| Entry | " + description + " |\n"
                self.assert_rewrite_passes(source, replacements)

    def test_default_parenthetical_preserves_identifier_kind(self):
        source = "If not an InvalidRange (which is the default), we will always be able "
        source += "to see the target that has already been seen if they are within this "
        source += "range of their last seen location."
        candidate = "When it is not an InvalidRange (the default), a previously seen "
        candidate += "target is always visible if it is within this range of its last seen location."
        delta = critical_token_delta(source, candidate)
        self.assertEqual(delta["lost"], [])
        self.assertEqual(delta["added"], [])
        self.assertFalse(delta["order_changed"])
        for side in ("source", "candidate"):
            self.assertIn(
                ("identifier", "InvalidRange"),
                [(item["kind"], item["value"]) for item in delta[side]],
            )
        self.assert_rewrite_passes(source + "\n", ((source, candidate),))

    def test_default_explanation_does_not_remove_identifier_fidelity(self):
        source = "The value uses InvalidRange (the default)."
        delta = critical_token_delta(source, source.replace("InvalidRange", "OtherRange"))
        self.assertIn("InvalidRange", [item["value"] for item in delta["lost"]])
        self.assertIn("OtherRange", [item["value"] for item in delta["added"]])

    def test_real_calls_retain_call_identity(self):
        calls = (
            ("Call InvalidRange (Value)", "InvalidRange"),
            ("Call InvalidRange (the default)", "InvalidRange"),
            ("Invoke run (Value)", "run"),
            ("InvalidRange ()", "InvalidRange"),
            ("InvalidRange (0)", "InvalidRange"),
            ("InvalidRange (A, B)", "InvalidRange"),
            ("InvalidRange (Namespace::Value)", "InvalidRange"),
            ("InvalidRange (a and b)", "InvalidRange"),
            ("InvalidRange (new Widget)", "InvalidRange"),
            ("request(s)", "request"),
        )
        for source, name in calls:
            with self.subTest(source=source):
                delta = critical_token_delta(source, source.replace(name, "ChangedCall", 1))
                self.assertIn(
                    ("call_identifier", name),
                    [(item["kind"], item["value"]) for item in delta["lost"]],
                )

    def test_ordinary_pascalcase_explanations_do_not_become_calls(self):
        for source in ("from (PascalCase)", "heap (PascalCase)", "device (PascalCase)"):
            with self.subTest(source=source):
                tokens = critical_token_delta(source, source)["source"]
                self.assertNotIn("call_identifier", [item["kind"] for item in tokens])

    def test_capitalized_default_parameter_keeps_call_identity(self):
        source = "InvalidRange (the Default)"
        tokens = critical_token_delta(source, source)["source"]
        self.assertIn(
            ("call_identifier", "InvalidRange"),
            [(item["kind"], item["value"]) for item in tokens],
        )

    def test_annotation_and_qualifier_declarations_remain_protected(self):
        for declaration in (
            "result run(_In_ Value item)",
            "result run(pointer __restrict value)",
        ):
            with self.subTest(declaration=declaration):
                self.assertTrue(is_standalone_function_declaration(declaration))
                self.assertTrue(_is_flattened_functional_code(declaration))
                self.assert_protected(declaration)

    def test_raw_string_defaults_preserve_complete_and_unfinished_declarations(self):
        for literal in ('R"tag(a " ) text)tag"', 'u8R"(a " ) text)"'):
            with self.subTest(literal=literal):
                declaration = "result run(const char* value = " + literal + ")"
                self.assertTrue(is_standalone_function_declaration(declaration))
                self.assertTrue(_is_flattened_functional_code(declaration))
                self.assert_protected(declaration)
                fragment = declaration[:-1] + ","
                self.assertTrue(is_function_head_fragment(fragment))
                self.assert_protected(fragment)

    def test_digit_separator_does_not_hide_outer_parameter_closure(self):
        declaration = "result run(int count = 1'000)"
        self.assertTrue(is_standalone_function_declaration(declaration))
        self.assertFalse(is_function_head_fragment(declaration))
        self.assert_protected(declaration)
        self.assertTrue(is_function_head_fragment(declaration[:-1] + ","))

    def test_unnamed_qualified_parameter_aliases_require_structural_evidence(self):
        for declaration in (
            "result destination(namespace_name::type);",
            "result destination(scope::type) const",
            "result_type destination(scope::type)",
        ):
            with self.subTest(declaration=declaration):
                self.assertTrue(is_standalone_function_declaration(declaration))
                self.assertTrue(_is_flattened_functional_code(declaration))
                self.assert_protected(declaration)

    def test_call_mentions_do_not_consume_a_prose_return_type(self):
        for text in ("See Foo()", "Ideally CreatePhysicsState()",
                     "Reached destination (EPathFollowingResult::Success)"):
            with self.subTest(text=text):
                self.assertFalse(is_standalone_function_declaration(text))
                self.assertEqual(embedded_declaration_ranges(text), [])
                self.assertFalse(_is_functional_line(text))

    def test_real_replay_narrative_boundaries_stay_editable(self):
        cases = (
            ("aimodule-2", "Reached destination (EPathFollowingResult::Success)", "Reached", "Arrival at"),
            ("chaos-117", "Particle Space == Actor Space (Transforms) Velocities in CoM Space.",
             "(Transforms) Velocities", "(Transforms); velocities"),
            ("chaos-2", "Particle Space == Actor Space (Transforms) Velocities in CoM Space.",
             "(Transforms) Velocities", "(Transforms), velocities"),
            ("chaos-160", "The entry contains INDEX_NONE (or uninitialized)", "or uninitialized", "or left uninitialized"),
            ("chaos-18", "Starting support direction in the Minkowski Sum. See GJKDistanceInitialVFromDirection().",
             "See", "Refer to"),
            ("uinstancedskinnedmeshcomponent-4", "Return true if CreatePhysicsState() should be called. "
             "Ideally CreatePhysicsState() should always succeed", "Ideally", "Ideally,"),
            ("aimodule", "TCounter::Type GetNextAvailableID() - returns next available ID and advances "
             "the internal counter uint32 GetSize() const - returns number of unique IDs created so far "
             "OnIndexForced(TCounter::Type Index) - called when given Index has been force-used.",
             "created so far", "created up to now"),
            ("aimodule-resource", "Structure used to define which subsystem requested locking of a specific "
             "AI resource (like movement, logic, etc.)", "like movement, logic, etc.", "movement or logic, for example"),
            ("chaos-2-2", "Managed arrays for simulation data used by the GeometryCollectionProxy "
             "FTransformDynamicCollection (FManagedArrayCollection)", "GeometryCollectionProxy ",
             "GeometryCollectionProxy: "),
        )
        for name, text, old, new in cases:
            with self.subTest(rel=name):
                document = parse_document((text + "\n").encode(), "fixture.md")
                candidates = {span.span_id: span.text.replace(old, new) for span in document.editable_spans}
                self.assertEqual(render_document(document, candidates), (text.replace(old, new) + "\n").encode())

    def test_gotcha_classification_is_prose_not_an_embedded_declaration(self):
        source = "- Treat every identifier (class/struct/enum/function/macro name, template parameter, "
        source += "namespace, header path, UPROPERTY/UFUNCTION specifier) as an exact reference fact "
        source += "- do not invent or paraphrase API names or signatures.\n"
        document = parse_document(source.encode(), "fixture/GOTCHA.md")
        self.assertEqual(embedded_declaration_ranges(source), [])
        prose = " ".join(span.text for span in document.editable_spans)
        self.assertIn("Treat every identifier", prose)
        self.assertIn("class/struct/enum/function/macro name", prose)
        self.assertIn("do not invent or paraphrase API names or signatures", prose)
        self.assertTrue(any("UPROPERTY/UFUNCTION" in span.text for span in document.immutable_spans))

    def test_inline_declarations_stop_at_the_first_balanced_call(self):
        signatures = ("TCounter::Type GetNextAvailableID()", "uint32 GetSize() const")
        source = signatures[0] + " returns an available ID; " + signatures[1] + " returns the number."
        self.assertEqual([source[start:end] for start, end in embedded_declaration_ranges(source)], list(signatures))
        source = "TArray<int> First() explains a < b > Next() in prose."
        self.assertEqual([source[start:end] for start, end in embedded_declaration_ranges(source)], ["TArray<int> First()"])
        for source in ("int Run(\nint Value)", "TArray<int First() text > Second()"):
            with self.subTest(source=source):
                self.assertEqual(embedded_declaration_ranges(source), [])

    def test_exact_function_and_class_bodies_remain_protected(self):
        bodies = (
            ("thierarchicalhashgrid2d", "int FloorToInt(float a) { return (int)a + ((int)a > a ? -1 : 0); }"),
            *((name, "class FEntityXXX : public FEntityXX { virtual void Serialize(FCADKernelArchive& Ar) "
               "override { FEntityXX::Serialize(Ar); ... } }")
              for name in ("cadkernel-14", "cadkernel-17", "cadkernel-6", "fcriterion")),
        )
        for name, code in bodies:
            with self.subTest(rel=name):
                text = "The implementation example is " + code + " and this explanation remains editable.\n"
                document = parse_document(text.encode(), "fixture.md")
                self.assertTrue(any(code in span.text for span in document.immutable_spans))
                self.assertTrue(any("explanation" in span.text for span in document.editable_spans))

    def test_balanced_body_ignores_literal_and_comment_delimiters(self):
        for code in ('int Run() { const char* x = "}"; return 1; }',
                     'int Run() { const char* x = R"tag(})tag"; return 1; }',
                     "int Run() { /* } */ return 1; }"):
            with self.subTest(code=code):
                self.assertEqual(embedded_declaration_ranges(code + " then explain"), [(0, len(code))])
        self.assertEqual(embedded_declaration_ranges("int Run() { // } not a closing brace"), [])

    def test_call_operator_declarations_have_no_required_narrative_tail(self):
        for parameters in ("const VectorRegister4Float V", "const VectorRegister4Float AToBRotation, "
                           "const VectorRegister4Float BToARotation, const VectorRegister4Float V"):
            code = "VectorRegister4Float operator() ( " + parameters + " ) const"
            with self.subTest(code=code):
                self.assertTrue(is_standalone_function_declaration(code))
                self.assertTrue(_is_flattened_functional_code(code))
                self.assertEqual(embedded_declaration_ranges(code), [(0, len(code))])
                self.assert_protected(code)
                self.assertEqual(_required_narrative_spans(parse_document((code + "\n").encode(), "fixture.md")), ())
        self.assertTrue(is_function_head_fragment("VectorRegister4Float operator() ( const VectorRegister4Float V,"))
        for prose in ("The operator() call handles these values.", "Use operator() (the callback form)."):
            with self.subTest(prose=prose):
                self.assertFalse(is_standalone_function_declaration(prose))
                self.assertEqual(embedded_declaration_ranges(prose), [])

    def test_qualified_identifier_after_prose_is_not_a_parameter_name(self):
        source = "Change to MeshDescription serialization (removed FMeshPolygon::HoleContours)"
        self.assertFalse(is_standalone_function_declaration(source.removeprefix("Change to ")))
        self.assertEqual(embedded_declaration_ranges(source), [])
        document = parse_document((source + "\n").encode(), "fixture.md")
        replacements = {span.span_id: span.text.replace("Change to", "Changes in") for span in document.editable_spans}
        self.assertEqual(render_document(document, replacements), (source.replace("Change to", "Changes in") + "\n").encode())
        for parameters in ("const ns::Value", "typename ns::Value", "_In_ ns::Value", "VALUE_API ns::Value",
                           "ns::Value value", "const ns::Value& value", "const ns::Value*", "volatile ns::Value"):
            with self.subTest(parameters=parameters):
                self.assert_protected("FResult Read(" + parameters + ");")

    def test_operator_explanations_remain_prose_but_real_operators_are_protected(self):
        explanation = "operator and the range element must be able to be compare with == operator Support GetNum() functionality"
        self.assertFalse(is_operator_signature(explanation))
        self.assertFalse(_is_functional_line(explanation))
        self.assertFalse(_is_functional_line("operator bool() explains conversion then calls Foo()"))
        for code in ("operator bool()", "operator const ns::Vector<T>*() const", "operator ns::Type**()",
                     "operator+(const FThing& Other)", "operator() (int Value) const", "operator[] (int Index)",
                     "operator new[](size_t Count)", "operator delete(void* Value)", "operator co_await()",
                     "operator==(const FThing& Other) const", "operator bool() const { return true; }"):
            with self.subTest(code=code):
                self.assertTrue(is_operator_signature(code))
                self.assert_protected(code)

    def test_operator_suffixes_preserve_balanced_noexcept_attributes_and_constraints(self):
        for code in (
            "operator bool() noexcept(false)",
            "operator bool() const noexcept(noexcept(Foo()))",
            'operator bool() noexcept(Check(")"))',
            "operator bool() const volatile & noexcept(false)",
            "operator bool() [[nodiscard]]",
            'operator bool() [[vendor::attribute("]]", Nested())]]',
            "operator bool() requires Valid<T>",
            "operator bool() const requires (sizeof(T) > 4)",
            "operator bool() requires Valid<T> && ns::Ready<T>",
            "operator bool() requires Valid<T> and (sizeof(T) > 4)",
            "operator bool() noexcept(false) requires Valid<T> { return true; }",
            "operator bool() noexcept(false) = delete;",
        ):
            with self.subTest(code=code):
                self.assertTrue(is_operator_signature(code))
                self.assert_protected(code)

    def test_operator_suffixes_reject_unbalanced_syntax_and_trailing_english(self):
        for code in (
            "operator bool() noexcept(false", "operator bool() noexcept()",
            "operator bool() [[nodiscard]", "operator bool() [[nodiscard]] explains conversion",
            "operator bool() noexcept(false) explains conversion then calls Foo()",
            "operator bool() requires Valid<T> when enabled", "operator bool() requires Valid<T",
            "operator bool() requires Valid<T> &&", "operator bool() requires this feature",
            "operator bool() requires (this feature is enabled)", "operator bool() requires",
            "operator bool() noexcept(false)\nrequires Valid<T>",
        ):
            with self.subTest(code=code):
                self.assertFalse(is_operator_signature(code))

    def test_semicolon_recasts_do_not_invent_declarations_in_narrative(self):
        pairs = (
            ("Particle Space == Actor Space (Transforms) Velocities in CoM Space.",
             "Particle Space == Actor Space (Transforms); velocities are expressed in CoM Space."),
            ("BaseFrictionThickness is usually positive (0 for disabled) and is the distance.",
             "BaseFrictionThickness is usually positive (0 for disabled); it gives the distance."),
            ("SoftSeparation is usually negative (0 for disabled), and indicates the depth.",
             "SoftSeparation is usually negative (0 for disabled); it marks the depth."),
            ("NOTE: only use signed types (or modify how we handle TIterationSettings::InvalidIterations above)",
             "NOTE: use only signed types (otherwise modify how TIterationSettings::InvalidIterations is handled above)"),
        )
        for source, candidate in pairs:
            with self.subTest(source=source):
                self.assertEqual(embedded_declaration_ranges(source), [])
                self.assertEqual(embedded_declaration_ranges(candidate), [])
                self.assertEqual(_embedded_functional_statement_signature(source),
                                 _embedded_functional_statement_signature(candidate))

    def test_parameter_guards_preserve_real_declarations_and_literal_defaults(self):
        for code in (
            "Result Run(Value);", "result run(value arg);", "result destination(scope::type);",
            "signed Read(int Value);", "FResult Run(const ns::Value& Value);",
            "FResult Run(decltype(0) Value);", "FResult Run(TArray<int, 0> Value);",
            "FResult Run(int Value = 0);", 'FResult Run(const char* Value = "0 for disabled");',
            "FResult Run(_In_ ns::Value Value);",
        ):
            with self.subTest(code=code):
                self.assertEqual(embedded_declaration_ranges(code), [(0, len(code))])
                self.assert_protected(code)
        for parameter in ("0 for disabled", "-1 for disabled", '"value"',
                          "otherwise modify how scope::Value is handled above"):
            self.assertFalse(is_standalone_function_declaration("FResult Run(" + parameter + ");"))

    def test_comparison_operands_cannot_be_embedded_declaration_heads(self):
        for operator in ("==", "!=", "<=", ">="):
            text = "Particle Space " + operator + " Actor Space (Transforms); explain the frame."
            self.assertEqual(embedded_declaration_ranges(text), [])
        code = "FResult Run(int Value);"
        text = "A == B; " + code
        self.assertEqual([text[start:end] for start, end in embedded_declaration_ranges(text)], [code])

    def test_balanced_math_alternatives_preserve_the_choice_without_required_prose(self):
        formulas = (
            "(A * Abs(A)) or (Sign(A) * Square(A))",
            "(A + B) or (Pow(A, 2) * B)", "(A - B) or (A + B) or (A * B)",
            "(A-B) or (x-y)", "(Abs(A)-Square(A)) or (Value-1)",
        )
        for formula in formulas:
            with self.subTest(formula=formula):
                self.assertTrue(_is_formula(formula))
                self.assert_protected(formula)
                source = "Get the signed square of the input, i.e. " + formula + " SignedSquare(2) -> 4\n"
                document = parse_document(source.encode(), "fixture.md")
                self.assertTrue(any(formula in span.text for span in document.immutable_spans))
                self.assertFalse(any(") or (Sign(A)" in span.text for span in _required_narrative_spans(document)))
                self.assertTrue(any("Get the signed square" in span.text for span in document.editable_spans))

    def test_math_alternatives_do_not_swallow_narrative_or_unbalanced_groups(self):
        for value in (
            "(A * Abs(A)) or (otherwise preserve the sign)",
            "(A means position) or (B means velocity)", "(non-negative) or (non-positive)",
            "(read-only) or (thread-safe)", "(non-blocking) or (wait-free)",
            "(a + b) or (this is disabled)",
            "(x-ray) or (x-axis)", "(A * Abs(A) or (Sign(A) * Square(A))",
            "(A + B) or (A * B) and explain this behavior", "(A + B)\nor (A * B)",
        ):
            with self.subTest(value=value):
                self.assertFalse(_is_formula(value))
        value = "(A + B) or (A * B) and explain this behavior\n"
        document = parse_document(value.encode(), "fixture.md")
        self.assertTrue(any("explain this behavior" in span.text for span in document.editable_spans))
        document = parse_document(b"(a + b) or (this is disabled)\n", "fixture.md")
        self.assertTrue(any("this is disabled" in span.text for span in document.editable_spans))

    def test_complete_embedded_typedef_aliases_are_exact_source_code(self):
        for declaration in (
            "typedef X Type;", "typedef int Index;", "typedef const char* Label;",
            "typedef unsigned long long Count;", "typedef ns::Value Value;",
            "typedef TArray<int> Values;", "typedef result_type result;",
        ):
            with self.subTest(declaration=declaration):
                source = "The type declaration is " + declaration + " and the explanation follows.\n"
                self.assertEqual([source[start:end] for start, end in embedded_declaration_ranges(source)], [declaration])
                document = parse_document(source.encode(), "fixture.md")
                self.assertTrue(any(declaration in span.text for span in document.immutable_spans))
                self.assertTrue(any("explanation follows" in span.text for span in document.editable_spans))
                candidate = source.replace(declaration, declaration[:-1] + ",")
                findings = _malformed_markdown_fidelity_findings(source, candidate)
                self.assertIn("FID_FUNCTIONAL_CODE_PATCH", [finding.code for finding in findings])

    def test_typedef_keyword_discussions_do_not_masquerade_as_aliases(self):
        for source in (
            "The typedef keyword defines a type alias; explain the alias.",
            "Discuss typedef keyword usage; the examples follow.",
            "The typedef keyword is mentioned here.", "Mention typedef X Type without a semicolon.",
            "typedef X Type, where X is the underlying integer type.",
            "Malformed typedef TArray<int Type;", "typedef T<int> words > Type;",
        ):
            with self.subTest(source=source):
                self.assertEqual(embedded_declaration_ranges(source), [])

    def test_real_counter_typedef_semicolon_is_not_rewriteable_prose(self):
        source = "TCounter needs to supply following functions: default constructor typedef X Type; "
        source += "where X is an integer type to be used as ID's internal type "
        source += "TCounter::Type GetNextAvailableID() - returns next available ID."
        candidate = source.replace("typedef X Type;", "typedef X Type,")
        document = parse_document((source + "\n").encode(), "fixture.md")
        self.assertTrue(any("typedef X Type;" in span.text for span in document.immutable_spans))
        self.assertIn("typedef X Type;", _embedded_functional_statement_signature(source))
        self.assertNotIn("typedef X Type;", _embedded_functional_statement_signature(candidate))
        findings = _malformed_markdown_fidelity_findings(source, candidate)
        self.assertIn("FID_FUNCTIONAL_CODE_PATCH", [finding.code for finding in findings])

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.markdown.code_detection",
        "kaizen_components.reprose_engine.markdown.declaration_syntax",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.markdown_fidelity",
        "kaizen_components.reprose_engine.verification.text_signatures",
    ],
}


if __name__ == "__main__":
    unittest.main()
