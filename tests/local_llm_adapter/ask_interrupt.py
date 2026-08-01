"""Static test mixins for local_llm_adapter."""

from __future__ import annotations

from tests._local_llm_adapter_support import (
    BrokerApprovalResult,
    L,
    deterministic_ids,
    engine,
    final_reply,
    json,
    make_adapter,
    marker_seq,
    markers,
    mock,
    path_prefix_allow,
    scripted_provider,
    threading,
    time,
    tmp_workspace,
    tool_reply,
)
class AskFailClosedTestPart1:

    def _tool(self, ran_flag):
        def _run(args):
            ran_flag["ran"] = True
            return "did it"
        return L.ToolSpec("act", "file_read", "an ask-defaulting tool", _run, targets=lambda a: ())

    def test_no_callback_fails_closed(self):
        eng = engine()  # no rules -> ask
        ran = {"ran": False}
        provider = scripted_provider([tool_reply("act"), final_reply("done")])
        adapter = make_adapter(eng, provider, tools={"act": self._tool(ran)})
        adapter.start_session()
        adapter.start_turn("go")
        self.assertFalse(ran["ran"], "no approval surface -> runner must not run")
        kinds = marker_seq(adapter.test_events)
        self.assertIn(("approval", "open"), kinds)
        self.assertIn(("approval", "declined"), kinds)

    def test_approving_callback_runs_tool(self):
        eng = engine()
        ran = {"ran": False}
        provider = scripted_provider([tool_reply("act"), final_reply("done")])
        adapter = make_adapter(eng, provider, tools={"act": self._tool(ran)})
        adapter.on_approval(lambda _req: L.DECISION_APPROVED)
        adapter.start_session()
        adapter.start_turn("go")
        self.assertTrue(ran["ran"], "an approving callback must run the tool")
        self.assertIn(("approval", "resolved"), marker_seq(adapter.test_events))

    def test_slow_callback_times_out_to_deny(self):
        eng = engine()
        ran = {"ran": False}
        provider = scripted_provider([tool_reply("act"), final_reply("done")])
        adapter = make_adapter(eng, provider, tools={"act": self._tool(ran)}, approval_timeout=0.05)

        def _slow(_req):
            time.sleep(1.0)
            return L.DECISION_APPROVED

        adapter.on_approval(_slow)
        adapter.start_session()
        adapter.start_turn("go")
        self.assertFalse(ran["ran"], "a timed-out approval fails closed -> runner must not run")
        self.assertIn(("approval", "declined"), marker_seq(adapter.test_events))

    def test_broker_delegation_skips_direct_c4_resolver_and_approval_events(self):
        ran = {"ran": False}
        adapter = make_adapter(
            engine(), scripted_provider([tool_reply("act"), final_reply("done")]),
            tools={"act": self._tool(ran)},
        )
        direct_c4 = mock.Mock(side_effect=AssertionError("record_ask must be broker-owned"))
        legacy = mock.Mock(side_effect=AssertionError("legacy resolver must be skipped"))
        broker = mock.Mock(return_value=L.DECISION_APPROVED)
        adapter.bind_session("as_broker_fixture")
        adapter.policy_engine.record_ask = direct_c4
        adapter.on_approval(legacy)
        adapter.set_approval_broker(broker)

        adapter.start_session()
        adapter.start_turn("go")

        self.assertTrue(ran["ran"])
        broker.assert_called_once()
        direct_c4.assert_not_called()
        legacy.assert_not_called()
        self.assertFalse(any(event["event_kind"] == "approval" for event in adapter.test_events))
        self.assertTrue(any(event["event_kind"] == "tool_call" and event["marker"] == "close_ok"
                            for event in adapter.test_events))

    def test_broker_denial_keeps_tool_failure_event_without_approval_events(self):
        ran = {"ran": False}
        adapter = make_adapter(
            engine(), scripted_provider([tool_reply("act"), final_reply("done")]),
            tools={"act": self._tool(ran)},
        )
        adapter.set_approval_broker(lambda _request: L.DECISION_DENIED)
        adapter.start_session()
        adapter.start_turn("go")

        self.assertFalse(ran["ran"])
        self.assertFalse(any(event["event_kind"] == "approval" for event in adapter.test_events))
        self.assertTrue(any(event["event_kind"] == "tool_call" and event["marker"] == "close_fail"
                            for event in adapter.test_events))

    def test_broker_typed_result_replaces_input_and_audits_before_close(self):
        ws = tmp_workspace(self)
        target = ws / "typed.txt"
        seen: list[dict] = []

        def run(args):
            seen.append(dict(args))
            target.write_bytes(str(args["content"]).encode("utf-8"))
            return "done"

        adapter = make_adapter(
            engine(),
            scripted_provider([
                tool_reply("write_file", path=str(target), content="unapproved"),
                final_reply("done"),
            ]),
            tools={
                "write_file": L.ToolSpec(
                    "write_file", "file_write", "write", run,
                    targets=lambda args: (str(args["path"]),),
                ),
            },
        )

        def broker(request):
            self.assertTrue(request["negotiated"])
            self.assertNotIn("content", request)
            return BrokerApprovalResult(
                L.DECISION_APPROVED,
                updated_input={"path": str(target), "content": "approved"},
                post_apply=lambda: {
                    "status": "OK", "partial_apply": False, "mismatches": [],
                },
            )

        adapter.set_approval_broker(broker)
        adapter.set_mutation_guard(lambda _action: None)
        adapter.start_session(cwd=str(ws))
        out = adapter.start_turn("go")

        self.assertEqual(out["status"], "OK")
        self.assertEqual(seen, [{"path": str(target), "content": "approved"}])
        self.assertEqual(target.read_bytes(), b"approved")
        event_order = marker_seq(adapter.test_events)
        self.assertLess(event_order.index(("verification", "point")), event_order.index(("tool_call", "close_ok")))

    def test_broker_post_apply_mismatch_is_fatal_and_never_claims_rollback(self):
        ws = tmp_workspace(self)
        target = ws / "mismatch.txt"
        tools = L.build_default_tools(ws)
        adapter = make_adapter(
            engine(),
            scripted_provider([
                tool_reply("write_file", path=str(target), content="after"),
                final_reply("must not be reached"),
            ]),
            tools={"write_file": tools["write_file"]},
        )
        mismatch = {
            "path": target.name, "expected_exists": True, "actual_exists": True,
            "expected_sha256": "1" * 64, "actual_sha256": "2" * 64,
        }
        adapter.set_approval_broker(lambda _request: BrokerApprovalResult(
            L.DECISION_APPROVED,
            post_apply=lambda: {
                "status": "DENIED", "code": L.DENIED_PARTIAL_APPLY,
                "partial_apply": True, "mismatches": [mismatch],
            },
        ))
        adapter.set_mutation_guard(lambda _action: None)
        adapter.start_session(cwd=str(ws))
        out = adapter.start_turn("go")

        self.assertEqual(out["status"], "FAILED")
        self.assertEqual(out["code"], L.DENIED_PARTIAL_APPLY)
        verification = [
            event for event in adapter.test_events
            if event["event_kind"] == "verification" and event["marker"] == "point"
        ]
        self.assertEqual(len(verification), 1)
        self.assertEqual(verification[0]["payload"]["mismatches"], [{
            **mismatch, "reason": "final_state_mismatch",
        }])
        self.assertEqual(verification[0]["payload"]["mismatch_count"], 1)
        self.assertTrue(verification[0]["payload"]["mismatch_evidence_complete"])
        tool_terminal = [
            event for event in adapter.test_events
            if event["event_kind"] == "tool_call" and event["marker"].startswith("close_")
        ]
        self.assertEqual([event["marker"] for event in tool_terminal], ["close_fail"])
        self.assertNotIn("rollback", json.dumps(verification).casefold())

class MutationGuardTestPart1:

    @staticmethod
    def _write_tool(target: Path, order: list[str]) -> L.ToolSpec:
        def run(_args):
            order.append("runner")
            target.write_text("mutated", encoding="utf-8")
            return "done"

        return L.ToolSpec("act", "file_write", "write", run, targets=lambda _args: (str(target),))

    def test_allow_then_guard_denial_closes_without_mutation(self):
        ws = tmp_workspace(self)
        target = ws / "guarded.txt"
        order: list[str] = []
        actions: list[policy.RequestedAction] = []
        adapter = make_adapter(
            engine(rules=[path_prefix_allow("file_write", str(ws), "r_allow")]),
            scripted_provider([tool_reply("act"), final_reply("done")]),
            tools={"act": self._write_tool(target, order)},
        )

        def guard(action):
            order.append("guard")
            actions.append(action)
            return {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_WRITER_BUSY",
                "retryable": True,
                "required_action": "wait for the current writer",
            }

        adapter.set_mutation_guard(guard)
        adapter.start_session(cwd=str(ws))
        adapter.start_turn("go")

        self.assertEqual(order, ["guard"])
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].verb, "file_write")
        self.assertFalse(target.exists())
        declined = [e for e in adapter.test_events
                    if e["event_kind"] == "approval" and e["marker"] == "declined"]
        failed = [e for e in adapter.test_events
                  if e["event_kind"] == "tool_call" and e["marker"] == "close_fail"]
        self.assertEqual(declined[-1]["code"], "DENIED_WORKSPACE_WRITER_BUSY")
        self.assertEqual(failed[-1]["code"], "DENIED_WORKSPACE_WRITER_BUSY")

    def test_human_approval_then_guard_then_runner_order(self):
        ws = tmp_workspace(self)
        target = ws / "approved.txt"
        order: list[str] = []
        adapter = make_adapter(
            engine(),
            scripted_provider([tool_reply("act"), final_reply("done")]),
            tools={"act": self._write_tool(target, order)},
        )
        adapter.on_approval(lambda _request: order.append("human") or L.DECISION_APPROVED)
        adapter.set_mutation_guard(lambda _action: order.append("guard") or None)
        adapter.start_session(cwd=str(ws))
        adapter.start_turn("go")

        self.assertEqual(order, ["human", "guard", "runner"])
        self.assertTrue(target.is_file())

    def test_hard_policy_deny_never_calls_guard(self):
        ws = tmp_workspace(self)
        target = ws / "denied.txt"
        order: list[str] = []
        adapter = make_adapter(
            engine(protected=[str(ws)]),
            scripted_provider([tool_reply("act"), final_reply("done")]),
            tools={"act": self._write_tool(target, order)},
        )
        adapter.set_mutation_guard(lambda _action: order.append("guard") or None)
        adapter.start_session(cwd=str(ws))
        adapter.start_turn("go")

        self.assertEqual(order, [])
        self.assertFalse(target.exists())

    def test_nonmutating_read_does_not_call_mutation_guard(self):
        ws = tmp_workspace(self)
        target = ws / "read.txt"
        target.write_text("safe", encoding="utf-8")
        order: list[str] = []
        tool = L.ToolSpec(
            "read", "file_read", "read", lambda _args: order.append("runner") or "safe",
            targets=lambda _args: (str(target),),
        )
        adapter = make_adapter(
            engine(rules=[path_prefix_allow("file_read", str(ws), "r_read")]),
            scripted_provider([tool_reply("read"), final_reply("done")]),
            tools={"read": tool},
        )
        adapter.set_mutation_guard(lambda _action: order.append("guard") or None)
        adapter.start_session(cwd=str(ws))
        adapter.start_turn("read")

        self.assertEqual(order, ["runner"])

class SteerInterruptTestPart1:

    def test_steer_injects_into_a_later_provider_call(self):
        # A provider that blocks between replies so the test can steer while a call is in flight. The
        # steered message is drained at the top of the NEXT iteration and must appear in that call's
        # messages (steer = inject-next-iteration).
        eng = engine()
        gate1 = threading.Event()     # release the 1st (blocked) call
        gate2 = threading.Event()     # release the 2nd (blocked) call
        at_first = threading.Event()
        at_second = threading.Event()
        state = {"i": 0, "calls": []}

        def provider(messages, **opts):
            state["calls"].append([dict(m) for m in messages])
            idx = state["i"]
            state["i"] += 1
            if idx == 0:
                at_first.set()
                gate1.wait(2.0)       # block call #1 until the test steers
                return {"text": "not-json-1"}
            if idx == 1:
                at_second.set()
                gate2.wait(2.0)
                return {"text": final_reply("done")}
            return {"text": final_reply("done")}

        events: list = []
        adapter = L.LocalLLMAdapter(eng, chat_provider=provider, tools={},
                                    recorder=events.append, logger=lambda _m: None,
                                    id_factory=deterministic_ids(), max_turns=10)
        adapter.start_session()
        box: dict = {}
        t = threading.Thread(target=lambda: box.__setitem__("out", adapter.start_turn("go")), daemon=True)
        t.start()
        self.assertTrue(at_first.wait(3.0), "provider should reach call #1")
        steer_out = adapter.steer("turn-1", "STEERED-INSTRUCTION")
        self.assertEqual(steer_out["status"], "OK")
        gate1.set()                    # let call #1 return; the loop drains the steer, then calls again
        self.assertTrue(at_second.wait(3.0), "provider should reach call #2 with the steered message")
        gate2.set()
        t.join(5.0)
        self.assertFalse(t.is_alive())
        # The steered message landed in call #2's messages (drained at the next iteration top).
        second_call_users = [m["content"] for m in state["calls"][1] if m["role"] == "user"]
        self.assertIn("STEERED-INSTRUCTION", second_call_users)
        self.assertEqual(box["out"]["status"], "OK")

    def test_interrupt_cancels_turn(self):
        # A provider that blocks on a non-final reply; interrupt() while blocked => at the next iteration
        # top the loop sees the flag and closes close_canceled with status CANCELED (non-preemptive: the
        # in-flight call completes first).
        eng = engine()
        gate = threading.Event()
        at_call = threading.Event()
        state = {"i": 0}

        def provider(messages, **opts):
            idx = state["i"]
            state["i"] += 1
            if idx == 0:
                at_call.set()
                gate.wait(2.0)         # block; the test interrupts while we are here
                return {"text": "not-json-keep-going"}   # non-final -> loop continues to the next top
            return {"text": final_reply("never reached")}

        events: list = []
        adapter = L.LocalLLMAdapter(eng, chat_provider=provider, tools={},
                                    recorder=events.append, logger=lambda _m: None,
                                    id_factory=deterministic_ids(), max_turns=10)
        adapter.start_session()
        box: dict = {}
        t = threading.Thread(target=lambda: box.__setitem__("out", adapter.start_turn("go")), daemon=True)
        t.start()
        self.assertTrue(at_call.wait(3.0))
        adapter.interrupt("turn-1")
        gate.set()                     # release the blocked call; the loop then honors the interrupt
        t.join(5.0)
        self.assertFalse(t.is_alive(), "the turn thread should finish after interrupt")
        self.assertEqual(box["out"]["status"], "CANCELED")
        self.assertIn("close_canceled", [m for m, _c, _p in markers(events, "turn")])

    def test_steer_without_active_turn_raises(self):
        adapter = make_adapter(engine(), scripted_provider([final_reply("x")]), tools={})
        adapter.start_session()
        with self.assertRaises(L.LocalLLMAdapterError) as ctx:
            adapter.steer("no-turn", "hi")
        self.assertEqual(ctx.exception.code, L.DENIED_NO_ACTIVE_TURN)

    def test_interrupt_does_not_poison_next_turn(self):
        # The interrupt flag is PER-TURN: an interrupt with no turn in flight (or from a prior turn)
        # must not cancel the NEXT turn -- start_turn clears the flag on entry.
        adapter = make_adapter(engine(), scripted_provider([final_reply("fresh")]), tools={})
        adapter.start_session()
        adapter.interrupt("stale")
        out = adapter.start_turn("go")
        self.assertEqual(out["status"], "OK", out)
        self.assertEqual(out["final"], "fresh")
