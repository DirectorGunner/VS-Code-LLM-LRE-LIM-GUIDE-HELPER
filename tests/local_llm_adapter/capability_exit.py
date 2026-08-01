"""Static test mixins for local_llm_adapter."""

from __future__ import annotations

from tests._local_llm_adapter_support import (
    KaizenDenied,
    L,
    SimpleNamespace,
    TurnResult,
    deterministic_ids,
    engine,
    final_reply,
    io,
    make_adapter,
    marker_writer_tool,
    markers,
    mock,
    os,
    path_prefix_allow,
    policy,
    redirect_stdout,
    scripted_provider,
    threading,
    tmp_workspace,
    tool_reply,
)
class CapabilitiesShimsTestPart1:

    def test_capabilities_exact(self):
        adapter = make_adapter(engine(), scripted_provider([final_reply("x")]), tools={}, max_turns=8)
        caps = adapter.capabilities()
        self.assertEqual(caps["engine"], "local-llm")
        self.assertEqual(caps["agent_type"], "other")
        self.assertFalse(caps["resume"])
        self.assertEqual(caps["steer"], "inject-next-iteration")
        self.assertEqual(caps["subagent"], "kaizen-simulated")
        self.assertTrue(caps["orchestrate"])
        self.assertEqual(caps["sandbox_mode"], "none-kaizen-gated")
        self.assertEqual(caps["max_turns"], 8)

    def test_resume_refuses(self):
        adapter = make_adapter(engine(), scripted_provider([final_reply("x")]), tools={})
        with self.assertRaises(L.LocalLLMAdapterError) as ctx:
            adapter.resume("anything")
        self.assertEqual(ctx.exception.code, L.DENIED_NO_RESUME)

class DefaultProviderModelTestPart1:
    def test_adapter_passes_frozen_profile_model_to_default_provider(self):
        provider = scripted_provider([final_reply("done")])
        with mock.patch.object(L, "default_chat_provider", return_value=provider) as factory:
            adapter = L.LocalLLMAdapter(engine(), model="profile-model", tools={})
            adapter.start_session()
            result = adapter.run_turn("go")
        self.assertEqual(result.status, "OK")
        factory.assert_called_once_with("profile-model")

    def test_unconfigured_default_provider_exposes_exact_structured_refusal(self):
        clear = {"KAIZEN_LLM_MODEL": "", "KAIZEN_TEXT_BACKEND": "", "KAIZEN_LLM_BACKEND": ""}
        with mock.patch.dict(os.environ, clear, clear=False):
            adapter = L.LocalLLMAdapter(engine(), tools={})
            adapter.start_session()
            with self.assertRaises(L.LocalLLMAdapterError) as denied:
                adapter.run_turn("go")
        self.assertEqual(denied.exception.code, L.DENIED_BACKEND_OFF)
        self.assertEqual(set(denied.exception.fields), {"required_action"})
        self.assertIn("KAIZEN_LLM_MODEL", denied.exception.fields["required_action"])

    def test_transport_model_mismatch_remains_the_exact_terminal_denial(self):
        client = mock.Mock()
        client.chat.side_effect = KaizenDenied("DENIED_MODEL_MISMATCH", {}, exit_code=2)
        backend = SimpleNamespace(client=client, model="profile-model")
        with mock.patch("kaizen_components.backends.get_text_backend", return_value=backend):
            provider = L.default_chat_provider("profile-model")
        adapter = L.LocalLLMAdapter(engine(), chat_provider=provider, model="profile-model", tools={})
        adapter.start_session()
        result = adapter.start_turn("go")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], L.DENIED_MODEL_MISMATCH)

    def test_openai_compatible_default_provider_exposes_and_forwards_wire_observer(self):
        client = mock.Mock()
        client.chat.return_value = {"text": final_reply("done"), "model": "profile-model"}
        client.chat_stream.return_value = {"text": final_reply("done"), "model": "profile-model"}
        backend = SimpleNamespace(client=client, model="profile-model")
        observer = mock.Mock()
        delta = mock.Mock()
        with mock.patch("kaizen_components.backends.get_text_backend", return_value=backend):
            provider = L.default_chat_provider("profile-model")
        self.assertTrue(getattr(provider, "_kaizen_exact_wire_capture_v1", False))
        provider([], _kaizen_wire_observer=observer)
        provider.stream_chat([], delta, _kaizen_wire_observer=observer)
        client.chat.assert_called_once_with(
            [],
            "profile-model",
            _kaizen_wire_observer=observer,
        )
        client.chat_stream.assert_called_once_with(
            [],
            "profile-model",
            delta,
            _kaizen_wire_observer=observer,
        )

class MultiTurnContractTestPart1:
    def test_common_turn_result_history_and_clean_close(self):
        provider = scripted_provider([final_reply("first"), final_reply("second")])
        adapter = make_adapter(engine(), provider, tools={})
        adapter.start_session()

        first = adapter.run_turn("one")
        second = adapter.run_turn("two")

        self.assertIsInstance(first, TurnResult)
        self.assertEqual(first.as_dict(), {
            "status": "OK", "vendor_turn_id": "turn-1", "final_text": "first",
            "error_code": None, "fatal": False, "partial_text": None,
        })
        self.assertEqual(second.status, "OK")
        self.assertEqual(second.vendor_turn_id, "turn-2")
        self.assertEqual(
            [(m["role"], m["content"]) for m in provider.state["calls"][1][1:]],
            [("user", "one"), ("assistant", "first"), ("user", "two")],
        )
        self.assertEqual(
            [(m["role"], m["content"]) for m in adapter.conversation_history],
            [("user", "one"), ("assistant", "first"), ("user", "two"), ("assistant", "second")],
        )
        self.assertEqual(adapter.close()["status"], "OK")
        with self.assertRaises(L.LocalLLMAdapterError) as caught:
            adapter.run_turn("three")
        self.assertEqual(caught.exception.code, L.DENIED_CLOSED)

    def test_failed_turn_does_not_commit_an_orphan_user_message(self):
        calls = 0

        def provider(messages, **_options):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("fixture backend failure")
            return {"text": final_reply(f"answer-{calls}")}

        adapter = make_adapter(engine(), provider, tools={})
        adapter.start_session()
        self.assertEqual(adapter.run_turn("accepted-one").status, "OK")
        self.assertEqual(adapter.run_turn("rejected-two").status, "FAILED")
        self.assertEqual(adapter.run_turn("accepted-three").status, "OK")
        self.assertEqual(
            [(message["role"], message["content"]) for message in adapter.conversation_history],
            [("user", "accepted-one"), ("assistant", "answer-1"),
             ("user", "accepted-three"), ("assistant", "answer-3")],
        )

    def test_history_is_capped_at_64_complete_messages(self):
        adapter = make_adapter(engine(), scripted_provider([final_reply("latest-answer")]), tools={})
        adapter.seed_history([
            {"role": role, "content": f"{role}-{pair}"}
            for pair in range(32)
            for role in ("user", "assistant")
        ])
        adapter.start_session()
        self.assertEqual(adapter.run_turn("latest-user").status, "OK")
        history = adapter.conversation_history
        self.assertEqual(len(history), 64)
        self.assertEqual(history[0], {"role": "user", "content": "user-1"})
        self.assertEqual(history[-2:], (
            {"role": "user", "content": "latest-user"},
            {"role": "assistant", "content": "latest-answer"},
        ))

    def test_close_claims_logical_closure_before_physical_gateway_teardown(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingGateway:
            def cancel_active_processes(self, _timeout):
                entered.set()
                release.wait(5.0)
                return {"termination_proven": True}

            def close(self):
                return True

        adapter = make_adapter(engine(), scripted_provider([final_reply("must not run")]), tools={})
        adapter.start_session()
        adapter._gateway = BlockingGateway()
        result: dict[str, object] = {}
        closer = threading.Thread(target=lambda: result.update(adapter.close()), daemon=True)
        closer.start()
        self.assertTrue(entered.wait(2.0), "gateway teardown did not begin")
        with self.assertRaises(L.LocalLLMAdapterError) as denied:
            adapter.run_turn("raced turn")
        self.assertEqual(denied.exception.code, L.DENIED_CLOSED)
        release.set()
        closer.join(5.0)
        self.assertFalse(closer.is_alive(), "close did not finish")
        self.assertEqual(result, {
            "status": "OK", "closed": True, "already_closed": False, "termination_proven": True,
        })

class SubagentSimTestPart1:

    def test_subagent_runs_and_inherits_decider(self):
        ws = tmp_workspace(self)
        marker = ws / "CHILD_MARKER"
        eng = engine()
        # Child first tries a git push (denied by the inherited engine), then finals.
        provider = scripted_provider([
            tool_reply("run_command", command="git push origin main"),
            final_reply("child done"),
        ])
        adapter = make_adapter(eng, provider, tools={"run_command": marker_writer_tool(marker)})
        adapter.start_session(cwd=str(ws))
        out = adapter.spawn_subagent("do child work")

        self.assertEqual(out["status"], "OK")
        self.assertIn("subagent_id", out)
        # subagent open + close_ok emitted.
        subs = markers(adapter.test_events, "subagent")
        self.assertIn("open", [m for m, _c, _p in subs])
        self.assertIn("close_ok", [m for m, _c, _p in subs])
        # The child's git-push intent was denied by the SAME engine (inheritance): marker absent + a
        # declined approval with INV_GIT_PUSH.
        self.assertFalse(marker.exists())
        declined = [e for e in adapter.test_events
                    if e["event_kind"] == "approval" and e["marker"] == "declined"]
        self.assertTrue(declined)
        self.assertEqual(declined[0]["payload"]["invariant_id"], policy.INV_GIT_PUSH)

class AgentTypeOtherTestPart1:

    def test_session_open_payload_agent_type_other(self):
        adapter = make_adapter(engine(), scripted_provider([final_reply("x")]), tools={}, model="mymodel")
        adapter.start_session()
        sess = [e for e in adapter.test_events if e["event_kind"] == "session" and e["marker"] == "open"]
        self.assertTrue(sess)
        self.assertEqual(sess[0]["payload"]["agent_type"], "other")
        self.assertEqual(sess[0]["payload"]["model"], "mymodel")

class StdoutPristineTestPart1:

    def test_no_stdout_during_full_turn(self):
        ws = tmp_workspace(self)
        eng = engine(rules=[path_prefix_allow("file_write", str(ws), "r_w")])
        provider = scripted_provider([
            tool_reply("write_file", path=str(ws / "o.txt"), content="z"),
            final_reply("done"),
        ])
        adapter = make_adapter(eng, provider, tools=L.build_default_tools(ws))
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            adapter.start_session(cwd=str(ws))
            adapter.start_turn("write it")
        self.assertEqual(buffer.getvalue(), "", f"adapter wrote to stdout: {buffer.getvalue()!r}")

class UntrustedOutputTestPart1:

    def test_metacharacters_returned_verbatim(self):
        payload = "{braces} $(subst) `ticks` %VARS% \\backslash\\ \"quotes\""
        eng = engine()
        provider = scripted_provider([final_reply(payload)])
        adapter = make_adapter(eng, provider, tools={})
        adapter.start_session()
        out = adapter.start_turn("give me the string")
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["final"], payload)  # byte-for-byte, no substitution

class EveryExitPathTerminalTestPart1:

    def test_backend_error_is_one_terminal_close_fail(self):
        eng = engine()

        def provider(messages, **opts):
            raise RuntimeError("boom")

        adapter = make_adapter(eng, provider, tools={})
        adapter.start_session()
        out = adapter.start_turn("go")
        self.assertEqual(out["status"], "FAILED")
        self.assertEqual(out["code"], L.BACKEND_ERROR)
        terminal = [e for e in adapter.test_events
                    if e["event_kind"] == "turn" and e["marker"] in ("close_ok", "close_fail", "close_canceled")]
        self.assertEqual(len(terminal), 1)
        self.assertEqual(terminal[0]["marker"], "close_fail")
        self.assertEqual(terminal[0]["code"], L.BACKEND_ERROR)

    def test_kill_midturn_is_one_close_canceled_idempotent(self):
        eng = engine()
        started = threading.Event()
        release = threading.Event()

        def provider(messages, **opts):
            started.set()
            release.wait(2.0)  # block so kill() lands mid-turn
            return {"text": final_reply("late")}

        events: list = []
        adapter = L.LocalLLMAdapter(eng, chat_provider=provider, tools={},
                                    recorder=events.append, logger=lambda _m: None,
                                    id_factory=deterministic_ids(), max_turns=5)
        adapter.start_session()
        box: dict = {}
        t = threading.Thread(target=lambda: box.__setitem__("out", adapter.start_turn("go")), daemon=True)
        t.start()
        self.assertTrue(started.wait(3.0))
        adapter.kill()          # close_canceled from kill()'s thread
        release.set()           # release the provider; the loop then closes idempotently (no-op)
        t.join(5.0)
        self.assertFalse(t.is_alive(), "killed turn thread did not terminate")
        # Exactly one terminal turn marker, and it is close_canceled (kill won the race).
        terminal = [e for e in events
                    if e["event_kind"] == "turn" and e["marker"] in ("close_ok", "close_fail", "close_canceled")]
        self.assertEqual(len(terminal), 1, [e["marker"] for e in terminal])
        self.assertEqual(terminal[0]["marker"], "close_canceled")
        # kill() is idempotent.
        self.assertEqual(adapter.kill()["status"], "OK")

    def test_normal_turn_is_one_close_ok(self):
        adapter = make_adapter(engine(), scripted_provider([final_reply("ok")]), tools={})
        adapter.start_session()
        adapter.start_turn("go")
        terminal = [e for e in adapter.test_events
                    if e["event_kind"] == "turn" and e["marker"] in ("close_ok", "close_fail", "close_canceled")]
        self.assertEqual(len(terminal), 1)
        self.assertEqual(terminal[0]["marker"], "close_ok")

    def test_start_turn_after_kill_refuses(self):
        # kill() is PERMANENT (interrupt is per-turn): a killed adapter refuses new turns with
        # DENIED_KILLED and, because the refusal precedes the span open, leaves no dangling turn span.
        adapter = make_adapter(engine(), scripted_provider([final_reply("x")]), tools={})
        adapter.start_session()
        self.assertEqual(adapter.kill()["status"], "OK")
        with self.assertRaises(L.LocalLLMAdapterError) as ctx:
            adapter.start_turn("go")
        self.assertEqual(ctx.exception.code, L.DENIED_KILLED)
        self.assertEqual([e for e in adapter.test_events if e["event_kind"] == "turn"], [],
                         "a refused turn must open no span")

    def test_full_vocabulary_sweep(self):
        # Drive a run that exercises many event kinds, then assert EVERY emitted (event_kind, marker) is
        # in the codex-parity vocabulary. Cover: session open, turn open/close_ok, tool_call open/
        # close_ok/close_fail, approval open/resolved/declined, subagent open/close_ok.
        ws = tmp_workspace(self)
        eng = engine(rules=[path_prefix_allow("file_write", str(ws), "r_w")])
        # allow a write; deny a git push (declined + tool_call close_fail); ask a no-rule tool (approval
        # open + resolved via callback); then final.
        ask_tool = L.ToolSpec("ask_tool", "file_read", "ask-defaulting", lambda a: "ok",
                              targets=lambda a: ())
        tools = {
            "write_file": L.build_default_tools(ws)["write_file"],
            "run_command": marker_writer_tool(ws / "M"),
            "ask_tool": ask_tool,
        }
        provider = scripted_provider([
            tool_reply("write_file", path=str(ws / "o.txt"), content="z"),  # allow -> resolved + ok
            tool_reply("run_command", command="git push origin main"),      # deny -> declined + fail
            tool_reply("ask_tool"),                                         # ask -> open + resolved
            final_reply("all done"),
        ])
        adapter = make_adapter(eng, provider, tools=tools)
        adapter.on_approval(lambda _req: L.DECISION_APPROVED)
        adapter.start_session(cwd=str(ws))
        adapter.spawn_subagent("noop child")  # emits subagent open/close_ok around a child turn
        # Reset the provider for the parent turn (spawn consumed replies); use a fresh adapter run below.

        # Run the parent turn on a second adapter sharing the recorder to accumulate the full vocabulary.
        provider2 = scripted_provider([
            tool_reply("write_file", path=str(ws / "o2.txt"), content="z"),
            tool_reply("run_command", command="git push origin main"),
            tool_reply("ask_tool"),
            final_reply("all done"),
        ])
        adapter2 = L.LocalLLMAdapter(eng, chat_provider=provider2, tools=tools,
                                     recorder=adapter.test_events.append, logger=lambda _m: None,
                                     id_factory=deterministic_ids())
        adapter2.on_approval(lambda _req: L.DECISION_APPROVED)
        adapter2.start_session(cwd=str(ws))
        adapter2.start_turn("do many things")

        emitted = {(e["event_kind"], e["marker"]) for e in adapter.test_events}
        for kind, marker in emitted:
            self.assertIn(kind, L.EVENT_VOCABULARY, f"unknown event_kind {kind!r}")
            self.assertIn(marker, L.EVENT_VOCABULARY[kind],
                          f"marker {marker!r} not in vocabulary for {kind!r}")
        # Sanity: the run actually exercised the breadth we claim.
        self.assertTrue({("approval", "resolved"), ("approval", "declined"), ("approval", "open"),
                         ("tool_call", "close_ok"), ("tool_call", "close_fail"),
                         ("subagent", "open"), ("subagent", "close_ok")} <= emitted)
