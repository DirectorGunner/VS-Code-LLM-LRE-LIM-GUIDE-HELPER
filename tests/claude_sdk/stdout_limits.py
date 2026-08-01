"""Static test mixins for claude_sdk_adapter."""

from __future__ import annotations

from tests._claude_sdk_adapter_support import (
    BrokerApprovalResult,
    ClaudeSdkAdapter,
    ClaudeSdkAdapterError,
    FAKE,
    claude_sdk,
    json,
    mock,
    sys,
    threading,
    time,
)
class ClaudeSdkAdapterTestPart2:

    def test_malformed_and_oversize_stdout_frames_fail_closed(self) -> None:
        for fault, code in (
            ("malformed-stdout", "DENIED_WORKER_PROTOCOL"),
            ("oversize-stdout", "DENIED_WORKER_OVERSIZE"),
            ("multibyte-oversize-stdout", "DENIED_WORKER_OVERSIZE"),
        ):
            with self.subTest(fault=fault):
                self.use_fault_worker(fault)
                with self.assertRaises(ClaudeSdkAdapterError) as raised:
                    self.open()
                self.assertEqual(raised.exception.code, code)
                self.assertIsNone(self.adapter._child)

    def test_worker_death_during_turn_retains_worker_died_outcome(self) -> None:
        self.use_fault_worker("worker-death-on-turn")
        self.open()
        self.adapter.bind_session("as-worker-death")
        result = self.adapter.run_turn("die deterministically")
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.error_code, "WORKER_DIED")
        self.assertTrue(result.fatal)

    def test_hanging_interrupt_uses_bounded_wait_and_proven_tree_cleanup(self) -> None:
        self.assertEqual(claude_sdk._INTERRUPT_TIMEOUT_SECONDS, 2.0)
        self.use_fault_worker("hang-interrupt")
        self.open()
        self.adapter._active_turn = "ct-hang-interrupt"
        started = time.monotonic()
        with mock.patch.object(claude_sdk, "_INTERRUPT_TIMEOUT_SECONDS", 0.05), \
                mock.patch.object(claude_sdk, "_CLOSE_TIMEOUT_SECONDS", 0.25):
            result = self.adapter.interrupt()
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertEqual(result, {
            "status": "ERROR", "code": "WORKER_DIED", "termination_proven": True,
        })
        self.assertIsNone(self.adapter._child)

    def test_hanging_close_uses_bounded_wait_and_proven_tree_cleanup(self) -> None:
        self.assertEqual(claude_sdk._CLOSE_TIMEOUT_SECONDS, 5.0)
        self.use_fault_worker("hang-close")
        self.open()
        started = time.monotonic()
        with mock.patch.object(claude_sdk, "_CLOSE_TIMEOUT_SECONDS", 0.05):
            result = self.adapter.close()
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertEqual(result, {
            "status": "ERROR", "closed": True, "code": "WORKER_DIED", "termination_proven": True,
        })
        self.assertIsNone(self.adapter._child)

    def test_interrupt_timeout_attempts_worker_kill_even_when_tool_cleanup_is_unproven(self) -> None:
        self.open()
        self.adapter._active_turn = "ct-unproven-interrupt"
        self.gateway.termination_proven = False
        with mock.patch.object(
            self.adapter, "_request", side_effect=ClaudeSdkAdapterError(
                "DENIED_WORKER_PROTOCOL", required_action="restart the unresponsive test worker",
            ),
        ), mock.patch.object(self.adapter, "_kill_tree", return_value=True) as kill_tree:
            result = self.adapter.interrupt()
        kill_tree.assert_called_once_with()
        self.assertEqual(result, {
            "status": "ERROR",
            "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
            "termination_proven": False,
        })

    def test_unproven_close_kill_reports_recovery_required(self) -> None:
        self.use_fault_worker("hang-close")
        self.open()
        with mock.patch.object(claude_sdk, "_CLOSE_TIMEOUT_SECONDS", 0.01), \
                mock.patch.object(self.adapter, "_kill_tree", return_value=False):
            result = self.adapter.close()
        self.assertEqual(result, {
            "status": "ERROR",
            "closed": True,
            "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
            "termination_proven": False,
        })

    def test_stderr_is_capped_and_redacted_before_logging(self) -> None:
        messages: list[str] = []
        self.use_fault_worker("stderr-flood", logger=messages.append)
        self.open()
        self.adapter.close()
        self.assertEqual(self.adapter._stderr_bytes, 64 * 1024 + 1)
        self.assertEqual(messages, ["Claude worker stderr suppressed (65536 bytes)"])
        self.assertNotIn("PRIVATE_STDERR_MUST_NOT_ESCAPE", "".join(messages))

    def test_profile_model_effort_and_auth_fail_closed(self) -> None:
        cases = [
            ({"model": "gone", "reasoning_effort": "high", "auth_mode": "subscription",
              "max_turns": 8}, "DENIED_MODEL_UNAVAILABLE"),
            ({"model": "claude-test-model", "reasoning_effort": "max", "auth_mode": "subscription",
              "max_turns": 8}, "DENIED_EFFORT_UNSUPPORTED"),
            ({"model": "claude-test-model", "reasoning_effort": "high", "auth_mode": "api-key",
              "max_turns": 8}, "DENIED_AUTH_MODE_MISMATCH"),
        ]
        for profile, code in cases:
            with self.subTest(code=code):
                self.adapter.kill()
                self.adapter = ClaudeSdkAdapter(
                    workspace_root=self.root, worker_command=[sys.executable, str(FAKE)],
                    gateway_factory=lambda **_kwargs: self.gateway,
                )
                setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / ("runtime-" + code)))
                self.model_io = self.bind_authority(self.adapter)
                with self.assertRaises(ClaudeSdkAdapterError) as raised:
                    self.adapter.open(profile, None)
                self.assertEqual(raised.exception.code, code)

    def test_non_oauth_worker_is_denied_without_identity_details(self) -> None:
        self.adapter._env_extra.update({
            "KAIZEN_FAKE_CLAUDE_AUTH_SOURCE": "api-key",
            "KAIZEN_FAKE_CLAUDE_CLAIM_SUBSCRIPTION": "1",
        })
        with self.assertRaises(ClaudeSdkAdapterError) as raised:
            self.open()
        self.assertEqual(raised.exception.code, "DENIED_AUTH_MODE_MISMATCH")
        self.assertNotIn("api-key", str(raised.exception.payload()))

    def test_callbacks_forward_to_gateway(self) -> None:
        self.open()
        broker = lambda _request: "denied"
        guard = lambda _action: None
        self.adapter.set_approval_broker(broker)
        self.adapter.set_mutation_guard(guard)
        self.assertIs(self.gateway.broker, broker)
        self.assertIs(self.gateway.guard, guard)

    def test_audit_gate_uses_metadata_only_lineage_and_executes_selected_input(self) -> None:
        seen_requests: list[dict] = []
        executed: list[tuple[str, dict, str]] = []
        self.gateway.invoke = lambda name, args, *, correlation_id: (
            executed.append((name, dict(args), correlation_id))
            or {"status": "OK", "fatal": False}
        )
        self.adapter._gateway = self.gateway
        self.adapter._active_turn = "ct-audit"
        self.adapter.set_audit_gate(lambda request: (
            seen_requests.append(dict(request))
            or BrokerApprovalResult(
                "approved", updated_input={"executable": "selected.exe", "argv": ["--safe"]},
                source_revision_id="rev-audit-1",
            )
        ))
        self.resolve_tool_callback(
            "ct-audit", "kaizen_run_process", "tool-audit",
            {"executable": "original.exe", "argv": ["--unsafe"]},
        )
        self.assertEqual(executed, [(
            "kaizen_run_process", {"executable": "selected.exe", "argv": ["--safe"]}, "tool-audit",
        )])
        body = seen_requests[0]["body"]
        self.assertEqual(body, {
            "audit_output": True,
            "tool": "kaizen_run_process",
            "call_id": "tool-audit",
            "callback": "tool",
            "original_model_io_id": body["original_model_io_id"],
        })
        self.assertNotIn("original.exe", json.dumps(seen_requests))
        callback = [call for call in self.model_io.calls
                    if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "callback_output"][-1]
        self.assertEqual(callback["source_revision_id"], "rev-audit-1")

    def test_forced_callback_denial_is_persisted_before_worker_resolution(self) -> None:
        self.adapter._active_turn = "ct-denial"
        journal_id = self.stage_inbound({
            "callback": "canUseTool",
            "tool_name": 7,
            "tool_input": "malformed private input",
            "options": {},
        })
        def resolve(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "tool.result":
                return {"accepted": True}
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=resolve) as request:
            self.adapter._handle_tool("ct-denial", {
                "name": "UNKNOWN_CALLBACK_TOOL", "call_id": "tool-denied", "phase": "can_use_tool",
                "journal_id": journal_id, "forced_code": "DENIED_WORKER_PROTOCOL",
            })
        self.assertEqual([call.args[0] for call in request.call_args_list].count("tool.result"), 1)
        callback = json.loads([call for call in self.model_io.calls
                               if call["operation"] == "prepare_outbound"
                               and call["boundary_kind"] == "callback_output"][-1]["payload"])
        self.assertEqual(callback["error"]["code"], "DENIED_WORKER_PROTOCOL")
        self.assertEqual(self.model_io.rows[[call for call in self.model_io.calls
                                           if call["operation"] == "prepare_outbound"
                                           and call["boundary_kind"] == "callback_output"][-1]["model_io_id"]]["state"],
                         "committed")

    def test_pre_tool_use_reuses_exact_can_use_tool_authorization_without_second_ask(self) -> None:
        self.adapter._active_turn = "ct-workflow-auth"
        seen: list[dict] = []
        self.adapter.set_workflow_authorizer(lambda request: (
            seen.append(dict(request)) or {"status": "OK", "decision": "allow"}
        ))
        args = {"name": "Build", "script": "steps: []"}
        can_journal = self.stage_inbound({
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": args,
            "options": {"toolUseID": "workflow-call-1"},
        })
        pre_journal = self.stage_inbound({
            "hook_event_name": "PreToolUse", "tool_name": "Workflow", "tool_input": args,
            "tool_use_id": "workflow-call-1",
        })

        def resolve(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "tool.result":
                return {"accepted": True}
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=resolve):
            self.adapter._handle_tool("ct-workflow-auth", {
                "name": "Workflow", "call_id": "workflow-call-1", "phase": "can_use_tool",
                "journal_id": can_journal,
            })
            self.adapter._handle_tool("ct-workflow-auth", {
                "name": "Workflow", "call_id": "workflow-call-1", "phase": "pre_tool_use",
                "journal_id": pre_journal,
            })
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["original_model_io_id"], self.adapter._workflow_source_model_io["workflow-call-1"])
        callbacks = [json.loads(call["payload"]) for call in self.model_io.calls
                     if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "callback_output"]
        self.assertEqual([item["result"]["decision"] for item in callbacks[-2:]], ["allow", "allow"])

    def test_pre_tool_use_input_mismatch_denies_without_reasking(self) -> None:
        self.adapter._active_turn = "ct-workflow-mismatch"
        seen: list[dict] = []
        self.adapter.set_workflow_authorizer(lambda request: (
            seen.append(dict(request)) or {"status": "OK", "decision": "allow"}
        ))
        can_journal = self.stage_inbound({
            "callback": "canUseTool", "tool_name": "Workflow",
            "tool_input": {"name": "Build", "script": "safe"},
            "options": {"toolUseID": "workflow-call-2"},
        })
        pre_journal = self.stage_inbound({
            "hook_event_name": "PreToolUse", "tool_name": "Workflow",
            "tool_input": {"name": "Build", "script": "changed"},
            "tool_use_id": "workflow-call-2",
        })

        def resolve(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "tool.result":
                return {"accepted": True}
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=resolve):
            self.adapter._handle_tool("ct-workflow-mismatch", {
                "name": "Workflow", "call_id": "workflow-call-2", "phase": "can_use_tool",
                "journal_id": can_journal,
            })
            self.adapter._handle_tool("ct-workflow-mismatch", {
                "name": "Workflow", "call_id": "workflow-call-2", "phase": "pre_tool_use",
                "journal_id": pre_journal,
            })
        self.assertEqual(len(seen), 1)
        callback = json.loads([call for call in self.model_io.calls
                               if call["operation"] == "prepare_outbound"
                               and call["boundary_kind"] == "callback_output"][-1]["payload"])
        self.assertEqual(callback["error"]["code"], "DENIED_MODEL_IO_REPLAY_MISMATCH")

    def test_workflow_output_binds_exact_sdk_message_model_io_without_replacing_launch_lineage(self) -> None:
        self.adapter._active_turn = "ct-workflow-source"
        self.adapter._workflow_source_model_io["workflow-source-1"] = "mi-callback-source"
        self.adapter._handle_event({
            "event": "workflow.event", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-workflow-source", "seq": 1,
            "body": {"kind": "launching", "tool_use_id": "workflow-source-1",
                     "input_sha256": "a" * 64, "input_bytes": 22, "source_kind": "named"},
        })
        sdk_journal = self.stage_inbound({"type": "user", "message": {"content": []}})
        sdk_model_io_id = self.adapter._inbound_model_io_ids[sdk_journal]
        self.adapter._handle_event({
            "event": "sdk.message", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-workflow-source", "seq": 2,
            "body": {"journal_id": sdk_journal, "sdk_type": "user", "retain": False},
        })
        self.adapter._handle_event({
            "event": "workflow.event", "session_id": self.adapter._worker_session_id,
            "turn_id": "ct-workflow-source", "seq": 3,
            "body": {"kind": "workflow_output", "tool_use_id": "workflow-source-1",
                     "task_id": "provider-task-1", "source_journal_id": sdk_journal},
        })
        occurrence = self.adapter.workflow_snapshot()[0]
        self.assertEqual(occurrence["source_model_io_id"], "mi-callback-source")
        self.assertEqual(occurrence["last_event_model_io_id"], sdk_model_io_id)

    def test_stop_request_failure_marks_workflow_control_lost_and_uncertain(self) -> None:
        """Mark Stop uncertain when the worker refuses the exact persisted control request."""

        launch = self.seed_stoppable_workflow("stop-1")

        def refuse(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "workflow.stop":
                raise ClaudeSdkAdapterError(
                    "DENIED_WORKFLOW_CONTROL_LOST", required_action="refresh workflow control authority",
                )
            raise AssertionError(operation)

        with mock.patch.object(self.adapter, "_request", side_effect=refuse):
            result = self.adapter.stop_workflow(launch["workflow_id"])
        self.assertEqual(result["status"], "DENIED")
        self.assertEqual(result["workflow"]["state"], "control_lost")
        self.assertTrue(result["workflow"]["stop_uncertain"])
        repeated = self.adapter.stop_workflow(launch["workflow_id"])
        self.assertEqual(repeated["code"], "DENIED_WORKFLOW_CONTROL_LOST")

    def test_concurrent_stop_latches_before_d15_and_creates_one_control_request(self) -> None:
        launch = self.seed_stoppable_workflow("race")
        entered = threading.Event()
        release = threading.Event()

        def resolve(operation, **kwargs):
            if operation == "journal.put":
                chunk = kwargs["body"]["chunk"]
                return {"transfer_id": chunk["transfer_id"], "index": chunk["index"],
                        "complete": chunk["index"] == chunk["count"] - 1}
            if operation == "workflow.stop":
                entered.set()
                self.assertTrue(release.wait(5))
                journal_id = self.stage_inbound({"op": "workflow.stop", "task_id": "provider-race", "accepted": True})
                return {"journal_id": journal_id}
            raise AssertionError(operation)

        results: list[dict] = []
        with mock.patch.object(self.adapter, "_request", side_effect=resolve):
            first = threading.Thread(target=lambda: results.append(dict(self.adapter.stop_workflow(launch["workflow_id"]))))
            first.start()
            self.assertTrue(entered.wait(5))
            second = threading.Thread(target=lambda: results.append(dict(self.adapter.stop_workflow(launch["workflow_id"]))))
            second.start()
            second.join(5)
            self.assertFalse(second.is_alive())
            release.set()
            first.join(5)
            self.assertFalse(first.is_alive())
        requests = [call for call in self.model_io.calls
                    if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "control_request"
                    and json.loads(call["payload"]).get("op") == "workflow.stop"]
        self.assertEqual(len(requests), 1)
        self.assertEqual(self.model_io.rows[requests[0]["model_io_id"]]["state"], "committed")
        self.assertEqual(sum(result.get("invoked") is True for result in results), 1)
        self.assertEqual(sum(result.get("idempotent") is True for result in results), 1)

    def test_terminal_before_stop_latch_creates_no_control_request(self) -> None:
        launch = self.seed_stoppable_workflow("terminal")
        self.adapter._workflow_projection.apply(
            {"kind": "task_notification", "task_id": "provider-terminal", "status": "completed",
             "source_model_io_id": "mi-terminal-final"},
            session_id="as-test", agent_run_id="ar-test",
        )
        before = len(self.model_io.calls)
        result = self.adapter.stop_workflow(launch["workflow_id"])
        self.assertEqual(result["status"], "OK")
        self.assertTrue(result["terminal"])
        self.assertEqual(len(self.model_io.calls), before)
