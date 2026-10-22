"""Template-only eligibility and source-bound authoring preserve independent gates."""
from dataclasses import replace
from hashlib import sha256
import json
import unittest

from kaizen_components.reprose_engine.authoring import author_contract
from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.classification.catalog import load_catalog, using_catalog
from kaizen_components.reprose_engine.classification.authoring_units import authoring_units, part_authority
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.coordination.patch_validation import validate_patches
from kaizen_components.reprose_engine.runners.authoring_contract import prompt_text, repair_text
from kaizen_components.reprose_engine.runners.unit_requests import (
    alias_of, expand_defects, render_request, validate_response)
from kaizen_components.reprose_engine.verification import prelint
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate


class TemplateAuthoringTests(unittest.TestCase):
    def prepare(self, text, rel="fixture/example.md"):
        document = parse_document(text.encode(), rel)
        required = _required_narrative_spans(document)
        return PreparedSource(rel, document.raw, document.source_sha256, document, required)

    def packet(self, prepared):
        units = authoring_units(prepared.document)
        parts = part_authority(units)
        return {"rel": prepared.rel, "authoring_units": units, "spans": [
            {"span_id": span.span_id, "text": span.text, **parts[span.span_id]} for span in prepared.required_spans
        ]}

    def verify(self, prepared, replacements):
        patches = [{"span_id": span.span_id, "replacement_text": text}
                   for span, text in zip(prepared.required_spans, replacements, strict=True)]
        packet = self.packet(prepared)
        validate_patches(patches, packet["spans"], error=ValueError)
        result = verify_candidate(prepared.source_raw, prepared.rel, patches,
                                  source_sha256=prepared.source_sha256, document=prepared.document,
                                  required_span_ids=[span.span_id for span in prepared.required_spans])
        return patches, result

    def test_short_fragments_are_selected_by_unit(self):
        for source, expected in (
            ("Passing INDEX_NONE as index will make this handle Invalid", ["Passing", "as index will make this handle Invalid"]),
            ("Use INDEX_NONE here.", ["Use", "here."]),
            ("Description", []), ("# More information", []),
            ("Use INDEX_NONE then INDEX_NONE again.", ["Use", "then", "again."]),
        ):
            with self.subTest(source=source):
                prepared = self.prepare(source)
                self.assertEqual([span.text for span in prepared.required_spans], expected)
                for unit in authoring_units(prepared.document):
                    self.assertEqual("".join(part["text"] for part in unit["parts"]),
                                     source[unit["parts"][0]["start"]:unit["parts"][-1]["end"]])

    def test_unchanged_short_part_passes_only_with_changed_complete_unit(self):
        prepared = self.prepare("Passing INDEX_NONE as index will make this handle Invalid")
        patches, result = self.verify(prepared, ["Passing", "as the index will render this handle Invalid"])
        self.assertEqual(result.blocking, ())
        self.assertEqual(prelint.lint_submission(prepared, patches)["warnings"], [])
        assert result.rendered_bytes is not None
        self.assertEqual(result.rendered_bytes.count(b"INDEX_NONE"), 1)
        short = self.prepare("Use INDEX_NONE here.")
        _, unchanged = self.verify(short, ["Use", "here."])
        self.assertIn("FID_REQUIRED_UNIT_NOOP", unchanged.blocking_codes)

    def test_long_fragment_still_requires_rewrite(self):
        prepared = self.prepare("Passing INDEX_NONE as index will make this handle Invalid")
        patches = [{"span_id": span.span_id, "replacement_text": span.text} for span in prepared.required_spans]
        result = verify_candidate(prepared.source_raw, prepared.rel, patches, source_sha256=prepared.source_sha256,
                                  required_span_ids=[span.span_id for span in prepared.required_spans])
        self.assertIn("FID_REQUIRED_PATCH_NOOP", result.blocking_codes)

    def test_immutable_duplication_and_numbers_are_still_rejected_and_negation_is_reviewed(self):
        for source, replacements, code in (
            ("Use INDEX_NONE here.", ["Apply INDEX_NONE", "there."], "CRITICAL_TOKEN_ADDED"),
            ("Read INDEX_NONE after 4 calls.", ["Inspect", "after 5 calls."], "NUMBER_CHANGED"),
        ):
            with self.subTest(code=code):
                prepared = self.prepare(source)
                patches = [{"span_id": span.span_id, "replacement_text": text}
                           for span, text in zip(prepared.required_spans, replacements, strict=True)]
                self.assertIn(code, {row["code"] for row in prelint.lint_submission(prepared, patches)["warnings"]})
        prepared = self.prepare("Never use INDEX_NONE here.")
        patches, result = self.verify(prepared, ["Apply this", "there."])
        linted = prelint.lint_submission(prepared, patches)
        self.assertNotIn("NEGATION_CHANGED", {row["code"] for row in linted["warnings"]})
        self.assertIn("NEGATION_CHANGED", {row["code"] for row in linted["notes"]})
        self.assertNotIn("NEGATION_CHANGED", result.blocking_codes)
        self.assertIn("NEGATION_CHANGED", [item.code for item in result.review])

    def test_wrapped_paragraphs_lists_and_cells_keep_boundaries(self):
        source = "- Use INDEX_NONE\n  here.\n- Read TOKEN there.\n\n| Key | Description |\n| --- | --- |\n| Name | Use INDEX_NONE here. |\n"
        prepared = self.prepare(source)
        units = authoring_units(prepared.document)
        self.assertEqual(len(units), 3)
        self.assertEqual([unit["container"] for unit in units], ["paragraph", "paragraph", "cell"])
        self.assertIn("\n  ", "".join(part["text"] for part in units[0]["parts"] if part["kind"] == "immutable"))
        self.assertEqual(sum(len([part for part in unit["parts"] if part["kind"] == "editable"]) for unit in units),
                         len(prepared.required_spans))

    def test_empty_list_item_is_not_a_heading_underline(self):
        prepared = self.prepare("- Highest priority affecting source (lowest to highest)\n-\n")
        self.assertEqual(len(prepared.required_spans), 1)
        self.assertEqual(authoring_units(prepared.document)[0]["container"], "paragraph")

    def test_templates_drive_request_and_complete_repair_scope(self):
        prepared = self.prepare("Use INDEX_NONE here.")
        packet = self.packet(prepared)
        text = prompt_text(packet)
        self.assertIn('"text": " INDEX_NONE "', text)
        self.assertIn('"allow_unchanged": true', text)
        defect = {"span": packet["spans"][1], "reasons": ["test"], "findings": [], "previous_replacement": "prior"}
        expanded = expand_defects(packet, [defect])
        self.assertEqual(len(expanded), 2)
        request = repair_text(packet, expanded)
        self.assertIn("prior", request)
        # The request names the span by its alias and never by its span id.
        self.assertIn('"' + alias_of(packet["spans"][0]["span_id"]) + '"', request)
        self.assertNotIn(packet["spans"][0]["span_id"], request)

    def test_missing_extra_reordered_and_duplicate_ids_are_rejected(self):
        packet = self.packet(self.prepare("Use INDEX_NONE here."))
        valid = [{"span_id": span["span_id"], "replacement_text": "Rewritten"} for span in packet["spans"]]
        for invalid in (valid[:1], valid[::-1], [valid[0], valid[0]], valid + [{"span_id": "immutable", "replacement_text": "x"}]):
            with self.assertRaises(ValueError):
                validate_response(invalid, packet["spans"], complete=True)

    def test_presentation_changes_are_pinned_and_unsafe_placeholders_refused(self):
        original = load_catalog()
        files = dict(original.files)
        files["common/authoring_request.md"] += "\nReview the complete source unit.\n"
        changed = load_catalog(files=files)
        self.assertNotEqual(original.digest, changed.digest)
        with using_catalog(changed):
            self.assertIn("Review the complete source unit.", prompt_text(self.packet(self.prepare("Use INDEX_NONE here."))))
        for placeholder in ("${units_json.attr}", "${unknown}", "$broken{"):
            files["common/authoring_request.md"] = original.files["common/authoring_request.md"] + placeholder
            with self.assertRaises(ClassificationError):
                load_catalog(files=files)

    def test_the_instructions_state_the_contract_limits_and_refuse_other_placeholders(self):
        page = author_contract()["thresholds"]["verbatim_run_words"]
        text = render_request(self.packet(self.prepare("Use INDEX_NONE here.")))
        self.assertIn(f"rejected when {page} or more consecutive words match the source", text)
        self.assertNotIn("$verbatim_run_words", text)
        original = load_catalog()
        files = dict(original.files)
        files["common/authoring_instructions.md"] = original.files["common/authoring_instructions.md"] + "\n$unknown\n"
        with self.assertRaises(ClassificationError):
            load_catalog(files=files)

    def test_new_scoped_policy_requires_only_template_and_fixtures(self):
        files = dict(load_catalog().files)
        files["common/longer_instruction.toml"] = '''schema_version = 1
[[authoring]]
id = "fixture.longer-instruction"
revision = 1
description = "Exercise a path-scoped alternative without engine edits."
priority = 10
minimum_unit_words = 3
minimum_fragment_words = 1
unchanged_fragment_max_words = 0
max_unit_chars = 4096
word_pattern = "common.authoring.word"
presentation = "common.mixed-prose"
[authoring.scope]
containers = ["paragraph"]
paths = ["fixture/scoped.md"]
[[authoring.fixtures]]
name = "eligible"
rel = "fixture/scoped.md"
input = "Use INDEX_NONE right here."
units = [["Use", "right here."]]
immutable = [" INDEX_NONE "]
[[authoring.fixtures]]
name = "too-short"
rel = "fixture/scoped.md"
input = "Use INDEX_NONE here."
units = []
immutable = []
'''
        selected = load_catalog(files=files)
        with using_catalog(selected):
            self.assertEqual(self.prepare("Use INDEX_NONE here.", "fixture/scoped.md").required_spans, ())
            units = authoring_units(self.prepare("Use INDEX_NONE right here.", "fixture/scoped.md").document)
            self.assertEqual(units[0]["policy_id"], "fixture.longer-instruction")
            self.assertFalse(any(part.get("allow_unchanged") for part in units[0]["parts"]))
            self.assertEqual(len(self.prepare("Use INDEX_NONE here.").required_spans), 2)

    def test_retained_catalog_without_authoring_keeps_its_selection(self):
        files = dict(load_catalog().files)
        del files["common/authoring.toml"]
        old = load_catalog(files=files)
        with using_catalog(old):
            self.assertEqual(self.prepare("Use INDEX_NONE here.").required_spans, ())

    def test_policy_ties_and_unit_bounds_fail_without_truncating_source(self):
        selected = load_catalog()
        original = selected.authoring[0]
        tied = replace(selected, authoring=(original, {**original, "id": "fixture.tie"}))
        with using_catalog(tied), self.assertRaisesRegex(ClassificationError, "ambiguous"):
            self.prepare("Use INDEX_NONE here.")
        bounded = replace(selected, authoring=({**original, "max_unit_chars": 4},))
        with using_catalog(bounded), self.assertRaisesRegex(ClassificationError, "exceeds"):
            self.prepare("Use INDEX_NONE here.")

    def test_explanation_names_threshold_for_excluded_prose(self):
        from kaizen_components.reprose_engine.classification.evidence import explain

        prepared = self.prepare("Description")
        decisions = explain(prepared.document, load_catalog())["authoring_decisions"]
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["policy_id"], "common.narrative-unit")
        self.assertEqual((decisions[0]["words"], decisions[0]["minimum_unit_words"]), (1, 2))
        self.assertFalse(decisions[0]["eligible"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.classification.authoring_units",
        "kaizen_components.reprose_engine.classification.bounded_regex",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.classification.evidence",
        "kaizen_components.reprose_engine.coordination.patch_validation",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.runners.authoring_contract",
        "kaizen_components.reprose_engine.runners.unit_requests",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.prelint",
    ],
}


if __name__ == "__main__":
    unittest.main()
