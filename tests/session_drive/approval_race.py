"""Static test mixins for session_drive."""

from __future__ import annotations

class ApprovalWaiterRaceTestPart1:
    def test_release_winning_after_event_wait_is_not_misreported_as_timeout(self) -> None:
        from kaizen_components.orchestration.session_drive import _ApprovalWaiter

        waiter = _ApprovalWaiter()
        rich = {"decision": "approved", "updated_input": {"x": 1}}

        class RacingEvent:
            def wait(self, _timeout):
                waiter.release(rich)
                return False

            def set(self):
                pass

        waiter._event = RacingEvent()
        value, timed_out = waiter.wait_result(0.0)
        self.assertIs(value, rich)
        self.assertFalse(timed_out)

    def test_timeout_expires_waiter_so_late_rich_approval_can_be_stashed(self) -> None:
        from kaizen_components.orchestration.session_drive import _ApprovalWaiter

        waiter = _ApprovalWaiter()
        _value, timed_out = waiter.wait_result(0.0)
        self.assertTrue(timed_out)
        self.assertFalse(waiter.release({"decision": "approved", "updated_input": {"x": 1}}))

class StructuredAdapterFailureTestPart1:
    def run_failure(self, error):
        from kaizen_components.orchestration.session_drive import DrivenSession, run_driven_turn

        class Adapter:
            def run_turn(self, _prompt):
                raise error

            def kill(self):
                return {"status": "OK", "killed": True, "termination_proven": True}

        adapter = Adapter()
        session = DrivenSession("session-1", "run-1", adapter, "local_llm", 1.0)
        self.assertIsNone(session.begin_turn())
        finalized = []
        logs = []
        run_driven_turn(
            session,
            adapter,
            "go",
            finalize=lambda *args: finalized.append(args),
            logger=logs.append,
        )
        return session, finalized, "\n".join(logs)

    def test_local_adapter_denial_code_survives_fatal_terminalization_and_logging(self) -> None:
        from kaizen_components.orchestration.adapters import local_llm as L

        session, finalized, log = self.run_failure(L.LocalLLMAdapterError(
            L.DENIED_BACKEND_OFF,
            required_action="configure one text model",
            endpoint="private endpoint",
        ))
        self.assertEqual(session.result.error_code, L.DENIED_BACKEND_OFF)
        self.assertEqual(finalized[0][0], "failed")
        self.assertEqual(finalized[0][1]["error_code"], L.DENIED_BACKEND_OFF)
        self.assertEqual(
            log,
            "driven turn run-1 crashed: LocalLLMAdapterError code=DENIED_BACKEND_OFF",
        )
        self.assertNotIn("configure one text model", log)
        self.assertNotIn("private endpoint", log)

    def test_unstructured_and_malformed_errors_log_type_only(self) -> None:
        class MalformedError(RuntimeError):
            def payload(self):
                return {"code": "denied_not_safe", "endpoint": "private endpoint"}

        for error in (RuntimeError("private exception text"), MalformedError("private exception text")):
            with self.subTest(error=type(error).__name__):
                session, finalized, log = self.run_failure(error)
                self.assertEqual(session.result.error_code, "ERROR_ADAPTER_TURN")
                self.assertEqual(finalized[0][1]["error_code"], "ERROR_ADAPTER_TURN")
                self.assertEqual(log, f"driven turn run-1 crashed: {type(error).__name__}")
                self.assertNotIn("private", log)

class StartEventsFinalTestPart1:
    def test_driven_turn_starts_streams_and_finalizes_ok(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi'}})\n"
            "rid = start['agent_run_id']\n"
            "state = wait_terminal(sup, rid)\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "seqs = [e['sequence_no'] for e in ev['events']]\n"
            "kinds = [(e['event_kind'], e['marker']) for e in ev['events']]\n"
            "fin_bodies = [e['body'] for e in ev['events'] if e['event_kind'] == 'finalization']\n"
            "out = {'start': start, 'terminal': state['terminal'], 'terminal_state': state['terminal_state'],\n"
            "       'seqs': seqs, 'kinds': kinds, 'cursor': ev['cursor'], 'ev_terminal': ev['terminal'],\n"
            "       'fin_bodies': fin_bodies}\n"
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["start"]["workspace_root"], str(self.root.resolve()))
        self.assertTrue(out["start"]["session_id"].startswith("as_"))
        self.assertTrue(out["start"]["agent_run_id"].startswith("ar_"))
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "success")
        # since=0 gapless-from-1 replay (the webview depends on this).
        self.assertEqual(out["seqs"], list(range(1, len(out["seqs"]) + 1)))
        # The T6 stream carries turn/tool_call/approval/finalization spans; the C1 session envelope is
        # NOT a T6 event kind (it is the agent_sessions row), so `session open` is not on the stream.
        self.assertIn(["turn", "open"], out["kinds"])
        self.assertIn(["turn", "close_ok"], out["kinds"])
        self.assertIn(["finalization", "close_ok"], out["kinds"])
        # The success finalization body carries the assistant's final answer -- the only stream event
        # that can (turn close_ok payload is status-only); the webview transcript reads it from here.
        self.assertEqual(out["fin_bodies"], ["done"])
        self.assertEqual(out["cursor"], out["seqs"][-1])
        self.assertTrue(out["ev_terminal"])

    def test_driven_turn_brackets_the_generation_phase_in_the_progress_ring(self) -> None:
        # UIX-017: the worker thread brackets the actual model generation so the composer strip advances
        # off backend-dispatch. A successful turn records exactly one turn:<rid>.generation start followed
        # by one finish whose sanitized code is the turn's OK outcome. Bracketing (not per-token) means the
        # ring gains at most one start/finish pair for generation on a non-streaming scripted turn.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi'}})\n"
            "rid = start['agent_run_id']\n"
            "wait_terminal(sup, rid)\n"
            "scope = 'turn:' + rid\n"
            "gen = [(e['state'], e['code']) for e in sup._progress_ring if e['scope'] == scope and e['stage'] == 'generation']\n"
            "dispatch = [(e['state'], e['code']) for e in sup._progress_ring if e['scope'] == scope and e['stage'] == 'backend-dispatch']\n"
            "sup.shutdown()\n"
            "out = {'gen': gen, 'dispatch': dispatch}\n"
        )
        # Exactly one generation bracket pair, ordered start-before-finish, finish coded from the OK outcome.
        # (JSON round-trips the tuples as lists.)
        self.assertEqual(out["gen"], [["start", "IN_PROGRESS"], ["finish", "OK"]])
        # backend-dispatch still brackets the synchronous worker hand-off; generation now covers the phase
        # that used to leave the strip frozen after it.
        self.assertIn(["start", "IN_PROGRESS"], out["dispatch"])
        self.assertIn(["finish", "OK"], out["dispatch"])

class LegacyContinuationTestPart1:

    def test_legacy_row_without_snapshot_continues_and_heals(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('one'), final_reply('healed')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'first'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "# Simulate a pre-continuation legacy row: strip both C1 and T5 snapshots.\n"
            "conn = db.connect()\n"
            "conn.execute('UPDATE agent_sessions SET policy_snapshot = NULL WHERE id = ?', (sid,))\n"
            "conn.execute('UPDATE agent_runs SET policy_snapshot = NULL WHERE id = ?', (rid,))\n"
            "conn.commit()\n"
            "turn = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'again'}})\n"
            "new_rid = turn.get('agent_run_id')\n"
            "wait_idle(sup, new_rid)\n"
            "adapter_history = [dict(item) for item in sup._driven[new_rid].adapter.conversation_history]\n"
            "healed = db.fetch_one('SELECT policy_snapshot IS NOT NULL FROM agent_sessions WHERE id = ?', (sid,))[0]\n"
            "profile_events = [json.loads(r[0]) for r in db.fetch_all(\n"
            "    \"SELECT body FROM agent_events WHERE agent_run_id = ? AND event_kind = 'profile'\", (new_rid,))]\n"
            "sup.shutdown()\n"
            "out = {'close': close.get('status'), 'adapter_history': adapter_history,\n"
            "       'turn': {k: turn.get(k) for k in ('status', 'agent_run_id', 'resumed_from', 'resume_fidelity', 'omitted_message_count')},\n"
            "       'rid': rid, 'healed': bool(healed),\n"
            "       'profile_hashes': [e.get('profile_hash') for e in profile_events],\n"
            "       'profile_fidelity': [e.get('resume_fidelity') for e in profile_events],\n"
            "       'profile_omitted': [e.get('omitted_message_count') for e in profile_events],\n"
            "       'start_hash': start['profile_hash']}\n"
        )
        self.assertEqual(out["close"], "OK")
        # The fresh local adapter receives one fixed, metadata-only continuation frame rather than an
        # unbounded per-message RAM seed; complete durable messages precede the retained current prompt.
        framed = out["adapter_history"][0]["content"]
        self.assertIn("KAIZEN_DURABLE_HISTORY_V1", framed)
        self.assertIn('"role":"user","text":"first"', framed)
        self.assertIn('"role":"assistant","text":"one"', framed)
        self.assertTrue(framed.endswith("again"))
        # The legacy conversation continues; the C1 is healed with a fresh stored snapshot whose hash
        # rides the resumed leg's profile event.
        self.assertEqual(out["turn"]["status"], "OK", out["turn"])
        self.assertEqual(out["turn"]["resumed_from"], out["rid"])
        self.assertTrue(out["healed"])
        self.assertEqual(len(out["profile_hashes"]), 1)
        self.assertTrue(out["profile_hashes"][0])
        self.assertEqual(out["turn"]["resume_fidelity"], "reduced")
        self.assertEqual(out["turn"]["omitted_message_count"], 0)
        self.assertEqual(out["profile_fidelity"], ["reduced"])
        self.assertEqual(out["profile_omitted"], [0])

class ProfileSwitchContinuationTestPart1:
    def test_idle_profile_switch_keeps_c1_lineage_and_latest_run_policy_across_restart(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('one'),final_reply('two'),final_reply('three')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first','profile':{'permission_mode':'plan'}}}); old,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,old)\n"
            "c1_before=db.fetch_one('SELECT permission_mode,profile_hash,policy_snapshot FROM agent_sessions WHERE id=?',(sid,)); old_before=db.fetch_one('SELECT permission_mode,profile_hash,policy_snapshot FROM agent_runs WHERE id=?',(old,))\n"
            "sw=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'second','profile':{'permission_mode':'ask'},'continuation':{'session_id':sid,'agent_run_id':old}}}); new=sw.get('agent_run_id'); wait_idle(sup,new)\n"
            "new_row=db.fetch_one('SELECT session_id,permission_mode,profile_hash,policy_snapshot FROM agent_runs WHERE id=?',(new,)); c1_after=db.fetch_one('SELECT permission_mode,profile_hash,policy_snapshot,state FROM agent_sessions WHERE id=?',(sid,)); listed=sup._handle_control({'op':'session/list','args':{'controller':'driven','limit':1000}})['sessions'][0]; calls=sup._driven[new].adapter.conversation_history\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':new}}); resumed=sup._handle_control({'op':'session/turn','args':{'agent_run_id':new,'prompt':'third'}}); newest=resumed.get('agent_run_id'); wait_idle(sup,newest); newest_row=db.fetch_one('SELECT session_id,permission_mode,profile_hash,policy_snapshot FROM agent_runs WHERE id=?',(newest,))\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':newest}}); conn=db.connect(); "
            "conn.execute('UPDATE agent_runs SET policy_snapshot=? WHERE id=?',('{bad',newest)); conn.commit(); "
            "before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; "
            "corrupt=sup._handle_control({'op':'session/turn','args':{'agent_run_id':newest,'prompt':'fourth'}}); "
            "conn.execute('UPDATE agent_runs SET policy_snapshot=? WHERE id=?',('',newest)); conn.commit(); "
            "empty=sup._handle_control({'op':'session/turn','args':{'agent_run_id':newest,'prompt':'fifth'}}); "
            "after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; sup.shutdown()\n"
            "core=lambda raw:{k:v for k,v in json.loads(raw).items() if k!='client_features'}; "
            "out={'start':start,'switch':sw,'resume':resumed,'old':old,'new':new,'sid':sid,"
            "'c1_same':list(c1_before)==list(c1_after[:3]),'c1_state':c1_after[3],"
            "'old_same':list(old_before)==list(db.fetch_one('SELECT permission_mode,profile_hash,policy_snapshot FROM agent_runs WHERE id=?',(old,))),"
            "'new_row':list(new_row),'newest_row':list(newest_row),"
            "'snapshot_core_same':core(new_row[3])==core(newest_row[3]),'latest_engine':listed['engine'],"
            "'latest_mode':listed['profile']['permission_mode'],'run_count':len(listed['runs']),"
            "'wrapped':'KAIZEN_DURABLE_HISTORY_V1' in calls[0]['content'],'corrupt':corrupt,'empty':empty,"
            "'counts':[before,after]}\n"
        )
        self.assertEqual(out["switch"]["status"], "OK", out)
        self.assertEqual(out["switch"]["session_id"], out["sid"])
        self.assertEqual(out["switch"]["resumed_from"], out["old"])
        self.assertNotEqual(out["new"], out["old"])
        self.assertTrue(out["c1_same"])
        self.assertEqual(out["c1_state"], "open")
        self.assertTrue(out["old_same"])
        self.assertEqual(out["new_row"][0], out["sid"])
        self.assertEqual(out["new_row"][1], "ask")
        self.assertEqual(out["latest_engine"], "local_llm")
        self.assertEqual(out["latest_mode"], "ask")
        self.assertEqual(out["run_count"], 2)
        self.assertTrue(out["wrapped"])
        self.assertEqual(out["resume"]["status"], "OK", out)
        self.assertEqual(out["newest_row"][1:3], out["new_row"][1:3])
        self.assertTrue(out["snapshot_core_same"])
        self.assertEqual(out["corrupt"]["code"], "DENIED_POLICY_SNAPSHOT_INVALID")
        self.assertEqual(out["empty"]["code"], "DENIED_POLICY_SNAPSHOT_INVALID")
        self.assertEqual(out["counts"][0], out["counts"][1])

    def test_per_run_policy_snapshot_is_daemon_owned_bounded_redacted_and_cross_machine_safe(self) -> None:
        out = self.drive(
            "from kaizen_components import agent_runs\n"
            "from kaizen_components.denials import KaizenDenied\n"
            "from kaizen_components.orchestration import policy\n"
            "from kaizen_components.session_protocol import pack_session_policy_snapshot\n"
            "sup=Supervisor(); snap=sup._build_session_snapshot('local_llm','plan'); packed=pack_session_policy_snapshot(policy.snapshot_to_json(snap),{})\n"
            "def ns(payload): return SimpleNamespace(payload_json=json.dumps(payload),summary='x',body='',task_id=None,agent_type='other',surface='app-server',test=False)\n"
            "def generic(value):\n"
            " try: agent_runs.agent_run_start(ns({'agent_type':'other','surface':'app-server','engine':'local_llm','permission_mode':'plan','profile_hash':snap.profile_hash,'policy_snapshot':value})); return 'OK'\n"
            " except KaizenDenied as exc: return exc.payload()['code']\n"
            "def trusted(value,engine=None,mode=None,digest=None):\n"
            " try: agent_runs.agent_run_start(ns({'agent_type':'other','surface':'app-server','engine':engine or value.engine,'permission_mode':mode or value.permission_mode,'profile_hash':digest or value.profile_hash}),_trusted_policy_snapshot=value); return 'OK'\n"
            " except KaizenDenied as exc: return exc.payload()['code']\n"
            "def trusted_raw(value):\n"
            " try: agent_runs.agent_run_start(ns({'agent_type':'other','surface':'app-server','engine':'local_llm','permission_mode':'plan','profile_hash':snap.profile_hash}),_trusted_policy_snapshot=value); return 'OK'\n"
            " except KaizenDenied as exc: return exc.payload()['code']\n"
            "home_rule={'id':'home','rule_type':'allow','verb':'file_read','match_kind':'path_prefix','pattern':'/home/alice/project','engine':None,'enabled':True}; home=policy.build_policy_snapshot('local_llm','plan','/home/alice/project',['/home/alice/project'],[home_rule],protected_paths=['/home/alice/.config'],vendor_config_paths=['/home/alice/.vendor'])\n"
            "secret_rule={**home_rule,'id':'secret','match_kind':'exact_command','pattern':'api_key=abcdefghijklmnopqrstuv'}; secret=policy.build_policy_snapshot('local_llm','plan','/home/alice/project',[],[secret_rule],protected_paths=[],vendor_config_paths=[])\n"
            "huge_rule={**home_rule,'id':'huge','pattern':'x'*1048577}; huge=policy.build_policy_snapshot('local_llm','plan',str(sup.workspace_root),[],[huge_rule],protected_paths=[],vendor_config_paths=[])\n"
            "out={'generic':generic(packed),'home':trusted(home),'secret':trusted(secret),'huge':trusted(huge),'engine':trusted(snap,engine='codex'),'mode':trusted(snap,mode='ask'),'not_object':generic('{bad'),'trusted_string':trusted_raw(packed)}; sup.shutdown()\n"
        )
        self.assertEqual(out["home"], "OK", out)
        self.assertEqual(out["secret"], "DENIED_TRACE_REDACTION")
        for key in ("generic", "huge", "engine", "mode", "not_object", "trusted_string"):
            self.assertEqual(out[key], "DENIED_POLICY_SNAPSHOT_INVALID", (key, out))

    def test_successor_t5_failure_preserves_the_closed_predecessor_c1(self) -> None:
        out = self.drive(
            "from kaizen_components import agent_runs,db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('one')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first'}}); old,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,old); before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; original=agent_runs.agent_run_start_conn\n"
            "def fail(*_args,**_kwargs): raise RuntimeError('record plane down')\n"
            "agent_runs.agent_run_start_conn=fail; "
            "result=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'second','profile':{'model':'fixture-model','permission_mode':'ask'},'continuation':{'session_id':sid,'agent_run_id':old}}}); "
            "agent_runs.agent_run_start_conn=original; "
            "after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; "
            "c1=db.fetch_one('SELECT state FROM agent_sessions WHERE id=?',(sid,))[0]; "
            "reduced=sup._safe_reduce(old); sup.shutdown(); "
            "out={'result':result,'counts':[before,after],'c1':c1,'terminal':reduced['terminal']}\n"
        )
        self.assertEqual(out["result"]["code"], "ERROR_SESSION_RECORD", out)
        self.assertEqual(out["counts"][0], out["counts"][1])
        self.assertEqual(out["c1"], "closed")
        self.assertTrue(out["terminal"])

    def test_deferred_codex_preflight_runs_only_after_predecessor_close_and_claim_reacquire(self) -> None:
        out = self.drive(
            "from kaizen_components import agent_runs,db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('one')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first','profile':{'permission_mode':'agent'}}}); old,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,old); held,denial=sup._acquire_writer_claim('agent',session_id=sid,agent_run_id=old); assert denial is None and held is not None; sup._get_driven(old).set_writer_claim(held.claim_id); old_claim=held.claim_id; observations=[]\n"
            "def gate(engine,*,provider_target=None): assert engine=='codex' and provider_target is None; return None\n"
            "sup._gate_driven_engine=gate; sup._validate_profile=lambda *_a,**_k:{'model':'codex-test','platform':None,'endpoint_config_hash':None,'reasoning_effort':None,'permission_mode':'agent','auth_mode':'subscription','profile_model':'codex-test','profile_platform':None,'profile_reasoning_effort':None}\n"
            "def preflight(_engine,_effective,_snapshot,_timeout,_model,_effort,binding,**_kwargs): observations.append({'claim':binding.current(),'terminal':sup._safe_reduce(old)['terminal']}); return {'status':'DENIED','code':'PREFLIGHT_STOP','_termination_proven':True}\n"
            "sup._vendor_preflight=preflight; before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; "
            "result=sup._handle_control({'op':'session/start','args':{'engine':'codex','prompt':'second','profile':{'model':'codex-test','permission_mode':'agent','auth_mode':'subscription'},'continuation':{'session_id':sid,'agent_run_id':old}}}); "
            "after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; state=db.fetch_one('SELECT state FROM agent_sessions WHERE id=?',(sid,))[0]; "
            "newest=db.fetch_one('SELECT id FROM agent_runs WHERE session_id=? ORDER BY created_at DESC, id DESC LIMIT 1',(sid,))[0]; newest_terminal=sup._safe_reduce(newest)['terminal']; "
            "sup.shutdown(); out={'result':result,'observations':observations,'old_claim':old_claim,'counts':[before,after],'state':state,'newest_terminal':newest_terminal}\n"
        )
        self.assertEqual(out["result"]["code"], "PREFLIGHT_STOP", out)
        self.assertEqual(len(out["observations"]), 1)
        self.assertTrue(out["observations"][0]["claim"])
        self.assertNotEqual(out["observations"][0]["claim"], out["old_claim"])
        self.assertTrue(out["observations"][0]["terminal"])
        # ARC-068 is satisfied by the TWO-PHASE claim: the durable intent -- not the receipt -- is what
        # precedes the vendor child, so the preflight can refuse before C1/T5 exist again. A refusal
        # that PROVED its child reaped therefore writes no successor run at all, and the newest run for
        # this conversation is still the closed predecessor. (Task 7.3 briefly asserted the opposite,
        # counts[1] == counts[0] + 1, while the whole claim sat above the preflight.)
        self.assertEqual(out["counts"][1], out["counts"][0], out)
        self.assertTrue(out["newest_terminal"], out)
        self.assertEqual(out["state"], "closed")

    def test_post_t5_startup_failure_identifies_the_failed_latest_successor(self) -> None:
        out = self.drive(
            "from kaizen_components import agent_runs,db\n"
            "sup=Supervisor(); sup.boot(); provider=scripted_provider([final_reply('one')]); install_factory(sup,provider)\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first'}}); old,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,old); before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; eng=make_engine()\n"
            "def failing_factory(agent_run_id,recorder,kwargs):\n"
            " adapter=L.LocalLLMAdapter(eng,chat_provider=provider,tools={},recorder=recorder,logger=lambda _m:None,id_factory=deterministic_ids(),**kwargs)\n"
            " def fail(**_kwargs): raise RuntimeError('startup failed')\n"
            " adapter.start_session=fail; return adapter\n"
            "sup._adapter_factory=failing_factory; "
            "result=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'second','profile':{'model':'fixture-model','permission_mode':'ask'},'continuation':{'session_id':sid,'agent_run_id':old}}}); "
            "latest=db.fetch_one('SELECT id FROM agent_runs WHERE session_id=? ORDER BY created_at DESC,id DESC LIMIT 1',(sid,))[0]; "
            "after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; "
            "terminal=sup._safe_reduce(latest)['terminal']; sup.shutdown(); "
            "out={'result':result,'old':old,'sid':sid,'latest':latest,'counts':[before,after],'terminal':terminal}\n"
        )
        self.assertEqual(out["result"]["code"], "ERROR_SESSION_START", out)
        self.assertEqual(out["result"]["session_id"], out["sid"])
        self.assertEqual(out["result"]["resumed_from"], out["old"])
        self.assertEqual(out["result"]["agent_run_id"], out["latest"])
        self.assertNotEqual(out["latest"], out["old"])
        self.assertEqual(out["counts"][1], out["counts"][0] + 1)
        self.assertTrue(out["terminal"])

class ConfiguredWorkspaceContinuationTestPart1:
    def test_missing_or_unreadable_snapshot_cannot_rebind_legacy_conversation(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "seed=Supervisor(); seed.boot(); install_factory(seed,scripted_provider([final_reply('one'),final_reply('two'),final_reply('three')]))\n"
            "a=seed._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'a'}}); wait_idle(seed,a['agent_run_id']); seed._handle_control({'op':'session/close','args':{'agent_run_id':a['agent_run_id']}})\n"
            "b=seed._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'b'}}); wait_idle(seed,b['agent_run_id']); seed._handle_control({'op':'session/close','args':{'agent_run_id':b['agent_run_id']}})\n"
            "c=seed._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'c'}}); wait_idle(seed,c['agent_run_id']); seed._handle_control({'op':'session/close','args':{'agent_run_id':c['agent_run_id']}})\n"
            "conn=db.connect(); conn.execute('UPDATE agent_sessions SET policy_snapshot=NULL WHERE id=?',(a['session_id'],)); conn.execute('UPDATE agent_runs SET policy_snapshot=NULL WHERE id=?',(a['agent_run_id'],)); conn.execute('UPDATE agent_runs SET policy_snapshot=? WHERE id=?',('{bad',b['agent_run_id'])); conn.commit(); conn.close(); seed.shutdown()\n"
            "workspace=Path(os.environ['KAIZEN_REPO_ROOT']).resolve()/'configured-workspace'; workspace.mkdir(); target=Supervisor(workspace_root=workspace); gates=[]; adapters=[]\n"
            "target._gate_driven_engine=lambda engine,**_k:gates.append(engine) or None; target._adapter_factory=lambda *_a,**_k:adapters.append(True)\n"
            "counts=lambda:[db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]; before=counts()\n"
            "missing=target._handle_control({'op':'session/turn','args':{'agent_run_id':a['agent_run_id'],'prompt':'again'}}); unreadable=target._handle_control({'op':'session/turn','args':{'agent_run_id':b['agent_run_id'],'prompt':'again'}}); foreign=target._handle_control({'op':'session/turn','args':{'agent_run_id':c['agent_run_id'],'prompt':'again'}}); after=counts(); target.shutdown()\n"
            "out={'missing':missing['code'],'unreadable':unreadable['code'],'foreign':foreign['code'],'before':before,'after':after,'gates':gates,'adapters':adapters}\n"
        )
        self.assertEqual(out["missing"], "DENIED_WORKSPACE_ROOT_UNATTESTED")
        self.assertEqual(out["unreadable"], "DENIED_POLICY_SNAPSHOT_INVALID")
        self.assertEqual(out["foreign"], "DENIED_WORKSPACE_ROOT_MISMATCH")
        self.assertEqual(out["after"], out["before"])
        self.assertEqual(out["gates"], [])
        self.assertEqual(out["adapters"], [])

    def test_snapshotless_latest_t5_inherits_only_an_exact_c1_envelope(self) -> None:
        out = self.drive(
            "from kaizen_components import agent_runs,db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply(str(i)) for i in range(7)]))\n"
            "def ns(**values): return type('N',(),values)()\n"
            "def seed(overrides):\n"
            " start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'seed'}}); wait_idle(sup,start['agent_run_id']); sup._handle_control({'op':'session/close','args':{'agent_run_id':start['agent_run_id']}})\n"
            " c1=db.fetch_one('SELECT engine,auth_mode,permission_mode,profile_hash,requested_model,requested_reasoning_effort FROM agent_sessions WHERE id=?',(start['session_id'],)); payload={'agent_type':'other','surface':'app-server','session_id':start['session_id'],'engine':c1[0],'permission_mode':c1[2],'profile_hash':c1[3]}; payload.update(overrides)\n"
            " run=agent_runs.agent_run_start(ns(payload_json=json.dumps(payload),summary='generic latest',body='',task_id=None,agent_type='other',surface='app-server',test=False)); agent_runs.agent_run_finalize(ns(agent_run_id=run['id'],conclusion='failed',summary='terminal',body='',finalization_code=None)); return run['id']\n"
            "cases={'exact':seed({}),'engine':seed({'engine':'codex'}),'auth':seed({'auth_mode':'subscription'}),'mode':seed({'permission_mode':'ask'}),'hash':seed({'profile_hash':'f'*64}),'model':seed({'requested_model':'mismatch'}),'effort':seed({'requested_reasoning_effort':'high'})}\n"
            "gates=[]; sup._gate_driven_engine=lambda engine,**_k:gates.append(engine) or {'status':'DENIED','code':'ENVELOPE_ACCEPTED'}; before=db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]; results={name:sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'next'}}).get('code') for name,rid in cases.items()}; after=db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]; sup.shutdown(); out={'results':results,'gates':gates,'counts':[before,after]}\n"
        )
        self.assertEqual(out["results"]["exact"], "ENVELOPE_ACCEPTED", out)
        for field in ("engine", "auth", "mode", "hash", "model", "effort"):
            self.assertEqual(out["results"][field], "DENIED_POLICY_SNAPSHOT_INVALID", (field, out))
        self.assertEqual(out["gates"], ["local_llm"])
        self.assertEqual(out["counts"][0], out["counts"][1])
