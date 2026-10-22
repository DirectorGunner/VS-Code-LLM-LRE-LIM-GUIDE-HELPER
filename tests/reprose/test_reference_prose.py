"""Qualified reference prose must not waive real calls, tokens or source ownership."""

import unittest

from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document, PatchError
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta
from kaizen_components.reprose_engine.verification.prelint import lint_submission


REFERENCE = "UNavigationSystemV1::SupportedAgents[0]"
SOURCE = ("All agents will operate on the same navmesh data, which will be picked "
          "from navigation system defaults (" + REFERENCE + ")")
CANDIDATE = ("Navigation system defaults choose the shared navmesh data that all "
             "agents will operate on (" + REFERENCE + ")")


class ReferenceProseTests(unittest.TestCase):
    def test_exact_prose_recast_preserves_technical_delta(self):
        delta = critical_token_delta(SOURCE, CANDIDATE)
        self.assertEqual(delta["lost"], [])
        self.assertEqual(delta["added"], [])
        self.assertFalse(delta["order_changed"])
        self.assertFalse(delta["default_concepts"]["changed"])
        for side in ("source", "candidate"):
            self.assertNotIn("call_identifier", {row["kind"] for row in delta[side]})
            values = {row["value"] for row in delta[side]}
            self.assertTrue({"UNavigationSystemV1", "::", "SupportedAgents", "0"} <= values)

    def test_reference_or_default_changes_still_fail(self):
        for old, new in (("SupportedAgents", "OtherAgents"), ("[0]", "[1]"),
                         ("UNavigationSystemV1", "UNavigationSystemV2")):
            with self.subTest(old=old):
                delta = critical_token_delta(SOURCE, CANDIDATE.replace(old, new))
                self.assertTrue(delta["lost"] and delta["added"])
        delta = critical_token_delta(SOURCE, CANDIDATE.replace("defaults choose", "chooses"))
        self.assertTrue(delta["default_concepts"]["changed"])

    def test_ambiguous_or_explicit_invocations_remain_protected(self):
        for text, name in (
            ("system defaults (Scope::Value);", "defaults"),
            ("operate on (Scope::Value);", "on"),
            ("defaults (Scope::Value)", "defaults"),
            ("on (Scope::Value)", "on"),
            ("Call defaults (Scope::Value)", "defaults"),
            ("Invoke on (Scope::Value)", "on"),
            ("Call navigation system defaults (Scope::Value)", "defaults"),
            ("Do not invoke agents will operate on (Scope::Value)", "on"),
            ("navigation system defaults(Scope::Value)", "defaults"),
            ("agents will operate on(Scope::Value)", "on"),
            ("navigation system GetDefaults (Scope::Value)", "GetDefaults"),
        ):
            with self.subTest(text=text):
                delta = critical_token_delta(text, text)
                self.assertIn(("call_identifier", name), {(r["kind"], r["value"]) for r in delta["source"]})

    def test_complex_arguments_cannot_borrow_reference_exemption(self):
        for argument in ("Scope::Value + 1", "Scope::Get()", "Scope::Value, Other",
                         "Scope::Value /* reference */", "Scope::Value[Count]", "Scope::Value[0 + 1]"):
            for phrase, name in (("navigation system defaults", "defaults"), ("agents will operate on", "on")):
                with self.subTest(argument=argument, phrase=phrase):
                    text = f"{phrase} ({argument})"
                    delta = critical_token_delta(text, text)
                    self.assertIn(("call_identifier", name), {(r["kind"], r["value"]) for r in delta["source"]})

    def test_padded_explicit_cue_is_not_lost_at_context_window_boundary(self):
        for phrase, name in (("navigation{}system defaults", "defaults"), ("agents{}will operate on", "on")):
            for padding in (59, 80, 160):
                text = "Call " + phrase.format(" " * padding) + " (Scope::Value)"
                delta = critical_token_delta(text, text)
                self.assertIn(("call_identifier", name), {(r["kind"], r["value"]) for r in delta["source"]})

    def test_source_bound_prelint_and_final_verifier_accept_paragraph_and_table(self):
        for prefix, suffix in (("", "\n"), ("| Name | Description |\n| --- | --- |\n| Entry | ", " |\n")):
            document = parse_document((prefix + SOURCE + suffix).encode(), "fixture.md")
            spans = [span for span in document.editable_spans if span.text.startswith("All agents")]
            self.assertEqual(len(spans), 1)
            span = spans[0]
            # The numeric subscript is immutable; only its surrounding prose is patched.
            self.assertTrue(span.text.endswith("SupportedAgents"))
            patches = [{"span_id": span.span_id, "replacement_text": CANDIDATE.split("[0]")[0]}]
            prepared = PreparedSource(document.rel, document.raw, document.source_sha256, document, tuple(spans))
            self.assertEqual(lint_submission(prepared, patches)["warnings"], [])
            verdict = verify_candidate(document.raw, document.rel, patches,
                                       source_sha256=document.source_sha256, required_span_ids=[span.span_id])
            self.assertTrue(verdict.deterministic_ok, verdict.to_dict())
            self.assertEqual(render_document(document, {p["span_id"]: p["replacement_text"] for p in patches}),
                             (prefix + CANDIDATE + suffix).encode())

    def test_protected_prefix_duplication_and_emphasis_still_reject(self):
        document = parse_document(b"Passing INDEX_NONE as index will make this handle Invalid\n", "fixture.md")
        span = next(span for span in document.editable_spans if span.text == "as index will make this handle Invalid")
        for replacement in ("This handle becomes Invalid when INDEX_NONE is passed as the index", "make it *Invalid*"):
            with self.subTest(replacement=replacement):
                with self.assertRaises(PatchError):
                    render_document(document, {span.span_id: replacement})
                patches = [{"span_id": span.span_id, "replacement_text": replacement}]
                verdict = verify_candidate(document.raw, document.rel, patches,
                                           source_sha256=document.source_sha256, required_span_ids=[span.span_id])
                self.assertFalse(verdict.deterministic_ok)
                if "INDEX_NONE" in replacement:
                    self.assertIn("FID_CRITICAL_TOKEN_ADDED", {row.code for row in verdict.blocking})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.critical_tokens",
        "kaizen_components.reprose_engine.verification.prelint",
    ],
}
