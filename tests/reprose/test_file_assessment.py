"""File repair uses authenticated source assembly and current canonical findings."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.analysis.rejection_retention import rejection_envelope
from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.runners import claude_runner, file_assessment
from kaizen_components.reprose_engine.runners.authoring_contract import defects


PROPERTY_SOURCE = (
    "If true, an unconnected pin will generate a `UPROPERTY` under the hood to connect as the input, "
    "which will be set to the literal value for the pin.\n"
)
PROPERTY_PREFIX = "When true, an unconnected pin creates a"
PROPERTY_TAIL = "to supply its input connection behind the scenes, with the pin's literal value assigned to it."
PROPERTY_DUPLICATE = "When true, a UPROPERTY is created for an unconnected pin"
SPAN_FIELDS = ("span_id", "text", "context", "heading", "line_index", "cell_index")


class FileAssessmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="file-assessment-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        policy = self.root / "policy.json"
        policy.write_bytes(b"{}")
        self.campaign = SimpleNamespace(
            root=self.root, skill="fixture", policy_path=policy,
            raw={"policy_sha256": sha256(b"{}").hexdigest(), "source_manifest_sha256": "c" * 64},
            tool_hashes={"parser": "a" * 64, "verifier": "b" * 64},
        )
        from kaizen_components.reprose_engine.classification.catalog import active_catalog

        self.campaign.content_catalog = active_catalog()
        self.prepare(PROPERTY_SOURCE)
        self.assertEqual([span.text for span in self.prepared.required_spans], [
            "If true, an unconnected pin will generate a",
            "under the hood to connect as the input, which will be set to the literal value for the pin.",
        ])
        self.assertTrue(any("`UPROPERTY`" in span.text for span in self.prepared.document.immutable_spans))
        self.load = self.enterContext(patch.object(
            file_assessment.configuration, "load_campaign", return_value=self.campaign,
        ))
        self.read = self.enterContext(patch.object(
            file_assessment.submission, "_prepare_source", side_effect=lambda *args: self.prepared,
        ))

    def prepare(self, source):
        document = parse_document(source.encode(), "fixture.md")
        self.prepared = PreparedSource(
            document.rel, document.raw, document.source_sha256, document,
            tuple(_required_narrative_spans(document)),
        )

    def packet(self):
        return {
            "rel": self.prepared.rel,
            "source_sha256": self.prepared.source_sha256,
            "parser_sha256": self.campaign.tool_hashes["parser"],
            "verifier_sha256": self.campaign.tool_hashes["verifier"],
            "spans": [
                {key: getattr(span, key) for key in SPAN_FIELDS}
                for span in self.prepared.required_spans
            ],
        }

    def patches(self, *replacements):
        self.assertEqual(len(replacements), len(self.prepared.required_spans))
        return [
            {"span_id": span.span_id, "replacement_text": text}
            for span, text in zip(self.prepared.required_spans, replacements, strict=True)
        ]

    def runner(self):
        runner = object.__new__(claude_runner.ClaudeRunner)
        runner.campaign_root = self.root
        runner.args = SimpleNamespace(max_repairs=2)
        runner.preamble = "Fixture"
        runner._call = Mock(side_effect=AssertionError("unexpected model call"))
        return runner

    @staticmethod
    def codes(rows):
        return {finding["code"] for row in rows for finding in row["findings"]}

    def test_real_unit_checks_detect_duplicate_immutable_property_and_self(self):
        cases = (
            (PROPERTY_SOURCE, (PROPERTY_DUPLICATE, PROPERTY_TAIL), "UPROPERTY"),
            ('If true, the specified UObject parameter will default to "self" if nothing is connected\n',
             ("When true, a specified UObject parameter will default to", '"self" whenever nothing is connected'),
             '"self"'),
        )
        for source, replacements, token in cases:
            with self.subTest(token=token):
                self.prepare(source)
                packet = self.packet()
                patches = self.patches(*replacements)
                original = deepcopy((packet, patches))
                self.assertEqual(defects(packet["spans"], patches), [])
                assessment = file_assessment.FileAssessment(self.root, packet)
                rows = assessment.check(patches)
                self.assertIn("CRITICAL_TOKEN_ADDED", self.codes(rows))
                self.assertIn("FID_CRITICAL_TOKEN_ADDED", self.codes(rows))
                self.assertEqual([row["span"]["span_id"] for row in rows],
                                 [span["span_id"] for span in packet["spans"]])
                for row, replacement in zip(rows, replacements, strict=True):
                    self.assertEqual(row["previous_replacement"], replacement)
                    self.assertTrue(row["local_assessment"])
                    added = next(item for item in row["findings"] if item["code"] == "CRITICAL_TOKEN_ADDED")
                    self.assertEqual(added["candidate_raw"].count(token), 2)
                    self.assertEqual(added["source_raw"].count(token), 1)
                self.assertEqual((packet, patches), original)

    def test_real_verifier_finds_originality_across_punctuation_separated_spans(self):
        source = "Fresh alpha beta gamma delta epsilon zeta *eta theta iota kappa lambda mu nu stale*.\n"
        self.prepare(source)
        packet = self.packet()
        patches = self.patches("New alpha beta gamma delta epsilon zeta", "eta theta iota kappa lambda mu nu updated")
        self.assertEqual(defects(packet["spans"], patches), [])
        assessment = file_assessment.FileAssessment(self.root, packet)
        rows = assessment.check(patches)
        self.assertIn("FID_VERBATIM_OVERLAP", self.codes(rows))
        self.assertEqual({row["span"]["span_id"] for row in rows},
                         {span["span_id"] for span in packet["spans"]})
        overlap = next(item for item in rows[0]["findings"] if item["code"] == "FID_VERBATIM_OVERLAP")
        self.assertEqual(overlap["details"]["run_length"], 13)

    def test_successive_checks_use_latest_candidate_and_clear_old_findings(self):
        packet = self.packet()
        assessment = file_assessment.FileAssessment(self.root, packet)
        bad = self.patches(PROPERTY_DUPLICATE, PROPERTY_TAIL)
        first = assessment.check(bad)
        second = assessment.check(self.patches(PROPERTY_PREFIX, PROPERTY_TAIL))
        self.assertIn("CRITICAL_TOKEN_ADDED", self.codes(first))
        self.assertEqual(second, [])
        self.assertEqual(assessment.document_findings, [])
        self.assertEqual(first[0]["previous_replacement"], PROPERTY_DUPLICATE)
        self.load.assert_called_once_with(self.root)
        self.read.assert_called_once_with(self.campaign, packet["rel"])

    def test_missing_patch_uses_coverage_defect_without_inventing_source_patch(self):
        packet = self.packet()
        assessment = file_assessment.FileAssessment(self.root, packet)
        complete = self.patches(PROPERTY_PREFIX, PROPERTY_TAIL)
        with patch.object(file_assessment.prelint, "lint_submission") as lint:
            with patch.object(file_assessment.submission, "_verify_prepared_submission") as verify:
                rows = assessment.check(complete[:1])
        lint.assert_not_called()
        verify.assert_not_called()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["span"]["span_id"], complete[1]["span_id"])
        self.assertIn("LOCAL_PATCH_MISSING", self.codes(rows))
        self.assertEqual(rows[0]["previous_replacement"], "")

    def test_unattributed_render_finding_is_current_raw_evidence(self):
        packet = self.packet()
        assessment = file_assessment.FileAssessment(self.root, packet)
        bad = self.patches(PROPERTY_PREFIX + " [new](destination)", PROPERTY_TAIL)
        rows = assessment.check(bad)
        finding = next(item for item in assessment.document_findings if item["code"] == "SRC_RENDER_FAILED")
        self.assertIn("Markdown structure", finding["details"]["error"])
        self.assertTrue(all(finding in row["findings"] for row in rows))
        self.assertEqual(assessment.check(self.patches(PROPERTY_PREFIX, PROPERTY_TAIL)), [])
        self.assertEqual(assessment.document_findings, [])

    def test_hash_and_assigned_field_changes_refuse_before_model_call(self):
        base = self.packet()
        variants = []
        for field in ("source_sha256", "parser_sha256", "verifier_sha256"):
            packet = deepcopy(base)
            packet[field] = "d" * 64
            variants.append((field, packet))
        for field in SPAN_FIELDS:
            packet = deepcopy(base)
            packet["spans"][0][field] = 999 if field in {"line_index", "cell_index"} else "changed"
            variants.append((field, packet))
        packet = deepcopy(base)
        self.assertGreaterEqual(len(packet["spans"]), 2)
        packet["spans"].reverse()
        self.assertNotEqual(packet["spans"], base["spans"])
        variants.append(("span order", packet))
        for name, packet in variants:
            with self.subTest(field=name):
                runner = self.runner()
                with self.assertRaisesRegex(ValueError, "differ"):
                    runner._solve_by_file(packet, "fixture", Mock())
                runner._call.assert_not_called()

    def test_missing_assigned_fields_including_nullable_fields_refuse(self):
        for field in SPAN_FIELDS:
            with self.subTest(field=field):
                packet = self.packet()
                del packet["spans"][0][field]
                runner = self.runner()
                with self.assertRaisesRegex(ValueError, "differ"):
                    runner._solve_by_file(packet, "fixture", Mock())
                runner._call.assert_not_called()

    def test_duplicate_unknown_or_reordered_patch_identity_refuses(self):
        assessment = file_assessment.FileAssessment(self.root, self.packet())
        patches = self.patches(PROPERTY_PREFIX, PROPERTY_TAIL)
        for invalid in (patches[::-1], [patches[0], patches[0]],
                        [patches[0], {"span_id": "unknown", "replacement_text": "Unknown prose."}]):
            with self.subTest(patches=invalid), self.assertRaisesRegex(ValueError, "differ"):
                assessment.check(invalid)

    def test_file_loop_repairs_newly_implicated_sibling_and_preserves_unrelated_patch(self):
        self.prepare(PROPERTY_SOURCE + "\nThe cache remains available while readers request another item.\n")
        packet = self.packet()
        prior = self.patches(PROPERTY_PREFIX, PROPERTY_TAIL,
                             "Readers retrieve further items from the available cache.")
        first_id, sibling_id, unrelated_id = [span["span_id"] for span in packet["spans"]]
        packet.update(action="repair", rejection=rejection_envelope(
            stage="prelint", patches=prior,
            findings=[{"code": "CRITICAL_TOKEN_ADDED", "span_id": first_id, "detail": "earlier finding"}],
        ))
        saved = deepcopy((packet, prior))
        runner = self.runner()
        bad = {"span_id": first_id, "replacement_text": PROPERTY_DUPLICATE}
        runner._call = Mock(side_effect=[([bad], {}), (deepcopy(prior[:2]), {})])
        patches, totals = runner._solve_by_file(packet, "fixture", Mock())
        self.assertEqual(runner._call.call_count, 2)
        self.assertEqual(patches, prior)
        self.assertEqual(patches[-1], saved[1][-1])
        self.assertEqual(totals["unresolved_spans"], 0)
        initial_prompt, repair_prompt = [call.args[0] for call in runner._call.call_args_list]
        self.assertNotIn(sibling_id, initial_prompt)
        self.assertIn(sibling_id, repair_prompt)
        self.assertIn("candidate_raw", repair_prompt)
        self.assertNotIn(unrelated_id, repair_prompt)
        self.assertEqual((packet, prior), saved)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.rejection_retention",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.runners.authoring_contract",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.reprose_engine.runners.file_assessment",
    ],
}


if __name__ == "__main__":
    unittest.main()
