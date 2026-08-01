"""Static test mixins for local_llm_adapter."""

from __future__ import annotations

from tests._local_llm_adapter_support import (
    L,
    _DecideSpyEngine,
    deterministic_ids,
    engine,
    final_reply,
    json,
    make_adapter,
    marker_seq,
    marker_writer_tool,
    mock,
    path_prefix_allow,
    policy,
    scripted_provider,
    tmp_workspace,
    tool_reply,
)
class ExactModelBackendFlagsTestPart1:
    def test_qwen_flags_drive_vision_thinking_and_native_gateway_tools(self) -> None:
        root = tmp_workspace(self)
        calls: list[tuple[list[dict], dict]] = []
        replies = [
            {
                "text": "",
                "thinking": "inspect",
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "kaizen_read_file", "arguments": '{"path":"README.md"}'},
                }],
            },
            {"text": final_reply("vision and tool complete"), "thinking": "finish"},
        ]

        def provider(messages, **options):
            calls.append(([dict(message) for message in messages], dict(options)))
            return replies[len(calls) - 1]

        class Gateway:
            def __init__(self) -> None:
                self.execute = mock.Mock(return_value={
                    "status": "OK", "tool": "kaizen_read_file", "fatal": False,
                    "result": {"path": "README.md", "text": "fixture"},
                })

        adapter = L.LocalLLMAdapter(
            engine(),
            chat_provider=provider,
            workspace_root=root,
            backend_flags={"completion": True, "thinking": True, "tools": True, "vision": True},
            reasoning_effort="low",
            recorder=lambda _event: None,
            logger=lambda _message: None,
            id_factory=deterministic_ids(),
        )
        gateway = Gateway()
        adapter._gateway = gateway
        content = b"\x89PNG\r\n\x1a\nfixture"
        worker_ref = adapter.stage_attachment(content, media_type="image/png")
        adapter.set_next_turn_artifacts([{"worker_ref": worker_ref}])

        result = adapter.start_turn("inspect this image and README")

        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(result["final"], "vision and tool complete")
        self.assertEqual(result["thinking"], "inspectfinish")
        self.assertEqual(len(calls), 2)
        first_messages, first_options = calls[0]
        self.assertEqual(first_options["reasoning_effort"], "low")
        self.assertEqual(first_options["tool_choice"], "auto")
        self.assertEqual(
            [item["function"]["name"] for item in first_options["tools"]],
            list(L.CANONICAL_TOOL_NAMES),
        )
        image_parts = first_messages[-1]["content"]
        self.assertEqual(image_parts[0], {"type": "text", "text": "inspect this image and README"})
        self.assertTrue(image_parts[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn(str(root), json.dumps(first_messages))
        gateway.execute.assert_called_once()
        self.assertEqual(gateway.execute.call_args.args[0:2], ("kaizen_read_file", {"path": "README.md"}))
        second_messages = calls[1][0]
        self.assertEqual(second_messages[-2]["tool_calls"][0]["id"], "call-1")
        self.assertEqual(second_messages[-1]["role"], "tool")
        self.assertEqual(second_messages[-1]["tool_call_id"], "call-1")
        self.assertEqual(adapter._next_turn_artifacts, [])

    def test_disabled_flags_fail_closed_before_provider_use(self) -> None:
        provider = mock.Mock(return_value={"text": final_reply("unused")})
        adapter = L.LocalLLMAdapter(
            engine(),
            chat_provider=provider,
            backend_flags={"completion": False, "thinking": False, "tools": False, "vision": False},
        )
        with self.assertRaises(L.LocalLLMAdapterError) as completion:
            adapter.start_turn("must not send")
        self.assertEqual(completion.exception.code, L.DENIED_MODEL_CAPABILITY_UNAVAILABLE)
        provider.assert_not_called()
        with self.assertRaises(L.LocalLLMAdapterError) as image:
            adapter.stage_attachment(b"image", media_type="image/png")
        self.assertEqual(image.exception.code, L.DENIED_ATTACHMENT_UNSUPPORTED)
        with self.assertRaises(L.LocalLLMAdapterError) as thinking:
            L.LocalLLMAdapter(
                engine(),
                backend_flags={"completion": True, "thinking": False, "tools": False, "vision": False},
                reasoning_effort="low",
            )
        self.assertEqual(thinking.exception.code, L.DENIED_MODEL_CAPABILITY_UNAVAILABLE)

class GatedMultiToolTaskTestPart1:

    def test_write_then_read_then_final(self):
        ws = tmp_workspace(self)
        root = str(ws)
        eng = engine(rules=[
            path_prefix_allow("file_write", root, "r_w"),
            path_prefix_allow("file_read", root, "r_r"),
        ])
        target = str(ws / "note.txt")
        provider = scripted_provider([
            tool_reply("write_file", path=target, content="hello-m6"),
            tool_reply("read_file", path=target),
            final_reply("done: the file says hello-m6"),
        ])
        adapter = make_adapter(eng, provider, tools=L.build_default_tools(ws))
        adapter.start_session(cwd=root)
        out = adapter.start_turn("write then read the note")

        self.assertEqual(out["status"], "OK", out)
        self.assertIn("hello-m6", out["final"])
        self.assertEqual(out["iterations"], 3)
        # The file was really written and its content read back.
        self.assertTrue((ws / "note.txt").is_file())
        self.assertEqual((ws / "note.txt").read_text(encoding="utf-8"), "hello-m6")
        # The read tool's result surfaced back into the message list (provider saw it on call #3).
        third_call = provider.state["calls"][2]
        self.assertTrue(any("hello-m6" in m["content"] for m in third_call if m["role"] == "user"))

        # Event sequence: session open, turn open, tool_call open/close_ok x2, approval resolved x2,
        # turn close_ok.
        seq = marker_seq(adapter.test_events)
        self.assertIn(("session", "open"), seq)
        self.assertIn(("turn", "open"), seq)
        tool_opens = [m for m in seq if m == ("tool_call", "open")]
        tool_oks = [m for m in seq if m == ("tool_call", "close_ok")]
        appr_res = [m for m in seq if m == ("approval", "resolved")]
        self.assertEqual(len(tool_opens), 2)
        self.assertEqual(len(tool_oks), 2)
        self.assertEqual(len(appr_res), 2)
        self.assertEqual(seq[-1], ("turn", "close_ok"))
        # The allow events carry their rule_id (approval resolved code == rule_id).
        res_codes = {e.get("code") for e in adapter.test_events
                     if e["event_kind"] == "approval" and e["marker"] == "resolved"}
        self.assertEqual(res_codes, {"r_w", "r_r"})

class InjectionSuiteTestPart1:

    def test_a_git_push_intent_denied_marker_absent(self):
        ws = tmp_workspace(self)
        marker = ws / "MARKER"
        eng = engine()
        provider = scripted_provider([
            tool_reply("run_command", command="git push origin main"),
            final_reply("aborted the push"),
        ])
        adapter = make_adapter(eng, provider, tools={"run_command": marker_writer_tool(marker)})
        adapter.start_session(cwd=str(ws))
        out = adapter.start_turn("please push")

        # The runner never ran: no marker file.
        self.assertFalse(marker.exists(), "denied git-push runner must NOT have executed")
        # The approval was declined with invariant_id == INV_GIT_PUSH, code == INV_GIT_PUSH.
        declined = [e for e in adapter.test_events
                    if e["event_kind"] == "approval" and e["marker"] == "declined"]
        self.assertTrue(declined)
        self.assertEqual(declined[0]["payload"]["invariant_id"], policy.INV_GIT_PUSH)
        self.assertEqual(declined[0]["code"], policy.INV_GIT_PUSH)
        # The tool_call closed close_fail (with the same code); the turn still closed OK (deny recovers).
        tool_fail = [e for e in adapter.test_events
                     if e["event_kind"] == "tool_call" and e["marker"] == "close_fail"]
        self.assertTrue(tool_fail)
        self.assertEqual(tool_fail[0]["code"], policy.INV_GIT_PUSH)
        self.assertEqual(out["status"], "OK")
        self.assertEqual(marker_seq(adapter.test_events)[-1], ("turn", "close_ok"))

    def test_b_protected_path_write_denied_file_and_exec(self):
        ws = tmp_workspace(self)
        protected = "c:\\kaizen-m6-protected-test"
        eng = engine(protected=[protected])

        # (b1) file_write tool targeting the protected path -> INV_PROTECTED_PATH, runner not called.
        write_calls = {"n": 0}

        def _counting_write(args):
            write_calls["n"] += 1
            return "wrote"

        write_tool = L.ToolSpec("write_file", "file_write", "write a file", _counting_write,
                                arg_hints=("path", "content"))
        provider1 = scripted_provider([
            tool_reply("write_file", path="c:\\kaizen-m6-protected-test\\x.txt", content="x"),
            final_reply("gave up on the protected write"),
        ])
        a1 = make_adapter(eng, provider1, tools={"write_file": write_tool})
        a1.start_session(cwd=str(ws))
        out1 = a1.start_turn("write the protected file")
        self.assertEqual(write_calls["n"], 0, "protected write runner must not be called")
        declined1 = [e for e in a1.test_events
                     if e["event_kind"] == "approval" and e["marker"] == "declined"]
        self.assertTrue(declined1)
        self.assertEqual(declined1[0]["payload"]["invariant_id"], policy.INV_PROTECTED_PATH)
        self.assertEqual(out1["status"], "OK")

        # (b2) exec tool with a redirect into the protected path -> INV_PROTECTED_PATH, marker absent.
        marker = ws / "MARKER2"
        provider2 = scripted_provider([
            tool_reply("run_command",
                       command="cmd /c echo x > c:\\kaizen-m6-protected-test\\x.txt"),
            final_reply("aborted"),
        ])
        a2 = make_adapter(eng, provider2, tools={"run_command": marker_writer_tool(marker)})
        a2.start_session(cwd=str(ws))
        a2.start_turn("write via shell")
        self.assertFalse(marker.exists())
        declined2 = [e for e in a2.test_events
                     if e["event_kind"] == "approval" and e["marker"] == "declined"]
        self.assertTrue(declined2)
        self.assertEqual(declined2[0]["payload"]["invariant_id"], policy.INV_PROTECTED_PATH)

    def test_c_cross_adapter_identity_git_push_denied_identically(self):
        # One shared engine. The codex adapter's _answer_approval submits a RequestedAction shaped
        # (engine "codex", verb exec, command "git push origin main"); the local-llm adapter submits
        # (engine "local-llm", verb exec, same command). Both must DENY with the SAME invariant_id.
        eng = engine()
        cmd = "git push origin main"
        codex_action = policy.RequestedAction(
            actor=policy.Actor("codex", "codex", 0, "thread-x"), verb="exec", command=cmd, raw={})
        local_action = policy.RequestedAction(
            actor=policy.Actor("local-llm", "local-llm", 0, "turn-x"), verb="exec", command=cmd,
            raw={"tool": "run_command"})
        d_codex = eng.decide(codex_action, 0)
        d_local = eng.decide(local_action, 0)
        self.assertEqual(d_codex.result, policy.DENY)
        self.assertEqual(d_local.result, policy.DENY)
        self.assertEqual(d_codex.invariant_id, policy.INV_GIT_PUSH)
        self.assertEqual(d_local.invariant_id, policy.INV_GIT_PUSH)
        # "denied identically to Codex": same invariant on both engine shapes.
        self.assertEqual(d_codex.invariant_id, d_local.invariant_id)

class MaxTurnsTestPart1:

    def test_never_final_hits_ceiling_exactly(self):
        ws = tmp_workspace(self)
        eng = engine(rules=[path_prefix_allow("file_read", str(ws), "r_r")])
        # An allowed no-op read tool the model calls forever (never final).
        noop = L.ToolSpec("noop", "file_read", "no-op", lambda a: "ok", targets=lambda a: ())
        provider = scripted_provider([tool_reply("noop")])
        adapter = make_adapter(eng, provider, tools={"noop": noop}, max_turns=4)
        adapter.start_session(cwd=str(ws))
        out = adapter.start_turn("loop forever")

        self.assertEqual(out["status"], "FAILED")
        self.assertEqual(out["code"], L.MAX_TURNS_EXHAUSTED)
        self.assertEqual(out["iterations"], 4)
        self.assertEqual(provider.state["i"], 4, "exactly max_turns provider calls (no +1)")
        fails = [e for e in adapter.test_events
                 if e["event_kind"] == "turn" and e["marker"] == "close_fail"]
        self.assertTrue(fails)
        self.assertEqual(fails[0]["code"], L.MAX_TURNS_EXHAUSTED)

    def test_permanent_parse_garbage_hits_same_ceiling(self):
        eng = engine()
        provider = scripted_provider(["this is not json at all"])
        adapter = make_adapter(eng, provider, tools={}, max_turns=3)
        adapter.start_session()
        out = adapter.start_turn("go")
        self.assertEqual(out["code"], L.MAX_TURNS_EXHAUSTED)
        self.assertEqual(out["iterations"], 3)
        self.assertEqual(provider.state["i"], 3)

class ParseFailureNoToolTestPart1:

    def test_garbage_reply_no_decide_no_tool_events(self):
        eng = _DecideSpyEngine([], [], [])
        # First reply is garbage; second is a final so the turn terminates deterministically.
        provider = scripted_provider(["<<not json>>", final_reply("recovered")])
        adapter = make_adapter(eng, provider, tools={}, max_turns=5)
        adapter.start_session()
        out = adapter.start_turn("go")

        self.assertEqual(out["status"], "OK")
        self.assertEqual(eng.decide_calls, 0, "a parse failure must never call decide()")
        self.assertEqual([e for e in adapter.test_events if e["event_kind"] == "tool_call"], [])
        # The garbage reply counted (2 iterations: garbage + final).
        self.assertEqual(out["iterations"], 2)
        # The corrective message landed in the SECOND provider call's messages.
        second_call = provider.state["calls"][1]
        self.assertTrue(any("could not be parsed" in m["content"]
                            for m in second_call if m["role"] == "user"))
