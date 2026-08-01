"""Verify frame, capability-probe, reference, model-catalog, and profile contracts for the Claude worker protocol."""
from __future__ import annotations

import json
import copy
import unittest
from pathlib import Path

from kaizen_components.orchestration import claude_worker_protocol as protocol_module
from kaizen_components.orchestration.claude_worker_protocol import (
    CAPABILITY_PROBE_FEATURES,
    DENIAL_CODES,
    MAX_DELTA_BYTES,
    MAX_FRAME_BYTES,
    JOURNAL_CHUNK_BYTES,
    JournalAssembler,
    TOOL_NAMES,
    TOOL_SCHEMA_CONTRACT,
    WorkerProtocolError,
    capability_probe_digest,
    decode_frame,
    encode_frame,
    journal_chunks,
    sanitize_model_catalog,
    validate_capability_probe_result,
    validate_profile,
    validate_reference,
    validate_workflow_relaunch_intent,
)
from kaizen_components.orchestration.model_io_protocol import context_sha256
from kaizen_components.orchestration.workflow_service import workflow_input_sha256


class FrameContractTest(unittest.TestCase):
    def test_request_response_event_round_trip(self) -> None:
        frames = [
            {"v": 1, "type": "request", "id": "r1", "op": "initialize", "session_id": "s1", "body": {}},
            {"v": 1, "type": "request", "id": "r2", "op": "capability.probe", "session_id": "s1",
             "body": {"feature": "streaming", "challenge": "cp-1"}},
            {"v": 1, "type": "request", "id": "r3", "op": "turn.release", "session_id": "s1",
             "turn_id": "t1", "body": {"relaunch_journal_id": "jo-1"}},
            {"v": 1, "type": "response", "id": "r1", "ok": True, "body": {}},
            {"v": 1, "type": "event", "event": "delta", "session_id": "s1", "turn_id": "t1",
             "seq": 1, "body": {"text": "hello"}},
        ]
        for frame in frames:
            self.assertEqual(decode_frame(encode_frame(frame)), frame)

    def test_unknown_operation_and_event_fail_closed(self) -> None:
        for frame in (
            {"v": 1, "type": "request", "id": "r1", "op": "shell", "body": {}},
            {"v": 1, "type": "event", "event": "mystery", "session_id": "s1", "seq": 1, "body": {}},
        ):
            with self.assertRaises(WorkerProtocolError) as raised:
                encode_frame(frame)
            self.assertEqual(raised.exception.code, "DENIED_WORKER_PROTOCOL")

    def test_operation_and_event_scopes_are_mandatory(self) -> None:
        invalid = (
            {"v": 1, "type": "request", "id": "r1", "op": "initialize", "body": {}},
            {"v": 1, "type": "request", "id": "r2", "op": "turn.start", "session_id": "s1", "body": {}},
            {"v": 1, "type": "request", "id": "r2-release", "op": "turn.release", "session_id": "s1",
             "body": {"relaunch_journal_id": "jo-1"}},
            {"v": 1, "type": "request", "id": "r3", "op": "session.close", "session_id": "s1",
             "turn_id": "t1", "body": {}},
            {"v": 1, "type": "event", "event": "delta", "session_id": "s1", "seq": 1,
             "body": {"text": "wrong turn"}},
            {"v": 1, "type": "event", "event": "initialized", "session_id": "s1", "turn_id": "t1",
             "seq": 1, "body": {}},
        )
        for frame in invalid:
            with self.subTest(frame=frame), self.assertRaises(WorkerProtocolError):
                encode_frame(frame)

    def test_exact_frame_ceiling_and_multiple_lines(self) -> None:
        frame = {"v": 1, "type": "response", "id": "r1", "ok": True, "body": {"x": ""}}
        accepted = {**frame, "body": {"x": "x" * (MAX_FRAME_BYTES - len(encode_frame(frame)))}}
        self.assertEqual(len(encode_frame(accepted)), MAX_FRAME_BYTES)
        rejected = {**accepted, "body": {"x": accepted["body"]["x"] + "x"}}
        with self.assertRaises(WorkerProtocolError) as raised:
            encode_frame(rejected)
        self.assertEqual(raised.exception.code, "DENIED_WORKER_OVERSIZE")
        valid_line = encode_frame({"v": 1, "type": "response", "id": "r1", "ok": True, "body": {}})
        with self.assertRaises(WorkerProtocolError) as multiline:
            decode_frame(valid_line + valid_line)
        self.assertEqual(multiline.exception.code, "DENIED_WORKER_PROTOCOL")

    def test_contract_constants(self) -> None:
        self.assertEqual(MAX_FRAME_BYTES, 1_048_576)
        self.assertEqual(MAX_DELTA_BYTES, 32_768)
        self.assertEqual(len(TOOL_NAMES), 5)
        self.assertEqual(len(CAPABILITY_PROBE_FEATURES), 6)
        self.assertEqual(len(set(CAPABILITY_PROBE_FEATURES)), 6)
        self.assertIn("DENIED_AUTH_MODE_MISMATCH", DENIAL_CODES)
        self.assertIn("MODEL_CALL_BUDGET_EXHAUSTED", DENIAL_CODES)

    def test_runtime_manifest_matches_frozen_contract(self) -> None:
        manifest_path = Path(protocol_module.__file__).resolve().with_name("vendor_workers") / "claude_agent" / "runtime-manifest.json"
        self.assertTrue(manifest_path.is_file(), f"Claude runtime manifest missing: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["sdk_version"], "0.3.207")
        self.assertEqual(manifest["zod_version"], "4.4.3")
        self.assertEqual(manifest["tools"], list(TOOL_NAMES))
        self.assertEqual(manifest["max_frame_bytes"], MAX_FRAME_BYTES)
        self.assertEqual(manifest["max_delta_bytes"], MAX_DELTA_BYTES)
        self.assertEqual(manifest["capability_probes"], list(CAPABILITY_PROBE_FEATURES))
        self.assertEqual(manifest["compaction_boundaries"], ["PreCompact", "compact_boundary"])
        self.assertFalse(manifest["lifecycle_scripts_allowed"])


class JournalContractTest(unittest.TestCase):
    def test_ordered_chunk_commit_and_exact_replay(self) -> None:
        payload = ("journal-λ" * (JOURNAL_CHUNK_BYTES // 5)).encode("utf-8")
        frames = journal_chunks(
            payload, journal_id="ji-contract", boundary_kind="sdk_message", source_event_id="sdk-contract",
        )
        self.assertGreater(len(frames), 1)
        assembler = JournalAssembler()
        for frame in frames[:-1]:
            self.assertIsNone(assembler.accept(frame))
        self.assertEqual(assembler.accept(frames[-1]), payload)
        for frame in frames[:-1]:
            self.assertIsNone(assembler.accept(frame))
        self.assertEqual(assembler.accept(frames[-1]), payload)

    def test_out_of_order_and_mismatched_replay_fail_closed(self) -> None:
        payload = b"x" * (JOURNAL_CHUNK_BYTES + 1)
        frames = journal_chunks(
            payload, journal_id="ji-order", boundary_kind="callback_input", source_event_id="callback-order",
        )
        with self.assertRaises(WorkerProtocolError) as order:
            JournalAssembler().accept(frames[1])
        self.assertEqual(order.exception.code, "DENIED_MODEL_IO_CHUNK_ORDER")
        assembler = JournalAssembler()
        for frame in frames:
            assembler.accept(frame)
        changed = copy.deepcopy(frames[0])
        changed["chunk"]["payload_sha256"] = "0" * 64
        with self.assertRaises(WorkerProtocolError) as replay:
            assembler.accept(changed)
        self.assertEqual(replay.exception.code, "DENIED_MODEL_IO_REPLAY_MISMATCH")

    def test_tool_schema_description_and_shape_mutations_change_context_hash(self) -> None:
        base = {"tool_schema_contract": copy.deepcopy(list(TOOL_SCHEMA_CONTRACT))}
        description = copy.deepcopy(base)
        description["tool_schema_contract"][0]["description"] += " changed"
        shape = copy.deepcopy(base)
        shape["tool_schema_contract"][0]["input_schema"]["properties"]["path"]["maxLength"] += 1
        self.assertNotEqual(context_sha256(base), context_sha256(description))
        self.assertNotEqual(context_sha256(base), context_sha256(shape))


class CapabilityProbeContractTest(unittest.TestCase):
    @staticmethod
    def result(feature: str, challenge: str = "cp-contract") -> dict:
        """Build challenge-bound proven evidence and add the required artifact reference for diff_snapshots."""
        value = {
            "probe_version": 1,
            "feature": feature,
            "challenge": challenge,
            "status": "proven",
            "evidence_sha256": capability_probe_digest(feature, challenge),
        }
        if feature == "diff_snapshots":
            value["artifact_ref"] = {
                "root": "runtime", "path": "outbox/probe.utf8", "sha256": "a" * 64,
                "bytes": 5, "encoding": "utf-8",
            }
        return value

    def test_each_feature_requires_its_own_exact_challenge_bound_evidence(self) -> None:
        for feature in CAPABILITY_PROBE_FEATURES:
            with self.subTest(feature=feature):
                value = self.result(feature)
                self.assertEqual(
                    validate_capability_probe_result(value, feature=feature, challenge="cp-contract"), value,
                )

    def test_malformed_cross_feature_and_unproven_results_fail_closed(self) -> None:
        cases = []
        wrong_digest = self.result("streaming")
        wrong_digest["evidence_sha256"] = "0" * 64
        cases.append((wrong_digest, "streaming", "cp-contract"))
        cross_feature = self.result("streaming")
        cases.append((cross_feature, "image_attachments", "cp-contract"))
        wrong_challenge = self.result("streaming")
        cases.append((wrong_challenge, "streaming", "cp-other"))
        unsupported = self.result("streaming")
        unsupported["status"] = "unsupported"
        cases.append((unsupported, "streaming", "cp-contract"))
        extra = self.result("streaming")
        extra["features"] = list(CAPABILITY_PROBE_FEATURES)
        cases.append((extra, "streaming", "cp-contract"))
        missing_artifact = self.result("diff_snapshots")
        missing_artifact.pop("artifact_ref")
        cases.append((missing_artifact, "diff_snapshots", "cp-contract"))
        for value, feature, challenge in cases:
            with self.subTest(value=value, feature=feature), self.assertRaises(WorkerProtocolError):
                validate_capability_probe_result(value, feature=feature, challenge=challenge)


class ReferenceContractTest(unittest.TestCase):
    def test_metadata_only_reference(self) -> None:
        ref = {"root": "cache", "path": "objects/aa/file", "sha256": "a" * 64, "bytes": 7,
               "encoding": "utf-8"}
        self.assertEqual(validate_reference(ref), ref)

    def test_reference_rejects_escape_and_raw_bytes(self) -> None:
        base = {"root": "cache", "path": "objects/file", "sha256": "a" * 64, "bytes": 7}
        for bad in ({**base, "path": "../file"}, {**base, "content": "secret"}, {**base, "bytes": True}):
            with self.assertRaises(WorkerProtocolError):
                validate_reference(bad)


class WorkflowRelaunchContractTest(unittest.TestCase):
    @staticmethod
    def intent(route: str = "resume") -> dict:
        source = {"script": "export const meta={name:'x',description:'x',phases:[]}"}
        expected = dict(source)
        value = {
            "schema": "workflow_relaunch_intent_v1",
            "route": route,
            "session_id": "as-test",
            "source_workflow_id": "workflow-test",
            "source_model_io_id": "mi-test",
            "source_input": source,
            "source_input_sha256": workflow_input_sha256(source),
            "predecessor_state": "killed" if route == "resume" else "completed",
            "expected_input": expected,
            "expected_input_sha256": "",
        }
        if route in {"resume", "rerun"}:
            value["predecessor_run_id"] = "wf_predecessor-1"
            expected["resumeFromRunId"] = value["predecessor_run_id"]
        value["expected_input_sha256"] = workflow_input_sha256(expected)
        return value

    def test_exact_resume_restart_and_rerun_intents_preserve_distinct_route_semantics(self) -> None:
        for route in ("resume", "restart", "rerun"):
            with self.subTest(route=route):
                intent = self.intent(route)
                self.assertEqual(validate_workflow_relaunch_intent(intent), intent)
                if route == "restart":
                    self.assertNotIn("predecessor_run_id", intent)
                    self.assertNotIn("resumeFromRunId", intent["expected_input"])
                    self.assertEqual(intent["expected_input_sha256"], intent["source_input_sha256"])
                else:
                    self.assertEqual(intent["expected_input"]["resumeFromRunId"], intent["predecessor_run_id"])
                    self.assertNotEqual(intent["expected_input_sha256"], intent["source_input_sha256"])

    def test_path_hash_and_checkpoint_mismatches_fail_closed(self) -> None:
        cases = []
        path_backed = self.intent()
        path_backed["expected_input"] = {"scriptPath": "vendor/session/workflow.js",
                                         "resumeFromRunId": path_backed["predecessor_run_id"]}
        path_backed["expected_input_sha256"] = workflow_input_sha256(path_backed["expected_input"])
        cases.append((path_backed, "DENIED_WORKFLOW_EVENT_INVALID"))
        wrong_hash = self.intent()
        wrong_hash["expected_input_sha256"] = "0" * 64
        cases.append((wrong_hash, "DENIED_MODEL_IO_REPLAY_MISMATCH"))
        wrong_checkpoint = self.intent()
        wrong_checkpoint["expected_input"]["resumeFromRunId"] = "wf_other-123"
        wrong_checkpoint["expected_input_sha256"] = workflow_input_sha256(wrong_checkpoint["expected_input"])
        cases.append((wrong_checkpoint, "DENIED_MODEL_IO_REPLAY_MISMATCH"))
        restart_checkpoint = self.intent("restart")
        restart_checkpoint["predecessor_run_id"] = "wf_unexpected-1"
        cases.append((restart_checkpoint, "DENIED_WORKFLOW_EVENT_INVALID"))
        for value, code in cases:
            with self.subTest(code=code), self.assertRaises(WorkerProtocolError) as raised:
                validate_workflow_relaunch_intent(value)
            self.assertEqual(raised.exception.code, code)


class ModelContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = sanitize_model_catalog([{
            "value": "claude-account-model", "displayName": "Account Model", "description": "available",
            "supportedEffortLevels": ["low", "high"], "supportsAdaptiveThinking": True,
            "supportsFastMode": False,
        }])

    def test_dynamic_catalog_and_profile(self) -> None:
        self.assertEqual(self.catalog[0]["id"], "claude-account-model")
        self.assertEqual(
            validate_profile(self.catalog, "claude-account-model", "high", 8, "subscription"),
            {"model": "claude-account-model", "reasoning_effort": "high", "max_turns": 8,
             "auth_mode": "subscription"},
        )

    def test_novel_effort_is_valid_only_for_the_advertising_model(self) -> None:
        catalog = sanitize_model_catalog([
            {"value": "claude-future", "displayName": "Future", "supportedEffortLevels": ["provider-ultra"]},
            {"value": "claude-other", "displayName": "Other", "supportedEffortLevels": ["high"]},
        ])
        self.assertEqual(
            validate_profile(catalog, "claude-future", "provider-ultra", 8, "subscription")["reasoning_effort"],
            "provider-ultra",
        )
        with self.assertRaises(WorkerProtocolError) as raised:
            validate_profile(catalog, "claude-other", "provider-ultra", 8, "subscription")
        self.assertEqual(raised.exception.code, "DENIED_EFFORT_UNSUPPORTED")

    def test_missing_model_effort_budget_and_auth_have_stable_codes(self) -> None:
        cases = [
            (("gone", "high", 8, "subscription"), "DENIED_MODEL_UNAVAILABLE"),
            (("claude-account-model", "max", 8, "subscription"), "DENIED_EFFORT_UNSUPPORTED"),
            (("claude-account-model", "high", 33, "subscription"), "MODEL_CALL_BUDGET_EXHAUSTED"),
            (("claude-account-model", "high", 8, "api-key"), "DENIED_AUTH_MODE_MISMATCH"),
        ]
        for args, code in cases:
            with self.subTest(code=code), self.assertRaises(WorkerProtocolError) as raised:
                validate_profile(self.catalog, *args)
            self.assertEqual(raised.exception.code, code)

    def test_omitted_effort_uses_provider_default_even_when_efforts_are_advertised(self) -> None:
        self.assertEqual(
            validate_profile(self.catalog, "claude-account-model", None, 8, "subscription"),
            {"model": "claude-account-model", "max_turns": 8, "auth_mode": "subscription"},
        )

    def test_models_without_effort_choices_require_no_effort_and_accept_both_turn_bounds(self) -> None:
        catalog = sanitize_model_catalog([{
            "value": "claude-no-effort", "displayName": "No Effort", "supportedEffortLevels": [],
        }])
        for max_turns in (1, 32):
            with self.subTest(max_turns=max_turns):
                self.assertEqual(
                    validate_profile(catalog, "claude-no-effort", None, max_turns, "subscription"),
                    {"model": "claude-no-effort", "max_turns": max_turns, "auth_mode": "subscription"},
                )
        with self.assertRaises(WorkerProtocolError) as raised:
            validate_profile(catalog, "claude-no-effort", "high", 8, "subscription")
        self.assertEqual(raised.exception.code, "DENIED_EFFORT_UNSUPPORTED")

    def test_malformed_or_empty_catalog_fails_closed(self) -> None:
        valid_boundary = sanitize_model_catalog([{
            "value": "m", "displayName": "M", "supportedEffortLevels": ["x" * 64],
        }])
        self.assertEqual(valid_boundary[0]["reasoning_efforts"], ["x" * 64])
        malformed = [
            [],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": "high"}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": [1]}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": [""]}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": [" high"]}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": ["high "]}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": ["x" * 65]}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": ["novel", "novel"]}],
            [{"value": "m", "displayName": "M", "supportedEffortLevels": [f"effort-{index}" for index in range(33)]}],
        ]
        for index, value in enumerate(malformed):
            with self.subTest(index=index), self.assertRaises(WorkerProtocolError) as raised:
                sanitize_model_catalog(value)
            self.assertEqual(raised.exception.code, "DENIED_MODEL_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
