"""Repair attribution retains canonical grouped findings and document fallback."""

from copy import deepcopy
import json
import unittest

from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.runners.authoring_contract import (
    attach_repair_context, defects, engine_defects, repair_defects, repair_text,
)
from kaizen_components.reprose_engine.verification import prelint


def repair_packet(findings):
    return {
        "action": "repair",
        "rejection": {
            "kind": "reprose-rejection-context",
            "schema_version": 1,
            "findings": findings,
        },
    }


class RepairFindingTests(unittest.TestCase):
    def test_canonical_prelint_targets_editable_sibling_of_uneditable_primary(self):
        document = parse_document(b"Z `state`; do not read the buffer.\n", "fixture.md")
        required = _required_narrative_spans(document)
        self.assertEqual([span.text for span in required], ["; do not read the buffer."])
        primary = next(span for span in document.spans if span.text == "Z")
        self.assertNotIn(primary.span_id, {span.span_id for span in document.immutable_spans})
        self.assertNotIn(primary.span_id, {span.span_id for span in required})
        prepared = PreparedSource(document.rel, document.raw, document.source_sha256, document, required)
        patches = [{"span_id": required[0].span_id, "replacement_text": "; read the buffer."}]
        findings = [row for row in prelint.lint_submission(prepared, patches)["notes"]
                    if row["code"] == "NEGATION_CHANGED"]
        self.assertEqual(len(findings), 1)
        editable_id = required[0].span_id
        self.assertEqual(findings[0]["span_id"], primary.span_id)
        self.assertNotEqual(findings[0]["span_id"], editable_id)
        self.assertIn(editable_id, findings[0]["span_ids"])

        attributed, document_findings = engine_defects(
            repair_packet(findings), [{"span_id": editable_id}])

        self.assertEqual(attributed, {editable_id: findings})
        self.assertEqual(document_findings, [])

    def test_grouped_targets_preserve_raw_duplicates_without_mutating_packet(self):
        finding = {
            "span_id": "protected",
            "span_ids": ["protected", "editable", "editable", 7, None],
            "code": "NEGATION_CHANGED",
            "source_raw": "Use `state`; do not read the buffer.",
            "candidate_raw": "Use `state`; read the buffer.",
            "details": {"evidence": ["full", "raw", "evidence"]},
        }
        packet = repair_packet([finding, deepcopy(finding)])
        before = deepcopy(packet)
        spans = [{"span_id": "editable"}, {"span_id": "clean"}, {"span_id": "7"}]
        spans_before = deepcopy(spans)

        attributed, document_findings = engine_defects(packet, spans)

        self.assertEqual(attributed, {"editable": [finding, finding]})
        self.assertEqual(document_findings, [])
        self.assertEqual(packet, before)
        self.assertEqual(spans, spans_before)

    def test_direct_and_nested_targets_remain_attributed_once_per_finding(self):
        direct = {"span_id": "direct", "code": "DIRECT"}
        nested = {"details": {"span_ids": ["nested", "nested"]}, "code": "NESTED"}
        combined = {
            "span_id": "direct", "span_ids": ["direct", "nested"],
            "details": {"span_ids": ["nested"]}, "code": "COMBINED",
        }
        attributed, document_findings = engine_defects(
            repair_packet([direct, nested, combined]),
            [{"span_id": "direct"}, {"span_id": "nested"}],
        )
        self.assertEqual(attributed, {"direct": [direct, combined], "nested": [nested, combined]})
        self.assertEqual(document_findings, [])

    def test_unknown_and_non_list_groups_remain_document_findings(self):
        findings = [
            {"span_id": "unknown", "span_ids": ["protected"], "code": "UNKNOWN"},
            {"code": "DOCUMENT", "details": {"evidence": "retained"}},
            {"span_ids": "editable", "code": "STRING_GROUP"},
            {"span_ids": {"editable": True}, "code": "MAPPING_GROUP"},
            {"span_ids": [7, None], "code": "NON_STRING_IDS"},
            "raw document rejection",
        ]
        attributed, document_findings = engine_defects(
            repair_packet(findings), [{"span_id": "editable"}, {"span_id": "7"}],
        )
        self.assertEqual(attributed, {})
        self.assertEqual(document_findings, findings)

    def test_legacy_fallback_and_author_packets_keep_existing_behavior(self):
        packet = {"action": "repair", "findings": ["editable:CODE:detail", "deterministic:document"]}
        self.assertEqual(
            engine_defects(packet, [{"span_id": "editable"}]),
            ({"editable": ["CODE:detail"]}, ["deterministic:document"]),
        )
        packet["action"] = "author"
        self.assertEqual(engine_defects(packet, [{"span_id": "editable"}]), ({}, []))


class RepairPromptProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.span = {
            "span_id": "editable",
            "text": (
                "The generic node handles several special cases while the controlled pawn "
                "plays the indicated asset (or waits for another task)."
            ),
        }
        self.earlier = "The pawn plays the indicated asset or waits for another task)."
        self.finding = {
            "span_id": "editable", "code": "UNMATCHED_PROSE_PARENTHESIS",
            "candidate_raw": self.earlier, "source_raw": self.span["text"],
            "details": {"evidence": ["full", "raw", "evidence"]},
        }
        self.packet = repair_packet([self.finding, deepcopy(self.finding)])
        self.packet.update(rel="fixture.md", spans=[self.span])
        self.packet["rejection"].update(
            stage="prelint",
            previous_patches=[{"span_id": "editable", "replacement_text": self.earlier}],
            guidance=[{
                "finding_codes": ["UNMATCHED_PROSE_PARENTHESIS"],
                "instruction": "Retain the source parentheses.",
            }],
        )

    def local_defects(self, prefix="At runtime, "):
        replacement = prefix + self.span["text"]
        found = defects([self.span], [{"span_id": "editable", "replacement_text": replacement}])
        self.assertEqual(len(found), 1)
        self.assertIn("VERBATIM_RUN", {row["code"] for row in found[0]["findings"]})
        return found

    def test_successive_local_repairs_keep_findings_bound_to_their_candidates(self):
        attributed, document = engine_defects(self.packet, [self.span])
        before = deepcopy((self.packet, attributed, document))
        prior_latest = None
        for prefix in ("At runtime, ", "During execution, "):
            local = self.local_defects(prefix)
            local_before = deepcopy(local)
            combined = attach_repair_context(self.packet, local, attributed, document)
            combined_before = deepcopy(combined)
            prompt = repair_text(self.packet, combined)
            history, latest = prompt.split("latest local findings:\n", 1)
            self.assertIn("Rejection stage: local", history)
            self.assertIn("Earlier engine rejection stage: prelint", history)
            self.assertIn("not been reassessed against the latest replacement", history)
            self.assertIn("UNMATCHED_PROSE_PARENTHESIS", history)
            self.assertNotIn("UNMATCHED_PROSE_PARENTHESIS", latest)
            self.assertNotIn("VERBATIM_RUN", history)
            self.assertIn("VERBATIM_RUN", latest)
            self.assertIn("earlier engine-rejected replacement for this span:\n" + self.earlier, history)
            current = local[0]["previous_replacement"]
            self.assertIn("latest locally rejected replacement:\n" + current, latest)
            self.assertNotIn(current, history)
            if prior_latest:
                self.assertNotIn(prior_latest, prompt)
            prior_latest = current
            self.assertEqual(combined[0]["findings"], local[0]["findings"])
            self.assertEqual(combined[0]["engine_context"]["findings"], attributed["editable"])
            raw = json.dumps(self.finding, sort_keys=True)
            self.assertEqual(prompt.count(raw), 1)
            self.assertEqual(len(combined[0]["engine_context"]["findings"]), 2)
            self.assertEqual(combined, combined_before)
            self.assertEqual(local, local_before)
        self.assertEqual((self.packet, attributed, document), before)

    def test_document_findings_stay_with_earlier_candidate_during_local_repair(self):
        finding = {"code": "DOCUMENT", "candidate_raw": "earlier complete document"}
        self.packet["rejection"]["findings"] = [finding, deepcopy(finding)]
        self.packet["rejection"]["stage"] = "verification"
        attributed, document = engine_defects(self.packet, [self.span])
        before = deepcopy((self.packet, attributed, document))
        combined = attach_repair_context(self.packet, self.local_defects(), attributed, document)
        prompt = repair_text(self.packet, combined, document_findings=document)
        history, latest = prompt.split("latest local findings:\n", 1)
        self.assertIn("Earlier engine rejection stage: verification", history)
        self.assertIn(json.dumps(finding, sort_keys=True), history)
        self.assertNotIn("earlier complete document", latest)
        self.assertNotIn("DOCUMENT-WIDE FINDINGS", prompt)
        self.assertEqual(combined[0]["engine_context"]["findings"], document)
        self.assertEqual((self.packet, attributed, document), before)

    def test_engine_only_repairs_preserve_candidate_and_document_fallback(self):
        for document_wide in (False, True):
            with self.subTest(document_wide=document_wide):
                finding = dict(self.finding)
                if document_wide:
                    finding.pop("span_id")
                self.packet["rejection"]["findings"] = [finding, deepcopy(finding)]
                attributed, document = engine_defects(self.packet, [self.span])
                before = deepcopy((self.packet, attributed, document))
                rows = repair_defects(self.packet, [self.span], attributed, document)
                rows_before = deepcopy(rows)
                prompt = repair_text(
                    self.packet, rows, whole_file=document_wide, document_findings=document,
                )
                self.assertIn("Rejection stage: prelint", prompt)
                self.assertIn("rejected because:", prompt)
                self.assertIn("previous rejected replacement:\n" + self.earlier, prompt)
                self.assertNotIn("EARLIER ENGINE ASSESSMENT", prompt)
                self.assertNotIn("latest local findings", prompt)
                self.assertEqual("WHOLE-FILE REPAIR FALLBACK" in prompt, document_wide)
                self.assertEqual("DOCUMENT-WIDE FINDINGS" in prompt, document_wide)
                self.assertEqual(len(rows[0]["findings"]), 2)
                self.assertEqual(prompt.count(json.dumps(finding, sort_keys=True)), 1)
                self.assertEqual(rows, rows_before)
                self.assertEqual((self.packet, attributed, document), before)

    def test_local_only_repair_preserves_prompt_without_inventing_history(self):
        packet = {"action": "author", "rel": "fixture.md", "spans": [self.span]}
        local = self.local_defects()
        before = deepcopy((packet, local))
        attached = attach_repair_context(packet, local, {}, [])
        self.assertEqual(attached, local)
        prompt = repair_text(packet, attached)
        self.assertEqual(prompt, repair_text(packet, local))
        self.assertIn("rejected because:", prompt)
        self.assertIn("previous rejected replacement:\n" + local[0]["previous_replacement"], prompt)
        self.assertNotIn("EARLIER ENGINE ASSESSMENT", prompt)
        self.assertNotIn("latest local findings", prompt)
        self.assertEqual((packet, local), before)

    def test_unavailable_earlier_patch_is_not_replaced_by_latest_text(self):
        self.packet["rejection"].pop("previous_patches")
        attributed, document = engine_defects(self.packet, [self.span])
        local = self.local_defects()
        combined = attach_repair_context(self.packet, local, attributed, document)
        prompt = repair_text(self.packet, combined)
        history, latest = prompt.split("latest local findings:\n", 1)
        self.assertIn("The earlier span replacement is unavailable in this repair packet.", history)
        self.assertIn(json.dumps(self.finding, sort_keys=True), history)
        self.assertNotIn(local[0]["previous_replacement"], history)
        self.assertIn(local[0]["previous_replacement"], latest)

    def test_local_failure_on_another_span_does_not_inherit_engine_stage_or_history(self):
        other_span = {**self.span, "span_id": "other"}
        self.packet["spans"].append(other_span)
        replacement = "At runtime, " + other_span["text"]
        other_local = defects([other_span], [{"span_id": "other", "replacement_text": replacement}])
        self.assertTrue(other_local)
        for stage in ("prelint", "verification"):
            self.packet["rejection"]["stage"] = stage
            attributed, document = engine_defects(self.packet, self.packet["spans"])
            self.assertNotIn("other", attributed)
            for include_history in (False, True):
                with self.subTest(stage=stage, include_history=include_history):
                    local = (self.local_defects() if include_history else []) + other_local
                    before = deepcopy((self.packet, local, attributed, document))
                    combined = attach_repair_context(self.packet, local, attributed, document)
                    prompt = repair_text(self.packet, combined)
                    self.assertIn("Rejection stage: local\n", prompt)
                    self.assertNotIn("\nRejection stage: " + stage + "\n", prompt)
                    other_prompt = prompt.split("span_id: other\n", 1)[1]
                    self.assertIn("latest local findings:\n", other_prompt)
                    self.assertIn("latest locally rejected replacement:\n" + replacement, other_prompt)
                    self.assertNotIn("EARLIER ENGINE ASSESSMENT", other_prompt)
                    self.assertNotIn("UNMATCHED_PROSE_PARENTHESIS", other_prompt)
                    self.assertNotIn(self.earlier, other_prompt)
                    self.assertNotIn("engine_context", combined[-1])
                    self.assertEqual(combined[-1]["findings"], other_local[0]["findings"])
                    self.assertEqual((self.packet, local, attributed, document), before)

    def test_equal_raw_findings_remain_in_both_assessment_sections(self):
        local = self.local_defects()
        finding = local[0]["findings"][0]
        local[0]["findings"] = [finding, deepcopy(finding)]
        self.packet["rejection"]["findings"] = [finding, deepcopy(finding)]
        attributed, document = engine_defects(self.packet, [self.span])
        before = deepcopy((self.packet, local, attributed, document))
        combined = attach_repair_context(self.packet, local, attributed, document)
        prompt = repair_text(self.packet, combined, document_findings=document)
        history, latest = prompt.split("latest local findings:\n", 1)
        raw = json.dumps(finding, sort_keys=True)
        self.assertEqual(history.count(raw), 1)
        self.assertEqual(latest.count(raw), 1)
        self.assertEqual(len(combined[0]["findings"]), 2)
        self.assertEqual(len(combined[0]["engine_context"]["findings"]), 2)
        self.assertEqual((self.packet, local, attributed, document), before)

    def test_empty_earlier_patch_is_distinct_from_unavailable_history(self):
        self.packet["rejection"]["previous_patches"][0]["replacement_text"] = ""
        self.packet["rejection"]["findings"] = [{"span_id": "editable", "code": "EMPTY"}]
        attributed, document = engine_defects(self.packet, [self.span])
        combined = attach_repair_context(self.packet, self.local_defects(), attributed, document)
        prompt = repair_text(self.packet, combined)
        history, _ = prompt.split("latest local findings:\n", 1)
        self.assertIn("earlier engine-rejected replacement for this span:\n\n", history)
        self.assertNotIn("unavailable in this repair packet", history)
        self.assertEqual(combined[0]["engine_context"]["previous_replacement"], "")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.runners.authoring_contract",
        "kaizen_components.reprose_engine.verification.prelint",
    ],
}


if __name__ == "__main__":
    unittest.main()
