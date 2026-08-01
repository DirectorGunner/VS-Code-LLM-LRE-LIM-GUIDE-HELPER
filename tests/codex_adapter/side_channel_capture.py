"""Static test mixins for codex_adapter."""

from __future__ import annotations

from tests._codex_adapter_support import (
    C,
    FAKE_APPROVAL_CMD,
    REPO_ROOT,
    children,
    codex_source_text,
    engine,
    exact_allow_for,
    io,
    json,
    make_adapter,
    markers,
    mock,
    os,
    policy,
    redirect_stdout,
    threading,
    wait_for,
)
class SideChannelMatrixTestPart1:

    def test_exec_wrapped_requires_explicit_restrictive_sandbox(self):
        adapter = make_adapter(engine())
        try:
            adapter.start_session()
            # Omitted sandbox -> refused.
            with self.assertRaises(C.CodexAdapterError) as ctx:
                adapter.exec_wrapped(["echo", "x"])
            self.assertEqual(ctx.exception.code, C.DENIED_SANDBOX_REQUIRED)
            # danger-full-access -> refused.
            with self.assertRaises(C.CodexAdapterError) as ctx2:
                adapter.exec_wrapped(["echo", "x"], sandbox_policy={"type": "danger-full-access"})
            self.assertEqual(ctx2.exception.code, C.DENIED_SANDBOX_REQUIRED)
        finally:
            adapter.kill()

    def test_exec_wrapped_echoes_the_explicit_policy(self):
        # A restrictive policy is passed and the fake echoes exactly it back (proving it arrived, and it
        # is never the user default). Use an allow-exact rule so the pseudo-run permits the exec.
        cmd = ["cmd", "/c", "echo", "hi"]
        adapter = make_adapter(exact_allow_for(cmd))
        try:
            adapter.start_session()
            policy_obj = {"type": "read-only", "networkAccess": False}
            out = adapter.exec_wrapped(cmd, sandbox_policy=policy_obj)
            self.assertEqual(out["status"], "OK")
            self.assertEqual(out["echoedSandboxPolicy"], policy_obj)  # explicit policy, echoed verbatim
        finally:
            adapter.kill()

    def test_exec_wrapped_guard_denial_prevents_rpc(self):
        cmd = ["cmd", "/c", "echo", "hi"]
        adapter = make_adapter(exact_allow_for(cmd))
        calls: list[policy.RequestedAction] = []

        def guard(action):
            calls.append(action)
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                "retryable": False,
                "required_action": "reconcile the writer lease",
            }

        adapter.set_mutation_guard(guard)
        try:
            adapter.start_session()
            with self.assertRaises(C.CodexAdapterError) as ctx:
                adapter.exec_wrapped(cmd, sandbox_policy={"type": "read-only"})
        finally:
            adapter.kill()

        self.assertEqual(ctx.exception.code, "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].verb, "exec")
        declined = [e for e in adapter.test_events
                    if e["event_kind"] == "approval" and e["marker"] == "declined"]
        failed = [e for e in adapter.test_events
                  if e["event_kind"] == "tool_call" and e["marker"] == "close_fail"]
        self.assertEqual(declined[-1]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(failed[-1]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")

    def test_git_push_through_exec_wrapped_denied_before_any_rpc(self):
        # A git-push argv is hard-denied by INV_GIT_PUSH at the pseudo-run, before any command/exec RPC
        # leaves the process (the fake would have echoed a result; we assert the refusal instead).
        adapter = make_adapter(engine())
        try:
            adapter.start_session()
            with self.assertRaises(C.CodexAdapterError) as ctx:
                adapter.exec_wrapped(["git", "push", "origin", "main"],
                                     sandbox_policy={"type": "read-only"})
            self.assertEqual(ctx.exception.code, C.DENIED_SIDE_CHANNEL_POLICY)
            self.assertEqual(ctx.exception.fields.get("invariant_id"), policy.INV_GIT_PUSH)
        finally:
            adapter.kill()

    def test_thread_shell_command_is_unreachable(self):
        adapter = make_adapter(engine())
        try:
            adapter.start_session()
            with self.assertRaises(C.CodexAdapterError) as ctx:
                adapter.shell_command("echo x")
            self.assertEqual(ctx.exception.code, C.DENIED_UNSANDBOXED_SIDE_CHANNEL)
        finally:
            adapter.kill()

    def test_adapter_never_sends_thread_shell_command_structurally(self):
        # Structural grep: the adapter source references thread/shellCommand ONLY via the refusal
        # constant SHELL_COMMAND_METHOD (defined once) -- there is no rpc.request/notify of it.
        src = codex_source_text()
        # The literal string appears only in the SHELL_COMMAND_METHOD assignment (+ docstrings), never
        # in a request(...) / notify(...) call.
        for line in src.splitlines():
            if "thread/shellCommand" in line and ("request(" in line or "notify(" in line):
                self.fail(f"adapter sends thread/shellCommand: {line.strip()}")
        # And the method is routed only through the deny path (SHELL_COMMAND_METHOD constant exists).
        self.assertIn('SHELL_COMMAND_METHOD = "thread/shellCommand"', src)

class MeasuredContainmentTestPart1:

    def test_sandbox_mode_reported(self):
        # ARC-065: start_session runs BEFORE the readiness probe, so the only truthful label at session
        # open is "unmeasured" -- on every platform. Nothing here infers a sandbox from os.name.
        adapter = make_adapter(engine())
        try:
            adapter.start_session()
            caps = adapter.capabilities()
            self.assertEqual(caps["sandbox_mode"], "unmeasured")
            # The session-open recorder event carries the same measured sandbox_mode.
            sess = [e for e in adapter.test_events if e["event_kind"] == "session" and e["marker"] == "open"]
            self.assertTrue(sess)
            self.assertEqual(sess[0]["payload"]["sandbox_mode"], "unmeasured")
            self.assertEqual(caps["containment"]["sandbox_readiness"]["status"], "unmeasured")
        finally:
            adapter.kill()

    def test_probe_promotes_the_label_to_the_measured_result(self):
        if os.name != "nt":
            self.skipTest("only the win32 path has a sandbox readiness probe to measure")
        adapter = make_adapter(engine())
        try:
            adapter.start_session()
            self.assertEqual(adapter.sandbox_mode, "unmeasured")
            adapter._probe_runtime_catalog()
            # The fake answers windowsSandbox/readiness with {"status": "ready"}.
            self.assertEqual(adapter.sandbox_mode, "vendor-sandboxed")
            self.assertEqual(adapter.containment_status()["sandbox_readiness"]["status"], "ready")
        finally:
            adapter.kill()

class UnknownServerRequestTestPart1:

    def test_unknown_request_safe_reply_and_survival(self):
        adapter = make_adapter(engine(), scenario="unknown-request")
        try:
            adapter.start_session(cwd=str(REPO_ROOT))
            adapter.start_thread(cwd=str(REPO_ROOT))
            adapter.start_turn("go")
            # The reader survives: the turn still completes after answering the bogus request.
            self.assertTrue(wait_for(lambda: any(
                e["event_kind"] == "turn" and e["marker"] in ("close_ok", "close_fail")
                for e in adapter.test_events)), "turn should complete after the unknown request")
            # A transport 'point' event recorded the safe denial.
            pts = [e for e in adapter.test_events if e["event_kind"] == "transport" and e["marker"] == "point"]
            self.assertTrue(pts)
            self.assertIn("unknownServerRequest", pts[0]["payload"]["method"])
        finally:
            adapter.kill()

class StdoutPristineTestPart1:

    def test_no_stdout_during_full_turn(self):
        buffer = io.StringIO()
        adapter = make_adapter(exact_allow_for(FAKE_APPROVAL_CMD), scenario="approval")
        try:
            with redirect_stdout(buffer):
                adapter.start_session(cwd=str(REPO_ROOT))
                adapter.start_thread(cwd=str(REPO_ROOT))
                adapter.start_turn("do it")
                self.assertTrue(wait_for(lambda: any(
                    e["event_kind"] == "turn" and e["marker"] in ("close_ok", "close_fail")
                    for e in adapter.test_events
                )), "turn did not complete")
        finally:
            adapter.kill()
        self.assertEqual(buffer.getvalue(), "", f"adapter wrote to stdout: {buffer.getvalue()!r}")

class TerminalOnKillTestPart1:

    def test_kill_midturn_emits_terminal_spans(self):
        adapter = make_adapter(engine(), scenario="interrupt-hang")
        adapter.start_session(cwd=str(REPO_ROOT))
        adapter.start_thread(cwd=str(REPO_ROOT))
        out = adapter.start_turn("hang")
        turn_id = out["turn_id"]
        self.assertTrue(wait_for(lambda: any(
            e["event_kind"] == "subagent" and e["marker"] == "open" for e in adapter.test_events)))
        child_pid = adapter._child.pid  # type: ignore[union-attr]
        adapter.kill()
        # Terminal spans synthesized for the open turn + item.
        turns = markers(adapter.test_events, "turn")
        subs = markers(adapter.test_events, "subagent")
        self.assertIn("close_canceled", [m for m, _c, _p in turns])
        self.assertIn("close_canceled", [m for m, _c, _p in subs])
        # The OWNED child tree is reaped.
        self.assertTrue(wait_for(lambda: not children.pid_alive(child_pid), timeout=10.0),
                        "owned child must be reaped on kill")
        # kill() is idempotent.
        self.assertEqual(adapter.kill()["status"], "OK")

    def test_kill_before_any_turn_is_clean(self):
        adapter = make_adapter(engine())
        adapter.start_session()
        self.assertEqual(adapter.kill()["status"], "OK")

    def test_kill_failure_keeps_child_and_never_claims_termination(self):
        for outcome in ("raises", "still-live"):
            with self.subTest(outcome=outcome):
                adapter = make_adapter(engine())
                child = mock.Mock()
                child.process.stdin = None
                child.process.stdout = None
                child.process.stderr = None
                child.poll.return_value = None
                if outcome == "raises":
                    child.kill_tree.side_effect = children.ChildTerminationError("fixture remains alive")
                adapter._child = child

                result = adapter.kill()

                self.assertEqual(result["status"], "ERROR")
                self.assertEqual(result["code"], C.RUNTIME_CLEANUP_FAILED)
                self.assertFalse(result["killed"])
                self.assertFalse(result["termination_proven"])
                self.assertIn("child_termination_unproven", result["cleanup_errors"])
                self.assertIs(adapter._child, child)
                retry = adapter.kill()
                self.assertEqual(retry["status"], "ERROR")
                self.assertFalse(retry["killed"])

class ProviderResultCaptureTestPart1:
    @staticmethod
    def client(
        adapter: C.CodexAdapter,
        raw: bytes,
        *,
        logger=lambda _message: None,
        on_gap=None,
    ) -> tuple[C._JsonRpcClient, mock.Mock]:
        child = mock.Mock()
        child.process.stdout = io.BytesIO(raw)
        child.process.stdin = io.BytesIO()
        client = C._JsonRpcClient(
            child,
            on_notification=lambda _method, _params: None,
            on_server_request=lambda _request_id, _method, _params: {},
            on_wire=adapter._capture_wire,
            on_gap=on_gap,
            logger=logger,
        )
        return client, child

    def test_methodless_result_is_captured_once_before_delivery_with_safe_metadata(self):
        events: list[dict] = []
        delivered = threading.Event()
        adapter = C.CodexAdapter(engine(), recorder=lambda event: (
            self.assertFalse(delivered.is_set()),
            events.append(event),
        ))
        raw = (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "result": "ready",
                    "params": {
                        "item": {"id": "\ud800"},
                        "turnId": "\ud800",
                        "timestamp": "invalid\u0000timestamp",
                    },
                },
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        client, _child = self.client(adapter, raw)
        client._pending[7] = delivered

        client._read_loop()

        captures = [
            event["provider_capture"] for event in events
            if event.get("provider_capture", {}).get("payload") == raw
        ]
        self.assertEqual(len(captures), 1, events)
        self.assertEqual(captures[0]["capture_kind"], "status")
        self.assertEqual(captures[0]["display_text"], "ready")
        self.assertNotIn("source_event_id", captures[0])
        self.assertNotIn("source_timestamp", captures[0])
        self.assertNotIn("vendor_turn_id", captures[0])
        self.assertTrue(delivered.is_set())
        self.assertEqual(client._results[7]["result"], "ready")

    def test_semantically_malformed_inbound_frame_is_captured_before_discard(self):
        order: list[str] = []
        events: list[dict] = []
        adapter = C.CodexAdapter(
            engine(),
            recorder=lambda event: (order.append("capture"), events.append(event)),
        )
        raw = b'{"jsonrpc":"2.0","method":7,"params":{}}\n'
        client, _child = self.client(adapter, raw, logger=lambda _message: order.append("discard"))

        client._read_loop()

        captures = [
            event["provider_capture"] for event in events
            if event.get("provider_capture", {}).get("payload") == raw
        ]
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["capture_kind"], "status")
        self.assertEqual(order, ["capture", "discard"])

    def test_methodless_result_recorder_failure_is_fatal_before_delivery(self):
        attempts: list[dict] = []

        def fail(event: dict) -> None:
            attempts.append(event)
            raise RuntimeError("fixture persistence failure")

        adapter = C.CodexAdapter(engine(), recorder=fail, logger=lambda _message: None)
        raw = b'{"jsonrpc":"2.0","id":9,"result":"must not deliver"}\n'
        client, child = self.client(adapter, raw)
        delivered = threading.Event()
        client._pending[9] = delivered

        client._read_loop()

        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["provider_capture"]["payload"], raw)
        self.assertEqual(adapter._capture_failure, C.DENIED_PROVIDER_IO_PERSISTENCE)
        self.assertNotIn(9, client._results)
        self.assertTrue(delivered.is_set())
        child.kill_tree.assert_called_once_with()

    def test_rpc_line_limit_retains_exact_prefix_before_gap_without_parsing(self):
        events: list[dict] = []
        adapter = C.CodexAdapter(engine(), recorder=events.append)
        raw = b"12345"
        client, _child = self.client(adapter, raw, on_gap=adapter._capture_gap)

        with mock.patch.object(C, "MAX_RPC_LINE_BYTES", len(raw) - 1):
            client._read_loop()

        captures = [event["provider_capture"] for event in events]
        self.assertEqual([capture["capture_kind"] for capture in captures], ["error", "gap"])
        self.assertEqual(captures[0]["payload"], raw)
        self.assertEqual(
            json.loads(captures[1]["payload"])["reason"],
            "rpc_line_limit_exceeded",
        )
        self.assertLess(captures[0]["source_sequence"], captures[1]["source_sequence"])

    def test_rpc_line_limit_persistence_failure_prevents_gap(self):
        attempts: list[dict] = []

        def fail(event: dict) -> None:
            attempts.append(event)
            raise RuntimeError("fixture persistence failure")

        adapter = C.CodexAdapter(engine(), recorder=fail, logger=lambda _message: None)
        raw = b"12345"
        gap = mock.Mock()
        client, child = self.client(adapter, raw, on_gap=gap)

        with mock.patch.object(C, "MAX_RPC_LINE_BYTES", len(raw) - 1):
            client._read_loop()

        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["provider_capture"]["payload"], raw)
        self.assertEqual(adapter._capture_failure, C.DENIED_PROVIDER_IO_PERSISTENCE)
        gap.assert_not_called()
        child.kill_tree.assert_called_once_with()
