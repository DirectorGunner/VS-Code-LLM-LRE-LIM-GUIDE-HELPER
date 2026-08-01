"""Static test mixins for provider_transport_adapters."""

from __future__ import annotations

import os
from pathlib import PurePosixPath, PureWindowsPath

from tests.provider_transport.support import (
    Path,
    SimpleNamespace,
    _BinaryOutput,
    _BlockingOutput,
    _Spawner,
    _StaticOutput,
    _line,
    claude_cli,
    json,
    subprocess,
    threading,
)


def validated_command(executable: str, *arguments: str, host: str = os.name) -> list[str]:
    """An absolute path to a supervisor-validated provider executable, shaped for ``host``.

    Both ``ClaudeCliAdapter.open`` and ``probe_exact_capability`` refuse a relative ``cmd[0]``. A
    hardcoded ``D:\\validated\\...`` literal is not absolute under ``PosixPath``, so it denied every
    case in this class on POSIX -- DENIED_WORKER_PROTOCOL from the adapter, ValueError from the
    probe. ``host`` is an explicit parameter so both shapes stay provable from either platform.
    """
    root = PureWindowsPath(r"D:\validated") if host == "nt" else PurePosixPath("/validated")
    return [str(root / executable), *arguments]


class ClaudeCliAdapterTestsPart1:
    def setUp(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.command = validated_command("claude.exe", "--vendor-bootstrap")
        self.root = Path(__file__).resolve().parents[2]

    def adapter(
        self,
        spawner: _Spawner,
        *,
        transport_id: str = "claude-cli",
        model: str = "claude-test-exact",
    ) -> claude_cli.ClaudeCliAdapter:
        adapter = claude_cli.ClaudeCliAdapter(
            cmd=self.command,
            transport_id=transport_id,
            recorder=self.records.append,
            spawner=spawner,
            workspace_root=self.root,
        )
        adapter.bind_session("as-test")
        opened = adapter.open(
            {"model": model, "auth_mode": "subscription", "permission_mode": "plan"},
            SimpleNamespace(workspace_root=str(self.root)),
        )
        self.assertEqual(opened["status"], "OK")
        return adapter

    @staticmethod
    def probe_help(aliases: list[str], efforts: list[str]) -> str:
        quoted_aliases = ", ".join(f"'{alias}'" for alias in aliases[:-1])
        alias_examples = (
            f"{quoted_aliases}, or '{aliases[-1]}'"
            if quoted_aliases else f"'{aliases[-1]}'"
        )
        return (
            "Usage: claude [options]\n"
            f"  --effort <level>  Effort level for the current session ({', '.join(efforts)})\n"
            "  --model <model>  Model for the current session. Provide an alias for the latest model "
            f"(e.g. {alias_examples}) or a model's full name (e.g. 'claude-test-5').\n"
        )

    def test_validated_fixture_commands_are_absolute_on_both_hosts(self) -> None:
        """The adapter and the probe both gate on ``Path(cmd[0]).is_absolute()``.

        A single hardcoded literal cannot satisfy that on both hosts, so every case in this class
        errored on POSIX. Both shapes are asserted here, from either platform, and the Windows shape
        is pinned to the value the rest of these fixtures have always used.
        """
        self.assertTrue(PureWindowsPath(validated_command("claude.exe", host="nt")[0]).is_absolute())
        self.assertTrue(PurePosixPath(validated_command("claude.exe", host="posix")[0]).is_absolute())
        self.assertEqual(validated_command("claude.exe", host="nt")[0], r"D:\validated\claude.exe")
        self.assertEqual(validated_command("claude.exe", host="posix")[0], "/validated/claude.exe")
        self.assertTrue(Path(self.command[0]).is_absolute())
        self.assertEqual(self.command[1:], ["--vendor-bootstrap"])

    def test_no_prompt_probe_keeps_cli_and_extension_catalogs_target_scoped(self) -> None:
        descriptors = []
        cases = (
            (
                "claude-cli",
                validated_command("claude-cli.exe", "--vendor-bootstrap"),
                ["fable", "sonnet"],
                ["low", "medium", "high"],
            ),
            (
                "claude-vscode",
                validated_command("claude-extension.exe"),
                ["opus"],
                ["xhigh", "max"],
            ),
        )
        for transport_id, command, aliases, efforts in cases:
            with self.subTest(transport_id=transport_id):
                spawner = _Spawner([
                    _StaticOutput(["2.1.195 (Claude Code)\n"]),
                    _StaticOutput([self.probe_help(aliases, efforts)]),
                ])

                descriptor = claude_cli.probe_exact_capability(
                    command,
                    workspace_root=self.root,
                    transport_id=transport_id,
                    spawner=spawner,
                )

                self.assertTrue(descriptor["drivable"])
                self.assertEqual(descriptor["transport_id"], transport_id)
                self.assertEqual(
                    [model["id"] for model in descriptor["models"]],
                    aliases,
                )
                self.assertTrue(all(
                    model["transport_id"] == transport_id
                    and model["selector_kind"] == "provider_alias"
                    and model["reasoning_efforts"] == []
                    for model in descriptor["models"]
                ))
                self.assertEqual(descriptor["attested_effort_levels"], efforts)
                self.assertEqual(descriptor["provenance"]["version"], "2.1.195 (Claude Code)")
                self.assertEqual(
                    [call["cmd"] for call in spawner.calls],
                    [[*command, "--version"], [*command, "--help"]],
                )
                self.assertTrue(all(call["stdin"] == subprocess.DEVNULL for call in spawner.calls))
                self.assertFalse(any(
                    forbidden in call["cmd"]
                    for call in spawner.calls
                    for forbidden in ("--print", "--session-id", "--resume")
                ))
                descriptors.append(descriptor)
        self.assertNotEqual(
            descriptors[0]["provenance"]["command_sha256"],
            descriptors[1]["provenance"]["command_sha256"],
        )

    def test_no_prompt_probe_rejects_malformed_oversized_and_timed_out_output(self) -> None:
        malformed = _Spawner([
            _StaticOutput(["2.1.195 (Claude Code)\n"]),
            _StaticOutput([
                "  --effort <level>  Effort level (low, high)\n"
                "  --model <model>  A full model name only.\n"
            ]),
        ])
        malformed_result = claude_cli.probe_exact_capability(
            self.command,
            workspace_root=self.root,
            transport_id="claude-cli",
            spawner=malformed,
        )
        self.assertFalse(malformed_result["drivable"])
        self.assertEqual(
            malformed_result["availability"]["code"],
            claude_cli.DENIED_WORKER_PROTOCOL,
        )

        oversized = _Spawner([
            _BinaryOutput(b"x" * (claude_cli.MAX_PROBE_STREAM_BYTES + 1)),
        ])
        oversized_result = claude_cli.probe_exact_capability(
            self.command,
            workspace_root=self.root,
            transport_id="claude-cli",
            spawner=oversized,
        )
        self.assertFalse(oversized_result["drivable"])
        self.assertEqual(
            oversized_result["availability"]["code"],
            claude_cli.DENIED_WORKER_OVERSIZE,
        )
        self.assertEqual(len(oversized.calls), 1)
        self.assertTrue(oversized.children[0].killed)

        timed_out = _Spawner([_BlockingOutput("still running\n")])
        timeout_result = claude_cli.probe_exact_capability(
            self.command,
            workspace_root=self.root,
            transport_id="claude-cli",
            timeout=0.02,
            spawner=timed_out,
        )
        self.assertFalse(timeout_result["drivable"])
        self.assertEqual(
            timeout_result["availability"]["code"],
            claude_cli.DENIED_CAPABILITY_PROBE_TIMEOUT,
        )
        self.assertEqual(len(timed_out.calls), 1)
        self.assertTrue(timed_out.children[0].killed)

    def test_direct_argv_lifecycle_order_and_partial_preservation(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        vendor_session = adapter._vendor_session_id
        output = _StaticOutput([
            _line({"type": "system", "subtype": "init", "session_id": vendor_session, "model": "claude-test-exact"}),
            _line({"type": "stream_event", "session_id": vendor_session, "event": {
                "type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "checking"},
            }}),
            _line({"type": "stream_event", "session_id": vendor_session, "event": {
                "type": "content_block_delta", "uuid": "shared-parent",
                "delta": {"type": "text_delta", "text": "first "},
            }}),
            _line({"type": "stream_event", "session_id": vendor_session, "event": {
                "type": "content_block_delta", "uuid": "shared-parent",
                "delta": {"type": "text_delta", "text": "second"},
            }}),
            _line({"type": "assistant", "session_id": vendor_session, "message": {
                "id": "msg-final", "content": [{"type": "text", "text": "first second"}],
            }}),
            _line({"type": "result", "subtype": "success", "session_id": vendor_session, "result": "done"}),
        ])
        spawner.outputs.append(output)
        deltas: list[dict[str, Any]] = []
        adapter.on_delta(deltas.append)

        result = adapter.run_turn("do the work")

        self.assertEqual(result.status, "OK")
        self.assertEqual(result.final_text, "done")
        self.assertEqual("".join(item["text"] for item in deltas), "first second")
        argv = spawner.calls[0]["cmd"]
        self.assertEqual(argv[: len(self.command)], self.command)
        self.assertIn("--input-format", argv)
        self.assertIn("stream-json", argv)
        self.assertIn(f"--session-id={vendor_session}", argv)
        self.assertNotIn("claude", argv[:1])
        wire = json.loads(spawner.children[0].process.stdin.value)
        self.assertEqual(wire["message"]["content"][0]["text"], "do the work")
        captures = [item["provider_capture"] for item in self.records]
        self.assertEqual(
            [item["capture_kind"] for item in captures],
            [
                "user_prompt", "session_start", "visible_reasoning_summary", "assistant_delta",
                "assistant_delta", "assistant_message", "assistant_final",
            ],
        )
        self.assertEqual(
            [item["source_sequence"] for item in captures],
            list(range(1, len(captures) + 1)),
        )
        self.assertTrue(all(isinstance(item["payload"], bytes) for item in captures))
        self.assertTrue(all("payload" not in item["payload"] for item in self.records))
        delta_source_ids = [
            item["source_event_id"] for item in captures if item["capture_kind"] == "assistant_delta"
        ]
        self.assertEqual(len(delta_source_ids), len(set(delta_source_ids)))
        self.assertTrue(all(item.startswith("shared-parent:occurrence:") for item in delta_source_ids))
        self.assertIsNone(adapter.active_turn_id)
        self.assertIsNone(adapter._child)
        self.assertTrue(spawner.children[0].process.stdout.closed)
        self.assertTrue(spawner.children[0].process.stderr.closed)

    def test_attested_alias_keeps_selector_and_records_provider_resolved_model(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner, model="sonnet")
        vendor_session = adapter._vendor_session_id
        resolved = "claude-sonnet-4-20260701"
        spawner.outputs.append(_StaticOutput([
            _line({
                "type": "system",
                "subtype": "init",
                "session_id": vendor_session,
                "model": resolved,
            }),
            _line({
                "type": "result",
                "subtype": "success",
                "session_id": vendor_session,
                "result": "done",
            }),
        ]))

        result = adapter.run_turn("resolve the alias")

        self.assertEqual(result.status, "OK")
        argv = spawner.calls[0]["cmd"]
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(adapter.effective_profile["model"], "sonnet")
        self.assertEqual(adapter.effective_profile["model_selector"], "sonnet")
        self.assertEqual(adapter.effective_profile["resolved_model"], resolved)
        session_start = next(
            item for item in self.records
            if item["provider_capture"]["capture_kind"] == "session_start"
        )
        self.assertEqual(session_start["payload"]["model_selector"], "sonnet")
        self.assertEqual(session_start["payload"]["resolved_model"], resolved)
        self.assertEqual(
            json.loads(session_start["provider_capture"]["payload"])["model"],
            resolved,
        )
        self.assertNotIn(
            "gap",
            [item["provider_capture"]["capture_kind"] for item in self.records],
        )

    def test_second_turn_uses_exact_resume_argument(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        vendor_session = adapter._vendor_session_id
        for final in ("one", "two"):
            spawner.outputs.append(_StaticOutput([
                _line({"type": "result", "subtype": "success", "session_id": vendor_session, "result": final}),
            ]))
            self.assertEqual(adapter.run_turn(final).status, "OK")
        self.assertIn(f"--session-id={vendor_session}", spawner.calls[0]["cmd"])
        self.assertIn(f"--resume={vendor_session}", spawner.calls[1]["cmd"])
        self.assertEqual(spawner.calls[1]["cmd"][: len(self.command)], self.command)

    def test_cancel_preserves_already_captured_partial_and_cleans_child(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        vendor_session = adapter._vendor_session_id
        blocking = _BlockingOutput(_line({
            "type": "stream_event",
            "session_id": vendor_session,
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "partial"}},
        }))
        spawner.outputs.append(blocking)
        box: dict[str, Any] = {}
        thread = threading.Thread(target=lambda: box.setdefault("result", adapter.run_turn("cancel me")))
        thread.start()
        for _ in range(1000):
            if adapter.active_turn_id is not None and len(self.records) >= 2:
                break
            threading.Event().wait(0.001)
        interrupted = adapter.interrupt()
        thread.join(5)

        self.assertFalse(thread.is_alive())
        self.assertEqual(interrupted["status"], "OK")
        self.assertEqual(box["result"].status, "CANCELED")
        self.assertEqual(box["result"].partial_text, "partial")
        self.assertTrue(spawner.children[0].killed)
        self.assertIsNone(adapter._child)
        gaps = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "gap"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(json.loads(gaps[0]["payload"])["reason"], "turn_interrupted_before_terminal")

    def test_stdout_eof_before_terminal_records_one_gap(self) -> None:
        spawner = _Spawner([_StaticOutput([])])
        adapter = self.adapter(spawner)

        result = adapter.run_turn("end early")

        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.error_code, claude_cli.CLAUDE_CLI_CHILD_EXITED)
        gaps = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "gap"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(json.loads(gaps[0]["payload"])["reason"], "stdout_ended_before_terminal")

    def test_malformed_and_oversized_output_fail_closed_after_durable_capture(self) -> None:
        malformed_spawner = _Spawner([_StaticOutput(["{not-json}\n"])])
        malformed = self.adapter(malformed_spawner)
        result = malformed.run_turn("malformed")
        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_PROTOCOL)
        self.assertTrue(result.fatal)
        malformed_capture = next(
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "error"
        )
        self.assertEqual(malformed_capture["capture_kind"], "error")
        self.assertEqual(malformed_capture["payload"], b"{not-json}\n")
        self.assertEqual(
            sum(item["provider_capture"]["capture_kind"] == "gap" for item in self.records),
            1,
        )

        self.records.clear()
        oversized_raw = b"x" * (claude_cli.MAX_LINE_BYTES + 1)
        oversized_spawner = _Spawner([_BinaryOutput(oversized_raw)])
        oversized = self.adapter(oversized_spawner)
        result = oversized.run_turn("oversized")
        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_OVERSIZE)
        oversized_occurrence = next(
            item for item in self.records
            if item["provider_capture"]["payload"] == oversized_raw
        )
        gap = next(
            item for item in self.records
            if item["provider_capture"]["capture_kind"] == "gap"
        )
        self.assertEqual(oversized_occurrence["provider_capture"]["capture_kind"], "error")
        self.assertLess(self.records.index(oversized_occurrence), self.records.index(gap))
        self.assertEqual(
            json.loads(gap["provider_capture"]["payload"])["reason"],
            "line_limit_exceeded",
        )
