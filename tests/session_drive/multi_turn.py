"""Static test mixins for session_drive."""

from __future__ import annotations

class MultiTurnLifecycleTestPart1:
    def test_two_turns_share_c1_t5_history_and_finalize_only_on_close(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([final_reply('first answer'), final_reply('second answer')])\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'first prompt'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"
            "state1 = sup._safe_reduce(rid)\n"
            "ev1 = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "turn2 = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'second prompt'}})\n"
            "wait_idle(sup, rid)\n"
            "state2 = sup._safe_reduce(rid)\n"
            "ev2 = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "listed_idle = sup._handle_control({'op': 'session/list', 'args': {'controller': 'driven', 'limit': 1}})['sessions'][0]\n"
            "from kaizen_components import db\n"
            "counts = [db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id = ?', (sid,))[0],\n"
            "          db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE id = ?', (rid,))[0]]\n"
            "t8_before = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "chat = [json.loads(e['body']) for e in ev2['events'] if e['event_kind'] == 'chat_message']\n"
            "second_call = prov.state['calls'][1]\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "state3 = sup._safe_reduce(rid)\n"
            "ev3 = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "listed_closed = sup._handle_control({'op': 'session/list', 'args': {'controller': 'driven', 'limit': 1}})['sessions'][0]\n"
            "t8_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "c1_state = db.fetch_one('SELECT state FROM agent_sessions WHERE id = ?', (sid,))[0]\n"
            "sup.shutdown()\n"
            "out = {'start': start, 'turn2': turn2, 'close': close, 'counts': counts,\n"
            "       'terminal1': state1['terminal'], 'terminal2': state2['terminal'],\n"
            "       'terminal3': state3['terminal'], 'terminal_state3': state3['terminal_state'],\n"
            "       'event_state1': ev1['turn_state'], 'event_state2': ev2['turn_state'],\n"
            "       't8_before': t8_before, 't8_after': t8_after, 'chat': chat,\n"
            "       'second_call': second_call, 'seqs': [e['sequence_no'] for e in ev3['events']],\n"
            "       'c1_state': c1_state, 'listed_idle': listed_idle, 'listed_closed': listed_closed}\n"
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["turn2"]["status"], "OK")
        self.assertEqual(out["counts"], [1, 1])
        self.assertFalse(out["terminal1"])
        self.assertFalse(out["terminal2"])
        self.assertEqual(out["event_state1"], "idle")
        self.assertEqual(out["event_state2"], "idle")
        self.assertEqual(out["listed_idle"]["session_id"], out["start"]["session_id"])
        self.assertEqual(out["listed_idle"]["controller"], "driven")
        self.assertEqual(out["listed_idle"]["latest_run_id"], out["start"]["agent_run_id"])
        self.assertEqual(out["listed_idle"]["latest_run_state"], "idle")
        self.assertEqual(len(out["listed_idle"]["runs"]), 1)
        self.assertEqual(out["listed_idle"]["runs"][0]["engine"], "local_llm")
        self.assertEqual(out["listed_idle"]["runs"][0]["profile"]["permission_mode"], "plan")
        self.assertEqual(out["t8_before"], 0)
        self.assertEqual(
            [(message["role"], message["text"]) for message in out["chat"]],
            [
                ("user", "first prompt"),
                ("assistant", "first answer"),
                ("user", "second prompt"),
                ("assistant", "second answer"),
            ],
        )
        # The second provider request carries the first complete exchange plus the new prompt.
        self.assertEqual(
            [(message["role"], message["content"]) for message in out["second_call"][1:]],
            [
                ("user", "first prompt"),
                ("assistant", "first answer"),
                ("user", "second prompt"),
            ],
        )
        self.assertEqual(out["close"]["status"], "OK")
        self.assertTrue(out["terminal3"])
        self.assertEqual(out["terminal_state3"], "success")
        self.assertEqual(out["t8_after"], 1)
        self.assertEqual(out["c1_state"], "closed")
        self.assertEqual(out["listed_closed"]["state"], "closed")
        self.assertEqual(out["listed_closed"]["latest_run_state"], "terminal")
        self.assertEqual(out["listed_closed"]["latest_terminal_state"], "success")
        self.assertEqual(out["seqs"], list(range(1, len(out["seqs"]) + 1)))

    def test_assistant_event_attribution_uses_its_durable_run_not_current_catalog(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('answer')]), catalog_models=['model-a'])\n"
            "start = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'question','profile':{'platform':'ollama','model':'model-a'}}})\n"
            "rid = start['agent_run_id']\n"
            "wait_idle(sup, rid)\n"
            "install_local_fixture_capability(sup, ['model-b'])\n"
            "events = sup._handle_control({'op':'session/events','args':{'agent_run_id':rid,'since':0}})['events']\n"
            "chat = [(json.loads(event['body'])['role'], event.get('provider'), event.get('model')) for event in events if event['event_kind'] == 'chat_message']\n"
            "sup.shutdown()\n"
            "out = {'chat': chat}\n"
        )
        self.assertEqual(out["chat"], [["user", None, None], ["assistant", "ollama", "model-a"]])

    def test_running_refuses_concurrent_turn_and_closed_conversation_continues(self) -> None:
        # Owner 2026-07-11: no conversation dead-ends. Mid-turn rules are unchanged (concurrent turn
        # refused, mid-turn close refused); an explicit close still writes the leg's single success T8
        # -- but a LATER turn CONTINUES the conversation as a new linked leg (the C1 reopens), and
        # close/turn against the OLD leg id refuse (no forking, one live leg).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "gate = threading.Event()\n"
            "base = scripted_provider([final_reply('done'), final_reply('continued')])\n"
            "def prov(messages, **opts):\n"
            "    gate.wait(5.0)\n"
            "    return base(messages, **opts)\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'one'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "deadline = time.monotonic() + 5.0\n"
            "sess = sup._get_driven(rid)\n"
            "while time.monotonic() < deadline and sess.adapter.active_turn_id is None:\n"
            "    time.sleep(0.01)\n"
            "concurrent = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'two'}})\n"
            "mid_close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "gate.set()\n"
            "wait_idle(sup, rid)\n"
            "closed = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "from kaizen_components import db\n"
            "state_closed = db.fetch_one('SELECT state FROM agent_sessions WHERE id = ?', (sid,))[0]\n"
            "after_turn = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'three'}})\n"
            "new_rid = after_turn.get('agent_run_id')\n"
            "wait_idle(sup, new_rid)\n"
            "state_reopened = db.fetch_one('SELECT state FROM agent_sessions WHERE id = ?', (sid,))[0]\n"
            "old_close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "new_close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': new_rid}})\n"
            "old_t8 = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "sup.shutdown()\n"
            "out = {'concurrent': concurrent, 'mid_close': mid_close, 'closed': closed,\n"
            "       'state_closed': state_closed, 'state_reopened': state_reopened,\n"
            "       'after_turn': {k: after_turn.get(k) for k in ('status', 'agent_run_id', 'resumed_from')},\n"
            "       'rid': rid, 'old_close': old_close, 'new_close': new_close, 'old_t8': old_t8}\n"
        )
        self.assertEqual(out["concurrent"]["code"], "DENIED_TURN_IN_PROGRESS")
        self.assertEqual(out["mid_close"]["code"], "DENIED_SESSION_NOT_IDLE")
        self.assertEqual(out["closed"]["status"], "OK")
        self.assertEqual(out["state_closed"], "closed")
        # The closed conversation CONTINUES: a new linked leg under the reopened C1.
        self.assertEqual(out["after_turn"]["status"], "OK")
        self.assertEqual(out["after_turn"]["resumed_from"], out["rid"])
        self.assertNotEqual(out["after_turn"]["agent_run_id"], out["rid"])
        self.assertEqual(out["state_reopened"], "open")
        # The OLD leg stays immutable (single T8, no re-close); the NEW leg closes normally.
        self.assertEqual(out["old_close"]["code"], "DENIED_SESSION_TERMINAL")
        self.assertEqual(out["old_t8"], 1)
        self.assertEqual(out["new_close"]["status"], "OK")

    def test_running_refuses_artifact_turn_before_cache_or_record_mutation(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "import threading, time\n"
            "sup=Supervisor(); sup.boot(); gate=threading.Event()\n"
            "base=scripted_provider([final_reply('done')])\n"
            "def prov(messages,**opts): gate.wait(5.0); return base(messages,**opts)\n"
            "install_factory(sup,prov)\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}})\n"
            "rid=start['agent_run_id']; sess=sup._get_driven(rid); deadline=time.monotonic()+5.0\n"
            "while time.monotonic()<deadline and sess.adapter.active_turn_id is None: time.sleep(0.01)\n"
            "sess.image_attachments=True; sess.governed_context=True\n"
            "root=Path(sup.repo_root); source=root/'src'/'concurrent-context.txt'; source.parent.mkdir(parents=True,exist_ok=True); source.write_text('bounded context',encoding='utf-8')\n"
            "image_bytes=b'\\x89PNG\\r\\n\\x1a\\nbody'; staged=sup._artifact_cache.store('images',image_bytes,scope_id='host',media_type='image/png',origin='host')\n"
            "image={'id':'img','kind':'image','artifact_ref':staged.artifact_ref,'sha256':staged.sha256,'bytes':staged.bytes,'media_type':'image/png'}\n"
            "context={'id':'ctx','kind':'file','source_path':'src/concurrent-context.txt'}\n"
            "cache_root=sup._artifact_cache.cache_root\n"
            "def cache_state(): return {p.relative_to(cache_root).as_posix():p.read_bytes().hex() for p in cache_root.rglob('*') if p.is_file()}\n"
            "def counts(): return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0],db.fetch_one('SELECT COUNT(*) FROM approval_requests')[0]]\n"
            "before_cache=cache_state(); before_counts=counts(); before_claim=sess.writer_claim_token\n"
            "concurrent=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'two','attachments':[image],'context_refs':[context]}})\n"
            "after_cache=cache_state(); after_counts=counts(); after_claim=sess.writer_claim_token\n"
            "gate.set(); wait_idle(sup,rid)\n"
            "before_failure_cache=cache_state(); before_failure_counts=counts()\n"
            "sess.image_attachments=False\n"
            "staging=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'stage','attachments':[image]}})\n"
            "materialization=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'materialize','context_refs':[{'id':'missing','kind':'file','source_path':'src/missing-context.txt'}]}})\n"
            "after_failure_cache=cache_state(); after_failure_counts=counts(); failure_state=sess.turn_state; failure_claim=sess.writer_claim_token\n"
            "sup.shutdown()\n"
            "out={'start':start['status'],'concurrent':concurrent,'cache_equal':before_cache==after_cache,'counts':[before_counts,after_counts],'claims':[before_claim,after_claim],'staging':staging,'materialization':materialization,'failure_cache_equal':before_failure_cache==after_failure_cache,'failure_counts':[before_failure_counts,after_failure_counts],'failure_state':failure_state,'failure_claim':failure_claim}\n"
        )
        self.assertEqual(out["start"], "OK")
        self.assertEqual(out["concurrent"]["code"], "DENIED_TURN_IN_PROGRESS")
        self.assertTrue(out["cache_equal"])
        self.assertEqual(out["counts"][0], out["counts"][1])
        self.assertEqual(out["claims"][0], out["claims"][1])
        self.assertEqual(out["staging"]["code"], "DENIED_ATTACHMENT_UNSUPPORTED")
        self.assertEqual(out["materialization"]["code"], "DENIED_CONTEXT_STALE")
        self.assertTrue(out["failure_cache_equal"])
        self.assertEqual(out["failure_counts"][0], out["failure_counts"][1])
        self.assertEqual(out["failure_state"], "idle")
        self.assertIsNone(out["failure_claim"])

    def test_redacted_and_oversize_messages_persist_explicit_placeholders(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "secret = 'sk-' + ('A' * 24)\n"
            "oversize = 'z' * ((1 << 20) + 1)\n"
            "prov = scripted_provider([final_reply(secret), final_reply('safe answer')])\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': secret}})\n"
            "rid = start['agent_run_id']\n"
            "wait_idle(sup, rid)\n"
            "sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': oversize}})\n"
            "wait_idle(sup, rid)\n"
            "sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "chat_events = [e for e in ev['events'] if e['event_kind'] == 'chat_message']\n"
            "chat = [json.loads(e['body']) for e in chat_events]\n"
            "all_bodies = '\\n'.join(e['body'] or '' for e in ev['events'])\n"
            "sup.shutdown()\n"
            "out = {'chat': chat, 'codes': [e['code'] for e in chat_events],\n"
            "       'secret_present': secret in all_bodies, 'oversize_present': oversize in all_bodies}\n"
        )
        self.assertEqual(
            [message["text"] for message in out["chat"]],
            [
                "[message omitted: redaction policy]",
                "[message omitted: redaction policy]",
                "[message omitted: exceeds 1 MiB limit]",
                "safe answer",
            ],
        )
        self.assertEqual(
            out["codes"],
            ["DENIED_CHAT_MESSAGE_REDACTED", "DENIED_CHAT_MESSAGE_REDACTED",
             "DENIED_CHAT_MESSAGE_OVERSIZE", None],
        )
        self.assertFalse(out["secret_present"])
        self.assertFalse(out["oversize_present"])

class ApproveByCorrelationTestPart1:
    def test_ask_approved_by_correlation_id_runs_the_tool(self) -> None:
        # No allow rule -> the echo tool intent decides ASK; the driver approves by the stream
        # correlation_id (race-free); the adapter waiter releases and the tool runs; then final.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('done')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "corr = wait_open_approval(sup, rid)\n"
            "appr = sup._handle_control({'op': 'approve', 'args': {'correlation_id': corr, 'session_id': sid, 'decision': 'approve'}})\n"
            "state = wait_terminal(sup, rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "out = {'corr': corr, 'appr': appr, 'terminal_state': state['terminal_state'], 'kinds': kinds}\n"
        )
        self.assertTrue(out["corr"])  # an approval/open surfaced with a correlation_id
        self.assertEqual(out["appr"]["status"], "OK")
        self.assertEqual(out["appr"]["state"], "approved")
        self.assertTrue(out["appr"]["waiter_released"])  # the LIVE adapter waiter was released
        self.assertEqual(out["terminal_state"], "success")
        self.assertIn(["approval", "open"], out["kinds"])
        self.assertIn(["approval", "resolved"], out["kinds"])
        self.assertIn(["tool_call", "close_ok"], out["kinds"])  # the tool actually ran post-approval

    def test_live_broker_waiter_wins_over_legacy_alt_key_collision(self) -> None:
        out = self.drive(
            "from kaizen_components import db, session_records\n"
            "sup=Supervisor(); sup.boot()\n"
            "install_factory(sup,scripted_provider([tool_reply('echo',path='x'),final_reply('done')]),engine=make_engine(),tools=echo_tools())\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'go'}}); rid,sid=start['agent_run_id'],start['session_id']\n"
            "corr=wait_open_approval(sup,rid); wait_waiter_parked(sup,rid,corr); managed=sup._get_driven(rid).live_approval_id(corr)\n"
            "legacy=db.new_id('apr')\n"
            "db.write_tx(lambda conn,attempt: session_records.insert_approval_conn(conn,approval_id=legacy,session_id=sid,correlation_id=corr,request_type='tool_approval',state='open',summary='legacy collision',created_at='2000-01-01T00:00:00+00:00',is_test=False))\n"
            "appr=sup._handle_control({'op':'approve','args':{'session_id':sid,'correlation_id':corr,'agent_run_id':rid,'decision':'approve'}})\n"
            "states=dict(db.fetch_all('SELECT id,state FROM approval_requests WHERE id IN (?,?)',(managed,legacy)))\n"
            "wait_idle(sup,rid); sup.shutdown(); out={'appr':appr,'managed':managed,'legacy':legacy,'states':states}\n"
        )
        self.assertEqual(out["appr"]["id"], out["managed"])
        self.assertEqual(out["states"][out["managed"]], "approved")
        self.assertEqual(out["states"][out["legacy"]], "open")

    def test_same_correlation_two_live_sessions_resolves_only_exact_session_run(self) -> None:
        out = self.drive(
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('a'),final_reply('b')]))\n"
            "a=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'a'}}); b=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'b'}})\n"
            "wait_idle(sup,a['agent_run_id']); wait_idle(sup,b['agent_run_id']); corr='same-correlation'\n"
            "oa=sup._approval_broker.open(session_id=a['session_id'],agent_run_id=a['agent_run_id'],correlation_id=corr,is_test=False)\n"
            "ob=sup._approval_broker.open(session_id=b['session_id'],agent_run_id=b['agent_run_id'],correlation_id=corr,is_test=False)\n"
            "sa=sup._get_driven(a['agent_run_id']); sb=sup._get_driven(b['agent_run_id']); wa=sa.bind_broker_approval(corr,oa['id']); wb=sb.bind_broker_approval(corr,ob['id'])\n"
            "mismatch=sup._handle_control({'op':'approve','args':{'session_id':b['session_id'],'correlation_id':corr,'agent_run_id':a['agent_run_id'],'decision':'approve'}})\n"
            "dec=sup._handle_control({'op':'approve','args':{'session_id':a['session_id'],'correlation_id':corr,'agent_run_id':a['agent_run_id'],'decision':'approve'}})\n"
            "states=[sup._approval_broker.get(oa['id'])['state'],sup._approval_broker.get(ob['id'])['state']]; released=[wa._released,wb._released]\n"
            "sup._handle_control({'op':'approve','args':{'session_id':b['session_id'],'correlation_id':corr,'agent_run_id':b['agent_run_id'],'decision':'deny'}})\n"
            "sa.clear_broker_approval(corr,oa['id']); sb.clear_broker_approval(corr,ob['id']); sup.shutdown()\n"
            "out={'mismatch':mismatch,'dec':dec,'states':states,'released':released,'ids':[oa['id'],ob['id']]}\n"
        )
        self.assertEqual(out["mismatch"]["code"], "DENIED_APPROVAL_SCOPE_MISMATCH")
        self.assertEqual(out["dec"]["id"], out["ids"][0])
        self.assertEqual(out["states"], ["approved", "open"])
        self.assertEqual(out["released"], [True, False])

class ApproveBeforeParkRaceTestPart1:
    def test_approve_landing_before_park_still_runs_the_tool(self) -> None:
        # THE race: approve lands after the broker's atomic C4+open commit but before waiter binding.
        # The supervisor's narrow failure-injection seam blocks at that exact boundary; the post-bind
        # authoritative broker recheck must then deliver the already-committed decision.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "opened, release = threading.Event(), threading.Event()\n"
            "def before_park(info): opened.set(); release.wait(10.0)\n"
            "sup._approval_before_park = before_park\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('done')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go', 'approval_timeout': 30.0}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "opened.wait(10.0)\n"
            "corr = wait_open_approval(sup, rid)\n"  # C4 row persisted; the waiter is NOT parked yet
            "appr = sup._handle_control({'op': 'approve', 'args': {'correlation_id': corr, 'session_id': sid, 'decision': 'approve'}})\n"
            "release.set()\n"  # now let on_approval park -> the on-park re-check resolves it
            "state = wait_terminal(sup, rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "out = {'corr': corr, 'appr': appr, 'terminal_state': state['terminal_state'], 'kinds': kinds}\n"
        )
        self.assertTrue(out["corr"])
        self.assertEqual(out["appr"]["status"], "OK")
        self.assertEqual(out["appr"]["state"], "approved")
        # The daemon resolve found NO parked waiter (the approve raced ahead of the park) -- the on-park
        # re-check is what unblocked the turn.
        self.assertFalse(out["appr"]["waiter_released"])
        self.assertEqual(out["terminal_state"], "success")
        self.assertIn(["tool_call", "close_ok"], out["kinds"])  # the tool ran despite the race

class FreeTextApprovalTransportTestPart1:
    def test_exact_answers_release_a_typed_result_and_invalid_maps_leave_the_waiter_parked(self) -> None:
        out = self.drive(
            "import threading\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('idle')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'start','approval_timeout':30.0}}); rid,sid=start['agent_run_id'],start['session_id']; sess=wait_idle(sup,rid)\n"
            "box={}\n"
            "request={'correlation_id':'free-text','request_type':'requestUserInput','summary':'Answer required','questions':[{'id':'reason','header':'Decision','question':'Why continue?','options':[],'ignored':'drop'},{'id':'mode','question':'Choose mode','options':[{'label':'Safe','description':'Use checks','ignored':True}]}],'ignored':'drop'}\n"
            "thread=threading.Thread(target=lambda: box.setdefault('result',sup._broker_adapter_approval(sess,request))); thread.start()\n"
            "corr=wait_open_approval(sup,rid); parked=wait_waiter_parked(sup,rid,corr)\n"
            "events=sup._handle_control({'op':'session/events','args':{'agent_run_id':rid,'since':0}})['events']; card=json.loads(next(e['body'] for e in events if e['event_kind']=='approval' and e['marker']=='open'))\n"
            "base={'correlation_id':corr,'session_id':sid,'decision':'approve'}; invalid=[]\n"
            "cases=[('missing',None),('wrong',{'other':'x'}),('extra',{'reason':'x','other':'y'}),('blank',{'reason':'   '}),('nul',{'reason':'bad\\x00value'}),('surrogate',{'reason':'\\ud800'}),('oversize',{'reason':'x'*(64*1024+1)})]\n"
            "for name,answers in cases:\n"
            " args=dict(base)\n"
            " if name!='missing': args['answers']=answers\n"
            " invalid.append([name,sup._handle_control({'op':'approve','args':args}).get('code')])\n"
            "approved=sup._handle_control({'op':'approve','args':{**base,'answers':{'reason':'  exact answer  '}}}); thread.join(5.0); result=box.get('result'); alive=thread.is_alive()\n"
            "sup.shutdown(); out={'corr':corr,'parked':parked,'card':card,'invalid':invalid,'approved':approved,'alive':alive,'type':type(result).__name__,'decision':getattr(result,'decision',None),'updated_input':getattr(result,'updated_input',None)}\n"
        )
        self.assertEqual(out["corr"], "free-text")
        self.assertTrue(out["parked"])
        self.assertEqual(out["card"], {"questions": [
            {"id": "reason", "question": "Why continue?", "header": "Decision"},
            {"id": "mode", "question": "Choose mode", "options": [{"label": "Safe", "description": "Use checks"}]},
        ]})
        self.assertEqual({code for _name, code in out["invalid"]}, {"DENIED_USER_INPUT_ANSWER_REQUIRED"}, out["invalid"])
        self.assertEqual(out["approved"]["status"], "OK")
        self.assertTrue(out["approved"]["waiter_released"])
        self.assertFalse(out["alive"])
        self.assertEqual(out["type"], "BrokerApprovalResult")
        self.assertEqual(out["decision"], "approved")
        self.assertEqual(out["updated_input"], {"answers": {"reason": "  exact answer  "}})

    def test_exact_answers_survive_approve_before_park(self) -> None:
        out = self.drive(
            "import threading\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('idle')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'start','approval_timeout':30.0}}); rid,sid=start['agent_run_id'],start['session_id']; sess=wait_idle(sup,rid)\n"
            "opened,release=threading.Event(),threading.Event(); sup._approval_before_park=lambda _info:(opened.set(),release.wait(10.0))\n"
            "box={}; request={'correlation_id':'free-race','request_type':'requestUserInput','questions':[{'id':'reason','question':'Why?'}]}\n"
            "thread=threading.Thread(target=lambda: box.setdefault('result',sup._broker_adapter_approval(sess,request))); thread.start(); opened.wait(10.0)\n"
            "approved=sup._handle_control({'op':'approve','args':{'correlation_id':'free-race','session_id':sid,'decision':'approve','answers':{'reason':'race answer'}}}); release.set(); thread.join(5.0); result=box.get('result'); alive=thread.is_alive()\n"
            "sup.shutdown(); out={'approved':approved,'alive':alive,'type':type(result).__name__,'decision':getattr(result,'decision',None),'updated_input':getattr(result,'updated_input',None)}\n"
        )
        self.assertEqual(out["approved"]["status"], "OK")
        self.assertFalse(out["approved"]["waiter_released"])
        self.assertFalse(out["alive"])
        self.assertEqual(out["type"], "BrokerApprovalResult")
        self.assertEqual(out["decision"], "approved")
        self.assertEqual(out["updated_input"], {"answers": {"reason": "race answer"}})
