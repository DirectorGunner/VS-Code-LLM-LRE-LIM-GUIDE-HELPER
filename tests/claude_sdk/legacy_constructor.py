"""Static test mixins for claude_sdk_adapter."""

from __future__ import annotations

from tests._claude_sdk_adapter_support import (
    AI_WORK,
    ClaudeModelIOJournal,
    ClaudeSdkAdapter,
    ClaudeSdkAdapterError,
    ClaudeWorkerClient,
    FAKE,
    FakeGateway,
    FakeModelIOStore,
    Path,
    WorkerProtocolError,
    authority_manifest,
    claude_cli,
    claude_sdk,
    create_adapter,
    json,
    mock,
    queue,
    secrets,
    sys,
    tempfile,
    threading,
    workflow_input_sha256,
    workflow_probe_input_sha256,
)
class ClaudeSdkAdapterTestPart1:
    @staticmethod
    def bind_authority(adapter: ClaudeSdkAdapter, store: FakeModelIOStore | None = None) -> FakeModelIOStore:
        model_io = store or FakeModelIOStore()
        adapter.bind_session("as-test")
        adapter.bind_model_io(model_io, "ar-test")
        adapter.bind_context_manifest(authority_manifest())
        return model_io

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(dir=AI_WORK)
        self.root = Path(self.tmp.name).resolve()
        self.events: list[dict] = []
        self.gateway = FakeGateway()
        self.adapter = ClaudeSdkAdapter(
            workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
            recorder=self.events.append,
            gateway_factory=lambda **_kwargs: self.gateway,
        )
        setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / "runtime"))
        self.model_io = self.bind_authority(self.adapter)

    def tearDown(self) -> None:
        self.adapter.kill()
        self.tmp.cleanup()

    def open(self) -> dict:
        return dict(self.adapter.open({
            "model": "claude-test-model",
            "reasoning_effort": "high",
            "permission_mode": "plan",
            "auth_mode": "subscription",
            "max_turns": 8,
        }, None))

    @staticmethod
    def relaunch_intent(route: str = "resume") -> dict:
        source = {"script": "export const meta={name:'x',description:'x',phases:[]}"}
        expected = dict(source)
        value = {
            "schema": "workflow_relaunch_intent_v1",
            "route": route,
            "session_id": "as-test",
            "source_workflow_id": "workflow-source",
            "source_model_io_id": "mi-source",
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

    def run_relaunch(self, staged: dict, prompt: str) -> tuple[object, dict, dict]:
        """Drive the adapter's host-owned ready/accept/release seam and return its terminal result."""

        results: list[object] = []
        thread = threading.Thread(target=lambda: results.append(self.adapter.run_turn(prompt)), daemon=True)
        thread.start()
        ready = dict(self.adapter.wait_workflow_relaunch_ready(
            staged["latch_id"], staged["intent_model_io_id"], timeout=5,
        ))
        self.assertEqual(ready["status"], "OK", ready)
        released = dict(self.adapter.release_workflow_relaunch(
            staged["latch_id"], staged["intent_model_io_id"], ready["turn_id"],
        ))
        self.assertEqual(released["status"], "OK", released)
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(results), 1)
        return results[0], ready, released

    def seed_stoppable_workflow(self, suffix: str) -> dict:
        """Create one owned stoppable occurrence after finalizing a separately correlated probe fixture."""

        self.open()
        self.finalize_workflow_capability(f"cap-{suffix}")
        launch = self.adapter._workflow_projection.apply(
            {"kind": "launching", "tool_use_id": f"workflow-{suffix}", "source_model_io_id": f"mi-{suffix}-source",
             "input_sha256": "b" * 64, "input_bytes": 18, "source_kind": "named"},
            session_id="as-test", agent_run_id="ar-test",
        )
        self.adapter._workflow_projection.apply(
            {"kind": "workflow_output", "tool_use_id": f"workflow-{suffix}", "task_id": f"provider-{suffix}",
             "source_model_io_id": f"mi-{suffix}-output"},
            session_id="as-test", agent_run_id="ar-test",
        )
        return launch

    def seed_probe_workflow(
        self,
        suffix: str,
        *,
        session_id: str = "as-test",
        agent_run_id: str = "ar-test",
    ) -> dict:
        """Create one canonical read-only P4A occurrence while keeping public Workflow controls dark."""

        tool_use_id = f"workflow-{suffix}"
        probe_id = f"workflow-probe-{suffix}"
        input_sha256 = workflow_probe_input_sha256(probe_id)
        launch = self.adapter._workflow_projection.apply(
            {
                "kind": "launching",
                "tool_use_id": tool_use_id,
                "source_model_io_id": f"mi-{suffix}-source",
                "input_sha256": input_sha256,
                "input_bytes": 256,
                "source_kind": "inline_script",
                "workflow_name": "kaizen-p4a-readonly-probe",
            },
            session_id=session_id,
            agent_run_id=agent_run_id,
        )
        self.adapter._workflow_projection.apply(
            {
                "kind": "workflow_output",
                "tool_use_id": tool_use_id,
                "task_id": f"provider-{suffix}",
                "source_model_io_id": f"mi-{suffix}-output",
            },
            session_id=session_id,
            agent_run_id=agent_run_id,
        )
        return {
            **launch,
            "tool_use_id": tool_use_id,
            "task_id": f"provider-{suffix}",
            "input_sha256": input_sha256,
        }

    def finalize_workflow_capability(self, suffix: str) -> dict:
        """Finalize one fully correlated terminal proof through the adapter's production validation seam."""

        occurrence = self.seed_probe_workflow(suffix)
        probe_id = f"workflow-probe-{suffix}"
        stop_model_io_id = f"mi-{suffix}-stop"
        self.adapter._workflow_projection.request_stop(occurrence["workflow_id"], session_id="as-test")
        self.adapter._workflow_projection.record_stop_result(
            occurrence["workflow_id"],
            session_id="as-test",
            source_model_io_id=stop_model_io_id,
        )
        self.adapter._workflow_probe_stop_correlation = {
            "probe_id": probe_id,
            "workflow_id": occurrence["workflow_id"],
            "tool_use_id": occurrence["tool_use_id"],
            "task_id": occurrence["task_id"],
            "input_sha256": occurrence["input_sha256"],
            "stop_control_model_io_id": stop_model_io_id,
        }
        self.adapter._workflow_projection.apply(
            {
                "kind": "task_notification",
                "task_id": occurrence["task_id"],
                "status": "stopped",
                "source_model_io_id": f"mi-{suffix}-terminal",
            },
            session_id="as-test",
            agent_run_id="ar-test",
        )
        proof = {
            "status": "proven",
            "sdk_version": "0.3.207",
            "probe_id": probe_id,
            "workflow_id": occurrence["workflow_id"],
            "tool_use_id": occurrence["tool_use_id"],
            "task_id": occurrence["task_id"],
            "input_sha256": occurrence["input_sha256"],
            "enable_workflows": True,
            "workflow_tool_reported": True,
            "task_id_mapped": True,
            "stop_task_mapped": True,
            "terminal_event_seen": True,
            "nested_gateway_mediated": True,
            "bounded_read_only": True,
            "no_unauthorized_effects": True,
        }
        return self.adapter._finalize_workflow_probe(proof, f"mi-{suffix}-proof")

    def stage_inbound(self, value: dict, *, transfer_id: str | None = None) -> str:
        journal_id = transfer_id or "ji-test-" + secrets.token_hex(6)
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ack = self.model_io.commit_inbound(
            session_id="as-test", agent_run_id="ar-test", source_event_id="test-inbound",
            boundary_kind="callback_input", payload=payload, turn_id=self.adapter._active_turn,
        )
        self.adapter._inbound_journals[journal_id] = payload
        self.adapter._inbound_model_io_ids[journal_id] = ack["model_io_id"]
        return journal_id

    def stage_result_message(self, *, num_turns: int, result: str = "fixture", subtype: str = "success") -> str:
        message = {"type": "result", "subtype": subtype, "result": result, "num_turns": num_turns}
        journal_id = self.stage_inbound(message)
        self.adapter._sdk_messages[journal_id] = self.adapter._take_inbound_journal(journal_id)
        return journal_id

    def resolve_tool_callback(self, turn_id: str, name: str, call_id: str, args: dict):
        journal_id = self.stage_inbound({
            "callback": "tool", "name": name, "input": args, "call_id": call_id,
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
            self.adapter._handle_tool(turn_id, {
                "name": name, "call_id": call_id, "phase": "execute", "journal_id": journal_id,
            })
        return request

    def use_fault_worker(self, fault: str, *, logger=None) -> None:
        self.adapter.kill()
        self.adapter = ClaudeSdkAdapter(
            workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
            recorder=self.events.append,
            logger=logger,
            gateway_factory=lambda **_kwargs: self.gateway,
            env={"KAIZEN_FAKE_CLAUDE_FAULT": fault},
        )
        setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / ("runtime-" + fault)))
        self.model_io = self.bind_authority(self.adapter)

    def test_legacy_engine_constructor_stays_sdk_while_cli_transport_is_distinct(self) -> None:
        self.assertIsNot(claude_cli.ClaudeCliAdapter, ClaudeSdkAdapter)
        alias_adapter = create_adapter(
            "claude_cli", workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
        )
        self.addCleanup(alias_adapter.kill)
        self.assertIsInstance(alias_adapter, ClaudeSdkAdapter)
        self.assertEqual(alias_adapter.engine_name, "claude")

    def test_open_stream_turn_and_close(self) -> None:
        opened = self.open()
        self.assertEqual(opened["profile"]["model"], "claude-test-model")
        self.assertEqual(opened["models"][0]["reasoning_efforts"], ["low", "high"])
        self.adapter.bind_session("as-test")
        deltas: list[str] = []
        self.adapter.on_delta(lambda event: deltas.append(event["text"]))
        result = self.adapter.run_turn("hello")
        self.assertEqual(result.status, "OK")
        self.assertEqual(result.final_text, "FAKE_CLAUDE_OK")
        self.assertEqual("".join(deltas), "FAKE_CLAUDE_OK")
        self.assertEqual([event["marker"] for event in self.events if event["event_kind"] == "turn"],
                         ["open", "close_ok"])
        closed = self.adapter.close()
        self.assertEqual(closed, {"status": "OK", "closed": True, "termination_proven": True})
        self.assertEqual(self.gateway.close_calls, 1)

    def test_adapter_composes_worker_client_and_model_io_journal(self) -> None:
        """Prove the provider facade delegates transport and D15 state to bounded helper objects."""

        self.assertIsInstance(self.adapter._worker_client, ClaudeWorkerClient)
        self.assertIsInstance(self.adapter._model_io_journal, ClaudeModelIOJournal)
        self.assertIs(self.adapter._pending, self.adapter._worker_client.pending)
        self.assertIs(self.adapter._inbound_journals, self.adapter._model_io_journal.inbound_payloads)

    def test_close_response_eof_preserves_committed_close_journal(self) -> None:
        """Prove worker EOF after its close response cannot erase the committed control result."""

        self.open()
        closed = self.adapter.close()
        self.assertEqual(closed, {"status": "OK", "closed": True, "termination_proven": True})
        close_rows = [
            call for call in self.model_io.calls
            if call["operation"] == "prepare_outbound" and call["boundary_kind"] == "control_request"
            and json.loads(call["payload"]) == {"op": "session.close"}
        ]
        self.assertEqual(len(close_rows), 1)
        self.assertEqual(self.model_io.rows[close_rows[0]["model_io_id"]]["state"], "committed")

    def test_system_prompt_allows_only_the_kaizen_mediated_workflow_exception(self) -> None:
        """Keep built-in Workflow usable without reopening any other vendor-native agent surface."""

        prompt = claude_sdk._SYSTEM_PROMPT
        self.assertIn("explicitly exposed built-in Workflow", prompt)
        self.assertIn("mediated by Kaizen policy and approval", prompt)
        self.assertIn("parent-conversation-only", prompt)
        self.assertIn("nested workflow agents must not invoke Workflow recursively", prompt)
        self.assertIn("any other agent or subagent", prompt)
        self.assertIn("vendor-native file, shell, web", prompt)

    def test_initial_initialize_outer_timeout_exceeds_worker_bound(self) -> None:
        self.assertEqual(claude_sdk._INITIALIZE_TIMEOUT_SECONDS, 135.0)
        self.assertGreater(claude_sdk._INITIALIZE_TIMEOUT_SECONDS, 120.0)
        with mock.patch.object(self.adapter, "_request", wraps=self.adapter._request) as request:
            self.open()
        initialize = next(call for call in request.call_args_list if call.args[0] == "initialize")
        self.assertEqual(initialize.kwargs["timeout"], claude_sdk._INITIALIZE_TIMEOUT_SECONDS)

    def test_request_timeout_retains_safe_operation_stage(self) -> None:
        child = mock.Mock()
        child.poll.return_value = None
        child.process.stdin = mock.Mock()
        self.adapter._child = child
        try:
            with self.assertRaises(ClaudeSdkAdapterError) as raised:
                self.adapter._request(
                    "initialize", session_id=self.adapter._worker_session_id, body={}, timeout=0.001,
                )
        finally:
            self.adapter._child = None
        self.assertEqual(raised.exception.code, "DENIED_WORKER_PROTOCOL")
        self.assertEqual(raised.exception.field, "initialize.timeout")

    def test_fatal_event_preserves_safe_field_through_pending_request_fanout(self) -> None:
        """Preserve safe protocol fields while stripping unsafe detail from every pending denial."""

        inbox: queue.Queue[dict] = queue.Queue(maxsize=1)
        self.adapter._pending["rq-pending"] = inbox
        self.adapter._handle_event({
            "event": "fatal", "session_id": self.adapter._worker_session_id, "seq": 1,
            "body": {"code": "DENIED_WORKER_PROTOCOL", "field": "account"},
        })
        self.assertEqual(inbox.get_nowait()["error"], {
            "code": "DENIED_WORKER_PROTOCOL", "field": "account",
        })
        unsafe: queue.Queue[dict] = queue.Queue(maxsize=1)
        self.adapter._pending.clear()
        self.adapter._pending["rq-unsafe"] = unsafe
        self.adapter._worker_failed(
            "DENIED_WORKER_PROTOCOL", "account\nPRIVATE_FIELD_MUST_NOT_ESCAPE",
        )
        self.assertEqual(unsafe.get_nowait()["error"], {"code": "DENIED_WORKER_PROTOCOL"})

    def test_host_protocol_wrappers_preserve_safe_fields(self) -> None:
        with mock.patch.object(
            claude_sdk, "sanitize_model_catalog", side_effect=WorkerProtocolError(field="models[0]"),
        ), self.assertRaises(ClaudeSdkAdapterError) as opened:
            self.open()
        self.assertEqual(opened.exception.field, "models[0]")

        self.adapter = ClaudeSdkAdapter(
            workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
            recorder=self.events.append,
            gateway_factory=lambda **_kwargs: self.gateway,
        )
        setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / "runtime-refresh-field"))
        self.model_io = self.bind_authority(self.adapter)
        self.open()
        with mock.patch.object(
            claude_sdk, "sanitize_model_catalog", side_effect=WorkerProtocolError(field="models[1]"),
        ), self.assertRaises(ClaudeSdkAdapterError) as refreshed:
            self.adapter.refresh_models()
        self.assertEqual(refreshed.exception.field, "models[1]")

    def test_model_without_effort_opens_without_null_or_invented_effort(self) -> None:
        self.adapter.kill()
        self.adapter = ClaudeSdkAdapter(
            workspace_root=self.root,
            worker_command=[sys.executable, str(FAKE)],
            recorder=self.events.append,
            gateway_factory=lambda **_kwargs: self.gateway,
            env={"KAIZEN_FAKE_CLAUDE_NO_EFFORT": "1"},
        )
        setattr(self.adapter, "_kaizen_vendor_runtime", str(self.root / "runtime-no-effort"))
        self.model_io = self.bind_authority(self.adapter)
        opened = self.adapter.open({
            "model": "claude-test-model",
            "permission_mode": "plan",
            "auth_mode": "subscription",
            "max_turns": 1,
        }, None)
        self.assertEqual(opened["models"][0]["reasoning_efforts"], [])
        self.assertEqual(opened["profile"], {
            "model": "claude-test-model",
            "max_turns": 1,
            "auth_mode": "subscription",
            "permission_mode": "plan",
        })
