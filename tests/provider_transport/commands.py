"""Static test mixins for provider_transport_adapters."""

from __future__ import annotations

from tests.provider_transport.support import (
    Path,
    SimpleNamespace,
    _BinaryOutput,
    _BlockingOutput,
    _FakeChild,
    _ReadFailure,
    _Spawner,
    _StaticOutput,
    _line,
    children,
    claude_cli,
    codex,
    json,
    sys,
    tempfile,
    threading,
)
class ClaudeCliAdapterTestsPart3:

    def test_recorder_failure_prevents_provider_spawn(self) -> None:
        spawner = _Spawner([])

        def fail(_event: dict[str, Any]) -> None:
            raise RuntimeError("fixture")

        adapter = claude_cli.ClaudeCliAdapter(
            cmd=self.command,
            recorder=fail,
            spawner=spawner,
            workspace_root=self.root,
        )
        adapter.bind_session("as-test")
        adapter.open(
            {"model": "claude-test-exact", "auth_mode": "subscription", "permission_mode": "plan"},
            SimpleNamespace(workspace_root=str(self.root)),
        )
        result = adapter.run_turn("do not deliver")
        self.assertEqual(result.error_code, claude_cli.DENIED_PROVIDER_IO_PERSISTENCE)
        self.assertEqual(spawner.calls, [])

    def test_kill_reaps_the_owned_child_and_unblocks_turn(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        vendor_session = adapter._vendor_session_id
        spawner.outputs.append(_BlockingOutput(_line({
            "type": "stream_event",
            "session_id": vendor_session,
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "partial"}},
        })))
        box: dict[str, Any] = {}
        thread = threading.Thread(target=lambda: box.setdefault("result", adapter.run_turn("kill me")))
        thread.start()
        for _ in range(1000):
            if adapter.active_turn_id is not None and len(self.records) >= 2:
                break
            threading.Event().wait(0.001)

        killed = adapter.kill()
        thread.join(5)

        self.assertEqual(killed["status"], "OK")
        self.assertTrue(killed["termination_proven"])
        self.assertFalse(thread.is_alive())
        self.assertEqual(box["result"].status, "CANCELED")
        self.assertTrue(spawner.children[0].killed)
        gaps = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "gap"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(json.loads(gaps[0]["payload"])["reason"], "turn_killed_before_terminal")

class CodexExplicitCommandTestsPart1:
    def test_explicit_command_prefix_never_resolves_through_path(self) -> None:
        exact = [r"D:\validated\codex.exe", "app-server"]
        self.assertEqual(codex._command_prefix(exact), exact)
        adapter = codex.CodexAdapter(object(), cmd=exact)
        self.assertEqual(adapter._cmd, exact)
        self.assertTrue(adapter._cmd_is_explicit)

    def test_raw_capture_precedes_normalization_and_disambiguates_repeated_item_ids(self) -> None:
        records: list[dict[str, Any]] = []
        adapter = codex.CodexAdapter(
            object(),
            cmd=[r"D:\validated\codex.exe", "app-server"],
            recorder=records.append,
        )
        adapter.thread_id = "thread-1"
        adapter.vendor_session_root_id = "root-1"
        adapter._active_turn = "turn-1"
        first = b'{"jsonrpc":"2.0","method":"item/agentMessage/delta","params":{"turnId":"turn-1","item":{"id":"item-1","type":"agentMessage"},"delta":"a"}}\n'
        second = b'{"jsonrpc":"2.0","method":"item/agentMessage/delta","params":{"turnId":"turn-1","item":{"id":"item-1","type":"agentMessage"},"delta":"b"}}\n'

        adapter._capture_wire("inbound", first, json.loads(first), None)
        adapter._capture_wire("inbound", second, json.loads(second), None)

        captures = [item["provider_capture"] for item in records]
        self.assertEqual([item["payload"] for item in captures], [first, second])
        self.assertEqual([item["capture_kind"] for item in captures], ["assistant_delta", "assistant_delta"])
        self.assertNotEqual(captures[0]["source_event_id"], captures[1]["source_event_id"])
        self.assertEqual(adapter._turn_partial_text["turn-1"], "ab")
        self.assertTrue(all("payload" not in item["payload"] for item in records))

    def test_codex_capture_persistence_failure_is_fatal_to_wire_handling(self) -> None:
        def fail(_event: dict[str, Any]) -> None:
            raise RuntimeError("fixture")

        adapter = codex.CodexAdapter(
            object(),
            cmd=[r"D:\validated\codex.exe", "app-server"],
            recorder=fail,
            logger=lambda _message: None,
        )
        raw = b'{"jsonrpc":"2.0","method":"turn/started","params":{"turn":{"id":"turn-1"}}}\n'
        with self.assertRaises(codex.CodexAdapterError) as raised:
            adapter._capture_wire("inbound", raw, json.loads(raw), None)
        self.assertEqual(raised.exception.code, codex.DENIED_PROVIDER_IO_PERSISTENCE)
        self.assertEqual(adapter._capture_failure, codex.DENIED_PROVIDER_IO_PERSISTENCE)

    def test_codex_stderr_read_failure_records_gap_and_kills_child(self) -> None:
        records: list[dict[str, Any]] = []
        child = _FakeChild(_StaticOutput([]))
        child.process.stderr = _ReadFailure()
        adapter = codex.CodexAdapter(
            object(),
            cmd=[r"D:\validated\codex.exe", "app-server"],
            recorder=records.append,
            logger=lambda _message: None,
        )
        adapter._child = child
        adapter._active_turn = "turn-1"

        adapter._drain_stderr()

        self.assertTrue(child.killed)
        gaps = [
            item["provider_capture"] for item in records
            if item["provider_capture"]["capture_kind"] == "gap"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(json.loads(gaps[0]["payload"])["reason"], "stderr_read_failed")

    def test_rpc_binary_reader_preserves_raw_bytes_before_notification_dispatch(self) -> None:
        raw = b'{"jsonrpc":"2.0","method":"turn/started","params":{"turn":{"id":"turn-1"}}}\n'
        child = _FakeChild(_BinaryOutput(raw))
        order: list[tuple[str, Any]] = []
        client = codex._JsonRpcClient(
            child,
            on_notification=lambda method, _params: order.append(("notification", method)),
            on_server_request=lambda _request_id, _method, _params: {},
            on_wire=lambda direction, payload, _message, _context: order.append((direction, payload)),
            logger=lambda _message: None,
        )

        client._read_loop()

        self.assertEqual(order[0], ("inbound", raw))
        self.assertEqual(order[1], ("notification", "turn/started"))

    def test_rpc_binary_reader_preserves_invalid_utf8_before_protocol_failure(self) -> None:
        raw = b'{"jsonrpc":"2.0","method":"turn/started","params":{"text":"\xff"}}\n'
        child = _FakeChild(_BinaryOutput(raw))
        seen: list[tuple[bytes, Any]] = []
        client = codex._JsonRpcClient(
            child,
            on_notification=lambda _method, _params: self.fail("malformed input dispatched"),
            on_server_request=lambda _request_id, _method, _params: {},
            on_wire=lambda _direction, payload, message, _context: seen.append((payload, message)),
            logger=lambda _message: None,
        )

        client._read_loop()

        self.assertEqual(seen, [(raw, None)])

    def test_outbound_capture_and_delivery_share_one_ordering_lock(self) -> None:
        child = _FakeChild(_BinaryOutput(b""))
        first_captured = threading.Event()
        release_first = threading.Event()
        second_captured = threading.Event()
        captured: list[str] = []

        def capture(_direction: str, _payload: bytes, message: dict[str, Any], _context: str | None) -> None:
            method = str(message["method"])
            captured.append(method)
            if method == "first":
                first_captured.set()
                release_first.wait(2)
            else:
                second_captured.set()

        client = codex._JsonRpcClient(
            child,
            on_notification=lambda _method, _params: None,
            on_server_request=lambda _request_id, _method, _params: {},
            on_wire=capture,
            logger=lambda _message: None,
        )
        first = threading.Thread(target=lambda: client.notify("first"))
        second = threading.Thread(target=lambda: client.notify("second"))
        first.start()
        self.assertTrue(first_captured.wait(1))
        second.start()
        self.assertFalse(second_captured.wait(0.05))
        release_first.set()
        first.join(2)
        second.join(2)

        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(captured, ["first", "second"])
        delivered = [
            json.loads(line)["method"]
            for line in child.process.stdin.value.splitlines()
        ]
        self.assertEqual(delivered, captured)

    def test_no_turn_exact_capability_probe_preserves_cli_and_extension_commands(self) -> None:
        root = Path(__file__).resolve().parents[2]
        fake = root / "tests" / "fake_codex_app_server.py"
        work = root / "AI" / "work"
        for transport_id, extra in (("codex-cli", []), ("codex-vscode", ["--debug"])):
            with self.subTest(transport_id=transport_id), tempfile.TemporaryDirectory(
                prefix="codex-exact-capability-",
                dir=work,
            ) as temp:
                command = [
                    sys.executable,
                    str(fake),
                    "--version-string", "0.130.0",
                    "--scenario", "plain-turn",
                    *extra,
                ]
                calls: list[list[str]] = []

                def spawn(argv: list[str], **kwargs: Any) -> Any:
                    calls.append(list(argv))
                    return children.spawn_owned(argv, **kwargs)

                result = codex.probe_exact_capability(
                    command,
                    workspace_root=temp,
                    transport_id=transport_id,
                    spawner=spawn,
                    timeout=10,
                )

                self.assertEqual(result["availability"]["state"], "available")
                self.assertTrue(result["drivable"])
                self.assertEqual(result["models"][0]["id"], "gpt-fake")
                self.assertEqual(result["default_model"], "gpt-fake")
                self.assertEqual(result["default_reasoning_effort"], "medium")
                self.assertEqual(result["provenance"]["transport_id"], transport_id)
                self.assertEqual(result["provenance"]["schema_safety"], "passed")
                self.assertEqual(calls, [command])
                self.assertNotIn("executable_path", result["provenance"])
