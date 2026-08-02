"""Static test mixins for session_drive."""

from __future__ import annotations

class WriterLeaseConcurrencyTestPart1:
    def test_same_session_request_cannot_borrow_canceling_turn_claim(self) -> None:
        out = self.drive(
            "import threading\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('done')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid=start['agent_run_id']; wait_idle(sup,rid)\n"
            "sess=sup._get_driven(rid); prior_result=sess.result.as_dict(); before_events=db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id=?',(rid,))[0]\n"
            "acquired,verified=[],[]; original_acquire=sup._acquire_writer_claim; original_verify=sup._writer_lease.verify\n"
            "def tracked_acquire(mode,**kwargs):\n"
            "    claim,denial=original_acquire(mode,**kwargs)\n"
            "    if claim is not None: acquired.append(claim.claim_id)\n"
            "    return claim,denial\n"
            "def tracked_verify(token,**kwargs): verified.append(token); return original_verify(token,**kwargs)\n"
            "sup._acquire_writer_claim=tracked_acquire; sup._writer_lease.verify=tracked_verify\n"
            "entered,release=threading.Event(),threading.Event(); original=sup._materialize_request_artifacts; result={}\n"
            "def blocked(**_kwargs):\n"
            "    entered.set(); release.wait(5); return None,{'status':'DENIED','code':'DENIED_CONTEXT_INVALID','required_action':'retry'}\n"
            "sup._materialize_request_artifacts=blocked\n"
            "def request_a(): result['a']=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'a'}})\n"
            "thread=threading.Thread(target=request_a); thread.start(); barrier=entered.wait(3)\n"
            "b=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'b'}})\n"
            "release.set(); thread.join(5); sup._materialize_request_artifacts=original\n"
            "after_events=db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id=?',(rid,))[0]; restored=sess.result.as_dict(); restored_state=sess.turn_state; restored_done=sess.turn_done.is_set(); marker_after='__workspace_writer__' in json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))\n"
            "tokens=[]; original_run=sess.adapter.run_turn\n"
            "def checked(prompt): tokens.append(sess.writer_claim_token); return original_run(prompt)\n"
            "sess.adapter.run_turn=checked; c=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'c'}}); wait_idle(sup,rid); sup.shutdown()\n"
            "out={'barrier':barrier,'a':result.get('a'),'b':b,'state_after':restored_state,'result_restored':prior_result==restored,'turn_done':restored_done,'events_equal':before_events==after_events,'marker_after':marker_after,'c':c,'tokens':tokens,'acquired':acquired,'verified':verified}\n"
        )
        self.assertTrue(out["barrier"])
        self.assertEqual(out["a"]["code"], "DENIED_CONTEXT_INVALID")
        self.assertEqual(out["b"]["code"], "DENIED_TURN_IN_PROGRESS")
        self.assertEqual(out["state_after"], "idle")
        self.assertTrue(out["result_restored"])
        self.assertTrue(out["turn_done"])
        self.assertTrue(out["events_equal"])
        self.assertFalse(out["marker_after"])
        self.assertEqual(out["c"]["status"], "OK")
        self.assertEqual(len(out["tokens"]), 1)
        self.assertEqual(len(out["acquired"]), 2)
        self.assertNotEqual(out["acquired"][0], out["acquired"][1])
        self.assertEqual(out["verified"], out["acquired"])
        self.assertEqual(out["tokens"], [out["acquired"][1]])

    def test_source_lease_remains_held_while_approval_is_parked(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "sup=Supervisor(); sup.boot()\n"
            "install_factory(sup,scripted_provider([tool_reply('echo',path='x'),final_reply('done')]),engine=make_engine(),tools=echo_tools())\n"
            "first=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','approval_timeout':30.0,'profile':{'permission_mode':'ask'}}}); rid,sid=first['agent_run_id'],first['session_id']\n"
            "corr=wait_open_approval(sup,rid); parked=wait_waiter_parked(sup,rid,corr)\n"
            "def counts(): return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0],db.fetch_one('SELECT COUNT(*) FROM approval_requests')[0]]\n"
            "before=counts(); c4_before=db.fetch_one('SELECT state FROM approval_requests WHERE session_id=? AND correlation_id=?',(sid,corr))[0]\n"
            "marker_before=json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))['__workspace_writer__']; token_before=sup._get_driven(rid).writer_claim_token\n"
            "second_args={'engine':'local_llm','prompt':'two\\n exact  spacing','profile':{'permission_mode':'agent'}}; envelope_before=json.dumps(second_args,sort_keys=True)\n"
            "second=sup._handle_control({'op':'session/start','args':second_args}); after=counts(); envelope_after=json.dumps(second_args,sort_keys=True)\n"
            "c4_after=db.fetch_one('SELECT state FROM approval_requests WHERE session_id=? AND correlation_id=?',(sid,corr))[0]\n"
            "marker_after=json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))['__workspace_writer__']; token_after=sup._get_driven(rid).writer_claim_token\n"
            "approved=sup._handle_control({'op':'approve','args':{'session_id':sid,'agent_run_id':rid,'correlation_id':corr,'decision':'approve'}}); wait_idle(sup,rid)\n"
            "registry_idle=json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8')); token_idle=sup._get_driven(rid).writer_claim_token\n"
            "third=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'three','profile':{'permission_mode':'ask'}}}); wait_idle(sup,third['agent_run_id']); sup.shutdown()\n"
            "out={'first':first['status'],'parked':parked,'corr':corr,'before':before,'after':after,'second':second,'envelope_same':envelope_before==envelope_after,'c4':[c4_before,c4_after],'marker_same':marker_before==marker_after,'marker':marker_before,'tokens':[token_before,token_after,token_idle],'approved':approved,'marker_idle':'__workspace_writer__' in registry_idle,'third':third['status']}\n"
        )
        self.assertEqual(out["first"], "OK")
        self.assertTrue(out["corr"])
        self.assertTrue(out["parked"])
        self.assertEqual(out["second"]["code"], "DENIED_WORKSPACE_WRITER_BUSY")
        self.assertEqual(
            set(out["second"]["holder"]),
            {"session_id", "agent_run_id", "permission_mode", "acquired_at"},
        )
        self.assertEqual(out["second"]["holder"]["session_id"], out["marker"]["session_id"])
        self.assertEqual(out["second"]["holder"]["agent_run_id"], out["marker"]["agent_run_id"])
        self.assertEqual(out["second"]["holder"]["permission_mode"], "ask")
        self.assertEqual(out["before"], out["after"])
        self.assertTrue(out["envelope_same"])
        self.assertEqual(out["c4"], ["open", "open"])
        self.assertTrue(out["marker_same"])
        self.assertEqual(out["tokens"][0], out["marker"]["claim_id"])
        self.assertEqual(out["tokens"][1], out["tokens"][0])
        self.assertIsNone(out["tokens"][2])
        self.assertEqual(out["approved"]["state"], "approved")
        self.assertTrue(out["approved"]["waiter_released"])
        self.assertFalse(out["marker_idle"])
        self.assertEqual(out["third"], "OK")

    def test_start_release_failure_is_recovery_denial_with_zero_records(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot()\n"
            "def counts(): return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "before=counts(); sup._materialize_request_artifacts=lambda **_kw:(None,{'status':'DENIED','code':'DENIED_CONTEXT_INVALID','required_action':'retry'}); sup._writer_lease.release=lambda *_a,**_kw:False\n"
            "result=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','profile':{'permission_mode':'ask'}}}); after=counts()\n"
            "out={'result':result,'counts':[before,after],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["counts"][0], out["counts"][1])
        self.assertTrue(out["recovery"])

    def test_live_prelaunch_release_failure_terminalizes_and_retains_recovery(self) -> None:
        out = self.drive(
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('done')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid=start['agent_run_id']; wait_idle(sup,rid)\n"
            "sup._materialize_request_artifacts=lambda **_kw:(None,{'status':'DENIED','code':'DENIED_CONTEXT_INVALID','required_action':'retry'}); sup._writer_lease.release=lambda *_a,**_kw:False\n"
            "result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'two'}}); reduced=sup._safe_reduce(rid)\n"
            "out={'result':result,'recovery':sup._writer_lease.recovery_required,'live':sup._get_driven(rid) is not None,'terminal':reduced['terminal']}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertTrue(out["recovery"])
        self.assertFalse(out["live"])
        self.assertTrue(out["terminal"])

    def test_resume_release_failure_is_recovery_denial_without_new_leg(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('done')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid=start['agent_run_id']; wait_idle(sup,rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "before=db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]; sup._materialize_request_artifacts=lambda **_kw:(None,{'status':'DENIED','code':'DENIED_CONTEXT_INVALID','required_action':'retry'}); sup._writer_lease.release=lambda *_a,**_kw:False\n"
            "result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'resume'}}); after=db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]\n"
            "out={'result':result,'runs':[before,after],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["runs"][0], out["runs"][1])
        self.assertTrue(out["recovery"])

    def test_start_context_rollback_uncertainty_is_recovery_with_zero_records(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.session_artifacts import SessionArtifactError\n"
            "sup=Supervisor(); sup.boot()\n"
            "def uncertain(**_kw): raise SessionArtifactError('DENIED_CONTEXT_INVALID','context_refs','retry',rollback_unproven=True)\n"
            "sup._session_artifacts.materialize=uncertain; before=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "result=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','profile':{'permission_mode':'ask'}}}); after=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "out={'result':result,'counts':[before,after],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["counts"][0], out["counts"][1])
        self.assertTrue(out["recovery"])

    def test_live_context_rollback_uncertainty_terminalizes_without_provider_call(self) -> None:
        out = self.drive(
            "from kaizen_components.orchestration.session_artifacts import SessionArtifactError\n"
            "provider=scripted_provider([final_reply('done')]); sup=Supervisor(); sup.boot(); install_factory(sup,provider)\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid=start['agent_run_id']; wait_idle(sup,rid)\n"
            "def uncertain(**_kw): raise SessionArtifactError('DENIED_CONTEXT_INVALID','context_refs','retry',rollback_unproven=True)\n"
            "sup._session_artifacts.materialize=uncertain; before=len(provider.state['calls']); result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'two'}}); reduced=sup._safe_reduce(rid)\n"
            "out={'result':result,'calls':[before,len(provider.state['calls'])],'terminal':reduced['terminal'],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["calls"][0], out["calls"][1])
        self.assertTrue(out["terminal"])
        self.assertTrue(out["recovery"])

    def test_resume_context_rollback_uncertainty_creates_no_new_leg_or_provider_call(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.session_artifacts import SessionArtifactError\n"
            "provider=scripted_provider([final_reply('done')]); sup=Supervisor(); sup.boot(); install_factory(sup,provider)\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "def uncertain(**_kw): raise SessionArtifactError('DENIED_CONTEXT_INVALID','context_refs','retry',rollback_unproven=True)\n"
            "sup._session_artifacts.materialize=uncertain; before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; calls=len(provider.state['calls']); result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'resume'}}); after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]\n"
            "out={'result':result,'runs':[before,after],'calls':[calls,len(provider.state['calls'])],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["runs"][0], out["runs"][1])
        self.assertEqual(out["calls"][0], out["calls"][1])
        self.assertTrue(out["recovery"])

    def test_instant_fatal_resume_leaves_terminal_leg_and_failed_conversation(self) -> None:
        out = self.drive(
            "import threading\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "created=[]\n"
            "class InstantAdapter:\n"
            "    def __init__(self,fatal): self.fatal=fatal\n"
            "    def bind_session(self,_sid): pass\n"
            "    def on_approval(self,_callback): pass\n"
            "    def start_session(self,**_kwargs): return {'status':'OK'}\n"
            "    def run_turn(self,_prompt):\n"
            "        return TurnResult(status='FAILED',error_code='FATAL_RESUME',fatal=True) if self.fatal else TurnResult(status='OK',final_text='done')\n"
            "    def close(self): return {'status':'OK','closed':True}\n"
            "    def kill(self): return {'status':'OK','killed':True,'termination_proven':True}\n"
            "def factory(_rid,_recorder,_kwargs):\n"
            "    adapter=InstantAdapter(bool(created)); created.append(adapter); return adapter\n"
            "sup=Supervisor(); sup.boot(); sup._adapter_factory=factory\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "real_start=threading.Thread.start\n"
            "def synchronous_start(thread): real_start(thread); thread.join(5)\n"
            "threading.Thread.start=synchronous_start\n"
            "try:\n"
            "    result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'resume'}})\n"
            "finally:\n"
            "    threading.Thread.start=real_start\n"
            "new_rid=result['agent_run_id']; reduced=sup._safe_reduce(new_rid); c1=db.fetch_one('SELECT state FROM agent_sessions WHERE id=?',(sid,))[0]; final=db.fetch_one(\"SELECT body FROM agent_events WHERE agent_run_id=? AND event_kind='finalization' ORDER BY sequence_no DESC LIMIT 1\",(new_rid,)); live=sup._get_driven(new_rid) is not None; recovery=sup._writer_lease.recovery_required; writer_active=sup._writer_lease.active; sup.shutdown()\n"
            "out={'start':start,'result':result,'old':rid,'new':new_rid,'terminal':reduced['terminal'],'terminal_state':reduced['terminal_state'],'c1':c1,'live':live,'final_body':final[0] if final else None,'recovery':recovery,'writer_active':writer_active}\n"
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["result"]["status"], "ERROR")
        self.assertEqual(out["result"]["code"], "ERROR_SESSION_RESUME")
        self.assertEqual(out["result"]["agent_run_id"], out["new"])
        self.assertNotEqual(out["new"], out["old"])
        self.assertEqual(out["result"]["resumed_from"], out["old"])
        self.assertEqual(out["result"]["turn_state"], "terminal")
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "failure")
        self.assertEqual(out["final_body"], "FATAL_RESUME")
        self.assertFalse(out["live"])
        self.assertEqual(out["c1"], "failed")
        self.assertFalse(out["recovery"])
        self.assertFalse(out["writer_active"])

    def test_concurrent_plan_and_source_resume_serialize_to_one_new_leg_each(self) -> None:
        out = self.drive(
            "import threading\n"
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('done')]))\n"
            "def exercise(mode,label):\n"
            "    start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':label,'profile':{'permission_mode':mode}}}); rid,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "    before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; entered,release=threading.Event(),threading.Event(); original=sup._materialize_request_artifacts; calls={'n':0}; results={}\n"
            "    def blocked(**kwargs):\n"
            "        calls['n']+=1\n"
            "        if calls['n']==1: entered.set(); release.wait(5)\n"
            "        return original(**kwargs)\n"
            "    sup._materialize_request_artifacts=blocked\n"
            "    a=threading.Thread(target=lambda:results.setdefault('a',sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'a'}}))); a.start(); barrier=entered.wait(3)\n"
            "    b=threading.Thread(target=lambda:results.setdefault('b',sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'b'}}))); b.start(); time.sleep(.1); waited=b.is_alive(); release.set(); a.join(5); b.join(5); sup._materialize_request_artifacts=original\n"
            "    after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; ok=next((value for value in results.values() if value.get('status')=='OK'),None)\n"
            "    if ok is not None: wait_idle(sup,ok['agent_run_id']); sup._handle_control({'op':'session/close','args':{'agent_run_id':ok['agent_run_id']}})\n"
            "    return {'barrier':barrier,'waited':waited,'results':results,'runs':[before,after],'materialize_calls':calls['n']}\n"
            "plan=exercise('plan','plan'); source=exercise('ask','source'); sup.shutdown(); out={'plan':plan,'source':source}\n"
        )
        for mode in ("plan", "source"):
            with self.subTest(mode=mode):
                result = out[mode]
                self.assertTrue(result["barrier"])
                self.assertTrue(result["waited"])
                self.assertEqual(result["runs"][1] - result["runs"][0], 1)
                self.assertEqual(result["materialize_calls"], 1)
                statuses = sorted(value["status"] for value in result["results"].values())
                self.assertEqual(statuses, ["DENIED", "OK"])

    def test_source_conflict_is_zero_record_and_normal_completion_releases(self) -> None:
        out = self.drive(
            "import threading\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "entered, release = threading.Event(), threading.Event()\n"
            "def provider(messages, **_opts):\n"
            "    entered.set(); release.wait(5); return {'text': final_reply('done')}\n"
            "sup = Supervisor(); sup.boot(); install_factory(sup, provider)\n"
            "first = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}})\n"
            "entered.wait(3)\n"
            "def counts(): return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0], db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "before = counts()\n"
            "second = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'two','profile':{'permission_mode':'agent'}}})\n"
            "after = counts()\n"
            "release.set(); wait_idle(sup, first['agent_run_id'])\n"
            "registry = json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))\n"
            "third = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'three','profile':{'permission_mode':'ask'}}})\n"
            "wait_idle(sup, third['agent_run_id'])\n"
            "sup.shutdown()\n"
            "out={'first':first['status'],'second':second,'before':before,'after':after,'third':third['status'],'marker_after_idle':'__workspace_writer__' in registry}\n"
        )
        self.assertEqual(out["first"], "OK")
        self.assertEqual(out["second"]["code"], "DENIED_WORKSPACE_WRITER_BUSY")
        self.assertEqual(out["second"]["holder"]["permission_mode"], "ask")
        self.assertEqual(out["before"], out["after"])
        self.assertFalse(out["marker_after_idle"])
        self.assertEqual(out["third"], "OK")

    def test_two_read_only_plan_turns_run_concurrently_without_a_claim(self) -> None:
        out = self.drive(
            "import threading\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "lock, ready, release = threading.Lock(), threading.Event(), threading.Event(); state={'n':0}\n"
            "def provider(messages, **_opts):\n"
            "    with lock:\n"
            "        state['n'] += 1\n"
            "        if state['n'] == 2: ready.set()\n"
            "    release.wait(5); return {'text': final_reply('read only')}\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup, provider)\n"
            "a=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'a','profile':{'permission_mode':'plan'}}})\n"
            "b=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'b','profile':{'permission_mode':'plan'}}})\n"
            "both=ready.wait(3); marker_during='__workspace_writer__' in json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))\n"
            "release.set(); wait_idle(sup,a['agent_run_id']); wait_idle(sup,b['agent_run_id']); sup.shutdown()\n"
            "out={'a':a['status'],'b':b['status'],'both':both,'marker':marker_during}\n"
        )
        self.assertEqual((out["a"], out["b"]), ("OK", "OK"))
        self.assertTrue(out["both"])
        self.assertFalse(out["marker"])

    def test_plan_first_write_acquires_late_and_blocks_source_before_records(self) -> None:
        out = self.drive(
            "import threading\n"
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "from kaizen_components.workspace_allocation import allocate_work_directory\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "entered, release = threading.Event(), threading.Event(); denials=[]; tracked=[]\n"
            "target=Path('.')\n"
            "class GuardAdapter:\n"
            "    def __init__(self): self.guard=None; self.session_id=None; self._child=SimpleNamespace(pid=7331)\n"
            "    @property\n"
            "    def active_turn_id(self): return None\n"
            "    def set_mutation_guard(self, cb): self.guard=cb\n"
            "    def bind_session(self, sid): self.session_id=sid\n"
            "    def on_approval(self, _cb): pass\n"
            "    def start_session(self, **_kw): return {'status':'OK'}\n"
            "    def run_turn(self, _prompt):\n"
            "        action=policy.RequestedAction(actor=policy.Actor('local_llm',self.session_id or 's',0),verb='file_write',targets=(str(target),),raw={'cwd':str(target.parent.parent.parent)})\n"
            "        denial=self.guard(action) if self.guard else {'code':'NO_GUARD'}; denials.append(denial)\n"
            "        tracked.append(json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8')).get('__workspace_writer__'))\n"
            "        if denial is None: target.parent.mkdir(parents=True,exist_ok=True); target.write_text('written',encoding='utf-8')\n"
            "        entered.set(); release.wait(5); return TurnResult(status='OK',final_text='done')\n"
            "    def kill(self): release.set(); return {'status':'OK','killed':True}\n"
            "    def close(self): return {'status':'OK','closed':True}\n"
            "repo=Path(os.environ['KAIZEN_REPO_ROOT']).resolve(); work_root=repo/'AI'/'work'; work_root.mkdir(parents=True)\n"
            "target=allocate_work_directory(work_root,'session_drive').path/'late.txt'; sup=Supervisor(); sup.boot(); sup._adapter_factory=lambda *_a,**_k: GuardAdapter()\n"
            "plan=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'write','profile':{'permission_mode':'plan'}}}); entered.wait(3)\n"
            "before=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]\n"
            "source=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'source','profile':{'permission_mode':'ask'}}})\n"
            "after=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]\n"
            "release.set(); wait_idle(sup,plan['agent_run_id']); marker=target.is_file(); sup.shutdown()\n"
            "out={'plan':plan['status'],'guard':denials[0] if denials else 'missing','source':source,'before':before,'after':after,'marker':marker,'tracked':tracked[0]}\n"
        )
        self.assertEqual(out["plan"], "OK")
        self.assertIsNone(out["guard"])
        self.assertTrue(out["marker"])
        self.assertEqual(out["tracked"]["child_pids"], [7331])
        self.assertFalse(out["tracked"]["spawn_pending"])
        self.assertEqual(out["source"]["code"], "DENIED_WORKSPACE_WRITER_BUSY")
        self.assertEqual(out["before"], out["after"])

    def test_persistent_child_reattaches_to_each_source_turn_claim(self) -> None:
        out = self.drive(
            "from kaizen_components.orchestration import supervisor as S\n"
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "markers=[]\n"
            "class PersistentAdapter:\n"
            "    def __init__(self): self._child=SimpleNamespace(pid=7441)\n"
            "    def bind_session(self,_sid): pass\n"
            "    def on_approval(self,_cb): pass\n"
            "    def start_session(self,**_kw): return {'status':'OK'}\n"
            "    def run_turn(self,_prompt): markers.append(json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))['__workspace_writer__']); return TurnResult(status='OK',final_text='done')\n"
            "    def close(self): return {'status':'OK','closed':True}\n"
            "    def kill(self): return {'status':'OK','killed':True}\n"
            "sup=Supervisor(); sup.boot(); sup._adapter_factory=lambda *_a,**_k: PersistentAdapter()\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); wait_idle(sup,start['agent_run_id'])\n"
            "turn=sup._handle_control({'op':'session/turn','args':{'agent_run_id':start['agent_run_id'],'prompt':'two'}}); wait_idle(sup,start['agent_run_id'])\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':start['agent_run_id']}}); out={'turn':turn,'markers':markers}\n"
        )
        self.assertEqual(out["turn"]["status"], "OK")
        self.assertEqual([marker["child_pids"] for marker in out["markers"]], [[7441], [7441]])
        self.assertNotEqual(out["markers"][0]["claim_id"], out["markers"][1]["claim_id"])

    def test_unproven_kill_retains_recovery_gate(self) -> None:
        out = self.drive(
            "import threading\n"
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "entered, release = threading.Event(), threading.Event()\n"
            "class StuckAdapter:\n"
            "    @property\n"
            "    def active_turn_id(self): return 'stuck'\n"
            "    def bind_session(self,_sid): pass\n"
            "    def on_approval(self,_cb): pass\n"
            "    def start_session(self,**_kw): return {'status':'OK'}\n"
            "    def run_turn(self,_prompt): entered.set(); release.wait(6); return TurnResult(status='OK',final_text='late')\n"
            "    def kill(self): return {'status':'ERROR','killed':True}\n"
            "sup=Supervisor(); sup.boot(); sup._adapter_factory=lambda *_a,**_k: StuckAdapter()\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'hold','profile':{'permission_mode':'ask'}}}); entered.wait(3)\n"
            "killed=sup._handle_control({'op':'session/kill','args':{'agent_run_id':start['agent_run_id']}})\n"
            "retry=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'retry','profile':{'permission_mode':'ask'}}})\n"
            "release.set(); time.sleep(.1)\n"
            "out={'killed':killed,'retry':retry}\n"
        )
        self.assertEqual(out["killed"]["status"], "DENIED")
        self.assertEqual(out["killed"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertFalse(out["killed"]["killed"])
        self.assertEqual(out["retry"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
