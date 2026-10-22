"""Preserve pragma string arguments and distinguish bounded default explanations."""

import unittest

from kaizen_components.reprose_engine.markdown.code_detection import _cpp_statement_ranges
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.markdown.document_model import PatchError
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.call_context import is_default_clause
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


PRAGMAS = (
    r'_Pragma ( "message/TaskGraphFwd.h\" \" Please update your code to the new API before '
    r'upgrading to the next release, otherwise your project will no longer compile.\")" )',
    r'_Pragma ( "message(\"Templates/IsMemberPointer.h has been deprecated, please use '
    r'<type_traits> and std::is_member_pointer instead.\" \" Please update your code to '
    r'the new API before upgrading to the next release, otherwise your project will '
    r'no longer compile.\")" )',
)
DEFAULT_SOURCE = "Summing Operation (the default is TPlus<>)"
DEFAULT_REWRITE = "Summing Operation (TPlus<> is the default)"


class PragmaOwnershipTests(unittest.TestCase):
    def assert_immutable(self, source, invocation):
        document = parse_document(source.encode(), "fixture.md")
        start = source.index(invocation)
        end = start + len(invocation)
        spans = [span for span in document.spans if span.start < end and span.end > start]
        self.assertTrue(spans)
        self.assertTrue(all(span.kind == "immutable" for span in spans), spans)
        self.assertEqual(render_document(document, {}), source.encode())
        for span in spans:
            with self.subTest(span=span.span_id), self.assertRaises(PatchError):
                render_document(document, {span.span_id: span.text + "changed"})
        return document

    def test_exact_retained_invocations_are_fully_source_owned(self):
        for invocation in PRAGMAS:
            with self.subTest(invocation=invocation):
                self.assertEqual(_cpp_statement_ranges(invocation), [(0, len(invocation))])
                document = self.assert_immutable(invocation + "\n", invocation)
                self.assertEqual(list(document.editable_spans), [])

    def test_escaped_quotes_and_literal_parentheses_do_not_truncate_range(self):
        invocation = r'_Pragma("message(\"Keep ) and ( and \\\\ exactly\")")'
        self.assertEqual(_cpp_statement_ranges(invocation), [(0, len(invocation))])
        self.assert_immutable(invocation + "\n", invocation)

    def test_adjacent_narrative_remains_editable(self):
        invocation = PRAGMAS[0]
        source = "Read these detailed instructions before using " + invocation + " in the current build.\n"
        document = self.assert_immutable(source, invocation)
        span = next(span for span in document.editable_spans if "Read these detailed" in span.text)
        candidate = span.text.replace("Read", "Review", 1)
        self.assertEqual(render_document(document, {span.span_id: candidate}),
                         source.replace("Read", "Review", 1).encode())

    def test_other_table_cells_remain_editable(self):
        invocation = PRAGMAS[1]
        source = ("| Definition | Description |\n| --- | --- |\n| " + invocation
                  + " | Read these detailed instructions before upgrading the current project. |\n")
        document = self.assert_immutable(source, invocation)
        span = next(span for span in document.editable_spans if "Read these detailed" in span.text)
        self.assertEqual(render_document(document, {span.span_id: span.text.replace("Read", "Review", 1)}),
                         source.replace("Read", "Review", 1).encode())

    def test_ordinary_pragma_prose_remains_editable(self):
        source = "Pragma handling requires more explanation about the active compiler.\n"
        document = parse_document(source.encode(), "fixture.md")
        self.assertTrue(any("Pragma handling" in span.text for span in document.editable_spans))

    def test_incomplete_nonliteral_or_multiline_arguments_are_not_new_ranges(self):
        for source in (
            '_Pragma ("unterminated)', '_Pragma ("complete string"',
            "_Pragma ('single quoted value')", '_Pragma ("one string" "another string")',
            '_Pragma ("one string" + value)', '_Pragma (BuildMessage())',
            '_Pragma ("line\nbreak")', '_Pragma\n("complete string")',
            'Other_Pragma ("complete string")', 'Pragma ("complete string")',
        ):
            with self.subTest(source=source):
                self.assertNotIn((0, len(source)), _cpp_statement_ranges(source))

    def test_pragma_literal_changes_still_fail_token_guard(self):
        for source in PRAGMAS:
            delta = critical_token_delta(source, source.replace("Please update", "Please change"))
            self.assertTrue(any(row["kind"] == "quoted_literal" for row in delta["lost"]))
            self.assertTrue(any(row["kind"] == "quoted_literal" for row in delta["added"]))


class DefaultClauseTests(unittest.TestCase):
    def test_default_predicate_requires_a_complete_raw_technical_reference(self):
        for argument in ("the default is TPlus<>", " The\tdefault is Namespace::Value \t"):
            self.assertTrue(is_default_clause(argument))
        for argument in (
            "the default is ordinary", "the default is TPlus<OtherValue>",
            "the default is TPlus<>, OtherValue", "the default is TPlus<> + OtherValue",
            "the default is TPlus<>()", "the default is (TPlus<>)",
            "the default is\nTPlus<>", "the default is TPlus<>\n",
            'the default is "TPlus<>"', "the default is `TPlus<>`",
            "the default is [TPlus<>](target)", "the default is TPlus<> /* note */",
        ):
            with self.subTest(argument=argument):
                self.assertFalse(is_default_clause(argument))

    def test_retained_default_reordering_preserves_tokens_in_both_directions(self):
        for source, candidate in ((DEFAULT_SOURCE, DEFAULT_REWRITE), (DEFAULT_REWRITE, DEFAULT_SOURCE)):
            delta = critical_token_delta(source, candidate)
            self.assertEqual(delta["lost"], [])
            self.assertEqual(delta["added"], [])
            self.assertFalse(delta["order_changed"])
            self.assertFalse(delta["default_concepts"]["changed"])

    def test_retained_table_rewrite_passes_full_verifier(self):
        source = "| Name | Description |\n| --- | --- |\n| Op | " + DEFAULT_SOURCE + " |\n"
        document = parse_document(source.encode(), "fixture.md")
        span = next(span for span in document.editable_spans if span.text == DEFAULT_SOURCE)
        patches = [{"span_id": span.span_id, "replacement_text": DEFAULT_REWRITE}]
        verdict = verify_candidate(document.raw, document.rel, patches,
                                   source_sha256=document.source_sha256,
                                   required_span_ids=[span.span_id])
        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())

    def test_qualified_and_empty_template_references_are_explanatory(self):
        for reference in ("TPlus<>", "FDefaultValue", "std::less<>", "Namespace::Value"):
            text = "Operation (the default is " + reference + ")"
            tokens = critical_token_delta(text, text)["source"]
            self.assertNotIn(("call_identifier", "Operation"),
                             [(row["kind"], row["value"]) for row in tokens])

    def test_explicit_and_code_like_calls_keep_call_identity(self):
        for head in ("Call Operation ", "Invoke Operation ", "Execute Operation ",
                     "Operation", "DefaultOperation ", "OPERATION ", "operation_name "):
            source = head + "(the default is TPlus<>)"
            with self.subTest(source=source):
                tokens = critical_token_delta(source, source)["source"]
                self.assertTrue(any(row["kind"] == "call_identifier" for row in tokens))

    def test_member_qualified_and_literal_call_names_remain_protected(self):
        for head in ("ns::Operation ", "object.Operation ", "object->Operation "):
            source = head + "(the default is TPlus<>)"
            self.assertTrue(critical_token_delta(source, source.replace("Operation", "Changed"))["lost"])
        for source in ('"Operation (the default is TPlus<>)"', '`Operation (the default is TPlus<>)`'):
            self.assertTrue(critical_token_delta(source, source.replace("Operation", "Changed"))["lost"])

    def test_changed_technical_reference_or_template_delimiters_still_fail(self):
        for candidate in (DEFAULT_REWRITE.replace("TPlus", "TMinus"),
                          DEFAULT_REWRITE.replace("<>", ""),
                          DEFAULT_REWRITE.replace("<>", "<FValue>")):
            with self.subTest(candidate=candidate):
                delta = critical_token_delta(DEFAULT_SOURCE, candidate)
                self.assertTrue(delta["lost"] or delta["added"])

    def test_markup_nested_expressions_and_extra_clauses_do_not_gain_exemption(self):
        for argument in (
            'the default is "TPlus<>"', "the default is `TPlus<>`",
            "the default is [TPlus<>](target)", "the default is TPlus<> /* note */",
            "the default is TPlus<> + OtherValue", "the default is TPlus<>()",
            "the default is TPlus<>, OtherValue",
            "the default is\nTPlus<>", "the default is (TPlus<>)",
        ):
            source = "Operation (" + argument + ")"
            with self.subTest(source=source):
                tokens = critical_token_delta(source, source)["source"]
                self.assertTrue(any(row["kind"] == "call_identifier" for row in tokens))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.code_detection",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.markdown.document_model",
        "kaizen_components.reprose_engine.verification.call_context",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.critical_tokens",
    ],
}
