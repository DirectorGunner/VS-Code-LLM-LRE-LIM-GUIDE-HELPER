"""Static test mixins for streaming."""

from __future__ import annotations

from tests._streaming_target_support import (
    ClaudeSdkAdapter,
    DrivenSession,
    Supervisor,
    WorkerProtocolError,
    _GENERATION_PROGRESS_MAX,
    json,
    mock,
    os,
)
class SupervisorDeltaTestPart1:
    def test_restart_and_observed_fallback(self) -> None:
        supervisor = Supervisor()
        self.assertEqual(supervisor._run_delta_state("missing", "driven", 7), ([], 0, True))
        self.assertEqual(supervisor._run_delta_state("observed", "observed", 7), ([], 7, False))

    def test_durable_final_can_correlate_to_ephemeral_turn(self) -> None:
        supervisor = Supervisor()
        captured: list[dict] = []
        supervisor.funnel_event = lambda *_args, **kwargs: captured.append(kwargs)  # type: ignore[method-assign]
        supervisor._record_chat_message(
            "run", "assistant", "final", turn_id="vendor-result", correlation_id="stream-turn",
        )
        self.assertEqual(captured[0]["correlation_id"], "stream-turn")
        self.assertEqual(json.loads(captured[0]["body"])["turn_id"], "vendor-result")

    def test_events_payload_carries_delta_state_within_loopback_budget(self) -> None:
        supervisor = Supervisor()
        payload = supervisor._events_payload(
            "run", [], 0, False, None,
            delta_state=([{"seq": 1, "turn_id": "turn", "text": "x"}], 1, False),
        )
        self.assertEqual(payload["delta_cursor"], 1)
        self.assertFalse(payload["delta_dropped"])
        self.assertLess(supervisor._response_bytes(payload), 1024 * 1024)

    def test_streaming_generation_markers_are_bounded_not_per_token(self) -> None:
        # UIX-017: the delta sink emits a COARSE generation-progress marker (one per stride admitted
        # deltas, hard-capped per turn) so a long stream shows motion in the strip without one ring append
        # per token. Driving many deltas must add only a handful of EVENTS_<n> markers, never one each.
        supervisor = Supervisor()
        captured: list = []

        class _Adapter:
            def on_delta(self, cb) -> None:  # noqa: ANN001 -- test double
                captured.append(cb)

        session = DrivenSession("s", "run", _Adapter(), "local_llm", 1.0, streaming=True)
        session.begin_turn()
        self.assertTrue(supervisor._bind_delta_stream(session))
        self.assertEqual(len(captured), 1, "the sink was installed on the streaming adapter")
        sink = captured[0]
        before = len(supervisor._progress_ring)
        deltas = 500
        for index in range(deltas):
            sink({"turn_id": "turn", "text": f"token-{index}"})
        markers = [
            entry for entry in supervisor._progress_ring
            if entry["scope"] == "turn:run" and entry["stage"] == "generation"
            and str(entry["code"]).startswith("EVENTS_")
        ]
        # Far fewer markers than deltas, capped by _GENERATION_PROGRESS_MAX; every marker code is sanitized.
        self.assertGreaterEqual(len(markers), 1)
        self.assertLessEqual(len(markers), _GENERATION_PROGRESS_MAX)
        self.assertLess(len(supervisor._progress_ring) - before, deltas // 10,
                        "the ring did not grow one entry per token")
        for marker in markers:
            self.assertTrue(marker["code"].startswith("EVENTS_") and marker["code"][7:].isdigit())

    def test_long_poll_returns_on_delta_and_does_not_consume_it(self) -> None:
        supervisor = Supervisor()
        session = DrivenSession("s", "run", object(), "local_llm", 1.0, streaming=True)
        session.begin_turn()
        supervisor._driven["run"] = session
        now = [0.0]

        def sleep(seconds: float) -> None:
            now[0] += seconds
            session.append_delta("turn", "arrived")

        supervisor._clock = lambda: now[0]
        supervisor._sleep = sleep
        with mock.patch.object(supervisor, "_conversation_run_controller", return_value="driven"), \
                mock.patch.object(supervisor, "_read_run_events", return_value=[]), \
                mock.patch.object(supervisor, "_driven_terminal", return_value=(False, None)):
            first = supervisor._handle_session_events({
                "agent_run_id": "run", "since": 0, "delta_since": 0, "wait": 1.0,
            })
            second = supervisor._handle_session_events({
                "agent_run_id": "run", "since": 0, "delta_since": 0, "wait": 0,
            })
        self.assertEqual(first["deltas"], second["deltas"])
        self.assertEqual(first["deltas"][0]["text"], "arrived")

class ClaudeStreamingTestPart1:
    @staticmethod
    def _adapter() -> ClaudeSdkAdapter:
        adapter = ClaudeSdkAdapter(worker_command=["node", "unused-worker.mjs"])
        adapter._active_turn = "turn-claude"
        return adapter

    def test_sdk_incremental_events_are_ordered(self) -> None:
        adapter = self._adapter()
        seen: list[dict[str, str]] = []
        adapter.on_delta(seen.append)
        for seq, fragment in enumerate(("Hel", "lo"), start=1):
            adapter._handle_event({
                "event": "delta", "session_id": adapter._worker_session_id,
                "turn_id": "turn-claude", "seq": seq, "body": {"text": fragment},
            })
        self.assertEqual("".join(item["text"] for item in seen), "Hello")
        self.assertEqual({item["turn_id"] for item in seen}, {"turn-claude"})

    def test_sdk_rejects_duplicate_delta_sequence(self) -> None:
        adapter = self._adapter()
        frame = {
            "event": "delta", "session_id": adapter._worker_session_id,
            "turn_id": "turn-claude", "seq": 1, "body": {"text": "H"},
        }
        adapter._handle_event(frame)
        with self.assertRaises(WorkerProtocolError):
            adapter._handle_event(frame)

class LiveOllamaStreamingTestPart1:
    def test_final_only_delta_matches_durable_assistant(self) -> None:
        from test_session_drive import LiveDrivenSmokeTest

        prompt = 'Reply with exactly {"final":"STREAM_OK"} and no other text.'
        body = (
            "sup = Supervisor(); sup.boot()\n"
            "sup._live_test_authorized = True\n"
            "start = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':"
            + repr(prompt) + ",'max_turns':2,'model':"
            + repr(os.environ["KAIZEN_LLM_MODEL"]) + "}})\n"
            "if start.get('status') != 'OK':\n"
            "    sup.shutdown(); out = {'start': start}\n"
            "else:\n"
            "    rid = start['agent_run_id']; wait_idle(sup, rid, budget=120.0)\n"
            "    wire = sup._handle_control({'op':'session/events','args':{'agent_run_id':rid,'since':0,'delta_since':0}})\n"
            "    chats = [event for event in wire.get('events',[]) if event.get('event_kind') == 'chat_message']\n"
            "    assistant = [event for event in chats if json.loads(event['body']).get('role') == 'assistant'][-1]\n"
            "    assistant_body = json.loads(assistant['body'])\n"
            "    deltas = wire.get('deltas',[])\n"
            "    close = sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "    sup.shutdown()\n"
            "    out = {'start': start, 'delta_text': ''.join(item['text'] for item in deltas),\n"
            "           'delta_turns': sorted(set(item['turn_id'] for item in deltas)),\n"
            "           'durable_text': assistant_body.get('text'), 'durable_turn': assistant_body.get('turn_id'),\n"
            "           'correlation': assistant.get('correlation_id'), 'dropped': wire.get('delta_dropped'),\n"
            "           'close': close}\n"
        )
        helper = LiveDrivenSmokeTest(methodName="test_real_ollama_driven_two_turns_share_context_and_close_once")
        out = helper._drive_real(body)
        self.assertEqual(out["start"]["status"], "OK", out)
        self.assertEqual(out["delta_text"], out["durable_text"], out)
        self.assertEqual(out["durable_text"], "STREAM_OK", out)
        self.assertEqual(out["delta_turns"], [out["durable_turn"]], out)
        self.assertEqual(out["correlation"], out["durable_turn"], out)
        self.assertFalse(out["dropped"], out)
        self.assertEqual(out["close"]["status"], "OK", out)
