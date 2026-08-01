"""Static test mixins for claude_sdk_adapter."""

from __future__ import annotations

from tests._claude_sdk_adapter_support import (
    ClaudeSdkAdapterError,
    claude_sdk,
    hashlib,
    json,
    mock,
    normalize_apply_evidence,
    threading,
    time,
    workflow_input_sha256,
)
class ClaudeSdkAdapterTestPart4:

    def test_workflow_capabilities_require_the_exact_initialized_runtime_version(self) -> None:
        """Keep every Workflow route dark before initialization and after a mismatched runtime response."""

        uninitialized = self.adapter.workflow_capability_results()
        self.assertFalse(uninitialized["workflows"])
        self.assertTrue(all(
            not route["available"] and route["code"] == "DENIED_WORKFLOW_VERSION_UNSUPPORTED"
            for route in uninitialized["routes"]
        ))
        self.adapter._env_extra["KAIZEN_FAKE_CLAUDE_RUNTIME_VERSION"] = "0.3.208"
        opened = self.open()
        self.assertEqual(opened["runtime_version"], "0.3.208")
        self.assertFalse(opened["workflow"]["workflows"])
        self.assertTrue(all(
            not route["available"] and route["code"] == "DENIED_WORKFLOW_VERSION_UNSUPPORTED"
            for route in opened["workflow"]["routes"]
        ))

    def test_close_reports_unproven_governed_tool_termination_fail_closed(self) -> None:
        self.open()
        self.gateway.termination_proven = False
        closed = self.adapter.close()
        self.assertEqual(closed["status"], "ERROR")
        self.assertEqual(closed["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertFalse(closed["termination_proven"])
        self.assertEqual(self.gateway.cancel_calls, 1)

    def test_prompt_is_persisted_inline_without_runtime_text_file(self) -> None:
        self.open()
        self.adapter.bind_session("as-test")
        self.assertEqual(self.adapter.run_turn("not-on-jsonl").status, "OK")
        user_messages = [call for call in self.model_io.calls
                         if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "user_message"]
        self.assertEqual(json.loads(user_messages[-1]["payload"]), {
            "prompt": "not-on-jsonl", "contexts": [], "images": [],
        })
        self.assertFalse((self.root / "runtime" / "inputs").exists())

    def test_relaunch_stage_is_idle_only_single_flight_and_cancel_is_exact(self) -> None:
        self.open()
        intent = self.relaunch_intent()
        staged = self.adapter.stage_workflow_relaunch(intent)
        self.assertEqual(staged["status"], "OK")
        self.assertEqual(staged["route"], "resume")
        self.assertEqual(staged["expected_input_sha256"], intent["expected_input_sha256"])
        control_rows = [
            row for row in self.model_io.rows.values()
            if row["boundary_kind"] == "control_request" and json.loads(row["payload"]) == intent
        ]
        self.assertEqual(len(control_rows), 1)
        self.assertEqual(control_rows[0]["state"], "prepared")
        with self.assertRaises(ClaudeSdkAdapterError) as duplicate:
            self.adapter.stage_workflow_relaunch(intent)
        self.assertEqual(duplicate.exception.code, "DENIED_SESSION_NOT_IDLE")
        self.assertEqual(
            self.adapter.cancel_workflow_relaunch("jo-wrong"),
            {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH"},
        )
        self.assertEqual(
            self.adapter.cancel_workflow_relaunch(staged["latch_id"]),
            {"status": "OK", "canceled": True, "latch_id": staged["latch_id"]},
        )
        self.assertEqual(control_rows[0]["state"], "uncertain")

    def test_relaunch_turn_consumes_control_on_normal_turn_without_fabricating_proof(self) -> None:
        self.open()
        staged = dict(self.adapter.stage_workflow_relaunch(self.relaunch_intent()))
        result, _ready, _released = self.run_relaunch(staged, "Run the exact committed workflow relaunch.")
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.error_code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        self.assertFalse(result.fatal)
        self.assertIsNone(self.adapter._workflow_relaunch_stage)
        intent_rows = [
            row for row in self.model_io.rows.values()
            if row["boundary_kind"] == "control_request"
            and json.loads(row["payload"]).get("schema") == "workflow_relaunch_intent_v1"
        ]
        self.assertEqual(len(intent_rows), 1)
        self.assertEqual(intent_rows[0]["state"], "committed")
        self.assertFalse(
            any(item.get("route") == "resume" and item.get("available") is True
                for item in self.adapter.workflow_capability_results()["routes"])
        )

    def test_relaunch_ready_precedes_accept_and_release_is_exactly_once(self) -> None:
        self.adapter._env_extra["KAIZEN_FAKE_CLAUDE_RELEASE_HOLD_SECONDS"] = "0.2"
        self.open()
        staged = dict(self.adapter.stage_workflow_relaunch(self.relaunch_intent()))
        operations: list[str] = []
        original_request = self.adapter._request

        def observed_request(operation: str, **kwargs):
            operations.append(operation)
            return original_request(operation, **kwargs)

        results: list[object] = []
        with mock.patch.object(self.adapter, "_request", side_effect=observed_request):
            thread = threading.Thread(
                target=lambda: results.append(self.adapter.run_turn("Release only after durable acceptance.")),
                daemon=True,
            )
            thread.start()
            ready = dict(self.adapter.wait_workflow_relaunch_ready(
                staged["latch_id"], staged["intent_model_io_id"], timeout=5,
            ))
            self.assertEqual(ready["status"], "OK", ready)
            intent_row = self.model_io.rows[staged["intent_model_io_id"]]
            self.assertEqual(intent_row["state"], "prepared")
            self.assertTrue(thread.is_alive())
            self.assertFalse(any(
                item.get("event_kind") == "turn" and item.get("marker") == "open"
                for item in self.events
            ))
            for drift in (
                ("jo-wrong", staged["intent_model_io_id"], ready["turn_id"]),
                (staged["latch_id"], "mi-wrong", ready["turn_id"]),
                (staged["latch_id"], staged["intent_model_io_id"], "ct-wrong"),
            ):
                self.assertEqual(
                    self.adapter.release_workflow_relaunch(*drift),
                    {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH"},
                )
            released = dict(self.adapter.release_workflow_relaunch(
                staged["latch_id"], staged["intent_model_io_id"], ready["turn_id"],
            ))
            self.assertEqual(released["status"], "OK", released)
            self.assertEqual(intent_row["state"], "accepted")
            replay = dict(self.adapter.release_workflow_relaunch(
                staged["latch_id"], staged["intent_model_io_id"], ready["turn_id"],
            ))
            self.assertEqual(replay, {**released, "idempotent": True})
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].error_code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        self.assertEqual(operations.count("turn.release"), 1)
        self.assertEqual(intent_row["state"], "committed")

    def test_relaunch_stage_rejects_path_mismatch_and_active_turn_before_worker_delivery(self) -> None:
        self.open()
        path_backed = self.relaunch_intent()
        path_backed["expected_input"] = {
            "scriptPath": "vendor/session/workflow.js",
            "resumeFromRunId": path_backed["predecessor_run_id"],
        }
        path_backed["expected_input_sha256"] = workflow_input_sha256(path_backed["expected_input"])
        before = len(self.model_io.calls)
        with self.assertRaises(ClaudeSdkAdapterError) as path_error:
            self.adapter.stage_workflow_relaunch(path_backed)
        self.assertEqual(path_error.exception.code, "DENIED_WORKFLOW_EVENT_INVALID")
        self.assertEqual(len(self.model_io.calls), before)
        self.adapter._active_turn = "ct-busy"
        with self.assertRaises(ClaudeSdkAdapterError) as busy:
            self.adapter.stage_workflow_relaunch(self.relaunch_intent())
        self.assertEqual(busy.exception.code, "DENIED_SESSION_NOT_IDLE")
        self.assertEqual(len(self.model_io.calls), before)
        self.adapter._active_turn = None

    def test_relaunch_timeout_and_worker_death_clear_control_without_capability_claim(self) -> None:
        self.open()
        staged = self.adapter.stage_workflow_relaunch(self.relaunch_intent())
        self.adapter._workflow_relaunch_stage["staged_at"] = (
            time.monotonic() - claude_sdk._WORKFLOW_RELAUNCH_STAGE_TIMEOUT_SECONDS - 1
        )
        timed_out = self.adapter.run_turn("must not reach the worker")
        self.assertEqual(timed_out.error_code, "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        self.assertFalse(timed_out.fatal)
        row = next(
            item for item in self.model_io.rows.values()
            if item["boundary_kind"] == "control_request"
            and json.loads(item["payload"]).get("schema") == "workflow_relaunch_intent_v1"
        )
        self.assertEqual(row["state"], "uncertain")
        self.assertFalse(any(
            item["operation"] == "prepare_outbound" and item["boundary_kind"] == "user_message"
            for item in self.model_io.calls
        ))
        self.assertEqual(
            self.adapter.cancel_workflow_relaunch(staged["latch_id"]),
            {"status": "DENIED", "code": "DENIED_MODEL_IO_REPLAY_MISMATCH"},
        )

        self.use_fault_worker("worker-death-on-turn")
        self.open()
        self.adapter.stage_workflow_relaunch(self.relaunch_intent())
        died = self.adapter.run_turn("die after latch installation")
        self.assertTrue(died.fatal)
        self.assertIn(died.error_code, {"WORKER_DIED", "DENIED_WORKSPACE_RECOVERY_REQUIRED"})
        relaunch_rows = [
            item for item in self.model_io.rows.values()
            if item["boundary_kind"] == "control_request"
            and json.loads(item["payload"]).get("schema") == "workflow_relaunch_intent_v1"
        ]
        self.assertEqual(len(relaunch_rows), 1)
        self.assertEqual(relaunch_rows[0]["state"], "uncertain")

    def test_process_card_metadata_excludes_output(self) -> None:
        opened = self.adapter._safe_tool_metadata({
            "call_id": "tool-1",
            "name": "kaizen_run_process",
            "input": {
                "executable": "tool.exe",
                "argv": ["--check"],
                "cwd": ".",
                "timeout_ms": 120_000,
            },
        })
        closed = self.adapter._safe_tool_result_metadata({
            "status": "OK",
            "result": {
                "exit_code": 0,
                "stdout": "private output",
                "stderr": "private error",
                "timed_out": False,
                "truncated": False,
                "effects_unknown": True,
                "policy_decision": "allow",
            },
        })
        self.assertEqual(opened["executable"], "tool.exe")
        self.assertEqual(opened["argv"], ["--check"])
        self.assertEqual(closed["exit_code"], 0)
        self.assertEqual(closed["stdout_sha256"], hashlib.sha256(b"private output").hexdigest())
        self.assertEqual(closed["stdout_bytes"], len(b"private output"))
        self.assertNotIn("stdout", closed)
        self.assertNotIn("stderr", closed)

    def test_proposal_card_retains_only_bounded_apply_truth(self) -> None:
        closed = self.adapter._safe_tool_result_metadata({
            "status": "OK",
            "result": {
                "applied": True,
                "partial_apply": False,
                "change_count": 2,
                "executor_status": "OK",
                "mismatches": [],
                "content": "must not persist",
            },
        })
        self.assertEqual(closed, {
            "applied": True,
            "partial_apply": False,
            "change_count": 2,
            "executor_status": "OK",
            "mismatches": [],
            "mismatch_count": 0,
            "mismatch_evidence_complete": True,
            "mismatch_evidence_uncertain": False,
            "mismatch_path_encoding": "tilde-codepoint-ascii-v1",
        })

    def test_fatal_gateway_result_terminalizes_before_later_worker_success(self) -> None:
        mismatch = {
            "path": "nested/name with space.txt",
            "reason": "final_state_mismatch",
            "expected_exists": True,
            "actual_exists": False,
            "expected_sha256": "a" * 64,
            "actual_sha256": None,
        }
        self.gateway.invoke = lambda *_args, **_kwargs: {
            "status": "DENIED",
            "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
            "fatal": True,
            "partial_apply": True,
            "mismatches": [mismatch],
        }
        self.adapter._gateway = self.gateway
        self.adapter._active_turn = "ct-fatal-tool"
        self.adapter._turn_result = None

        request = self.resolve_tool_callback(
            "ct-fatal-tool", "kaizen_propose_changes", "tool-fatal",
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
        )

        terminal = self.adapter._turn_result
        self.assertIsNotNone(terminal)
        self.assertTrue(terminal.fatal)
        self.assertEqual(terminal.error_code, "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertTrue(self.adapter._turn_done.is_set())
        self.assertEqual([call.args[0] for call in request.call_args_list].count("tool.result"), 1)
        close = [event for event in self.events if event["event_kind"] == "tool_call"][-1]
        self.assertTrue(close["persistence_required"])
        evidence = close["payload"]["result"]
        self.assertEqual(evidence["mismatch_count"], 1)
        self.assertTrue(evidence["mismatch_evidence_complete"])

        result_journal_id = self.stage_result_message(num_turns=1, result="must not win")
        self.adapter._handle_event({
            "event": "turn.result",
            "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-fatal-tool",
            "seq": 1,
            "body": {"journal_id": result_journal_id, "subtype": "success", "ok": True, "num_turns": 1},
        })
        self.assertIs(self.adapter._turn_result, terminal)
        self.assertIsNone(terminal.final_text)

    def test_fatal_gateway_result_survives_oversize_staging_failure(self) -> None:
        mismatches = [{
            "path": f"d{index:03}/" + " " * 1_018 + "z",
            "reason": "final_state_mismatch",
            "expected_exists": True,
            "actual_exists": False,
            "expected_sha256": "a" * 64,
            "actual_sha256": None,
        } for index in range(128)]
        evidence = normalize_apply_evidence({
            "partial_apply": True,
            "mismatches": mismatches,
        })
        self.gateway.invoke = lambda *_args, **_kwargs: {
            "status": "DENIED",
            "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
            "fatal": True,
            **evidence,
        }
        self.adapter._gateway = self.gateway
        self.adapter._active_turn = "ct-fatal-stage"
        self.adapter._turn_result = None

        request = self.resolve_tool_callback(
            "ct-fatal-stage", "kaizen_propose_changes", "tool-fatal-stage",
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
        )

        self.assertFalse(hasattr(self.adapter, "_stage_runtime_bytes"))
        terminal = self.adapter._turn_result
        self.assertIsNotNone(terminal)
        self.assertTrue(terminal.fatal)
        self.assertEqual(terminal.error_code, "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertTrue(self.adapter._turn_done.is_set())
        self.assertEqual([call.args[0] for call in request.call_args_list].count("tool.result"), 1)
        callback_payload = json.loads([
            call for call in self.model_io.calls
            if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "callback_output"
        ][-1]["payload"])
        self.assertEqual(callback_payload["error"]["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertTrue(callback_payload["error"]["fatal"])

        result_journal_id = self.stage_result_message(num_turns=1, result="must not win")
        self.adapter._handle_event({
            "event": "turn.result",
            "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-fatal-stage",
            "seq": 1,
            "body": {"journal_id": result_journal_id, "subtype": "success", "ok": True, "num_turns": 1},
        })
        self.assertIs(self.adapter._turn_result, terminal)
        self.assertIsNone(terminal.final_text)

    def test_critical_recorder_failure_forces_recovery_terminal_result(self) -> None:
        self.gateway.invoke = lambda *_args, **_kwargs: {
            "status": "DENIED",
            "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
            "fatal": True,
            "partial_apply": True,
            "mismatches": [{"path": "", "reason": "apply_outcome_uncertain"}],
        }
        self.adapter._gateway = self.gateway
        self.adapter._recorder = mock.Mock(side_effect=RuntimeError("durable sink rejected"))
        self.adapter._active_turn = "ct-recorder-fail"
        self.adapter._turn_result = None

        request = self.resolve_tool_callback(
            "ct-recorder-fail", "kaizen_propose_changes", "tool-recorder-fail",
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
        )

        self.assertEqual(self.adapter._turn_result.error_code, "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertTrue(self.adapter._turn_result.fatal)
        request.assert_not_called()
