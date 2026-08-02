"""Static test mixins for local_llm_adapter."""

from __future__ import annotations

from tests._local_llm_adapter_support import (
    BrokerApprovalResult,
    L,
    Supervisor,
    deterministic_ids,
    engine,
    final_reply,
    make_adapter,
    mock,
    policy,
    scripted_provider,
    sys,
    tmp_workspace,
    tool_reply,
)
class CanonicalToolGatewayTestPart1:
    def snapshot(self, root: Path, mode: str = "plan") -> policy.PolicySnapshot:
        return policy.build_policy_snapshot(
            "local_llm",
            mode,
            str(root),
            [],
            [],
            protected_paths=[],
            vendor_config_paths=[],
        )

    def production_adapter(
        self,
        root: Path,
        snapshot: policy.PolicySnapshot,
        provider,
        events: list[dict],
        *,
        provider_target_id: str | None = None,
        transport_id: str | None = None,
    ) -> L.LocalLLMAdapter:
        supervisor = Supervisor.__new__(Supervisor)
        supervisor.repo_root = root
        supervisor.workspace_root = root
        supervisor._adapter_factory = None
        supervisor.policy = snapshot.build_engine()
        supervisor.log = lambda _message: None
        request = {"engine_name": "local_llm", "model": "fixture", "max_turns": 3}
        if provider_target_id is not None:
            request["provider_target_id"] = provider_target_id
            request["transport_id"] = transport_id
        adapter = supervisor._build_driven_adapter(
            "ar_gateway",
            request,
            snapshot=snapshot,
            recorder_override=events.append,
        )
        adapter._chat_provider = provider
        adapter._id_factory = deterministic_ids()
        adapter.bind_session("as_gateway")
        self.addCleanup(adapter.close)
        return adapter

    def test_default_local_gateway_carries_apply_recovery_factory(self):
        root = tmp_workspace(self)
        snapshot = self.snapshot(root)
        recovery_factory = lambda: None
        adapter = L.LocalLLMAdapter(
            snapshot.build_engine(),
            workspace_root=root,
            apply_recovery_callback_factory=recovery_factory,
        )

        gateway = adapter._make_gateway(snapshot)
        self.addCleanup(gateway.close)

        self.assertIs(gateway._recovery_callback_factory, recovery_factory)

    def test_production_constructor_accepts_and_freezes_local_target_kwargs(self):
        root = tmp_workspace(self)
        snapshot = self.snapshot(root)
        adapter = self.production_adapter(
            root,
            snapshot,
            scripted_provider([final_reply("done")]),
            [],
            provider_target_id="llama_cpp",
            transport_id="llama-cpp",
        )
        opened = adapter.open({
            "model": "fixture",
            "provider_target_id": "llama_cpp",
            "transport_id": "llama-cpp",
        }, snapshot)
        self.assertEqual(opened["provider_target_id"], "llama_cpp")
        self.assertEqual(opened["transport_id"], "llama-cpp")
        with self.assertRaises(L.LocalLLMAdapterError) as mismatch:
            adapter.open({
                "provider_target_id": "ollama",
                "transport_id": "ollama",
            }, snapshot)
        self.assertEqual(mismatch.exception.code, "DENIED_PROVIDER_TARGET_MISMATCH")
        with self.assertRaises(L.LocalLLMAdapterError) as invalid:
            L.LocalLLMAdapter(
                snapshot.build_engine(),
                provider_target_id="ollama",
                transport_id="llama-cpp",
            )
        self.assertEqual(invalid.exception.code, "DENIED_PROVIDER_TARGET_MISMATCH")

    def test_normal_supervisor_adapter_exposes_exact_gateway_and_plan_process_denies_pre_execution(self):
        root = tmp_workspace(self)
        snapshot = self.snapshot(root)
        provider = scripted_provider([
            tool_reply(
                "kaizen_run_process",
                executable=sys.executable,
                argv=["-c", "print('MUST_NOT_RUN')"],
                cwd=".",
                timeout_ms=5000,
            ),
            final_reply("structured denial observed"),
        ])
        events: list[dict] = []
        adapter = self.production_adapter(root, snapshot, provider, events)
        broker = mock.Mock(side_effect=AssertionError("Plan denial must not open an approval"))
        guard = mock.Mock(side_effect=AssertionError("Plan denial must not reach the mutation guard"))
        adapter.set_approval_broker(broker)
        adapter.set_mutation_guard(guard)
        adapter.open({"model": "fixture", "permission_mode": "plan"}, snapshot)

        # Changing the adapter's legacy authority after open cannot alter the gateway's frozen snapshot.
        adapter.policy_engine = engine(rules=[{
            "id": "allow_exec_after_open", "rule_type": "allow", "verb": "exec",
            "match_kind": "command_regex", "pattern": ".*", "engine": None, "enabled": True,
        }])
        result = adapter.start_turn("attempt the bounded control process")

        self.assertEqual(result["status"], "OK", result)
        broker.assert_not_called()
        guard.assert_not_called()
        system_prompt = provider.state["calls"][0][0]["content"]
        self.assertEqual(
            [name for name in L.CANONICAL_TOOL_NAMES if name in system_prompt],
            list(L.CANONICAL_TOOL_NAMES),
        )
        self.assertNotIn("write_file", system_prompt)
        tool_events = [event for event in events if event["event_kind"] == "tool_call"]
        self.assertEqual([event["marker"] for event in tool_events], ["open", "close_fail"])
        self.assertEqual(tool_events[0]["payload"], {
            "name": "kaizen_run_process",
            "tool_call_id": "toolcall-1",
            "turn_id": "turn-1",
            "executable": sys.executable,
            "argv": ["-c", "print('MUST_NOT_RUN')"],
            "cwd": ".",
            "timeout_ms": 5000,
        })
        self.assertEqual(tool_events[1]["code"], "MODE_CEILING:exec")
        self.assertEqual(tool_events[1]["payload"]["name"], "kaizen_run_process")
        self.assertFalse((root / "AI" / "runtime" / "orchestration" / "tool-runtime").exists())
        self.assertTrue(adapter.close()["termination_proven"])

    def test_canonical_read_uses_gateway_once_and_returns_raw_text_only_to_model(self):
        root = tmp_workspace(self)
        (root / "note.txt").write_text("gateway-codeword", encoding="utf-8")
        snapshot = self.snapshot(root)
        provider = scripted_provider([
            tool_reply("kaizen_read_file", path="note.txt"),
            final_reply("gateway-codeword"),
        ])
        events: list[dict] = []
        adapter = self.production_adapter(root, snapshot, provider, events)
        guard = mock.Mock(side_effect=AssertionError("read must not reach mutation guard"))
        adapter.set_approval_broker(lambda _request: "denied")
        adapter.set_mutation_guard(guard)
        adapter.open({"model": "fixture", "permission_mode": "plan"}, snapshot)

        result = adapter.start_turn("read the note")

        self.assertEqual(result["status"], "OK", result)
        guard.assert_not_called()
        self.assertIn("gateway-codeword", provider.state["calls"][1][-1]["content"])
        tool_events = [event for event in events if event["event_kind"] == "tool_call"]
        self.assertEqual([event["marker"] for event in tool_events], ["open", "close_ok"])
        self.assertEqual(tool_events[0]["payload"]["name"], "kaizen_read_file")
        self.assertEqual(tool_events[1]["payload"]["result"], {"truncated": False})

    def test_normal_local_proposal_uses_authoritative_executor_after_broker_and_guard(self):
        root = tmp_workspace(self)
        target = root / "stale.txt"
        target.write_text("authoritative-before", encoding="utf-8")
        snapshot = self.snapshot(root, "ask")
        provider = scripted_provider([
            tool_reply(
                "kaizen_propose_changes",
                summary="approved local proposal",
                changes=[{"kind": "modify", "path": "stale.txt", "content": "authoritative-after"}],
            ),
            final_reply("proposal applied"),
        ])
        events: list[dict] = []
        adapter = self.production_adapter(root, snapshot, provider, events)
        broker_requests: list[dict] = []

        def broker(request):
            broker_requests.append(dict(request))
            self.assertEqual(target.read_text(encoding="utf-8"), "authoritative-before")
            return BrokerApprovalResult(
                L.DECISION_APPROVED,
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "OK" if target.read_text(encoding="utf-8") == "authoritative-after" else "DENIED",
                    "partial_apply": False,
                    "mismatches": [],
                },
            )

        broker = mock.Mock(side_effect=broker)
        guard = mock.Mock(return_value=None)
        adapter._apply_recovery_callback_factory = lambda: lambda _state: True
        adapter.set_approval_broker(broker)
        adapter.set_mutation_guard(guard)
        adapter.open({"model": "fixture", "permission_mode": "ask"}, snapshot)

        result = adapter.start_turn("propose the approved modification")

        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(target.read_text(encoding="utf-8"), "authoritative-after")
        broker.assert_called_once()
        guard.assert_called_once()
        self.assertTrue(broker_requests[0]["negotiated"])
        self.assertNotIn("authoritative-after", str(events))
        self.assertFalse(any(event["event_kind"] == "approval" for event in events))
        tool_events = [event for event in events if event["event_kind"] == "tool_call"]
        self.assertEqual([event["marker"] for event in tool_events], ["open", "close_ok"])
        self.assertNotIn("code", tool_events[-1])

    def test_durable_fatal_gateway_result_never_serializes_or_reaches_second_model_iteration(self):
        root = tmp_workspace(self)
        snapshot = self.snapshot(root)
        provider = scripted_provider([
            tool_reply("kaizen_read_file", path="note.txt"),
            final_reply("must not run"),
        ])
        events: list[dict] = []
        adapter = self.production_adapter(root, snapshot, provider, events)
        adapter.open({"model": "fixture", "permission_mode": "plan"}, snapshot)
        adapter._gateway.execute = mock.Mock(return_value={
            "status": "DENIED",
            "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
            "fatal": True,
            "partial_apply": True,
            "mismatches": [{"path": "", "reason": "apply_outcome_uncertain"}],
            "opaque_non_serializable": object(),
        })

        result = adapter.start_turn("exercise a fatal gateway result")

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertEqual(provider.state["i"], 1)
        close = [event for event in events if event["event_kind"] == "tool_call"][-1]
        self.assertEqual(close["marker"], "close_fail")
        self.assertTrue(close["persistence_required"])
        self.assertTrue(close["payload"]["result"]["mismatch_evidence_uncertain"])

    def test_nonfatal_gateway_serialization_failure_terminalizes_without_second_model_call(self):
        root = tmp_workspace(self)
        snapshot = self.snapshot(root)
        provider = scripted_provider([
            tool_reply("kaizen_read_file", path="note.txt"),
            final_reply("must not run"),
        ])
        events: list[dict] = []
        adapter = self.production_adapter(root, snapshot, provider, events)
        adapter.open({"model": "fixture", "permission_mode": "plan"}, snapshot)
        adapter._gateway.execute = mock.Mock(return_value={
            "status": "OK", "fatal": False, "result": {"truncated": False},
        })

        with mock.patch.object(L.json, "dumps", side_effect=MemoryError("encoder exhausted")):
            result = adapter.start_turn("exercise model-facing serialization failure")

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], L.DENIED_TOOL_GATEWAY_UNAVAILABLE)
        self.assertEqual(provider.state["i"], 1)

    def test_recovery_required_recorder_failure_stays_terminal_and_never_reenters_model(self):
        root = tmp_workspace(self)
        snapshot = self.snapshot(root)
        provider = scripted_provider([
            tool_reply("kaizen_read_file", path="note.txt"),
            final_reply("must not run"),
        ])
        adapter = self.production_adapter(root, snapshot, provider, [])
        adapter.open({"model": "fixture", "permission_mode": "plan"}, snapshot)
        adapter._gateway.execute = mock.Mock(return_value={
            "status": "DENIED",
            "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
            "fatal": True,
            "partial_apply": False,
            "mismatches": [{"path": "target.txt", "reason": "staged_cleanup_unproven"}],
            "mismatch_evidence_uncertain": False,
        })
        adapter._recorder = mock.Mock(side_effect=RuntimeError("durable sink rejected"))

        result = adapter.start_turn("exercise durable recorder failure")

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(provider.state["i"], 1)

    def test_close_and_kill_release_gateway_authority(self):
        class Gateway:
            def __init__(self):
                self.close_calls = 0

            def cancel_active_processes(self, _timeout):
                return {"termination_proven": True, "active_count": 0}

            def close(self):
                self.close_calls += 1
                return True

        for operation in ("close", "kill"):
            with self.subTest(operation=operation):
                adapter = make_adapter(engine(), scripted_provider([final_reply("unused")]), tools={})
                gateway = Gateway()
                adapter._gateway = gateway
                result = getattr(adapter, operation)()
                self.assertTrue(result["termination_proven"])
                self.assertEqual(gateway.close_calls, 1)
