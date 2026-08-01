"""Static test mixins for codex_adapter."""

from __future__ import annotations

from tests._codex_adapter_support import (
    C,
    COMPATIBLE_SCHEMA,
    children,
    fake_cmd,
    make_h2_adapter,
    mock,
    policy,
    snapshot,
    threading,
    wait_for,
)
class H23LogicalConversationTestPart1:

    def test_two_turns_share_child_thread_and_context(self):
        adapter = make_h2_adapter()
        self.addCleanup(adapter.kill)
        pid = adapter._child.pid
        thread_id = adapter.thread_id
        first = adapter.run_turn("remember alpha")
        second = adapter.run_turn("what came first?")
        self.assertEqual(first.status, "OK")
        self.assertEqual(second.status, "OK")
        self.assertNotEqual(first.vendor_turn_id, second.vendor_turn_id)
        self.assertIn("remember alpha", second.final_text)
        self.assertEqual(adapter._child.pid, pid)
        self.assertEqual(adapter.thread_id, thread_id)
        self.assertIsNone(adapter.active_turn_id)

    def test_terminal_notification_before_start_reply_is_not_lost(self):
        adapter = make_h2_adapter(scenario="early-terminal")
        self.addCleanup(adapter.kill)
        result = adapter.run_turn("race")
        self.assertEqual(result.status, "OK")
        self.assertEqual(result.vendor_turn_id, "turn-fake-0001")

    def test_last_final_agent_message_wins_and_turn_id_is_vendor_id(self):
        adapter = make_h2_adapter(scenario="multiple-final")
        self.addCleanup(adapter.kill)
        result = adapter.run_turn("final ordering")
        self.assertEqual(result.status, "OK")
        self.assertEqual(result.vendor_turn_id, "turn-fake-0001")
        self.assertEqual(result.final_text, "last final for turn 1")

    def test_steer_and_interrupt_target_real_active_turn(self):
        adapter = make_h2_adapter(scenario="interrupt-hang")
        self.addCleanup(adapter.kill)
        box: dict[str, object] = {}

        def run_turn() -> None:
            try:
                box["result"] = adapter.run_turn("hang")
            except BaseException as error:  # pragma: no cover - re-raised with the original traceback below
                box["error"] = error

        worker = threading.Thread(target=run_turn)
        worker.start()
        self.assertTrue(wait_for(lambda: adapter.active_turn_id is not None))
        active = adapter.active_turn_id
        steered = adapter.steer("more detail")
        self.assertEqual(steered["turn_id"], active)
        adapter.interrupt()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        error = box.get("error")
        if isinstance(error, BaseException):
            raise error
        result = box["result"]
        self.assertEqual(result.status, "CANCELED")
        self.assertEqual(result.vendor_turn_id, active)

    def test_close_reaps_idle_persistent_child(self):
        adapter = make_h2_adapter()
        pid = adapter._child.pid
        self.assertEqual(adapter.run_turn("done").status, "OK")
        self.assertEqual(adapter.close()["status"], "OK")
        self.assertTrue(wait_for(lambda: not children.pid_alive(pid), timeout=10.0))

class H23ApprovalFamiliesTestPart1:

    def test_all_current_and_legacy_families(self):
        cases = {
            "approval": "commandExecution",
            "file-approval": "fileChange",
            "permissions-approval": "permissions",
            "user-input": "requestUserInput",
            "mcp-elicitation": "mcpElicitation",
            "legacy-exec": "legacyExecCommand",
            "legacy-patch": "legacyPatch",
        }
        for scenario, request_type in cases.items():
            with self.subTest(scenario=scenario):
                adapter = make_h2_adapter(scenario=scenario)
                try:
                    adapter.on_approval(lambda _request: C.DECISION_APPROVED)
                    result = adapter.run_turn("approve once")
                    self.assertEqual(result.status, "OK")
                    events = [event for event in adapter.test_events
                              if event["event_kind"] == "approval"
                              and event["payload"].get("request_type") == request_type]
                    self.assertTrue(events, adapter.test_events)
                    self.assertEqual(events[-1]["payload"]["decision"], C.DECISION_APPROVED)
                finally:
                    adapter.kill()

    def test_early_resolution_before_wait_is_consumed_once(self):
        adapter = make_h2_adapter(scenario="approval", approval_timeout=0.2)
        calls: list[str] = []
        adapter.on_approval(lambda request: calls.append(request["correlation_id"]) or C.DECISION_APPROVED)
        try:
            result = adapter.run_turn("early")
        finally:
            adapter.kill()
        self.assertEqual(result.status, "OK")
        self.assertEqual(len(calls), 1)

    def test_policy_denial_never_calls_helper(self):
        adapter = make_h2_adapter(mode="plan", scenario="deny")
        helper_calls: list[object] = []
        adapter.on_approval(lambda request: helper_calls.append(request) or C.DECISION_APPROVED)
        try:
            result = adapter.run_turn("push")
        finally:
            adapter.kill()
        self.assertEqual(result.status, "OK")
        self.assertEqual(helper_calls, [], "hard denial invoked the approval helper")
        declined = [event for event in adapter.test_events
                    if event["event_kind"] == "approval" and event["marker"] == "declined"]
        self.assertTrue(declined)
        self.assertEqual(declined[0]["payload"]["invariant_id"], policy.INV_GIT_PUSH)

    def test_approval_helper_exception_fails_closed_without_stranding_turn(self):
        adapter = make_h2_adapter(scenario="approval")

        def broken(_request):
            raise RuntimeError("helper failed")

        adapter.on_approval(broken)
        try:
            result = adapter.run_turn("safe failure")
        finally:
            adapter.kill()
        self.assertEqual(result.status, "OK")
        self.assertTrue(any(event["marker"] == "declined" for event in adapter.test_events
                            if event["event_kind"] == "approval"))

    def test_c4_persists_before_single_open_and_resolver(self):
        adapter = make_h2_adapter(scenario="approval")
        adapter.bind_session("as_fixture")
        order: list[str] = []
        adapter._recorder = lambda event: order.append(
            "open" if event["event_kind"] == "approval" and event["marker"] == "open" else "event"
        )
        adapter.policy_engine.record_ask = lambda _decision, _session: (
            order.append("persist") or {"status": "OK", "id": "ap_fixture"}
        )
        adapter.on_approval(lambda _request: order.append("resolver") or C.DECISION_APPROVED)
        try:
            result = adapter.run_turn("ordered approval")
        finally:
            adapter.kill()
        self.assertEqual(result.status, "OK")
        self.assertEqual(order.count("open"), 1)
        self.assertEqual(order.count("resolver"), 1)
        self.assertLess(order.index("persist"), order.index("open"))
        self.assertLess(order.index("open"), order.index("resolver"))

    def test_c4_persistence_failure_denies_without_open_or_resolver(self):
        adapter = make_h2_adapter(scenario="approval")
        adapter.bind_session("as_fixture")
        adapter.policy_engine.record_ask = mock.Mock(side_effect=OSError("fixture persistence failure"))
        resolver = mock.Mock(return_value=C.DECISION_APPROVED)
        adapter.on_approval(resolver)
        try:
            result = adapter.run_turn("fail closed")
        finally:
            adapter.kill()
        self.assertEqual(result.status, "OK")
        resolver.assert_not_called()
        self.assertFalse(any(event["event_kind"] == "approval" and event["marker"] == "open"
                             for event in adapter.test_events))

    def test_malformed_and_unknown_approval_shapes_deny_without_policy(self):
        adapter = make_h2_adapter()
        resolver = mock.Mock(return_value=C.DECISION_APPROVED)
        adapter.on_approval(resolver)
        try:
            cases = {
                C.APPROVAL_METHOD: {"decision": C.WIRE_DECLINE},
                C.FILE_CHANGE_APPROVAL_METHOD: {"decision": C.WIRE_DECLINE},
                C.PERMISSIONS_APPROVAL_METHOD: {"permissions": {}, "scope": "turn"},
                "item/tool/requestUserInput": {"answers": {}},
                C.MCP_ELICITATION_METHOD: {"action": "decline"},
                C.LEGACY_EXEC_APPROVAL_METHOD: {"decision": "denied"},
                C.LEGACY_PATCH_APPROVAL_METHOD: {"decision": "denied"},
            }
            for method, expected in cases.items():
                with self.subTest(method=method):
                    self.assertEqual(adapter._handle_server_request(1, method, {}), expected)
            unknown = adapter._handle_server_request(2, "item/newApproval/request", {})
            self.assertIn("error", unknown)
        finally:
            adapter.kill()
        resolver.assert_not_called()

    def test_free_text_user_input_requires_exact_typed_broker_answers(self):
        adapter = make_h2_adapter()
        question = {"questions": [{"id": "reason", "header": "Decision", "question": "Continue?"}]}
        try:
            adapter.set_approval_broker(lambda _request: C.BrokerApprovalResult(
                C.DECISION_APPROVED, updated_input={"answers": {"reason": "Explicit operator answer"}},
            ))
            self.assertEqual(adapter._answer_user_input(question), {
                "answers": {"reason": {"answers": ["Explicit operator answer"]}},
            })

            adapter.set_approval_broker(lambda _request: C.BrokerApprovalResult(C.DECISION_APPROVED))
            self.assertEqual(adapter._answer_user_input(question), {"answers": {"reason": {"answers": []}}})

            malformed = (
                {"answers": {"other": "wrong id"}},
                {"answers": {"reason": ""}},
                {"answers": {"reason": "x" * (64 * 1024 + 1)}},
                {"answers": {"reason": "contains\x00nul"}},
                {"answers": {"reason": 7}},
            )
            for updated_input in malformed:
                with self.subTest(updated_input=updated_input):
                    adapter.set_approval_broker(lambda _request, value=updated_input: C.BrokerApprovalResult(
                        C.DECISION_APPROVED, updated_input=value,
                    ))
                    self.assertEqual(adapter._answer_user_input(question), {
                        "answers": {"reason": {"answers": []}},
                    })
        finally:
            adapter.kill()

    def test_choice_user_input_keeps_vendor_labels_for_binary_decisions(self):
        adapter = make_h2_adapter()
        question = {"questions": [{
            "id": "decision", "header": "Approve", "question": "Continue?",
            "options": [{"label": "Accept", "description": "run"}, {"label": "Decline", "description": "stop"}],
        }]}
        try:
            for decision, expected in ((C.DECISION_APPROVED, "Accept"), (C.DECISION_DENIED, "Decline")):
                with self.subTest(decision=decision):
                    adapter.set_approval_broker(lambda _request, value=decision: C.BrokerApprovalResult(value))
                    self.assertEqual(adapter._answer_user_input(question), {
                        "answers": {"decision": {"answers": [expected]}},
                    })
        finally:
            adapter.kill()

class H23FailureAndProfileTestPart1:
    def _unopened(self, scenario: str = "plain-turn", *, turn_timeout: float = 0.2) -> C.CodexAdapter:
        snap = snapshot("ask")
        adapter = C.CodexAdapter(
            snap.build_engine(), cmd=fake_cmd(scenario=scenario), logger=lambda _message: None,
            request_timeout=2.0, turn_timeout=turn_timeout, schema_capabilities=COMPATIBLE_SCHEMA,
        )
        adapter.test_snapshot = snap  # type: ignore[attr-defined]
        return adapter

    def _profile(self, mode: str = "ask", auth: str = "subscription") -> dict:
        return {"model": "gpt-fake", "reasoning_effort": "medium",
                "permission_mode": mode, "auth_mode": auth}

    def test_malformed_terminal_is_fatal_and_reaped(self):
        adapter = make_h2_adapter(scenario="malformed-notification", turn_timeout=0.2)
        pid = adapter._child.pid
        result = adapter.run_turn("bad terminal")
        self.assertEqual(result.status, "FAILED")
        self.assertTrue(result.fatal)
        self.assertEqual(result.error_code, C.CODEX_TURN_TIMEOUT)
        self.assertTrue(wait_for(lambda: not children.pid_alive(pid), timeout=10.0))

    def test_child_exit_is_fatal_and_does_not_hang(self):
        adapter = make_h2_adapter(scenario="child-failure", turn_timeout=1.0)
        result = adapter.run_turn("die")
        self.assertEqual(result.status, "FAILED")
        self.assertTrue(result.fatal)
        self.assertEqual(result.error_code, C.CODEX_CHILD_EXITED)
        adapter.kill()

    def test_profile_mismatch_denied_before_first_prompt(self):
        adapter = self._unopened("profile-mismatch")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter.open(self._profile(), adapter.test_snapshot)
        self.assertEqual(ctx.exception.code, C.DENIED_PROFILE_MISMATCH)
        self.assertIsNone(adapter._child)

    def test_helper_not_loaded_denies_open_and_reaps(self):
        adapter = self._unopened("helper-failure")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter.open(self._profile(), adapter.test_snapshot)
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertIsNone(adapter._child)

    def test_full_denied_before_spawn(self):
        adapter = self._unopened()
        full_snapshot = snapshot("full")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter.open(self._profile("full"), full_snapshot)
        self.assertEqual(ctx.exception.code, C.DENIED_PROFILE_UNSUPPORTED)
        self.assertIsNone(adapter._child)
