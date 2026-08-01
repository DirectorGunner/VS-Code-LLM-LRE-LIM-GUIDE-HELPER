"""Static test mixins for local_model_io."""

from __future__ import annotations

from tests.local_model_io.support import (
    L,
    LocalModelIOPersistenceError,
    STREAM_FRAME_CHECKPOINT,
    WIRE_CAPTURE_MARKER,
    WIRE_OBSERVER_OPTION,
    _StreamPersister,
    engine,
    final_reply,
    json,
    make_adapter,
    scripted_provider,
)
class StreamPartialTestPart1:

    def _streaming_provider(self, script):
        """A provider whose stream_chat runs ``script(on_delta)`` and returns its result."""
        def flat(_messages, **_opts):
            raise AssertionError("flat path must not run when stream_chat is proven")

        def stream_chat(_messages, on_delta, **_opts):
            return script(on_delta)

        flat.stream_chat = stream_chat
        return flat

    def test_mid_stream_interrupt_closes_canceled_with_partial_and_chunks(self):
        """Interrupt during streaming aborts the call, keeps the partial, and never claims an error."""
        holder = {}

        def script(on_delta):
            on_delta('{"final": "hello ')
            holder["adapter"].interrupt()
            on_delta('world"}')
            raise AssertionError("stream must abort at the interrupted delta")

        adapter = self.bound_adapter(self._streaming_provider(script))
        holder["adapter"] = adapter
        adapter.on_delta(lambda _d: None)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "CANCELED", result)
        self.assertEqual(result.get("partial"), "hello ")
        closes = [e for e in adapter.test_events if e["event_kind"] == "turn" and e["marker"].startswith("close")]
        self.assertEqual([e["marker"] for e in closes], ["close_canceled"])
        self.assertTrue(closes[0]["payload"].get("mid_stream"))
        states = {r[0]: r[3] for r in self.rows()}
        self.assertEqual(states["local:turn-1:um:0"], "uncertain")
        self.assertEqual(states["local:turn-1:qc"], "committed")
        self.assertEqual(states.get("local:turn-1:sc:0:0"), "committed")
        self.assertEqual(states.get("local:turn-1:sc:0:1"), "committed")
        # The capture plane keeps every ARRIVED fragment (the abort raced the second network read);
        # the display partial above remains exactly what the user saw before the stop.
        chunks = [
            json.loads(bytes(row[4]).decode("utf-8"))["chunks"]
            for row in self.rows()
            if ":sc:" in row[0]
        ]
        self.assertEqual(chunks, [['{"final": "hello '], ['world"}']])

    def test_stream_error_keeps_partial_and_fails_backend_error(self):
        """A provider failure mid-stream keeps arrived content and closes close_fail BACKEND_ERROR."""
        def script(on_delta):
            on_delta('{"final": "part')
            raise RuntimeError("socket reset")

        adapter = self.bound_adapter(self._streaming_provider(script))
        adapter.on_delta(lambda _d: None)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], L.BACKEND_ERROR)
        self.assertEqual(result.get("partial"), "part")
        closes = [e for e in adapter.test_events if e["event_kind"] == "turn" and e["marker"].startswith("close")]
        self.assertEqual([e["marker"] for e in closes], ["close_fail"])
        states = {r[0]: r[3] for r in self.rows()}
        self.assertEqual(states["local:turn-1:um:0"], "uncertain")
        self.assertEqual(states.get("local:turn-1:sc:0:0"), "committed")

    def test_stream_chunks_coalesce_on_byte_bound(self):
        """Fragments beyond the byte bound flush as multiple committed chunk occurrences in order."""
        big = "x" * 9000

        def script(on_delta):
            on_delta(big)
            on_delta('{"final": "done"}')
            return {"text": final_reply("done")}

        adapter = self.bound_adapter(self._streaming_provider(script))
        adapter.on_delta(lambda _d: None)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "OK", result)
        chunk_sources = [r[0] for r in self.rows() if ":sc:" in r[0]]
        self.assertEqual(chunk_sources, ["local:turn-1:sc:0:0", "local:turn-1:sc:0:1"])
        self.assertTrue(all(r[3] == "committed" for r in self.rows()))

    def test_frame_checkpoint_rides_the_fallback_sink_and_cancels_reasoning_only_streams(self):
        """F5: STREAM_FRAME_CHECKPOINT propagates through the persistence sink, so a reasoning-only
        stream (zero display fragments) still honors the stop at its next transport frame."""
        holder = {}

        def script(on_delta):
            checkpoint = getattr(on_delta, STREAM_FRAME_CHECKPOINT, None)
            self.assertTrue(callable(checkpoint), "the sink must carry the transport checkpoint")
            checkpoint()  # pre-stop reasoning frame: a no-op
            holder["adapter"].interrupt()
            checkpoint()  # post-stop reasoning frame: raises with no display delta involved
            raise AssertionError("stream must abort at the frame checkpoint")

        adapter = self.bound_adapter(self._streaming_provider(script))
        holder["adapter"] = adapter
        deltas = []
        adapter.on_delta(deltas.append)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "CANCELED", result)
        self.assertNotIn("partial", result)
        self.assertEqual(deltas, [], "reasoning-only frames must never become visible deltas")
        closes = [e for e in adapter.test_events if e["event_kind"] == "turn" and e["marker"].startswith("close")]
        self.assertEqual([e["marker"] for e in closes], ["close_canceled"])

    def test_interrupted_stream_that_dies_finalizes_canceled_not_backend_error(self):
        """UIX-027: a stop was requested, then the stream died -- the turn closes canceled with its
        durable partial, never as a backend failure."""
        holder = {}

        def script(on_delta):
            on_delta('{"final": "kept ')
            holder["adapter"].interrupt()
            raise RuntimeError("socket reset after the stop")

        adapter = self.bound_adapter(self._streaming_provider(script))
        holder["adapter"] = adapter
        adapter.on_delta(lambda _d: None)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "CANCELED", result)
        self.assertEqual(result.get("partial"), "kept ")
        closes = [e for e in adapter.test_events if e["event_kind"] == "turn" and e["marker"].startswith("close")]
        self.assertEqual([e["marker"] for e in closes], ["close_canceled"])
        states = {r[0]: r[3] for r in self.rows()}
        self.assertEqual(states.get("local:turn-1:sc:0:0"), "committed")

    def test_partial_rides_turn_result(self):
        """run_turn maps the accumulated partial onto TurnResult.partial_text for the supervisor."""
        holder = {}

        def script(on_delta):
            on_delta('{"final": "kept')
            holder["adapter"].interrupt()
            on_delta("x")
            raise AssertionError("unreachable")

        adapter = self.bound_adapter(self._streaming_provider(script))
        holder["adapter"] = adapter
        adapter.on_delta(lambda _d: None)
        result = adapter.run_turn("hi")
        self.assertEqual(result.status, "CANCELED")
        self.assertEqual(result.partial_text, "kept")
        self.assertFalse(result.fatal)

    def test_exact_wire_interrupt_captures_arrived_lines_without_completed_model_response(self):
        """An interrupt keeps every arrived raw line while only pre-interrupt text reaches the user."""
        holder = {}
        first = b'{"message":{"content":"{\\"final\\":\\"kept"},"thinking":"reason-1"}\n'
        second = b'{"message":{"content":" tail\\"}"},"done_reason":"stop"}\n'

        def flat(_messages, **_opts):
            raise AssertionError("flat path must not run")

        def stream_chat(_messages, on_delta, **opts):
            observer = opts.pop(WIRE_OBSERVER_OPTION)
            observer("stream_line", first)
            on_delta('{"final":"kept')
            holder["adapter"].interrupt()
            observer("stream_line", second)
            on_delta(' tail"}')
            raise AssertionError("interrupt callback must stop the provider")

        flat.stream_chat = stream_chat
        setattr(flat, WIRE_CAPTURE_MARKER, True)
        adapter = self.bound_adapter(
            flat,
            provider_target_id="llama_cpp",
            transport_id="llama-cpp",
        )
        holder["adapter"] = adapter
        adapter.on_delta(lambda _delta: None)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "CANCELED", result)
        self.assertEqual(result["partial"], "kept")
        wire_rows = self.provider_rows()
        self.assertEqual(len({row[0].split(":")[1] for row in wire_rows}), 1)
        self.assertTrue(wire_rows[0][0].endswith(":0:0"))
        self.assertTrue(wire_rows[1][0].endswith(":0:1"))
        self.assertEqual(
            [(row[1], row[2], row[3], row[4]) for row in wire_rows],
            [
                ("llama-cpp", "llama.cpp", 0, "assistant_delta"),
                ("llama-cpp", "llama.cpp", 1, "assistant_delta"),
            ],
        )
        self.assertEqual([bytes(row[6]) for row in wire_rows], [first, second])
        self.assertNotIn("local:turn-1:sm:0", [row[0] for row in self.rows()])

    def test_wire_commit_failure_releases_no_delta_and_preserves_uncertain_call(self):
        """A control-database write failure aborts before the source fragment can reach any display sink."""

        def fail_wire(*_args, **_kwargs):
            raise RuntimeError("db down")

        self.provider_store.record = fail_wire

        def flat(_messages, **_opts):
            raise AssertionError("flat path must not run")

        def stream_chat(_messages, on_delta, **opts):
            opts.pop(WIRE_OBSERVER_OPTION)("stream_line", b'{"response":"never shown"}\n')
            on_delta('{"final":"never shown"}')
            return {"text": final_reply("never shown")}

        flat.stream_chat = stream_chat
        setattr(flat, WIRE_CAPTURE_MARKER, True)
        deltas: list[dict] = []
        adapter = self.bound_adapter(
            flat,
            provider_target_id="ollama",
            transport_id="ollama",
        )
        adapter.on_delta(deltas.append)
        result = adapter.start_turn("hi")
        self.assertEqual(result["status"], "FAILED", result)
        self.assertEqual(result["code"], "DENIED_PROVIDER_IO_PERSISTENCE")
        self.assertEqual(deltas, [])
        states = {row[0]: row[3] for row in self.rows()}
        self.assertEqual(states["local:turn-1:um:0"], "uncertain")

    def test_failed_fallback_flush_retains_chunks_and_source_index_for_retry(self):
        """A failed commit retries the same bytes at the same deterministic source index."""
        attempts: list[tuple[int, list[str]]] = []

        class Binder:
            fail = True

            def commit_stream_chunks(self, _turn_id, _call_index, flush_index, chunks):
                attempts.append((flush_index, list(chunks)))
                if self.fail:
                    self.fail = False
                    raise LocalModelIOPersistenceError(RuntimeError("db down"))

        persister = _StreamPersister(Binder(), "turn", 0)
        persister.feed("kept")
        with self.assertRaises(LocalModelIOPersistenceError):
            persister.flush_for_display()
        persister.flush_for_display()
        self.assertEqual(attempts, [(0, ["kept"]), (0, ["kept"])])

class RecordPartialSeamTestPart1:

    class _Adapter:
        def __init__(self, result) -> None:
            self._result = result

        def run_turn(self, _prompt):
            return self._result

        def kill(self):
            return {"status": "OK", "killed": True}

    class _Session:
        agent_run_id = "run-x"

        def finish_turn(self, _result) -> None:
            return None

    def _drive(self, result):
        from kaizen_components.orchestration.session_drive import run_driven_turn

        partials: list[str] = []
        run_driven_turn(
            self._Session(), self._Adapter(result), "hi",
            finalize=lambda *_a, **_k: None,
            record_partial=lambda r: partials.append(r.partial_text),
            logger=lambda _m: None,
        )
        return partials

    def test_canceled_with_partial_fires_record_partial(self):
        from kaizen_components.orchestration.adapters import TurnResult

        result = TurnResult(status="CANCELED", vendor_turn_id="t", partial_text="kept")
        self.assertEqual(self._drive(result), ["kept"])

    def test_ok_and_partial_free_results_do_not_fire(self):
        from kaizen_components.orchestration.adapters import TurnResult

        self.assertEqual(self._drive(TurnResult(status="OK", final_text="done")), [])
        self.assertEqual(self._drive(TurnResult(status="CANCELED")), [])

class NonInterferenceTestPart1:
    def test_unbound_adapter_writes_no_rows_and_turn_behavior_is_unchanged(self):
        """Without bind_model_io the adapter behaves exactly as before and the store stays empty."""
        provider = scripted_provider([final_reply("done")])
        adapter = make_adapter(engine(), provider, tools={})
        adapter.bind_session("session-1")
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(self.rows(), [])
