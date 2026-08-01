"""Static test mixins for local_model_io."""

from __future__ import annotations

from tests.local_model_io.support import (
    L,
    LocalModelIOBinder,
    LocalModelIOPersistenceError,
    LocalProviderIOPersistenceError,
    OpenAICompatClient,
    STREAM_FRAME_CHECKPOINT,
    WIRE_CAPTURE_MARKER,
    WIRE_OBSERVER_OPTION,
    final_reply,
    hashlib,
    json,
    mock,
)
class ReplayAndStreamingTestPart1:
    def test_begin_turn_exact_retry_replays_without_duplicate_rows(self):
        """The deterministic source ids make an exact begin_turn retry idempotent."""
        binder = LocalModelIOBinder(self.store, agent_run_id="run-1", session_id_getter=lambda: "session-1")
        envelope = {"engine": "local-llm", "model": None, "max_turns": 8, "options": {},
                    "system_prompt": "s", "tools": []}
        binder.begin_turn(lambda messages, **_o: {"text": "x"}, "turn-r", envelope)
        binder.begin_turn(lambda messages, **_o: {"text": "x"}, "turn-r", envelope)
        count = self.conn.execute(
            "SELECT COUNT(*) FROM model_io_entries WHERE boundary_kind = 'query_configuration'",
        ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_streaming_call_crosses_the_same_boundaries(self):
        """A streaming provider persists the same pair and still reaches the delta sink."""
        def flat(messages, **_opts):
            raise AssertionError("flat path must not run when stream_chat is proven")

        def stream_chat(_messages, on_delta, **_opts):
            on_delta('{"final": "st')
            on_delta('reamed"}')
            return {"text": final_reply("streamed")}

        flat.stream_chat = stream_chat
        deltas: list[dict] = []
        adapter = self.bound_adapter(flat)
        adapter.on_delta(deltas.append)
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(result["final"], "streamed")
        self.assertTrue(deltas, "delta sink must observe streamed fragments")
        sources = [r[0] for r in self.rows()]
        self.assertEqual(
            sources,
            [
                "local:turn-1:qc",
                "local:turn-1:um:0",
                "local:turn-1:sc:0:0",
                "local:turn-1:sc:0:1",
                "local:turn-1:sm:0",
            ],
        )
        self.assertTrue(all(r[3] == "committed" for r in self.rows()))

    def test_exact_wire_provider_stores_raw_response_once_with_exact_hash(self):
        """Raw Ollama bytes use ProviderIO while ModelIO retains one normalized completion."""
        raw = (
            b'{"model":"m","choices":[{"message":{"content":"{\\"final\\":\\"done\\"}",'
            b'"thinking":"private chain","tool_calls":[{"id":"call-1"}]}}],"usage":{"output_tokens":7}}'
        )

        def provider(_messages, **opts):
            observer = opts.pop(WIRE_OBSERVER_OPTION)
            observer("response", raw)
            return {"text": final_reply("done"), "model": "m", "usage": {"output_tokens": 7}}

        setattr(provider, WIRE_CAPTURE_MARKER, True)
        adapter = self.bound_adapter(
            provider,
            provider_target_id="ollama",
            transport_id="ollama",
        )
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(
            [row[0] for row in self.rows()],
            ["local:turn-1:qc", "local:turn-1:um:0", "local:turn-1:sm:0"],
        )
        normalized = json.loads(bytes(self.rows()[-1][4]).decode("utf-8"))
        self.assertEqual(normalized["response"]["text"], final_reply("done"))
        wire_rows = self.provider_rows()
        self.assertEqual(len(wire_rows), 1)
        self.assertEqual(wire_rows[0][1:6], ("ollama", "ollama", 0, "assistant_message", "displayed_to_user"))
        self.assertEqual(bytes(wire_rows[0][6]), raw)
        self.assertEqual(wire_rows[0][7], hashlib.sha256(raw).hexdigest())

    def test_exact_wire_stream_keeps_lines_in_provider_io_and_one_model_completion(self):
        """A completed llama.cpp stream has raw ordered lines plus one canonical normalized response."""
        raw_lines = (
            b'{"message":{"thinking":"inspect"},"done":false}\n',
            b'{"message":{"content":"{\\"final\\":\\"done\\"}"},"done":true}\n',
        )

        def flat(_messages, **_opts):
            raise AssertionError("flat path must not run")

        def stream_chat(_messages, on_delta, **opts):
            observer = opts.pop(WIRE_OBSERVER_OPTION)
            self.assertTrue(callable(getattr(on_delta, STREAM_FRAME_CHECKPOINT, None)))
            observer("stream_line", raw_lines[0])
            observer("stream_line", raw_lines[1])
            on_delta(final_reply("done"))
            return {"text": final_reply("done"), "model": "m"}

        flat.stream_chat = stream_chat
        setattr(flat, WIRE_CAPTURE_MARKER, True)
        adapter = self.bound_adapter(
            flat,
            provider_target_id="llama_cpp",
            transport_id="llama-cpp",
        )
        adapter.on_delta(lambda _delta: None)
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(
            [row[0] for row in self.rows()],
            ["local:turn-1:qc", "local:turn-1:um:0", "local:turn-1:sm:0"],
        )
        self.assertEqual(
            [(row[1], row[2], row[3], row[4], bytes(row[6])) for row in self.provider_rows()],
            [
                ("llama-cpp", "llama.cpp", 0, "assistant_delta", raw_lines[0]),
                ("llama-cpp", "llama.cpp", 1, "assistant_delta", raw_lines[1]),
            ],
        )

    def test_zero_byte_http_stream_records_empty_provider_response_without_model_completion(self):
        """An empty HTTP-200 body is exact ProviderIO even though the normalized turn is denied."""
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        response.status = 200
        response.readline.return_value = b""
        client = OpenAICompatClient("http://127.0.0.1:1/v1")

        def flat(_messages, **_opts):
            raise AssertionError("flat path must not run")

        def stream_chat(messages, on_delta, **opts):
            return client.chat_stream(messages, "m", on_delta, **opts)

        flat.stream_chat = stream_chat
        setattr(flat, WIRE_CAPTURE_MARKER, True)
        adapter = self.bound_adapter(
            flat,
            provider_target_id="llama_cpp",
            transport_id="llama-cpp",
        )
        adapter.on_delta(lambda _delta: None)
        with mock.patch("urllib.request.urlopen", return_value=response):
            result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "FAILED", result)
        self.assertEqual(result["code"], L.BACKEND_ERROR)
        self.assertNotIn("sdk_message", [row[1] for row in self.rows()])
        wire_rows = self.provider_rows()
        self.assertEqual(len(wire_rows), 1)
        self.assertEqual(
            wire_rows[0][1:6],
            ("llama-cpp", "llama.cpp", 0, "assistant_message", "displayed_to_user"),
        )
        self.assertEqual(bytes(wire_rows[0][6]), b"")
        self.assertEqual(wire_rows[0][7], hashlib.sha256(b"").hexdigest())

    def test_exact_wire_replay_is_idempotent_and_changed_bytes_fail_closed(self):
        """A repeated source index accepts exact bytes once and rejects a changed replay."""
        binder = LocalModelIOBinder(
            self.store,
            agent_run_id="run-1",
            session_id_getter=lambda: "session-1",
            provider_target_id="llama_cpp",
            transport_id="llama-cpp",
            provider_io_store=self.provider_store,
        )
        binder.begin_turn(lambda _messages: {"text": "unused"}, "turn-wire", {
            "engine": "local-llm",
            "model": "m",
            "max_turns": 1,
            "options": {},
            "system_prompt": "s",
            "tools": [],
        })
        call = binder.record_call("turn-wire", [{"role": "user", "content": "x"}], {})
        raw = b'{"response":"same"}'
        binder.commit_provider_occurrence("turn-wire", call["index"], 0, "response", raw)
        binder.commit_provider_occurrence("turn-wire", call["index"], 0, "response", raw)
        source_id = self.provider_rows()[0][0]
        self.assertTrue(source_id.startswith("local-wire:"))
        self.assertTrue(source_id.endswith(":0:0"))
        count = self.conn.execute(
            "SELECT COUNT(*) FROM provider_io_entries WHERE source_event_id = ?",
            (source_id,),
        ).fetchone()[0]
        self.assertEqual(count, 1)
        row = self.conn.execute(
            "SELECT transport_id,provider,source_sequence FROM provider_io_entries "
            "WHERE source_event_id = ?",
            (source_id,),
        ).fetchone()
        self.assertEqual(row, ("llama-cpp", "llama.cpp", 0))
        with self.assertRaises(LocalProviderIOPersistenceError):
            binder.commit_provider_occurrence(
                "turn-wire",
                call["index"],
                0,
                "response",
                b'{"response":"changed"}',
            )
        with self.assertRaises(LocalProviderIOPersistenceError) as reclassified:
            binder.commit_provider_occurrence(
                "turn-wire",
                call["index"],
                0,
                "http_error",
                raw,
            )
        self.assertEqual(reclassified.exception.cause_code, "DENIED_PROVIDER_IO_REPLAY_MISMATCH")
        self.assertEqual(len(self.provider_rows()), 1)

    def test_capture_gap_uses_provider_io_gap_visibility_and_exact_payload(self):
        """A bounded local capture gap is explicit ProviderIO data, never a ModelIO wire row."""
        binder = LocalModelIOBinder(
            self.store,
            agent_run_id="run-1",
            session_id_getter=lambda: "session-1",
            provider_target_id="ollama",
            transport_id="ollama",
            provider_io_store=self.provider_store,
        )
        binder.begin_turn(lambda _messages: {"text": "unused"}, "turn-gap", {
            "engine": "local-llm",
            "model": "m",
            "max_turns": 1,
            "options": {},
            "system_prompt": "s",
            "tools": [],
        })
        call = binder.record_call("turn-gap", [], {})
        payload = b'{"capture_gap":{"reason":"http_error_body_missing"}}'
        binder.commit_provider_occurrence(
            "turn-gap",
            call["index"],
            0,
            "capture_gap",
            payload,
        )
        row = self.provider_rows()[0]
        self.assertEqual(row[1:6], ("ollama", "ollama", 0, "gap", "capture_gap"))
        self.assertEqual(bytes(row[6]), payload)
        self.assertFalse(any(":wr:" in model_row[0] for model_row in self.rows()))

    def test_failed_request_prepare_retries_the_same_call_index(self):
        """A failed user-message prepare does not consume its deterministic call identity."""
        original_prepare = self.store.prepare_outbound
        attempts: list[str] = []

        def prepare(**kwargs):
            if kwargs["boundary_kind"] == "user_message":
                attempts.append(kwargs["source_event_id"])
                if len(attempts) == 1:
                    raise RuntimeError("db unavailable")
            return original_prepare(**kwargs)

        self.store.prepare_outbound = prepare
        binder = LocalModelIOBinder(
            self.store,
            agent_run_id="run-1",
            session_id_getter=lambda: "session-1",
        )
        binder.begin_turn(lambda _messages: {"text": "unused"}, "turn-prepare", {
            "engine": "local-llm",
            "model": "m",
            "max_turns": 1,
            "options": {},
            "system_prompt": "s",
            "tools": [],
        })
        with self.assertRaises(LocalModelIOPersistenceError):
            binder.record_call("turn-prepare", [], {})
        call = binder.record_call("turn-prepare", [], {})
        self.assertEqual(call["index"], 0)
        self.assertEqual(attempts, ["local:turn-prepare:um:0", "local:turn-prepare:um:0"])
