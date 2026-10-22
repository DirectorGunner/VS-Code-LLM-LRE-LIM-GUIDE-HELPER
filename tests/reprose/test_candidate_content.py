"""Retain content refusals as evidence without staging an attempt file; a claimed task changes only through its row."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.analysis import rejection_retention
from kaizen_components.reprose_engine.coordination import (
    claim_allocation, patch_validation, task_execution, unit_passes,
)
from kaizen_components.reprose_engine.coordination.scheduler_settings import ClaimedTask, LeaseLost, SchedulerError
from kaizen_components.reprose_engine.database import campaigns, records, tasks, units
from kaizen_components.reprose_engine.serialization import canonical_bytes
from tests.reprose import test_settings


CAMPAIGN = "202610140000_candidate_content_fixture_run"
CONTROLLER = "fixture-controller"
HOLDER = CONTROLLER + "/0"


class PatchContentValidationTests(unittest.TestCase):
    def setUp(self):
        self.spans = [{"span_id": "s", "text": "Source sentence.", "heading": "", "context": ""}]

    def patches(self, text):
        return [{"span_id": "s", "replacement_text": text}]

    def test_strict_entrypoints_keep_content_guards_and_messages(self):
        cases = (
            ("", "runner patch 0 has an empty replacement"),
            (" Changed sentence.", "runner patch 0 contains forbidden whitespace"),
            ("Changed sentence. ", "runner patch 0 contains forbidden whitespace"),
            ("Changed\nsentence.", "runner patch 0 contains forbidden whitespace"),
            ("Changed\rsentence.", "runner patch 0 contains forbidden whitespace"),
            ("Changed\tsentence.", "runner patch 0 contains forbidden whitespace"),
            ("Changed\x1a sentence.", "runner patch 0 introduces characters its source span does not use: U+001A"),
            ("Changedé sentence.", "runner patch 0 introduces characters its source span does not use: U+00E9"),
            ("Source sentence.", "runner patch 0 is a no-op"),
        )
        for replacement, message in cases:
            with self.subTest(replacement=repr(replacement)):
                candidate = self.patches(replacement)
                for checker in (
                    lambda: patch_validation.validate_patches(
                        candidate, self.spans, error=SchedulerError, label="runner patch"),
                    lambda: claim_allocation._validate_patches(candidate, {"spans": self.spans}),
                ):
                    with self.assertRaises(SchedulerError) as caught:
                        checker()
                    self.assertEqual(str(caught.exception), message)

    def test_assessment_keeps_all_content_findings_and_exact_text(self):
        self.spans.extend({**self.spans[0], "span_id": name} for name in ("empty", "same"))
        candidates = [
            {"span_id": "s", "replacement_text": " Changed\x1a sentence.\n"},
            {"span_id": "empty", "replacement_text": ""},
            {"span_id": "same", "replacement_text": "Source sentence."},
        ]
        original = deepcopy(candidates)
        normalized, findings = patch_validation.assess_patch_content(
            candidates, self.spans, error=SchedulerError, label="runner patch",
        )
        self.assertEqual(list(normalized), original)
        self.assertEqual(candidates, original)
        self.assertEqual([row["span_id"] for row in findings], ["s", "s", "empty", "same"])
        self.assertEqual(len({row["code"] for row in findings}), 4)
        self.assertTrue(all(row["code"].isascii() and row["code"].isprintable() for row in findings))
        self.assertIn("U+001A", json.dumps(findings))

    def test_source_context_repertoire_and_printable_ascii_stay_available(self):
        self.spans[0]["context"] = "café"
        candidate = self.patches("Changed café sentence!")
        expected = patch_validation.validate_patches(candidate, self.spans, error=SchedulerError)
        actual, findings = patch_validation.assess_patch_content(candidate, self.spans, error=SchedulerError)
        self.assertEqual(actual, expected)
        self.assertEqual(findings, [])

    def test_full_structure_is_checked_before_content_is_classified(self):
        spans = [*self.spans, {**self.spans[0], "span_id": "other"}]
        candidates = [*self.patches("Changed\x1a sentence."), {"span_id": "other"}]
        with self.assertRaisesRegex(SchedulerError, "invalid schema"):
            patch_validation.assess_patch_content(candidates, spans, error=SchedulerError)
        with self.assertRaisesRegex(SchedulerError, "U\\+001A"):
            patch_validation.validate_patches(candidates, spans, error=SchedulerError)


class CandidateContentExecutionTests(unittest.TestCase):
    def setUp(self):
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="candidate-content-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / "db" / "reprose.db"
        self.output = self.root / "authored.md"
        source_root = self.root / "source"
        source_root.mkdir()
        self.source = source_root / "sample.md"
        self.source.write_bytes(b"Source sentence.\n")
        source_hash = sha256(self.source.read_bytes()).hexdigest()
        self.campaign: Any = SimpleNamespace(
            root=self.root, source_root=source_root, skill="fixture", config_path=self.root / "campaign.json", raw={},
            report_root=self.root / "reports", tool_hashes={"parser": "a" * 64, "verifier": "b" * 64},
            content_catalog=None,
        )
        rel = "fixture/sample.md"
        campaigns.register(CAMPAIGN, "candidate_content_fixture", "fixture", None, [(0, rel, source_hash)],
                           path=self.database)
        record = tasks.claim(CAMPAIGN, HOLDER, lease_seconds=60.0, path=self.database)
        assert record is not None
        packet = {"rel": rel, "source_sha256": source_hash, "action": "author",
                  "spans": [{"span_id": "s", "text": "Source sentence.", "heading": "", "context": ""}]}
        self.task = ClaimedTask(rel=rel, record=record, holder=HOLDER, worker_id="0", packet=packet,
                                packet_sha256=sha256(canonical_bytes(packet)).hexdigest(), generation="generation")
        self.executor = task_execution.TaskExecution()
        self.record_result = Mock()
        self.executor.__dict__.update(
            root=self.root, campaign=self.campaign, campaign_id=CAMPAIGN, controller_id=CONTROLLER,
            database=self.database, max_attempts=3, settings=SimpleNamespace(task_timeout=1),
            runner_model="fixture-model", runner_effort="high", _stop=threading.Event(), _lock=threading.Lock(),
            _stranded=[], _callers={}, _reauthenticate_campaign=Mock(return_value=self.campaign), _emit=Mock(),
            _record_result=self.record_result,
        )
        self.prepared = SimpleNamespace(source_sha256=source_hash, document=object())
        self.enterContext(patch.object(task_execution.fidelity_review, "review", return_value=({"fixture": True}, [])))
        self.enterContext(patch.object(
            task_execution.submission, "_prepare_source", return_value=self.prepared,
        ))
        self.prelint = self.enterContext(patch.object(task_execution, "_prelint_evidence", return_value=([], [])))
        self.verify = self.enterContext(patch.object(
            task_execution.submission, "complete_submission", side_effect=self.accept,
        ))
        self.retain = self.enterContext(patch.object(
            rejection_retention, "retain", wraps=rejection_retention.retain,
        ))
        self.executor._bind_runner_task(self.task)

    def accept(self, campaign, rel, patches, *, expected_source_sha256=None, **_options):
        self.assertEqual(expected_source_sha256, self.prepared.source_sha256)
        self.assertFalse(any("\x1a" in patch["replacement_text"] for patch in patches))
        return task_execution.submission.Completion(
            record={"rel": rel, "kind": "fixture-completion"}, rendered=b"Changed sentence.\n", target=self.output,
        )

    def terminal(self, text="Changed\x1a sentence."):
        return {"type": "task/completed", "patches": [{"span_id": "s", "replacement_text": text}]}

    def row(self):
        found = tasks.get(self.task.record.task_id, path=self.database)
        assert found is not None
        return found

    def records(self):
        issues = []
        retained = rejection_retention.read_records(self.campaign, rels=[self.task.rel], issues=issues)
        self.assertEqual(issues, [])
        self.assertTrue(all(record["authenticated"] for record in retained))
        return retained

    def assert_nothing_staged(self):
        """Only the database, the retained rejections and the source exist: no attempt or claim file was written."""

        written = {path.relative_to(self.root).parts[0] for path in self.root.rglob("*") if path.is_file()}
        self.assertLessEqual(written, {"db", "reports", "source"})

    def test_control_rejection_is_retained_exactly_and_the_task_stays_claimed(self):
        terminal = self.terminal()
        accepted, findings = self.executor._commit_candidate(self.task, terminal)
        self.assertFalse(accepted)
        self.assertIn("U+001A", " ".join(findings))
        record, = self.records()
        self.assertEqual(record["patches"], terminal["patches"])
        self.assertEqual(record["rejection"]["previous_patches"], terminal["patches"])
        self.assertEqual(record["findings"], self.task.packet["_pending_rejection"]["findings"])
        self.assertEqual(record["stage"], "prelint")
        raw = Path(record["record_path"]).read_bytes()
        self.assertIn(b"\\u001a", raw)
        self.assertNotIn(b"\x1a", raw)
        row = self.row()
        self.assertEqual((row.state, row.holder, row.verdicts, row.patches), ("claimed", HOLDER, 0, None))
        self.assert_nothing_staged()
        self.verify.assert_not_called()

    def test_repair_after_a_content_rejection_finishes_the_task_row_and_its_file(self):
        client = Mock()
        client.wait_task.return_value = self.terminal("Changed sentence.")
        self.executor._resolve_task(client, self.task, self.terminal())
        row = self.row()
        self.assertEqual((row.state, row.holder), ("done", None))
        self.assertEqual(row.patches, [{"span_id": "s", "replacement_text": "Changed sentence."}])
        self.assertEqual(self.output.read_bytes(), b"Changed sentence.\n")
        self.assertEqual(self.task.attempt_count, 2)
        self.assertEqual(client.submit_task.call_count, 1)
        submitted = client.submit_task.call_args.args[1]
        self.assertEqual(submitted["action"], "repair")
        self.assertEqual(submitted["rejection"]["previous_patches"], self.terminal()["patches"])
        self.assertEqual(self.verify.call_count, 1)
        self.assertEqual(len(self.records()), 1)
        self.record_result.assert_called_once_with(self.task, "completed", attempt_count=2,
                                                   runner={"calls": 0, "repair_rounds": 0, "inner_codes": {}})
        calls = records.calls(CAMPAIGN, path=self.database)
        self.assertEqual([(call["role"], call["outcome"], call["controller_id"]) for call in calls],
                         [("runner", "completed", CONTROLLER)])

    def test_content_exhaustion_takes_one_verdict_at_the_attempt_limit(self):
        client = Mock()
        # Each repair attempt is refused for a different reason, so the claim reaches its attempt limit rather than the
        # dead-end stop that ends a claim whose rejection repeats the previous findings.
        client.wait_task.side_effect = [self.terminal(""), self.terminal()]
        self.executor._resolve_task(client, self.task, self.terminal())
        row = self.row()
        self.assertEqual((row.state, row.holder, row.verdicts), ("ready", None, 1))
        self.assertIn("U+001A", " ".join(row.detail["rejection"]["findings"]))
        self.assertEqual(row.detail["rejection"]["attempt_count"], 3)
        self.assertEqual(self.task.attempt_count, self.executor.max_attempts)
        self.assertEqual(client.submit_task.call_count, self.executor.max_attempts - 1)
        self.assertEqual({record["attempt_count"] for record in self.records()}, {1, 2, 3})
        result = self.record_result.call_args
        self.assertEqual(result.args, (self.task, "rejected"))
        self.assertEqual((result.kwargs["attempt_count"], result.kwargs["verdicts"], result.kwargs["set_aside"]),
                         (3, 1, False))
        self.assertFalse(result.kwargs["repeated"])
        self.assert_nothing_staged()
        self.verify.assert_not_called()

    def test_a_rejection_repeating_the_previous_findings_ends_the_claim_at_the_second_attempt(self):
        client = Mock()
        client.wait_task.return_value = self.terminal()
        self.executor._resolve_task(client, self.task, self.terminal())
        row = self.row()
        self.assertEqual((row.state, row.holder, row.verdicts), ("ready", None, 1))
        self.assertEqual((row.detail["rejection"]["attempt_count"], row.detail["rejection"]["repeated"]), (2, True))
        self.assertEqual(self.task.attempt_count, 2)
        self.assertEqual(client.submit_task.call_count, 1)
        self.assertEqual({record["attempt_count"] for record in self.records()}, {1, 2})
        result = self.record_result.call_args
        self.assertEqual(result.args, (self.task, "rejected"))
        self.assertEqual((result.kwargs["attempt_count"], result.kwargs["repeated"]), (2, True))
        self.assert_nothing_staged()
        self.verify.assert_not_called()

    def test_a_second_rejection_replaces_the_repair_rejection_and_both_are_retained(self):
        self.prelint.return_value = (["NOOP_RISK"], [{"code": "NOOP_RISK", "span_id": "s"}])
        accepted, findings = self.executor._commit_candidate(self.task, self.terminal("Prior candidate."))
        self.assertFalse(accepted)
        self.executor._prepare_repair_packet(self.task, findings)
        self.executor._bind_runner_task(self.task)
        accepted, findings = self.executor._commit_candidate(self.task, self.terminal())
        self.assertFalse(accepted)
        self.executor._prepare_repair_packet(self.task, findings)
        self.assertEqual(self.task.state, "repair")
        self.assertEqual(self.task.packet["rejection"]["previous_patches"], self.terminal()["patches"])
        self.assertEqual(sorted((record["stage"], record["attempt_count"]) for record in self.records()),
                         [("prelint", 1), ("prelint", 2)])
        self.assertEqual(self.row().state, "claimed")
        self.assert_nothing_staged()
        self.verify.assert_not_called()

    def test_bad_shape_order_and_type_remain_errors_before_retention(self):
        cases = ([], [{"span_id": "s"}], [{"span_id": "other", "replacement_text": "Changed."}],
                 [{"span_id": "s", "replacement_text": None}])
        for patches in cases:
            with self.subTest(patches=patches), self.assertRaises(SchedulerError):
                self.executor._commit_candidate(self.task, {"patches": patches})
        self.retain.assert_not_called()
        self.verify.assert_not_called()
        self.assertEqual(self.row().state, "claimed")

    def test_fidelity_rejection_is_retained_and_repaired_through_the_real_unit_protocol(self):
        self.task.packet["authoring_units"] = [{
            "unit_id": "unit", "parts": [{"kind": "editable", "span_id": "s", "text": "Source sentence."}],
        }]
        finding = {"span_id": "s", "code": "FIDELITY_CHANGED", "detail": "The actor changed.",
                   "source_quote": "Source sentence.", "candidate_quote": "Changed sentence."}
        with patch.object(task_execution.fidelity_review, "review", return_value=({}, [finding])):
            accepted, _ = self.executor._commit_candidate(self.task, self.terminal("Changed sentence."))
        self.assertFalse(accepted)
        self.assertEqual((self.row().state, self.task.unit_outcome), ("ready", "flagged"))
        retained, = self.records()
        self.assertEqual((retained["stage"], retained["findings"]), ("fidelity", [finding]))
        stored = units.listing(self.task.record.task_id, path=self.database)
        packet = unit_passes.pass_two_packet(self.task.packet, stored, stage="fidelity")
        envelope = packet["rejection"]
        self.assertEqual(envelope["stage"], "fidelity")
        self.assertEqual(envelope["guidance"][0]["family"], "meaning")
        self.assertEqual(rejection_retention._envelope_problem(
            envelope, stage="fidelity", patches=envelope["previous_patches"], findings=[finding],
        ), "")
        claimed = tasks.claim(CAMPAIGN, HOLDER, lease_seconds=60, path=self.database)
        assert claimed is not None
        self.task = ClaimedTask(rel=self.task.rel, record=claimed, holder=HOLDER, worker_id="0", packet=packet,
                                packet_sha256=sha256(canonical_bytes(packet)).hexdigest(), generation="repair")
        self.executor._bind_runner_task(self.task)
        accepted, _ = self.executor._commit_candidate(self.task, self.terminal("Changed sentence."))
        self.assertTrue(accepted)
        self.assertEqual(self.row().state, "done")
        unit, = units.listing(claimed.task_id, path=self.database)
        self.assertEqual((unit["state"], unit["pass_number"], unit["attempts"]), ("accepted", 2, 2))
        self.assertEqual(len(self.records()), 1)

    def test_source_mismatch_is_not_reclassified_as_content_rejection(self):
        self.prepared.source_sha256 = "f" * 64
        with self.assertRaisesRegex(SchedulerError, "prepared source"):
            self.executor._commit_candidate(self.task, self.terminal())
        self.retain.assert_not_called()
        self.verify.assert_not_called()

    def test_a_lost_lease_is_not_reclassified_as_a_content_rejection(self):
        tasks.release(self.task.record.task_id, HOLDER, environment=False, reason="fixture", path=self.database)
        with self.assertRaises(LeaseLost):
            self.executor._commit_candidate(self.task, self.terminal("Changed sentence."))
        self.retain.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assertEqual(self.row().state, "ready")

    def test_retention_failure_blocks_repair_and_any_verdict(self):
        self.retain.side_effect = OSError("fixture retention failure")
        client = Mock()
        with self.assertRaisesRegex(SchedulerError, "rejection evidence could not be retained"):
            self.executor._resolve_task(client, self.task, self.terminal())
        self.assertEqual(self.task.attempt_count, 1)
        client.submit_task.assert_not_called()
        self.record_result.assert_not_called()
        row = self.row()
        self.assertEqual((row.state, row.holder, row.verdicts), ("claimed", HOLDER, 0))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.rejection_retention",
        "kaizen_components.reprose_engine.coordination.claim_allocation",
        "kaizen_components.reprose_engine.coordination.patch_validation",
        "kaizen_components.reprose_engine.coordination.scheduler_settings",
        "kaizen_components.reprose_engine.coordination.task_execution",
        "kaizen_components.reprose_engine.database.tasks",
        "kaizen_components.reprose_engine.serialization",
    ],
}
