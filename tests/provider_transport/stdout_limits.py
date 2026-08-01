"""Static test mixins for provider_transport_adapters."""

from __future__ import annotations

from tests.provider_transport.support import (
    _BinaryOutput,
    _FakeChild,
    _ReadFailure,
    _Spawner,
    _StaticOutput,
    _line,
    claude_cli,
    json,
    mock,
)
class ClaudeCliAdapterTestsPart2:

    def test_stdout_cumulative_limit_retains_crossing_line_without_releasing_delta(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        first = _line({"type": "system", "subtype": "progress"}).encode("utf-8")
        crossing = _line({
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "delta": {"type": "text_delta", "text": "must not release"},
            },
        }).encode("utf-8")
        spawner.outputs.append(_BinaryOutput(first + crossing))
        deltas: list[dict[str, Any]] = []
        adapter.on_delta(deltas.append)

        with mock.patch(
            "kaizen_components.orchestration.adapters.claude_cli_runtime.stream.MAX_TURN_PAYLOAD_BYTES",
            len(first),
        ):
            result = adapter.run_turn("cross the cumulative bound")

        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_OVERSIZE)
        crossing_occurrences = [
            item for item in self.records
            if item["provider_capture"]["payload"] == crossing
        ]
        self.assertEqual(len(crossing_occurrences), 1)
        self.assertEqual(
            crossing_occurrences[0]["provider_capture"]["capture_kind"],
            "error",
        )
        gap = next(
            item for item in self.records
            if item["provider_capture"]["capture_kind"] == "gap"
        )
        self.assertLess(self.records.index(crossing_occurrences[0]), self.records.index(gap))
        self.assertEqual(
            json.loads(gap["provider_capture"]["payload"])["reason"],
            "turn_payload_limit_exceeded",
        )
        self.assertEqual(deltas, [])

    def test_stdout_limits_after_terminal_still_retain_bytes_and_emit_gap(self) -> None:
        cases = (
            (
                "line",
                b"x" * (claude_cli.MAX_LINE_BYTES + 1),
                claude_cli.MAX_TURN_PAYLOAD_BYTES,
                "line_limit_exceeded",
            ),
            (
                "cumulative",
                b"next\n",
                None,
                "turn_payload_limit_exceeded",
            ),
        )
        for name, crossing, payload_limit, reason in cases:
            with self.subTest(name=name):
                self.records.clear()
                spawner = _Spawner([])
                adapter = self.adapter(spawner)
                terminal = _line({
                    "type": "result",
                    "subtype": "success",
                    "session_id": adapter._vendor_session_id,
                    "result": "done",
                }).encode("utf-8")
                spawner.outputs.append(_BinaryOutput(terminal + crossing))
                effective_payload_limit = (
                    len(terminal) if payload_limit is None else payload_limit
                )

                with mock.patch(
                    "kaizen_components.orchestration.adapters.claude_cli_runtime.stream.MAX_TURN_PAYLOAD_BYTES",
                    effective_payload_limit,
                ):
                    result = adapter.run_turn("terminal then overflow")

                self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_OVERSIZE)
                occurrence = next(
                    item for item in self.records
                    if item["provider_capture"]["payload"] == crossing
                )
                gap = next(
                    item for item in self.records
                    if item["provider_capture"]["capture_kind"] == "gap"
                )
                self.assertEqual(occurrence["provider_capture"]["capture_kind"], "error")
                self.assertLess(self.records.index(occurrence), self.records.index(gap))
                self.assertEqual(
                    json.loads(gap["provider_capture"]["payload"])["reason"],
                    reason,
                )

    def test_stderr_limits_retain_crossing_bytes_before_gap_even_after_terminal(self) -> None:
        cases = (
            ("line", b"12345", 4, claude_cli.MAX_STDERR_PAYLOAD_BYTES, "stderr_line_limit_exceeded"),
            ("cumulative", b"first\nsecond\n", claude_cli.MAX_LINE_BYTES, 6, "stderr_payload_limit_exceeded"),
        )
        for name, payload, line_limit, payload_limit, reason in cases:
            with self.subTest(name=name):
                self.records.clear()
                adapter = self.adapter(_Spawner([]))
                child = _FakeChild(_StaticOutput([]))
                child.process.stderr = _BinaryOutput(payload)
                turn_id = f"stderr-{name}"
                adapter._terminal_turns.add(turn_id)
                errors: list[claude_cli.ClaudeCliAdapterError] = []

                with mock.patch(
                    "kaizen_components.orchestration.adapters.claude_cli_runtime.session.MAX_LINE_BYTES",
                    line_limit,
                ), mock.patch(
                            "kaizen_components.orchestration.adapters.claude_cli_runtime.session.MAX_STDERR_PAYLOAD_BYTES",
                            payload_limit,
                        ):
                    adapter._drain_stderr(child, turn_id, errors)

                crossing = payload if name == "line" else b"second\n"
                occurrence = next(
                    item for item in self.records
                    if item["provider_capture"]["payload"] == crossing
                )
                gap = next(
                    item for item in self.records
                    if item["provider_capture"]["capture_kind"] == "gap"
                )
                self.assertEqual(occurrence["provider_capture"]["capture_kind"], "error")
                self.assertLess(self.records.index(occurrence), self.records.index(gap))
                self.assertEqual(
                    json.loads(gap["provider_capture"]["payload"])["reason"],
                    reason,
                )
                self.assertEqual([error.code for error in errors], [claude_cli.DENIED_WORKER_OVERSIZE])
                self.assertTrue(child.killed)

    def test_stderr_limit_capture_persistence_failure_is_not_downgraded(self) -> None:
        raw = b"12345"
        attempts: list[dict[str, Any]] = []
        adapter = self.adapter(_Spawner([]))
        child = _FakeChild(_StaticOutput([]))
        child.process.stderr = _BinaryOutput(raw)
        errors: list[claude_cli.ClaudeCliAdapterError] = []

        def fail(event: dict[str, Any]) -> None:
            attempts.append(event)
            if event["provider_capture"]["payload"] == raw:
                raise RuntimeError("fixture stderr persistence failure")

        adapter._recorder = fail
        with mock.patch(
            "kaizen_components.orchestration.adapters.claude_cli_runtime.stream.MAX_LINE_BYTES",
            len(raw) - 1,
        ):
            adapter._drain_stderr(child, "stderr-persistence", errors)

        self.assertEqual([error.code for error in errors], [claude_cli.DENIED_PROVIDER_IO_PERSISTENCE])
        self.assertEqual(
            [item["provider_capture"]["payload"] for item in attempts],
            [raw],
        )
        self.assertTrue(child.killed)

    def test_limit_capture_persistence_failure_wins_and_prevents_success_claim(self) -> None:
        raw = b"12345"
        for failure_point in ("occurrence", "gap"):
            with self.subTest(failure_point=failure_point):
                attempts: list[dict[str, Any]] = []
                spawner = _Spawner([_BinaryOutput(raw)])
                adapter = self.adapter(spawner)

                def recorder(event: dict[str, Any]) -> None:
                    attempts.append(event)
                    capture = event["provider_capture"]
                    if failure_point == "occurrence" and capture["payload"] == raw:
                        raise RuntimeError("fixture retained-byte persistence failure")
                    if failure_point == "gap" and capture["capture_kind"] == "gap":
                        raise RuntimeError("fixture gap persistence failure")

                adapter._recorder = recorder
                with mock.patch(
                    "kaizen_components.orchestration.adapters.claude_cli_runtime.stream.MAX_LINE_BYTES",
                    len(raw) - 1,
                ):
                    result = adapter.run_turn("persistence must win")

                self.assertEqual(result.error_code, claude_cli.DENIED_PROVIDER_IO_PERSISTENCE)
                retained = [
                    item for item in attempts
                    if item["provider_capture"]["payload"] == raw
                ]
                self.assertEqual(len(retained), 1)
                gaps = [
                    item for item in attempts
                    if item["provider_capture"]["capture_kind"] == "gap"
                ]
                self.assertEqual(len(gaps), 0 if failure_point == "occurrence" else 1)
                if gaps:
                    self.assertLess(attempts.index(retained[0]), attempts.index(gaps[0]))

    def test_binary_read_preserves_invalid_utf8_provider_bytes(self) -> None:
        raw = b'{"type":"error","error":"bad-utf8-\xff"}\n'
        spawner = _Spawner([_BinaryOutput(raw)])
        adapter = self.adapter(spawner)

        result = adapter.run_turn("preserve exact bytes")

        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_PROTOCOL)
        error_capture = next(
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "error"
        )
        self.assertEqual(error_capture["payload"], raw)

    def test_parseable_semantic_shape_error_is_captured_once_before_denial(self) -> None:
        raw = (
            json.dumps(
                {
                    "type": "stream_event",
                    "event": {
                        "type": "content_block_delta",
                        "delta": {"type": "text_delta", "text": 7},
                    },
                },
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        adapter = self.adapter(_Spawner([_BinaryOutput(raw)]))

        result = adapter.run_turn("capture before validation")

        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_PROTOCOL)
        occurrences = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["payload"] == raw
        ]
        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0]["capture_kind"], "error")
        self.assertLess(
            self.records.index(next(item for item in self.records if item["provider_capture"]["payload"] == raw)),
            self.records.index(next(
                item for item in self.records
                if item["provider_capture"]["capture_kind"] == "gap"
            )),
        )

    def test_invalid_optional_metadata_cannot_veto_exact_raw_capture(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        raw = (
            json.dumps(
                {
                    "type": "result",
                    "subtype": "success",
                    "session_id": adapter._vendor_session_id,
                    "result": "done",
                    "id": "\ud800",
                    "timestamp": "invalid\u0000timestamp",
                },
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        spawner.outputs.append(_BinaryOutput(raw))

        result = adapter.run_turn("omit invalid metadata")

        self.assertEqual(result.status, "OK")
        occurrences = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["payload"] == raw
        ]
        self.assertEqual(len(occurrences), 1)
        self.assertNotIn("source_event_id", occurrences[0])
        self.assertNotIn("source_timestamp", occurrences[0])

    def test_assistant_reasoning_frame_has_one_exact_raw_capture(self) -> None:
        spawner = _Spawner([])
        adapter = self.adapter(spawner)
        assistant_raw = (
            json.dumps(
                {
                    "type": "assistant",
                    "session_id": adapter._vendor_session_id,
                    "message": {
                        "id": "reasoning-message",
                        "content": [
                            {"type": "thinking", "thinking": "first reason"},
                            {"type": "reasoning", "text": "second reason"},
                            {"type": "text", "text": "visible answer"},
                        ],
                    },
                },
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        result_raw = (
            json.dumps(
                {
                    "type": "result",
                    "subtype": "success",
                    "session_id": adapter._vendor_session_id,
                    "result": "done",
                },
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        spawner.outputs.append(_BinaryOutput(assistant_raw + result_raw))

        result = adapter.run_turn("capture reasoning once")

        self.assertEqual(result.status, "OK")
        occurrences = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["payload"] == assistant_raw
        ]
        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0]["capture_kind"], "assistant_message")

    def test_tool_or_approval_control_is_captured_then_denied(self) -> None:
        spawner = _Spawner([_StaticOutput([_line({
            "type": "control_request", "request_id": "approval-1", "request": {"subtype": "can_use_tool"},
        })])])
        adapter = self.adapter(spawner)
        result = adapter.run_turn("request a tool")
        self.assertEqual(result.error_code, claude_cli.DENIED_TOOL_UNSUPPORTED)
        self.assertIn(
            "approval_request",
            [item["provider_capture"]["capture_kind"] for item in self.records],
        )

    def test_provider_error_is_captured_and_returned_fail_closed(self) -> None:
        spawner = _Spawner([_StaticOutput([_line({
            "type": "error", "error": "provider unavailable", "error_code": "PROVIDER_UNAVAILABLE",
        })])])
        adapter = self.adapter(spawner)

        result = adapter.run_turn("fail visibly")

        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_PROTOCOL)
        self.assertTrue(result.fatal)
        provider_error = next(
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "error"
        )
        self.assertEqual(provider_error["display_text"], "provider unavailable")

    def test_stderr_flood_is_drained_and_captured_without_entering_t6_payload(self) -> None:
        stderr = [f"warning-{index:04d}:" + ("x" * 128) + "\n" for index in range(500)]
        spawner = _Spawner([], [stderr])
        adapter = self.adapter(spawner)
        vendor_session = adapter._vendor_session_id
        spawner.outputs.append(_StaticOutput([
            _line({"type": "result", "subtype": "success", "session_id": vendor_session, "result": "done"}),
        ]))

        result = adapter.run_turn("drain stderr")

        self.assertEqual(result.status, "OK")
        stderr_events = [item for item in self.records if item["summary"] == "Claude CLI stderr"]
        self.assertEqual(len(stderr_events), 500)
        self.assertEqual(
            stderr_events[0]["provider_capture"]["payload"],
            stderr[0].encode("utf-8"),
        )
        self.assertTrue(all("payload" not in item["payload"] for item in stderr_events))

    def test_stderr_read_failure_records_gap_and_fails_closed(self) -> None:
        spawner = _Spawner([_StaticOutput([
            _line({"type": "result", "subtype": "success", "result": "must not succeed"}),
        ])])

        def broken_stderr_spawn(cmd: list[str], **kwargs: Any) -> _FakeChild:
            child = spawner(cmd, **kwargs)
            child.process.stderr = _ReadFailure()
            return child

        adapter = self.adapter(broken_stderr_spawn)  # type: ignore[arg-type]

        result = adapter.run_turn("capture every visible occurrence")

        self.assertEqual(result.error_code, claude_cli.DENIED_WORKER_PROTOCOL)
        self.assertTrue(result.fatal)
        self.assertTrue(spawner.children[0].killed)
        gaps = [
            item["provider_capture"] for item in self.records
            if item["provider_capture"]["capture_kind"] == "gap"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(json.loads(gaps[0]["payload"])["reason"], "stderr_read_failed")
