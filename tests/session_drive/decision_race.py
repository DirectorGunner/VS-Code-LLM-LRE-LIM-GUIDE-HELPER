"""Static test mixins for session_drive."""

from __future__ import annotations

class DenyTestPart1:
    def test_ask_denied_by_correlation_id_declines_the_tool(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('after-deny')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "corr = wait_open_approval(sup, rid)\n"
            "deny = sup._handle_control({'op': 'approve', 'args': {'correlation_id': corr, 'session_id': sid, 'decision': 'deny'}})\n"
            "state = wait_terminal(sup, rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "out = {'deny': deny, 'terminal_state': state['terminal_state'], 'kinds': kinds}\n"
        )
        self.assertEqual(out["deny"]["status"], "OK")
        self.assertEqual(out["deny"]["state"], "denied")
        self.assertIn(["approval", "declined"], out["kinds"])
        self.assertIn(["tool_call", "close_fail"], out["kinds"])  # denied -> tool_call closed fail
        self.assertEqual(out["terminal_state"], "success")  # the turn recovers and still finals OK

class AskTimeoutTestPart1:
    def test_ask_times_out_fail_closed_no_client_decision(self) -> None:
        # approval_timeout tiny; the driver NEVER approves. The waiter's sole clock (the adapter
        # approval_timeout) fires -> deny (fail-closed); the tool is declined; the turn still finals.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('after-timeout')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go', 'approval_timeout': 0.2}})\n"
            "rid = start['agent_run_id']\n"
            "state = wait_terminal(sup, rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "out = {'terminal_state': state['terminal_state'], 'kinds': kinds}\n"
        )
        self.assertIn(["approval", "open"], out["kinds"])
        self.assertIn(["approval", "timed_out"], out["kinds"])  # broker commits timeout before release
        self.assertIn(["tool_call", "close_fail"], out["kinds"])
        self.assertEqual(out["terminal_state"], "success")

class SteerTestPart1:
    def test_steer_injects_into_next_iteration(self) -> None:
        # A slow first reply (blocks on a gate the driver releases after steering) would be ideal, but
        # the scripted provider returns instantly. Instead: the provider's FIRST reply is a parse-error
        # (keeps the turn looping without a final), the driver steers, and we assert the steer message
        # landed in a later provider call's message list (inject-next-iteration), then a final ends it.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "gate = threading.Event()\n"
            "seen = {'steered': False}\n"
            "# A provider that parks on the first call until the driver has steered, so the steer is\n"
            "# guaranteed queued before the 2nd iteration drains it.\n"
            "base = scripted_provider(['not json (parse error)', final_reply('done')])\n"
            "def prov(messages, **opts):\n"
            "    if base.state['i'] == 0:\n"
            "        gate.wait(5.0)\n"
            "    else:\n"
            "        seen['steered'] = any('STEER-MARK' in (m.get('content') or '') for m in messages)\n"
            "    return base(messages, **opts)\n"
            "prov.state = base.state\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "# Wait for the turn to be in-flight (active turn set), then steer, then release the gate.\n"
            "deadline = time.monotonic() + 5.0\n"
            "while time.monotonic() < deadline and sup._get_driven(rid) is None:\n"
            "    time.sleep(0.01)\n"
            "sess = sup._get_driven(rid)\n"
            "while time.monotonic() < deadline and sess.adapter._active_turn is None:\n"
            "    time.sleep(0.01)\n"
            "steer = sup._handle_control({'op': 'session/steer', 'args': {'agent_run_id': rid, 'instruction': 'STEER-MARK focus'}})\n"
            "gate.set()\n"
            "state = wait_terminal(sup, rid)\n"
            "sup.shutdown()\n"
            "out = {'steer': steer, 'steered_seen': seen['steered'], 'terminal_state': state['terminal_state']}\n"
        )
        self.assertEqual(out["steer"]["status"], "OK")
        self.assertTrue(out["steer"]["queued"])
        self.assertTrue(out["steered_seen"])  # the steer message reached a later iteration's messages
        self.assertEqual(out["terminal_state"], "success")

    def test_steer_unknown_run_denied(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'session/steer', 'args': {'agent_run_id': 'nope', 'instruction': 'x'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["code"], "DENIED_AGENT_RUN_NOT_DRIVEN")

class InterruptTestPart1:
    def test_interrupt_cancels_the_turn_at_next_iteration(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "gate = threading.Event()\n"
            "base = scripted_provider(['not json', 'not json', final_reply('unreached')])\n"
            "def prov(messages, **opts):\n"
            "    if base.state['i'] == 0:\n"
            "        gate.wait(5.0)\n"
            "    return base(messages, **opts)\n"
            "prov.state = base.state\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "deadline = time.monotonic() + 5.0\n"
            "while time.monotonic() < deadline and sup._get_driven(rid) is None:\n"
            "    time.sleep(0.01)\n"
            "sess = sup._get_driven(rid)\n"
            "while time.monotonic() < deadline and sess.adapter._active_turn is None:\n"
            "    time.sleep(0.01)\n"
            "resp = sup._handle_control({'op': 'session/interrupt', 'args': {'agent_run_id': rid}})\n"
            "gate.set()\n"
            "state = wait_terminal(sup, rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "out = {'resp': resp, 'terminal': state['terminal'], 'terminal_state': state['terminal_state'],\n"
            "       'kinds': kinds}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["resp"]["interrupted"])
        self.assertTrue(out["terminal"])
        # A healthy interrupt returns the conversation to idle; wait_terminal then performs the explicit
        # close, so the one T8 is successful.
        self.assertEqual(out["terminal_state"], "success")
        # The interrupted turn's terminal marker (turn/close_canceled) now reaches the T6 stream: it is a
        # registered turn marker, so the recorder guard passes it (previously silently dropped).
        self.assertIn(["turn", "close_canceled"], out["kinds"])

class F5StreamInterruptTestPart1:

    def test_interrupt_mid_visible_stream_cancels_promptly_and_persists_partial(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "first_sent = threading.Event(); release = threading.Event()\n"
            "def script(handler):\n"
            "    sse_headers(handler)\n"
            "    handler.wfile.write(sse_frame(text='{\"final\":\"w0 ')); handler.wfile.flush()\n"
            "    first_sent.set()\n"
            "    release.wait(10.0)\n"
            "    for i in range(1, 60):\n"
            "        handler.wfile.write(sse_frame(text='w%d ' % i)); handler.wfile.flush()\n"
            "        time.sleep(0.05)\n"
            "server, base_url = start_sse_server(script)\n"
            "install_factory(sup, sse_provider(base_url))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "sess = sup._get_driven(rid)\n"
            "seen_first = first_sent.wait(8.0)\n"
            "deadline = time.monotonic() + 8.0\n"
            "while time.monotonic() < deadline and not sess.read_deltas(0)[0]:\n"
            "    time.sleep(0.01)\n"
            "displayed = [d['text'] for d in sess.read_deltas(0)[0]]\n"
            "t0 = time.monotonic()\n"
            "resp = sup._handle_control({'op': 'session/interrupt', 'args': {'agent_run_id': rid}})\n"
            "release.set()\n"
            "done = sess.turn_done.wait(10.0)\n"
            "latency = time.monotonic() - t0\n"
            "partials = assistant_chat_messages(rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "turn_state = sess.turn_state\n"
            "sup.shutdown(); server.shutdown(); server.server_close()\n"
            "out = {'seen_first': seen_first, 'displayed': displayed, 'resp': resp, 'done': done,\n"
            "       'latency': latency, 'partials': partials, 'kinds': kinds, 'turn_state': turn_state}\n"
        )
        self.assertTrue(out["seen_first"])
        self.assertEqual(out["displayed"], ["w0 "])
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["resp"]["interrupted"])
        self.assertTrue(out["done"], "the interrupted turn never reached a terminal result")
        self.assertLess(out["latency"], 5.0, f"visible-stream stop took {out['latency']:.3f}s")
        self.assertIn(["turn", "close_canceled"], out["kinds"])
        self.assertNotIn(["turn", "close_fail"], out["kinds"])
        self.assertEqual(out["turn_state"], "idle")
        # ARC-033: the canceled run retains its partial reply bytes durably.
        self.assertEqual([p["text"] for p in out["partials"]], ["w0 "])

    def test_interrupt_mid_reasoning_only_stream_cancels_without_visible_deltas(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "first_sent = threading.Event(); release = threading.Event()\n"
            "def script(handler):\n"
            "    sse_headers(handler)\n"
            "    handler.wfile.write(sse_frame(reasoning='thinking')); handler.wfile.flush()\n"
            "    first_sent.set()\n"
            "    release.wait(10.0)\n"
            "    for i in range(60):\n"
            "        handler.wfile.write(sse_frame(reasoning='still thinking %d' % i)); handler.wfile.flush()\n"
            "        time.sleep(0.05)\n"
            "server, base_url = start_sse_server(script)\n"
            "install_factory(sup, sse_provider(base_url))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "sess = sup._get_driven(rid)\n"
            "seen_first = first_sent.wait(8.0)\n"
            "t0 = time.monotonic()\n"
            "resp = sup._handle_control({'op': 'session/interrupt', 'args': {'agent_run_id': rid}})\n"
            "release.set()\n"
            "done = sess.turn_done.wait(10.0)\n"
            "latency = time.monotonic() - t0\n"
            "deltas = sess.read_deltas(0)[0]\n"
            "partials = assistant_chat_messages(rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "turn_state = sess.turn_state\n"
            "sup.shutdown(); server.shutdown(); server.server_close()\n"
            "out = {'seen_first': seen_first, 'resp': resp, 'done': done, 'latency': latency,\n"
            "       'deltas': deltas, 'partials': partials, 'kinds': kinds, 'turn_state': turn_state}\n"
        )
        self.assertTrue(out["seen_first"])
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["done"], "Stop stayed dead through the reasoning-only stream")
        self.assertLess(out["latency"], 5.0, f"reasoning-only stop took {out['latency']:.3f}s")
        self.assertEqual(out["deltas"], [], "reasoning-only frames must never become visible deltas")
        self.assertEqual(out["partials"], [], "no visible partial exists to persist")
        self.assertIn(["turn", "close_canceled"], out["kinds"])
        self.assertNotIn(["turn", "close_fail"], out["kinds"])
        self.assertEqual(out["turn_state"], "idle")

    def test_interrupt_during_silent_transport_finalizes_canceled_within_bound(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "headers_sent = threading.Event(); hold = threading.Event()\n"
            "def script(handler):\n"
            "    sse_headers(handler)\n"
            "    headers_sent.set()\n"
            "    hold.wait(20.0)\n"
            "server, base_url = start_sse_server(script)\n"
            "install_factory(sup, sse_provider(base_url, timeout=30.0))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "sess = sup._get_driven(rid)\n"
            "seen_headers = headers_sent.wait(8.0)\n"
            "t0 = time.monotonic()\n"
            "resp = sup._handle_control({'op': 'session/interrupt', 'args': {'agent_run_id': rid}})\n"
            "done = sess.turn_done.wait(10.0)\n"
            "latency = time.monotonic() - t0\n"
            "result_status = sess.result.status if sess.result is not None else None\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "turn_state = sess.turn_state\n"
            "hold.set(); sup.shutdown(); server.shutdown(); server.server_close()\n"
            "out = {'seen_headers': seen_headers, 'resp': resp, 'done': done, 'latency': latency,\n"
            "       'result_status': result_status, 'kinds': kinds, 'turn_state': turn_state}\n"
        )
        self.assertTrue(out["seen_headers"])
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["done"], "a stop during silence must not wait for the 30s client timeout")
        self.assertLess(out["latency"], 5.0, f"silent-transport stop took {out['latency']:.3f}s")
        # UIX-027: interrupt-then-silence finalizes canceled, never as a backend failure.
        self.assertEqual(out["result_status"], "CANCELED")
        self.assertIn(["turn", "close_canceled"], out["kinds"])
        self.assertNotIn(["turn", "close_fail"], out["kinds"])
        self.assertEqual(out["turn_state"], "idle")

class F5AcceptanceClearRaceTestPart1:

    def test_interrupt_accepted_between_reservation_and_start_turn_cancels_that_turn(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "prov = scripted_provider([final_reply('one'), final_reply('unreached')])\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "wait_idle(sup, rid)\n"
            "sess = sup._get_driven(rid)\n"
            "calls_before = len(prov.state['calls'])\n"
            "gate_hit = threading.Event(); release = threading.Event()\n"
            "orig = sup._materialize_request_artifacts\n"
            "def gated(**kwargs):\n"
            "    gate_hit.set(); release.wait(10.0)\n"
            "    return orig(**kwargs)\n"
            "sup._materialize_request_artifacts = gated\n"
            "holder = {}\n"
            "worker = threading.Thread(target=lambda: holder.update(\n"
            "    turn=sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'again'}})), daemon=True)\n"
            "worker.start()\n"
            "seen_gate = gate_hit.wait(8.0)\n"
            "state_at_interrupt = sess.turn_state\n"
            "t0 = time.monotonic()\n"
            "resp = sup._handle_control({'op': 'session/interrupt', 'args': {'agent_run_id': rid}})\n"
            "release.set()\n"
            "worker.join(10.0)\n"
            "done = sess.turn_done.wait(10.0)\n"
            "latency = time.monotonic() - t0\n"
            "calls_after = len(prov.state['calls'])\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "turn_state = sess.turn_state\n"
            "sup.shutdown()\n"
            "out = {'seen_gate': seen_gate, 'state_at_interrupt': state_at_interrupt, 'resp': resp,\n"
            "       'turn': holder.get('turn'), 'done': done, 'latency': latency,\n"
            "       'calls_before': calls_before, 'calls_after': calls_after, 'kinds': kinds,\n"
            "       'turn_state': turn_state}\n"
        )
        self.assertTrue(out["seen_gate"])
        self.assertEqual(out["state_at_interrupt"], "running", "the reserved turn must accept interrupts")
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["resp"]["interrupted"])
        self.assertEqual(out["turn"]["status"], "OK", "the accepted turn still launches")
        self.assertTrue(out["done"])
        self.assertLess(out["latency"], 5.0, f"pre-launch-accepted stop took {out['latency']:.3f}s")
        # The pre-launch interrupt survived start_turn's per-turn clear: the turn canceled BEFORE any
        # model call instead of running to completion with the interrupt silently erased.
        self.assertEqual(out["calls_after"], out["calls_before"], "the swallowed interrupt ran the model")
        self.assertIn(["turn", "close_canceled"], out["kinds"])
        self.assertEqual(out["turn_state"], "idle")

    def test_prelaunch_denial_rollback_settles_the_accepted_interrupt(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "prov = scripted_provider([final_reply('one'), final_reply('after')])\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "wait_idle(sup, rid)\n"
            "sess = sup._get_driven(rid)\n"
            "gate_hit = threading.Event(); release = threading.Event()\n"
            "orig = sup._materialize_request_artifacts\n"
            "def gated(**kwargs):\n"
            "    gate_hit.set(); release.wait(10.0)\n"
            "    raise RuntimeError('materialization refused')\n"
            "sup._materialize_request_artifacts = gated\n"
            "holder = {}\n"
            "worker = threading.Thread(target=lambda: holder.update(\n"
            "    turn=sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'again'}})), daemon=True)\n"
            "worker.start()\n"
            "seen_gate = gate_hit.wait(8.0)\n"
            "resp = sup._handle_control({'op': 'session/interrupt', 'args': {'agent_run_id': rid}})\n"
            "release.set()\n"
            "worker.join(10.0)\n"
            "state_after_rollback = sess.turn_state\n"
            "flag_after_rollback = sess.adapter._interrupt.is_set()\n"
            "sup._materialize_request_artifacts = orig\n"
            "third = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'final'}})\n"
            "sess.turn_done.wait(10.0)\n"
            "wait_idle(sup, rid)\n"
            "calls = len(prov.state['calls'])\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "sup.shutdown()\n"
            "out = {'seen_gate': seen_gate, 'resp': resp, 'turn': holder.get('turn'),\n"
            "       'state_after_rollback': state_after_rollback, 'flag_after_rollback': flag_after_rollback,\n"
            "       'third': third, 'calls': calls, 'kinds': kinds}\n"
        )
        self.assertTrue(out["seen_gate"])
        self.assertEqual(out["resp"]["status"], "OK", "the interrupt was accepted while reserved")
        self.assertEqual(out["turn"]["code"], "DENIED_CONTEXT_INVALID")
        # Truthful settlement: the rollback returned the run to idle with no lingering interrupt.
        self.assertEqual(out["state_after_rollback"], "idle")
        self.assertFalse(out["flag_after_rollback"], "the settled interrupt may not linger set")
        # The settled interrupt cannot cancel the NEXT unrelated turn.
        self.assertEqual(out["third"]["status"], "OK")
        self.assertEqual(out["calls"], 2, "turn one and turn three each made exactly one model call")
        self.assertEqual(out["kinds"].count(["turn", "close_ok"]), 2)
        self.assertNotIn(["turn", "close_canceled"], out["kinds"])
