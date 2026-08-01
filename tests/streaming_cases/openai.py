"""Static test mixins for streaming."""

from __future__ import annotations

from tests._streaming_target_support import (
    KaizenDenied,
    OpenAICompatClient,
    _Body,
    _Lines,
    io,
    json,
    mock,
    urllib,
)
class OpenAIStreamingTestPart1:
    def _chat(self, lines: list[bytes]):
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        deltas: list[str] = []
        with mock.patch("urllib.request.urlopen", return_value=_Lines(lines)):
            result = client.chat_stream([{"role": "user", "content": "x"}], "m", deltas.append)
        return result, deltas

    def test_openai_sse_is_ordered_and_aggregated(self) -> None:
        result, deltas = self._chat([
            b': keepalive\n',
            b'data: {"model":"m","choices":[{"delta":{"content":"Hel"}}]}\n',
            b'data: {"choices":[{"delta":{"content":"lo"}}],"usage":{"output_tokens":2}}\n',
            b'data: [DONE]\n',
        ])
        self.assertEqual(deltas, ["Hel", "lo"])
        self.assertEqual(result, {"text": "Hello", "usage": {"output_tokens": 2}, "model": "m"})

    def test_qwen_stream_preserves_thinking_and_fragmented_native_tool_call(self) -> None:
        events = [
            {"model": "m", "choices": [{"delta": {"reasoning": "inspect"}}]},
            {"choices": [{"delta": {"tool_calls": [{
                "index": 0, "id": "call-1", "type": "function",
                "function": {"name": "kaizen_read_", "arguments": '{"path":'},
            }]}}]},
            {"choices": [{"delta": {"tool_calls": [{
                "index": 0, "function": {"name": "file", "arguments": '"README.md"}'},
            }]}}]},
        ]
        lines = [f"data: {json.dumps(event)}\n".encode("utf-8") for event in events]
        lines.append(b"data: [DONE]\n")
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        with mock.patch("urllib.request.urlopen", return_value=_Lines(lines)):
            result = client.chat_stream(
                [{"role": "user", "content": "x"}],
                "m",
                lambda _fragment: None,
                tools=[{"type": "function"}],
            )
        self.assertEqual(result["text"], "")
        self.assertEqual(result["thinking"], "inspect")
        self.assertEqual(result["tool_calls"], [{
            "id": "call-1", "type": "function",
            "function": {"name": "kaizen_read_file", "arguments": '{"path":"README.md"}'},
        }])

    def test_every_exact_stream_line_commits_before_extraction_or_delta(self) -> None:
        lines = [
            b": keepalive\n",
            b'data: {"model":"m","choices":[{"delta":{"reasoning":"inspect","tool_calls":[{"id":"1"}]}}]}\n',
            b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n',
            b"data: [DONE]\n",
        ]
        wire: list[tuple[str, bytes]] = []
        deltas: list[str] = []

        def observe(kind: str, payload: bytes) -> None:
            wire.append((kind, payload))

        def emit(fragment: str) -> None:
            self.assertEqual([payload for _, payload in wire], lines[:3])
            deltas.append(fragment)

        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        with mock.patch("urllib.request.urlopen", return_value=_Lines(lines)):
            result = client.chat_stream(
                [{"role": "user", "content": "x"}],
                "m",
                emit,
                _kaizen_wire_observer=observe,
            )
        self.assertEqual(result["text"], "ok")
        self.assertEqual(deltas, ["ok"])
        self.assertEqual(wire, [("stream_line", line) for line in lines])
        self.assertIn(b'"reasoning":"inspect"', wire[1][1])
        self.assertIn(b'"tool_calls"', wire[1][1])
        self.assertIn(b'"finish_reason":"stop"', wire[2][1])

    def test_zero_byte_stream_commits_empty_response_before_existing_denial(self) -> None:
        observed: list[tuple[str, bytes]] = []
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        with mock.patch("urllib.request.urlopen", return_value=_Lines([])), self.assertRaises(
            KaizenDenied,
        ) as caught:
            client.chat_stream(
                [{"role": "user", "content": "x"}],
                "m",
                lambda _text: self.fail("an empty stream cannot emit a delta"),
                _kaizen_wire_observer=lambda kind, raw: observed.append((kind, raw)),
            )
        self.assertEqual(observed, [("response", b"")])
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_MALFORMED")

    def test_zero_byte_stream_observer_failure_wins_over_empty_stream_denial(self) -> None:
        class PersistenceFailure(RuntimeError):
            pass

        def fail_observer(kind: str, raw: bytes) -> None:
            self.assertEqual((kind, raw), ("response", b""))
            raise PersistenceFailure("turso unavailable")

        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        with mock.patch("urllib.request.urlopen", return_value=_Lines([])), self.assertRaisesRegex(
            PersistenceFailure,
            "turso unavailable",
        ):
            client.chat_stream(
                [{"role": "user", "content": "x"}],
                "m",
                lambda _text: self.fail("an empty stream cannot emit a delta"),
                _kaizen_wire_observer=fail_observer,
            )

    def test_every_present_stream_model_must_be_the_exact_selected_string(self) -> None:
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        for lines in (
            [
                b'data: {"model":"other","choices":[{"delta":{"content":"wrong"}}]}\n',
                b'data: {"model":"m","choices":[{"delta":{"content":"masked"}}]}\n',
            ],
            [b'data: {"model":null,"choices":[{"delta":{"content":"wrong"}}]}\n'],
        ):
            deltas: list[str] = []
            with self.subTest(lines=lines), mock.patch("urllib.request.urlopen", return_value=_Lines(lines)):
                with self.assertRaises(KaizenDenied) as caught:
                    client.chat_stream([{"role": "user", "content": "x"}], "m", deltas.append)
                self.assertEqual(caught.exception.code, "DENIED_MODEL_MISMATCH")
                self.assertEqual(deltas, [])

    def test_empty_data_heartbeat_is_ignored(self) -> None:
        result, deltas = self._chat([
            b"data:\n",
            b'data: {"choices":[{"delta":{"content":"ok"}}]}\n',
            b"data: [DONE]\n",
        ])
        self.assertEqual(result["text"], "ok")
        self.assertEqual(deltas, ["ok"])

    def test_bom_is_accepted_only_on_the_first_stream_line(self) -> None:
        result, _ = self._chat([
            b'\xef\xbb\xbfdata: {"choices":[{"delta":{"content":"ok"}}]}\n',
            b"data: [DONE]\n",
        ])
        self.assertEqual(result["text"], "ok")
        with self.assertRaises(KaizenDenied) as caught:
            self._chat([
                b": heartbeat\n",
                b'\xef\xbb\xbfdata: {"choices":[{"delta":{"content":"bad"}}]}\n',
            ])
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_MALFORMED")

    def test_multiple_stream_choices_are_denied(self) -> None:
        with self.assertRaises(KaizenDenied) as caught:
            self._chat([b'data: {"choices":[{"delta":{}},{"delta":{}}]}\n'])
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_MALFORMED")

    def test_buffered_chat_forces_nonstream_and_rejects_multiple_choices(self) -> None:
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        client._post = mock.Mock(return_value={"choices": [{"message": {"content": "ok"}}]})
        self.assertEqual(client.chat([], "m", stream=True)["text"], "ok")
        self.assertFalse(client._post.call_args.args[1]["stream"])
        client._post.return_value = {"choices": [{"message": {}}, {"message": {}}]}
        with self.assertRaises(KaizenDenied) as caught:
            client.chat([], "m")
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_MALFORMED")

    def test_buffered_chat_rejects_a_present_null_model_before_content(self) -> None:
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        client._post = mock.Mock(return_value={
            "model": None,
            "choices": [{"message": {"content": "must not be accepted"}}],
        })
        with self.assertRaises(KaizenDenied) as caught:
            client.chat([], "m")
        self.assertEqual(caught.exception.code, "DENIED_MODEL_MISMATCH")

    def test_ollama_jsonl_and_one_shot_fallback(self) -> None:
        result, deltas = self._chat([
            b'{"model":"m","message":{"content":"one"},"done":false}\n',
            b'{"message":{"content":" two"},"done":true}\n',
        ])
        self.assertEqual(result["text"], "one two")
        self.assertEqual(deltas, ["one", " two"])

        result, deltas = self._chat([
            b'{"choices":[{"message":{"content":"complete"}}],"model":"m"}\n',
        ])
        self.assertEqual(result["text"], "complete")
        self.assertEqual(deltas, ["complete"])

    def test_callback_failure_propagates_and_stops_transport(self) -> None:
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        with mock.patch("urllib.request.urlopen", return_value=_Lines([
            b'data: {"choices":[{"delta":{"content":"ok"}}]}\n', b'data: [DONE]\n',
        ])):
            with self.assertRaisesRegex(RuntimeError, "sink"):
                client.chat_stream(
                    [{"role": "user", "content": "x"}], "m",
                    lambda _text: (_ for _ in ()).throw(RuntimeError("sink")),
                )

    def test_malformed_json_and_utf8_fail_closed(self) -> None:
        for line in (b"data: {bad}\n", b"data: \xff\n"):
            wire: list[tuple[str, bytes]] = []
            client = OpenAICompatClient("http://127.0.0.1:1/v1")
            with self.subTest(line=line), mock.patch(
                "urllib.request.urlopen", return_value=_Lines([line]),
            ), self.assertRaises(KaizenDenied) as caught:
                client.chat_stream(
                    [{"role": "user", "content": "x"}],
                    "m",
                    lambda _text: None,
                    _kaizen_wire_observer=lambda kind, raw: wire.append((kind, raw)),
                )
            self.assertEqual(caught.exception.code, "DENIED_BACKEND_MALFORMED")
            self.assertEqual(wire, [("stream_line", line)])

    def test_overlong_stream_line_fails_closed(self) -> None:
        wire: list[tuple[str, bytes]] = []
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        overlong = b"x" * (OpenAICompatClient._STREAM_LINE_MAX_BYTES + 1)
        with mock.patch("urllib.request.urlopen", return_value=_Lines([
            overlong,
        ])), self.assertRaises(KaizenDenied) as caught:
            client.chat_stream(
                [{"role": "user", "content": "x"}],
                "m",
                lambda _text: None,
                _kaizen_wire_observer=lambda kind, raw: wire.append((kind, raw)),
            )
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_MALFORMED")
        self.assertEqual(wire[0], ("http_error", overlong))
        self.assertEqual(wire[1][0], "capture_gap")
        gap = json.loads(wire[1][1])
        self.assertEqual(gap["capture_gap"]["reason"], "stream_line_limit_exceeded")

    def test_overlong_stream_line_persistence_failure_prevents_gap_and_delta(self) -> None:
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        overlong = b"x" * (OpenAICompatClient._STREAM_LINE_MAX_BYTES + 1)
        observed: list[tuple[str, bytes]] = []
        deltas: list[str] = []

        def fail(kind: str, raw: bytes) -> None:
            observed.append((kind, raw))
            if kind == "http_error":
                raise RuntimeError("fixture persistence failure")

        with mock.patch(
            "urllib.request.urlopen",
            return_value=_Lines([overlong]),
        ), self.assertRaisesRegex(RuntimeError, "fixture persistence failure"):
            client.chat_stream(
                [{"role": "user", "content": "x"}],
                "m",
                deltas.append,
                _kaizen_wire_observer=fail,
            )

        self.assertEqual(observed, [("http_error", overlong)])
        self.assertEqual(deltas, [])

    def test_nonstream_and_http_error_bodies_are_observed_exactly(self) -> None:
        response = (
            b'{"model":"m","choices":[{"message":{"content":"ok","thinking":"why",'
            b'"tool_calls":[{"id":"call"}]}}],"usage":{"output_tokens":1}}'
        )
        observed: list[tuple[str, bytes]] = []
        client = OpenAICompatClient("http://127.0.0.1:1/v1")
        with mock.patch("urllib.request.urlopen", return_value=_Body(response)):
            result = client.chat(
                [{"role": "user", "content": "x"}],
                "m",
                _kaizen_wire_observer=lambda kind, raw: observed.append((kind, raw)),
            )
        self.assertEqual(result["text"], "ok")
        self.assertEqual(observed, [("response", response)])

        error_body = b'{"error":"model unavailable","reasoning":"retained"}'
        http_error = urllib.error.HTTPError(
            "http://127.0.0.1:1/v1/chat/completions",
            404,
            "missing",
            {},
            io.BytesIO(error_body),
        )
        observed.clear()
        with mock.patch("urllib.request.urlopen", side_effect=http_error), self.assertRaises(
            KaizenDenied,
        ) as caught:
            client.chat(
                [{"role": "user", "content": "x"}],
                "m",
                _kaizen_wire_observer=lambda kind, raw: observed.append((kind, raw)),
            )
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_HTTP")
        self.assertEqual(observed, [("http_error", error_body)])

        missing_body = urllib.error.HTTPError(
            "http://127.0.0.1:1/v1/chat/completions",
            503,
            "missing",
            {},
            None,
        )
        observed.clear()
        with mock.patch("urllib.request.urlopen", side_effect=missing_body), mock.patch(
            "kaizen_components.backends.http_retry._effective_retry_delays",
            return_value=(),
        ), self.assertRaises(KaizenDenied):
            client.chat(
                [{"role": "user", "content": "x"}],
                "m",
                _kaizen_wire_observer=lambda kind, raw: observed.append((kind, raw)),
            )
        self.assertEqual(observed[0][0], "capture_gap")
        self.assertEqual(
            json.loads(observed[0][1])["capture_gap"]["reason"],
            "http_error_body_missing",
        )
