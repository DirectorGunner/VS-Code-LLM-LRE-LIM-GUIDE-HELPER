"""Static test mixins for streaming."""

from __future__ import annotations

from tests._streaming_target_support import (
    DELTA_BATCH_MAX_BYTES,
    DELTA_RING_MAX_BYTES,
    DELTA_RING_MAX_CHUNKS,
    DeltaRing,
    DrivenSession,
    KaizenDenied,
    LocalLLMAdapter,
    OpenAICompatClient,
    STREAM_FRAME_CHECKPOINT,
    _CadenceStop,
    _FinalDeltaExtractor,
    _ScriptedSSEServer,
    _sse_headers,
    json,
    mock,
    policy,
    threading,
    time,
)
class LocalFinalStreamingTestPart1:
    def test_lexer_suppresses_tool_json_and_decodes_split_escapes(self) -> None:
        tool = _FinalDeltaExtractor()
        self.assertEqual(tool.feed('{"tool":"write_file","args":{"content":"secret"}}'), "")

        answer = 'line one\nquote: "x" and emoji \U0001f600'
        encoded = json.dumps({"final": answer}, ensure_ascii=True)
        final = _FinalDeltaExtractor()
        self.assertEqual("".join(final.feed(char) for char in encoded), answer)

    def test_adapter_emits_only_final_text_with_stable_turn_id(self) -> None:
        replies = [
            json.dumps({"tool": "unknown", "args": {"context": "must-not-stream"}}),
            json.dumps({"final": 'hello\n"world" \U0001f600'}, ensure_ascii=True),
        ]
        state = {"index": 0}

        def provider(_messages, **_opts):
            raise AssertionError("buffered provider path must not run")

        def stream(_messages, on_delta, **_opts):
            text = replies[state["index"]]
            state["index"] += 1
            for char in text:
                on_delta(char)
            return {"text": text}

        provider.stream_chat = stream  # type: ignore[attr-defined]
        ids = iter(("turn-one",))
        adapter = LocalLLMAdapter(
            policy.PolicyEngine([], [], []), chat_provider=provider,
            id_factory=lambda _prefix: next(ids), logger=lambda _message: None,
        )
        adapter.start_session()
        deltas: list[dict[str, str]] = []
        adapter.on_delta(deltas.append)
        result = adapter.start_turn("answer")
        self.assertEqual(result["status"], "OK")
        self.assertEqual("".join(item["text"] for item in deltas), 'hello\n"world" \U0001f600')
        self.assertEqual({item["turn_id"] for item in deltas}, {"turn-one"})
        self.assertNotIn("must-not-stream", "".join(item["text"] for item in deltas))

    def test_interrupt_stops_a_reasoning_only_stream_on_its_next_frame(self) -> None:
        """A received reasoning frame checks cancellation without becoming a visible text delta."""

        class ReasoningFrames:
            def __init__(self) -> None:
                self.first = threading.Event()
                self.release_next = threading.Event()
                self.read_count = 0
                self.closed = False

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.closed = True
                return False

            def readline(self, _limit: int) -> bytes:
                self.read_count += 1
                if self.read_count == 1:
                    self.first.set()
                    return b'data: {"model":"m","choices":[{"delta":{"reasoning":"thinking"}}]}\n'
                if self.read_count == 2:
                    self.release_next.wait(3.0)
                    return b'data: {"model":"m","choices":[{"delta":{"reasoning":"still thinking"}}]}\n'
                return b'data: {"model":"m","choices":[{"delta":{"content":"{\\"final\\":\\"late\\"}"}}]}\n'

        response = ReasoningFrames()
        client = OpenAICompatClient("http://127.0.0.1:1/v1")

        def provider(_messages, **_opts):
            raise AssertionError("buffered provider path must not run")

        def stream(messages, on_delta, **opts):
            return client.chat_stream(messages, "m", on_delta, **opts)

        provider.stream_chat = stream  # type: ignore[attr-defined]
        adapter = LocalLLMAdapter(
            policy.PolicyEngine([], [], []), chat_provider=provider,
            id_factory=lambda _prefix: "reasoning-turn", logger=lambda _message: None,
        )
        adapter.start_session()
        deltas: list[dict[str, str]] = []
        adapter.on_delta(deltas.append)
        result: dict[str, object] = {}
        worker = threading.Thread(target=lambda: result.update(adapter.start_turn("stop me")), daemon=True)
        with mock.patch("urllib.request.urlopen", return_value=response):
            worker.start()
            self.assertTrue(response.first.wait(3.0), "the reasoning stream never started")
            interrupted = adapter.interrupt()
            response.release_next.set()
            worker.join(1.0)

        self.assertFalse(worker.is_alive(), "Stop did not terminate at the next reasoning frame")
        self.assertEqual(interrupted["status"], "OK")
        self.assertEqual(result["status"], "CANCELED")
        self.assertEqual(response.read_count, 2, "the post-interrupt final frame must not be consumed")
        self.assertTrue(response.closed)
        self.assertEqual(deltas, [], "reasoning-only frames must never become visible deltas")

    def test_malformed_partial_has_terminal_failure_not_tool_metadata(self) -> None:
        raw = '{"final":"partial'

        def provider(_messages):
            return {"text": raw}

        def stream(_messages, on_delta):
            on_delta(raw)
            return {"text": raw}

        provider.stream_chat = stream  # type: ignore[attr-defined]
        adapter = LocalLLMAdapter(
            policy.PolicyEngine([], [], []), chat_provider=provider, max_turns=1,
            id_factory=lambda _prefix: "turn-failed", logger=lambda _message: None,
        )
        adapter.start_session()
        deltas: list[dict[str, str]] = []
        adapter.on_delta(deltas.append)
        result = adapter.start_turn("x")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual("".join(item["text"] for item in deltas), "partial")

class SilentTransportCancellationTestPart1:

    def _serve(self, script) -> _ScriptedSSEServer:
        server = _ScriptedSSEServer(script)
        self.addCleanup(server.close)
        return server

    def _run_stream(self, client, on_delta):
        """Run chat_stream on a worker thread; return (thread, holder) with error/elapsed-from-start."""
        holder: dict[str, object] = {}

        def work() -> None:
            try:
                holder["result"] = client.chat_stream([{"role": "user", "content": "x"}], "m", on_delta)
            except Exception as error:  # noqa: BLE001 -- the test asserts the exact type
                holder["error"] = error
            holder["ended_at"] = time.monotonic()

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return thread, holder

    def test_checkpoint_cancels_pure_silence_within_the_poll_cadence(self) -> None:
        """A stop during TTFB silence (headers sent, zero body bytes) acts in ~one poll interval,
        not the 30s client timeout."""
        headers_sent = threading.Event()
        hold = threading.Event()
        self.addCleanup(hold.set)

        def script(handler) -> None:
            _sse_headers(handler)
            headers_sent.set()
            hold.wait(20.0)

        server = self._serve(script)
        stop = threading.Event()

        def on_delta(_fragment: str) -> None:
            self.fail("a silent stream can never emit a visible delta")

        def checkpoint() -> None:
            if stop.is_set():
                raise _CadenceStop()

        setattr(on_delta, STREAM_FRAME_CHECKPOINT, checkpoint)
        client = OpenAICompatClient(server.base_url, timeout=30.0)
        thread, holder = self._run_stream(client, on_delta)
        self.assertTrue(headers_sent.wait(5.0), "the scripted stream never opened")
        stop_at = time.monotonic()
        stop.set()
        thread.join(10.0)
        self.assertFalse(thread.is_alive(), "cancellation never interrupted the silent read")
        self.assertIsInstance(holder.get("error"), _CadenceStop)
        latency = float(holder["ended_at"]) - stop_at  # type: ignore[arg-type]
        self.assertLess(latency, 5.0, f"silent-stream cancel took {latency:.3f}s")

    def test_cancel_during_mid_stream_silence_keeps_received_deltas(self) -> None:
        frames_sent = threading.Event()
        hold = threading.Event()
        self.addCleanup(hold.set)

        def script(handler) -> None:
            _sse_headers(handler)
            handler.wfile.write(b'data: {"model":"m","choices":[{"delta":{"content":"a"}}]}\n')
            handler.wfile.write(b'data: {"choices":[{"delta":{"content":"b"}}]}\n')
            handler.wfile.flush()
            frames_sent.set()
            hold.wait(20.0)

        server = self._serve(script)
        stop = threading.Event()
        deltas: list[str] = []

        def on_delta(fragment: str) -> None:
            deltas.append(fragment)

        def checkpoint() -> None:
            if stop.is_set():
                raise _CadenceStop()

        setattr(on_delta, STREAM_FRAME_CHECKPOINT, checkpoint)
        client = OpenAICompatClient(server.base_url, timeout=30.0)
        thread, holder = self._run_stream(client, on_delta)
        self.assertTrue(frames_sent.wait(5.0))
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and len(deltas) < 2:
            time.sleep(0.01)
        self.assertEqual(deltas, ["a", "b"], "both visible deltas must arrive before the stop")
        stop_at = time.monotonic()
        stop.set()
        thread.join(10.0)
        self.assertFalse(thread.is_alive())
        self.assertIsInstance(holder.get("error"), _CadenceStop)
        latency = float(holder["ended_at"]) - stop_at  # type: ignore[arg-type]
        self.assertLess(latency, 5.0, f"mid-stream-silence cancel took {latency:.3f}s")

    def test_cadence_path_preserves_stream_framing_and_result(self) -> None:
        """Chunk boundaries mid-line, multiple lines per chunk, BOM, keepalives, and [DONE] all
        normalize identically through the carry-buffer read used for cancellation polling."""

        def script(handler) -> None:
            _sse_headers(handler)
            first = b'\xef\xbb\xbfdata: {"model":"m","choices":[{"delta":{"content":"He"}}]}\n'
            handler.wfile.write(first[:17])
            handler.wfile.flush()
            handler.wfile.write(first[17:])
            handler.wfile.flush()
            handler.wfile.write(
                b': keepalive\n'
                b'data: {"choices":[{"delta":{"content":"llo"}}],"usage":{"u":1}}\n'
                b'data: [DONE]\n',
            )
            handler.wfile.flush()

        server = self._serve(script)
        deltas: list[str] = []

        def on_delta(fragment: str) -> None:
            deltas.append(fragment)

        setattr(on_delta, STREAM_FRAME_CHECKPOINT, lambda: None)
        client = OpenAICompatClient(server.base_url, timeout=30.0)
        result = client.chat_stream([{"role": "user", "content": "x"}], "m", on_delta)
        self.assertEqual(result, {"text": "Hello", "usage": {"u": 1}, "model": "m"})
        self.assertEqual(deltas, ["He", "llo"])

    def test_silence_without_cancel_still_times_out_as_backend_unavailable(self) -> None:
        """The poll cadence must not extend or shortcut the client timeout when no stop arrives."""
        hold = threading.Event()
        self.addCleanup(hold.set)

        def script(handler) -> None:
            _sse_headers(handler)
            hold.wait(20.0)

        server = self._serve(script)
        polls: list[float] = []

        def on_delta(_fragment: str) -> None:
            self.fail("a silent stream can never emit a visible delta")

        setattr(on_delta, STREAM_FRAME_CHECKPOINT, lambda: polls.append(time.monotonic()))
        client = OpenAICompatClient(server.base_url, timeout=1.2)
        started = time.monotonic()
        with self.assertRaises(KaizenDenied) as caught:
            client.chat_stream([{"role": "user", "content": "x"}], "m", on_delta)
        elapsed = time.monotonic() - started
        self.assertEqual(caught.exception.code, "DENIED_BACKEND_UNAVAILABLE")
        self.assertGreaterEqual(elapsed, 1.0, "the client timeout must still bound consecutive silence")
        self.assertLess(elapsed, 10.0)
        self.assertGreaterEqual(len(polls), 1, "silence must poll the checkpoint on the bounded cadence")

class DeltaRingTestPart1:
    def test_monotonic_nonconsuming_reads_and_turn_correlation(self) -> None:
        ring = DeltaRing()
        ring.append("turn-a", "one")
        ring.append("turn-a", "two")
        first = ring.read(0)
        second = ring.read(0)
        self.assertEqual(first, second)
        self.assertEqual([item["seq"] for item in first[0]], [1, 2])
        self.assertEqual([item["text"] for item in first[0]], ["one", "two"])
        self.assertFalse(first[2])

    def test_count_drop_returns_no_incomplete_suffix(self) -> None:
        ring = DeltaRing()
        for _ in range(DELTA_RING_MAX_CHUNKS + 1):
            ring.append("turn", "x")
        deltas, cursor, dropped = ring.read(0)
        self.assertEqual(deltas, [])
        self.assertEqual(cursor, DELTA_RING_MAX_CHUNKS + 1)
        self.assertTrue(dropped)

    def test_byte_drop_returns_no_incomplete_suffix(self) -> None:
        ring = DeltaRing()
        chunk_bytes = 32 * 1024
        chunk_count = DELTA_RING_MAX_BYTES // chunk_bytes + 1
        for _ in range(chunk_count):
            ring.append("turn", "x" * chunk_bytes)
        deltas, cursor, dropped = ring.read(0)
        self.assertEqual(deltas, [])
        self.assertEqual(cursor, chunk_count)
        self.assertTrue(dropped)

    def test_unicode_split_and_pages_are_bounded(self) -> None:
        ring = DeltaRing()
        text = "\U0001f600" * 200_000
        ring.append("turn", text)
        deltas, cursor, dropped = ring.read(0)
        self.assertFalse(dropped)
        self.assertGreater(cursor, 0)
        wire = json.dumps({"deltas": deltas}, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        self.assertLessEqual(len(wire), DELTA_BATCH_MAX_BYTES)
        # Read every bounded page and prove UTF-8 splitting did not alter text.
        parts: list[str] = []
        cursor = 0
        while True:
            page, next_cursor, page_dropped = ring.read(cursor)
            self.assertFalse(page_dropped)
            parts.extend(item["text"] for item in page)
            if next_cursor == cursor:
                break
            cursor = next_cursor
        self.assertEqual("".join(parts), text)

    def test_driven_session_accepts_only_live_running_deltas(self) -> None:
        session = DrivenSession("s", "r", object(), "local_llm", 1.0, streaming=True)
        self.assertEqual(session.append_delta("turn", "before"), 0)
        self.assertIsNone(session.begin_turn())
        self.assertEqual(session.append_delta("turn", "during"), 1)
        self.assertEqual(session.complete_delta_turn(), "turn")
        self.assertIsNone(session.complete_delta_turn())
