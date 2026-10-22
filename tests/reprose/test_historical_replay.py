"""Exact packet-backed rejected replay without historical provenance upgrades."""

from __future__ import annotations

from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.reprose import campaign_fixture
from kaizen_components.reprose_engine.analysis import (
    accepted_evidence, rejection_replay, rejection_replay_records, rejection_retention, rejection_render, rejection_text,
)
from kaizen_components.reprose_engine.campaign import configuration, submission
from kaizen_components.reprose_engine.database import tasks
from kaizen_components.reprose_engine.database.connection import encode, transaction
from kaizen_components.reprose_engine.markdown.segment_builder import _context, _span_id
from kaizen_components.reprose_engine.serialization import canonical_bytes

WORK = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "historical_replay_fixtures"
SOURCE = b"# Fixture\n\nThe worker reads each item from the queue.\n\nThe queue stores each item until the worker reads it.\n"
REPLACEMENTS = ["Each queued item is read by the worker.", "An item stays in the queue until the worker reads it."]


class HistoricalReplayTests(unittest.TestCase):
    def setUp(self):
        WORK.mkdir(parents=True, exist_ok=True)
        self.fixture = Path(tempfile.mkdtemp(prefix="historical-", dir=WORK)).resolve()
        self.identity = self.fixture.stat()
        self.addCleanup(self.remove_fixture)
        source_root = self.fixture / "source"
        source_root.mkdir()
        self.source = source_root / "sample.md"
        self.source.write_bytes(SOURCE)
        pair, _ = campaign_fixture.initialize(self, self.fixture, source_root)
        self.root, self.config = pair.work_folder, pair.campaign_folder / "campaign.json"
        self.campaign = configuration.load_campaign(self.config)
        self.rel = "fixture/sample.md"
        self.prepared = submission._prepare_source(self.campaign, self.rel)
        packet = submission.prepare_packet(self.campaign, self.rel)
        self.packet_path = Path(packet.pop("report_path"))
        self.packet = packet
        self.assertEqual(len(packet["spans"]), 2)
        for index, span in enumerate(packet["spans"]):
            span["span_id"] = _span_id(self.rel, 100 + index, span["text"])
        self.record = {
            "schema_version": 1, "kind": rejection_retention.RECORD_KIND, "rel": self.rel,
            "stage": "verifier", "attempt_count": 1, "recorded_at": "fixture",
            "tool_hashes": dict(self.campaign.tool_hashes), "rendered": ["historical finding"],
            "findings": [{"code": "FID_CRITICAL_TOKEN_LOST", "message": "retained original"}],
        }
        self.record_path = self.campaign.report_root / "rejected" / "historical.json"
        self.record_path.parent.mkdir()
        self.link_record()

    def remove_fixture(self):
        target = self.fixture.resolve(strict=True)
        self.assertEqual(target.parent, WORK.resolve(strict=True))
        self.assertFalse(target.is_symlink() or target.is_junction())
        current = target.stat()
        self.assertEqual((current.st_dev, current.st_ino), (self.identity.st_dev, self.identity.st_ino))
        shutil.rmtree(target)
        self.assertFalse(target.exists())

    def save(self):
        self.packet_path.write_bytes(canonical_bytes(self.packet))
        self.record_path.write_bytes(canonical_bytes(self.record))

    def link_record(self):
        self.record["spans"] = [{"span_id": row["span_id"], "text": row["text"]} for row in self.packet["spans"]]
        self.record["patches"] = [{"span_id": row["span_id"], "replacement_text": REPLACEMENTS[index % 2]}
                                  for index, row in enumerate(self.packet["spans"])]
        self.record["candidate_sha256"] = sha256(canonical_bytes({"patches": self.record["patches"]})).hexdigest()
        self.save()

    def snapshot(self):
        """Every fixture file outside the campaign database's folder, whose rows each case compares itself."""

        return {path.relative_to(self.fixture).as_posix(): (sha256(path.read_bytes()).hexdigest(),
                                                          path.stat().st_mtime_ns)
                for path in self.fixture.rglob("*")
                if path.is_file() and path.relative_to(self.fixture).parts[0] != "db"}

    def replay(self):
        before = self.snapshot()
        try:
            return rejection_replay_records.replay_rejected(self.campaign, rels=[self.rel])
        finally:
            self.assertEqual(self.snapshot(), before, "read-only replay mutated evidence")

    def test_exact_packet_recovers_current_candidate_without_upgrading_history(self):
        result = self.replay()
        self.assertEqual((result["replayed"], result["recovered"], result["unreplayable"], result["errors"]), (1, 1, 0, 0))
        row, = result["rows"]
        self.assertEqual(row["current_verification_status"], "passed")
        self.assertEqual(result["current_passed"], 1)
        self.assertFalse(row["record_authenticated"] or row["authenticated_evidence"] or row["comparison_available"])
        self.assertEqual(row["historical_baseline_status"], "unauthenticated")
        self.assertEqual(row["recorded_findings"], self.record["findings"])
        self.assertEqual(row["new_findings"], [])
        self.assertEqual(row["cleared_findings"], [])
        self.assertEqual(row["authority_failure"]["error_type"], "PrelintAuthorityError")
        evidence = row["recovery"]
        self.assertEqual(evidence["record_file_sha256"], sha256(self.record_path.read_bytes()).hexdigest())
        self.assertEqual(evidence["packet_sha256"], sha256(self.packet_path.read_bytes()).hexdigest())
        self.assertEqual(evidence["source_sha256"], sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual([row["replacement_text"] for row in evidence["current_patches"]], REPLACEMENTS)

    def test_newly_required_span_is_unchanged_and_normally_blocked(self):
        self.packet["spans"].pop()
        self.link_record()
        result = self.replay()
        self.assertEqual((result["recovered"], result["current_blocked"], result["current_passed"]), (1, 1, 0))
        row, = result["rows"]
        self.assertFalse(row["would_accept"])
        self.assertIn("FID_REQUIRED_PATCH_NOOP", [finding["code"] for finding in row["verifier_findings"]])
        self.assertEqual(row["recovery"]["current_patches"][1]["replacement_text"], self.prepared.required_spans[1].text)
        self.assertEqual(row["recovery"]["unchanged_required_span_ids"], [self.prepared.required_spans[1].span_id])

    def test_publication_marker_bom_and_crlf_are_preserved_exactly(self):
        marker = b"> Area reference. Original prose; identifiers preserved verbatim."
        raw = b"\xef\xbb\xbf" + SOURCE.replace(b"\n\n", b"\n\n" + marker + b"\n\n", 1).replace(b"\n", b"\r\n")
        source_root = self.fixture / "marker-source"
        self.source = source_root / "area/references/sample.md"
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(raw)
        pair, _ = campaign_fixture.initialize(self, self.fixture, source_root, name="marker_fixture_run")
        self.root, self.config = pair.work_folder, pair.campaign_folder / "campaign.json"
        self.campaign = configuration.load_campaign(self.config)
        self.rel = "fixture/area/references/sample.md"
        self.prepared = submission._prepare_source(self.campaign, self.rel)
        self.packet = submission.prepare_packet(self.campaign, self.rel)
        self.packet_path = Path(self.packet.pop("report_path"))
        for index, span in enumerate(self.packet["spans"]):
            span["span_id"] = _span_id(self.rel, 100 + index, span["text"])
        self.record["rel"] = self.rel
        self.record_path = self.campaign.report_root / "rejected/historical.json"
        self.record_path.parent.mkdir()
        self.link_record()
        result = self.replay()
        self.assertEqual(result["current_passed"], 1)
        for span, replacement in zip(self.prepared.required_spans, REPLACEMENTS):
            self.assertEqual(raw.count(span.text.encode("utf-8")), 1)
            raw = raw.replace(span.text.encode("utf-8"), replacement.encode("utf-8"))
        recovery = result["rows"][0]["recovery"]
        self.assertEqual(recovery["historical_candidate_sha256"], sha256(raw).hexdigest())
        published = raw.replace(marker + b"\r\n\r\n", b"")
        self.assertEqual(recovery["historical_rendered_sha256"], sha256(published).hexdigest())

    def test_missing_packet_stays_unreplayable(self):
        self.packet_path.unlink()
        result = self.replay()
        self.assertEqual((result["unreplayable"], result["errors"]), (1, 0))
        self.assertEqual(result["rows"][0]["recovery"]["reason"], "historical-packet-unavailable")

    def test_changed_source_is_an_evidence_error(self):
        self.source.write_bytes(SOURCE + b"\nExtra source text.\n")
        result = self.replay()
        self.assertEqual((result["recovered"], result["errors"]), (0, 1))
        self.assertEqual(result["rows"][0]["error_stage"], "source-evidence")

    def test_current_id_immutable_source_drift_blocks_before_prelint(self):
        for span, current in zip(self.packet["spans"], self.prepared.required_spans):
            span["span_id"] = current.span_id
        self.link_record()
        self.source.write_bytes(SOURCE.replace(b"# Fixture", b"# Changed"))
        with patch.object(rejection_replay_records, "_prelint_findings") as prelint:
            result = self.replay()
        prelint.assert_not_called()
        self.assertEqual((result["current_passed"], result["errors"]), (0, 1))
        self.assertEqual(result["rows"][0]["error_stage"], "source-evidence")

    def accepted_fixture(self):
        """Finish the fixture file's registered author task with patches for its current spans."""

        patches = [{"span_id": span.span_id, "replacement_text": replacement}
                   for span, replacement in zip(self.prepared.required_spans, REPLACEMENTS)]
        submitted = self.root / "current.json"
        submitted.write_bytes(canonical_bytes({"patches": patches}))
        return submission.integrate_submission(self.campaign, self.rel, submitted, None)

    def test_accepted_source_and_record_changes_cannot_override_manifest(self):
        completion = self.accepted_fixture()
        finished = tasks.get(completion["task_id"])
        assert finished is not None
        self.assertEqual((finished.state, finished.subject), ("done", self.rel))
        self.source.write_bytes(SOURCE.replace(b"# Fixture", b"# Changed"))
        rendered_path = self.campaign.root / completion["working_path"]
        rendered = rendered_path.read_bytes().replace(b"# Fixture", b"# Changed")
        rendered_path.write_bytes(rendered)
        record = {**finished.result, "source_sha256": sha256(self.source.read_bytes()).hexdigest(),
                  "rendered_sha256": sha256(rendered).hexdigest(), "rendered_bytes": len(rendered)}
        with transaction() as connection:
            connection.execute("UPDATE tasks SET result = ? WHERE task_id = ?", (encode(record), finished.task_id))
        changed = tasks.get(finished.task_id)
        before = self.snapshot()
        result = rejection_replay.replay_accepted(self.campaign, rels=[self.rel])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(tasks.get(finished.task_id), changed)
        self.assertEqual((result["checked"], len(result["errors"])), (0, 1))
        self.assertIn("manifest", result["errors"][0]["error"])
        self.assertEqual(result["errors"][0]["task_id"], finished.task_id)

    def test_accepted_source_rechecked_after_catalog_read(self):
        self.accepted_fixture()
        original = rejection_replay_records._rendered_bytes
        def drift_after_catalog(campaign, evidence):
            rendered = original(campaign, evidence)
            self.source.write_bytes(SOURCE.replace(b"# Fixture", b"# Changed"))
            return rendered
        with patch.object(rejection_replay, "_rendered_bytes", side_effect=drift_after_catalog):
            with self.assertRaises(configuration.PipelineError):
                rejection_replay.replay_accepted(self.campaign, rels=[self.rel])

    def test_changed_manifest_is_not_a_recovery_success(self):
        self.campaign.source_manifest.write_bytes(b"{}")
        result = self.replay()
        self.assertEqual((result["recovered"], result["errors"]), (0, 1))

    def test_wrong_packet_source_digest_errors(self):
        self.packet["source_sha256"] = "0" * 64
        self.save()
        self.assertEqual(self.replay()["errors"], 1)

    def test_wrong_packet_rel_errors(self):
        self.packet["rel"] = "fixture/other.md"
        self.save()
        self.assertEqual(self.replay()["errors"], 1)

    def test_different_packet_tools_stay_unreplayable(self):
        self.packet["parser_sha256"] = "0" * 64
        self.save()
        self.assertEqual(self.replay()["unreplayable"], 1)

    def test_matching_but_undeclared_packet_tools_are_not_trusted(self):
        self.packet["parser_sha256"] = "0" * 64
        self.record["tool_hashes"]["parser"] = "0" * 64
        self.save()
        self.assertEqual(self.replay()["unreplayable"], 1)

    def test_corrupt_legacy_candidate_digest_errors(self):
        self.record["candidate_sha256"] = "0" * 64
        self.save()
        self.assertEqual(self.replay()["errors"], 1)

    def test_current_id_legacy_tampering_is_rejected_before_current_checks(self):
        for span, current in zip(self.packet["spans"], self.prepared.required_spans):
            span["span_id"] = current.span_id
        self.link_record()
        self.record["candidate_sha256"] = "0" * 64
        self.save()
        with patch.object(rejection_replay_records, "_prelint_findings") as prelint:
            result = self.replay()
        prelint.assert_not_called()
        self.assertEqual((result["current_passed"], result["errors"]), (0, 1))
        row, = result["rows"]
        self.assertEqual(row["error_type"], "RetainedEvidenceError")
        self.assertEqual(row["evidence_error_code"], "RETAINED_CANDIDATE_DIGEST_MISMATCH")
        self.assertEqual(row["record_file_sha256"], sha256(self.record_path.read_bytes()).hexdigest())
        self.assertEqual(row["recorded_findings"], self.record["findings"])

    def test_current_id_legacy_without_digest_does_not_invent_historical_integrity(self):
        for span, current in zip(self.packet["spans"], self.prepared.required_spans):
            span["span_id"] = current.span_id
        self.link_record()
        self.record.pop("candidate_sha256")
        self.save()
        row, = self.replay()["rows"]
        self.assertEqual(row["current_verification_status"], "passed")
        self.assertEqual(row["retained_candidate_digest_status"], "absent")
        self.assertFalse(row["comparison_available"] or row["authenticated_evidence"])
        self.assertNotIn("candidate_sha256", json.loads(self.record_path.read_bytes()))

    def test_recovered_legacy_without_digest_does_not_invent_a_recorded_hash(self):
        self.record.pop("candidate_sha256")
        self.save()
        row, = self.replay()["rows"]
        self.assertEqual(row["current_verification_status"], "passed")
        self.assertEqual(row["retained_candidate_digest_status"], "absent")
        self.assertIsNone(row["recovery"]["recorded_candidate_sha256"])
        self.assertFalse(row["comparison_available"] or row["authenticated_evidence"])
        self.assertNotIn("candidate_sha256", json.loads(self.record_path.read_bytes()))

    def test_reordered_patches_are_not_silently_reordered(self):
        self.record["patches"].reverse()
        self.record["candidate_sha256"] = sha256(canonical_bytes({"patches": self.record["patches"]})).hexdigest()
        self.save()
        self.assertEqual(self.replay()["errors"], 1)

    def test_duplicate_span_identity_errors(self):
        self.packet["spans"][1] = dict(self.packet["spans"][0])
        self.link_record()
        self.assertEqual(self.replay()["errors"], 1)

    def test_overlapping_coordinates_with_distinct_ids_error(self):
        self.packet["spans"][1] = dict(self.packet["spans"][0])
        self.packet["spans"][1]["span_id"] = _span_id(self.rel, 101, self.packet["spans"][1]["text"])
        self.link_record()
        self.assertEqual(self.replay()["errors"], 1)

    def test_corrupt_span_identity_errors(self):
        self.packet["spans"][0]["span_id"] = "span-000100-" + "0" * 64
        self.link_record()
        self.assertEqual(self.replay()["errors"], 1)

    def test_ambiguous_text_on_recorded_line_stays_unreplayable(self):
        self.packet["spans"][0]["text"] = "e"
        self.packet["spans"][0]["span_id"] = _span_id(self.rel, 100, "e")
        self.link_record()
        result = self.replay()
        self.assertEqual(result["unreplayable"], 1)
        self.assertEqual(result["rows"][0]["recovery"]["reason"], "historical-coordinate-unavailable")

    def test_wrong_line_coordinate_stays_unreplayable(self):
        self.packet["spans"][0]["line_index"] = 1
        self.save()
        self.assertEqual(self.replay()["unreplayable"], 1)

    def test_bool_line_coordinate_errors(self):
        self.packet["spans"][0]["line_index"] = True
        self.save()
        self.assertEqual(self.replay()["errors"], 1)

    def test_wrong_context_errors(self):
        self.packet["spans"][0]["context"] = "unrelated"
        self.save()
        self.assertEqual(self.replay()["errors"], 1)

    def test_duplicate_packet_json_keys_error(self):
        self.packet_path.write_bytes(b'{"schema_version":1,"schema_version":1}')
        self.assertEqual(self.replay()["errors"], 1)

    def test_nonfinite_packet_json_errors(self):
        self.packet_path.write_bytes(b'{"schema_version":NaN}')
        self.assertEqual(self.replay()["errors"], 1)

    def test_protected_reconstruction_mismatch_does_not_pass(self):
        with patch.object(accepted_evidence, "reconstruct_patches", side_effect=accepted_evidence.ReconstructionMismatch(1, "old", "new")):
            result = self.replay()
        row, = result["rows"]
        self.assertEqual(result["unreplayable"], 1)
        self.assertFalse(row["would_accept"])
        self.assertEqual(row["recovery"]["reconstruction_details"]["line_index"], 1)

    def test_historical_heading_edit_is_not_mapped_to_prose(self):
        span = self.packet["spans"][0]
        span.update(text="Fixture", line_index=1, context=_context(self.prepared.document.text, 2, 9),
                    span_id=_span_id(self.rel, 100, "Fixture"))
        self.link_record()
        result = self.replay()
        self.assertEqual((result["recovered"], result["unreplayable"]), (0, 1))
        self.assertEqual(result["rows"][0]["recovery"]["reconstruction_details"]["line_index"], 1)

    def test_historical_comparison_gate_stays_nonzero_after_current_pass(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = rejection_replay.main(["--campaign", str(self.config), "--json"])
        self.assertEqual(code, 1)
        result = json.loads(output.getvalue())["rejected"]
        self.assertEqual((result["current_passed"], result["comparison_unavailable"]), (1, 1))

    def test_current_and_historical_presentation_are_separate_and_replaceable(self):
        result = self.replay()
        with patch.dict(rejection_text.TEXT, {"evaluation_summary": "CURRENT {current_passed}/{current_blocked}",
                                             "baseline_summary": "BASELINE {comparison_unavailable}"}):
            rendered = rejection_render.render_text(result, None)
        self.assertIn("CURRENT 1/0", rendered)
        self.assertIn("BASELINE 1", rendered)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.accepted_evidence",
        "kaizen_components.reprose_engine.analysis.rejection_render",
        "kaizen_components.reprose_engine.analysis.rejection_replay",
        "kaizen_components.reprose_engine.analysis.rejection_replay_records",
        "kaizen_components.reprose_engine.analysis.rejection_retention",
        "kaizen_components.reprose_engine.analysis.rejection_text",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.submission",
        "kaizen_components.reprose_engine.markdown.segment_builder",
        "kaizen_components.reprose_engine.serialization",
    ],
}


if __name__ == "__main__":
    existed = WORK.exists()
    try:
        outcome = unittest.main(exit=False)
    finally:
        if not existed and WORK.exists() and not any(WORK.iterdir()):
            WORK.rmdir()
    raise SystemExit(0 if outcome.result.wasSuccessful() else 1)
