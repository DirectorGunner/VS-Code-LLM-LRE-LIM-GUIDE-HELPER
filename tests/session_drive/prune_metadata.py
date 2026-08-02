"""Static test mixins for session_drive."""

from __future__ import annotations

class SessionPruneTestPart1:
    def test_legacy_test_roots_are_absent_from_prune_and_shutdown_proof(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.db_schema_additive import LEGACY_TEST_GUARD_SQL\n"
            "sid='as_legacy_test'; rid='ar_legacy_test'; stamp='2026-07-20T00:00:00+00:00'\n"
            "tables=('agent_sessions','agent_runs','approval_requests')\n"
            "def seed(conn,attempt):\n"
            " for table in tables: conn.execute(f'DROP TRIGGER {table}_reject_legacy_test_insert')\n"
            " conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash,is_test) VALUES (?,?,?,?,?,?,?,?,1)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            " conn.execute(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id,is_test) VALUES (?,?,?,?,?,?,?,?,?,1)\",(rid,stamp,'other','app-server','started','run','','h',sid))\n"
            " conn.execute(\"INSERT INTO approval_requests (id,created_at,updated_at,session_id,correlation_id,request_type,state,summary,content_hash,is_test) VALUES (?,?,?,?,?,?,?,?,?,1)\",('ap_legacy_test',stamp,stamp,sid,'corr','process','open','approval','h'))\n"
            " conn.execute(\"INSERT INTO model_io_entries (id,created_at,session_id,agent_run_id,created_event_id,source_event_id,direction,boundary_kind,payload_format,payload,payload_sha256,payload_bytes,delivery_state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)\",('mio_legacy_test',stamp,sid,rid,'ae_legacy_test','source','outbound','user_message','sdk-json-v1',b'{}','a'*64,2,'prepared'))\n"
            " for statement in LEGACY_TEST_GUARD_SQL:\n"
            "  if any(f'{table}_reject_legacy_test_insert' in statement for table in tables): conn.execute(statement)\n"
            "db.write_tx(seed); sup=Supervisor()\n"
            "proof=sup._shutdown_proof(cleanup_proven=True)\n"
            "prune=sup._handle_control({'op':'session/prune','args':{'session_id':sid}})\n"
            "counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE id=?',(rid,))[0],db.fetch_one('SELECT COUNT(*) FROM model_io_entries WHERE agent_run_id=?',(rid,))[0]]\n"
            "sup.shutdown(); out={'proof':proof,'prune':prune,'counts':counts}\n"
        )
        self.assertEqual(out["proof"]["approvals"], 0)
        self.assertEqual(out["proof"]["prepared"], 0)
        self.assertTrue(out["proof"]["children_clean"])
        self.assertEqual(out["prune"]["code"], "DENIED_SESSION_NOT_FOUND")
        self.assertEqual(out["counts"], [1, 1, 1])

    def test_complete_closure_is_deleted_once_and_unrelated_rows_survive(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "def add_closure(conn,sid,rid,prefix):\n"
            " stamp='2026-07-20T00:00:00+00:00'\n"
            " conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) VALUES (?,?,?,?,?,?,?,?)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            " conn.execute(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id) VALUES (?,?,?,?,?,?,?,?,?)\",(rid,stamp,'other','app-server','completed','run','','h',sid))\n"
            " conn.execute(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",(prefix+'_event',stamp,rid,1,'model_io','point','event','','h'))\n"
            " conn.execute(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",(prefix+'_final',stamp,rid,2,'finalization','close_ok','done','','h'))\n"
            " conn.execute(\"INSERT INTO model_io_entries (id,created_at,session_id,agent_run_id,created_event_id,source_event_id,direction,boundary_kind,payload_format,payload,payload_sha256,payload_bytes,delivery_state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)\",(prefix+'_mio',stamp,sid,rid,prefix+'_event',prefix+'_source','inbound','sdk_message','sdk-json-v1',b'{}','a'*64,2,'committed'))\n"
            " conn.execute(\"INSERT INTO user_instructions (id,created_at,session_id,seq,instruction,summary,content_hash) VALUES (?,?,?,?,?,?,?)\",(prefix+'_ui',stamp,sid,1,'instruction','instruction','h'))\n"
            " conn.execute(\"INSERT INTO goals (id,created_at,updated_at,session_id,state,title,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",(prefix+'_goal',stamp,stamp,sid,'active','goal','goal','','h'))\n"
            " conn.execute(\"INSERT INTO approval_requests (id,created_at,updated_at,session_id,correlation_id,request_type,state,summary,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",(prefix+'_approval',stamp,stamp,sid,prefix+'_corr','process','denied','approval','h'))\n"
            " conn.execute(\"INSERT INTO trace_events (id,created_at,kind,level,session_id,status,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",(prefix+'_trace',stamp,'conversation','default',sid,'recorded','trace','','h'))\n"
            " conn.execute(\"INSERT INTO eval_scores (id,created_at,trace_event_id,name,data_type,source,content_hash) VALUES (?,?,?,?,?,?,?)\",(prefix+'_score',stamp,prefix+'_trace','quality','label','user','h'))\n"
            " conn.execute(\"INSERT INTO session_request_receipts (client_request_id,operation,request_sha256,state,session_id,agent_run_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)\",(prefix+'_crid','session/turn','digest','accepted',sid,rid,stamp,stamp))\n"
            "db.write_tx(lambda conn,attempt:(add_closure(conn,'as_prune','ar_prune','target'),add_closure(conn,'as_keep','ar_keep','keep')))\n"
            "original=db.write_tx; calls=[]\n"
            "def counted(operation,**kwargs): calls.append(1); return original(operation,**kwargs)\n"
            "db.write_tx=counted; sup=Supervisor()\n"
            "try: result=sup._handle_control({'op':'session/prune','args':{'session_id':'as_prune'}})\n"
            "finally: db.write_tx=original\n"
            "tables=list(result.get('deleted',{})); remaining={table:db.fetch_one(f'SELECT COUNT(*) FROM {table}')[0] for table in tables}\n"
            "target_refs={\n"
            " 'agent_sessions':db.fetch_one(\"SELECT COUNT(*) FROM agent_sessions WHERE id='as_prune'\")[0],\n"
            " 'agent_runs':db.fetch_one(\"SELECT COUNT(*) FROM agent_runs WHERE session_id='as_prune'\")[0],\n"
            " 'trace_events':db.fetch_one(\"SELECT COUNT(*) FROM trace_events WHERE session_id='as_prune'\")[0],\n"
            " 'model_io_entries':db.fetch_one(\"SELECT COUNT(*) FROM model_io_entries WHERE session_id='as_prune'\")[0]}\n"
            "sup.shutdown(); out={'result':result,'calls':len(calls),'remaining':remaining,'target_refs':target_refs}\n"
        )
        self.assertEqual(out["calls"], 1)
        self.assertEqual(out["target_refs"], {
            "agent_sessions": 0, "agent_runs": 0, "trace_events": 0, "model_io_entries": 0,
        })
        # ARC-068 (plan task 7.3): the pruned conversation's receipt goes with it and the unrelated
        # conversation's receipt survives -- a receipt outliving its session would replay durable
        # identifiers that no longer resolve.
        self.assertEqual(out["remaining"], {table: 1 for table in (
            "eval_scores", "trace_events", "model_io_entries", "agent_runs", "user_instructions",
            "goals", "approval_requests", "session_request_receipts", "agent_sessions",
        )} | {"agent_events": 2, "provider_io_entries": 0})
        self.assertEqual(out["result"], {
            "status": "OK", "session_id": "as_prune", "deleted": {
                "eval_scores": 1, "trace_events": 1, "provider_io_entries": 0,
                "model_io_entries": 1, "agent_events": 2,
                "agent_runs": 1, "user_instructions": 1, "goals": 1, "approval_requests": 1,
                "session_request_receipts": 1,
                "agent_sessions": 1,
            },
        })

    def test_malformed_unknown_nonterminal_and_live_targets_are_denied_without_deletes(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from types import SimpleNamespace\n"
            "stamp='2026-07-20T00:00:00+00:00'\n"
            "def seed(conn,attempt):\n"
            " for sid,rid in [('as_nonterminal','ar_nonterminal'),('as_live','ar_live')]:\n"
            "  conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) VALUES (?,?,?,?,?,?,?,?)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            "  conn.execute(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id) VALUES (?,?,?,?,?,?,?,?,?)\",(rid,stamp,'other','app-server','started','run','','h',sid))\n"
            " conn.execute(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",('live_final',stamp,'ar_live',1,'finalization','close_ok','done','','h'))\n"
            "db.write_tx(seed); sup=Supervisor()\n"
            "malformed=[\n"
            " sup._handle_control({'op':'session/prune','args':{}}),\n"
            " sup._handle_control({'op':'session/prune','args':{'session_id':'as_nonterminal','extra':True}}),\n"
            " sup._handle_control({'op':'session/prune','args':{'session_id':'   '}}),\n"
            " sup._handle_control({'op':'session/prune','args':{'session_id':'x'*257}})]\n"
            "unknown=sup._handle_control({'op':'session/prune','args':{'session_id':'as_missing'}})\n"
            "nonterminal=sup._handle_control({'op':'session/prune','args':{'session_id':'as_nonterminal'}})\n"
            "with sup._driven_lock: sup._driven['ar_live']=SimpleNamespace(session_id='as_live')\n"
            "live=sup._handle_control({'op':'session/prune','args':{'session_id':'as_live'}})\n"
            "with sup._driven_lock: sup._driven.pop('ar_live',None)\n"
            "counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "sup.shutdown(); out={'malformed':malformed,'unknown':unknown,'nonterminal':nonterminal,'live':live,'counts':counts}\n"
        )
        self.assertEqual([item["code"] for item in out["malformed"]], [
            "DENIED_SESSION_PRUNE_FIELDS_REQUIRED", "DENIED_SESSION_PRUNE_FIELDS_REQUIRED",
            "DENIED_SESSION_PRUNE_SESSION_INVALID", "DENIED_SESSION_PRUNE_SESSION_INVALID",
        ])
        self.assertEqual(out["unknown"]["code"], "DENIED_SESSION_NOT_FOUND")
        self.assertEqual(out["nonterminal"]["code"], "DENIED_SESSION_PRUNE_ACTIVE")
        self.assertEqual(out["nonterminal"]["agent_run_ids"], ["ar_nonterminal"])
        self.assertEqual(out["live"]["code"], "DENIED_SESSION_PRUNE_ACTIVE")
        self.assertEqual(out["live"]["agent_run_ids"], ["ar_live"])
        self.assertEqual(out["counts"], [2, 2, 1])

    def test_prune_wins_resume_race_and_continuation_cannot_mint_run(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "import threading\n"
            "stamp='2026-07-20T00:00:00+00:00'; sid='as_prune_wins'; rid='ar_prune_wins'\n"
            "def seed(conn,attempt):\n"
            " conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) VALUES (?,?,?,?,?,?,?,?)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            " conn.execute(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id) VALUES (?,?,?,?,?,?,?,?,?)\",(rid,stamp,'other','app-server','completed','run','','h',sid))\n"
            " conn.execute(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",('prune_wins_final',stamp,rid,1,'finalization','close_ok','done','','h'))\n"
            "db.write_tx(seed); sup=Supervisor(); original_write=db.write_tx; original_lock_for_run=sup._resume_lock_for_run\n"
            "prune_in_tx=threading.Event(); release_prune=threading.Event(); continuation_has_lock=threading.Event(); results={}\n"
            "def blocked_write(operation,**kwargs):\n"
            " if threading.current_thread().name=='prune':\n"
            "  prune_in_tx.set()\n"
            "  if not release_prune.wait(5): raise RuntimeError('prune race fixture timed out')\n"
            " return original_write(operation,**kwargs)\n"
            "def observed_lock_for_run(run_id):\n"
            " lock=original_lock_for_run(run_id); continuation_has_lock.set(); return lock\n"
            "db.write_tx=blocked_write; sup._resume_lock_for_run=observed_lock_for_run\n"
            "def prune_call(): results['prune']=sup._handle_control({'op':'session/prune','args':{'session_id':sid}})\n"
            "def continue_call(): results['continue']=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'continue'}})\n"
            "prune_thread=threading.Thread(target=prune_call,name='prune'); prune_thread.start(); prune_entered=prune_in_tx.wait(5)\n"
            "continue_thread=threading.Thread(target=continue_call,name='continue'); continue_thread.start(); continuation_waiting=continuation_has_lock.wait(5) and continue_thread.is_alive()\n"
            "runs_while_prune_holds=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]\n"
            "release_prune.set(); prune_thread.join(5); continue_thread.join(5)\n"
            "db.write_tx=original_write; sup._resume_lock_for_run=original_lock_for_run\n"
            "counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]]\n"
            "with sup._resume_locks_guard: lock_removed=sid not in sup._resume_locks\n"
            "alive=[prune_thread.is_alive(),continue_thread.is_alive()]; sup.shutdown()\n"
            "out={'results':results,'prune_entered':prune_entered,'continuation_waiting':continuation_waiting,'runs_while_prune_holds':runs_while_prune_holds,'counts':counts,'lock_removed':lock_removed,'alive':alive}\n"
        )
        self.assertTrue(out["prune_entered"])
        self.assertTrue(out["continuation_waiting"])
        self.assertEqual(out["runs_while_prune_holds"], 1)
        self.assertEqual(out["results"]["prune"]["status"], "OK")
        self.assertEqual(out["results"]["continue"]["status"], "DENIED")
        self.assertIn(out["results"]["continue"]["code"], {
            "DENIED_AGENT_RUN_NOT_DRIVEN", "DENIED_SESSION_IDENTITY_MISMATCH",
        })
        self.assertEqual(out["counts"], [0, 0])
        self.assertTrue(out["lock_removed"])
        self.assertEqual(out["alive"], [False, False])

    def test_continuation_wins_resume_race_and_prune_deletes_nothing(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "import threading\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('first'),final_reply('continued')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first'}}); rid=start['agent_run_id']; sid=start['session_id']\n"
            "wait_idle(sup,rid); closed=sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "continuation_in_lock=threading.Event(); release_continuation=threading.Event(); prune_waiting=threading.Event(); results={}\n"
            "class TrackingRLock:\n"
            " def __init__(self): self.lock=threading.RLock()\n"
            " def __enter__(self):\n"
            "  if threading.current_thread().name=='prune': prune_waiting.set()\n"
            "  self.lock.acquire(); return self\n"
            " def __exit__(self,*_args): self.lock.release()\n"
            "tracking_lock=TrackingRLock()\n"
            "with sup._resume_locks_guard: sup._resume_locks[sid]=tracking_lock\n"
            "original_resume=sup._resume_driven_conversation\n"
            "def blocked_resume(run_id,prompt,request_args=None):\n"
            " continuation_in_lock.set()\n"
            " if not release_continuation.wait(5): raise RuntimeError('continuation race fixture timed out')\n"
            " return original_resume(run_id,prompt,request_args)\n"
            "sup._resume_driven_conversation=blocked_resume\n"
            "def continue_call(): results['continue']=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'continue'}})\n"
            "def prune_call(): results['prune']=sup._handle_control({'op':'session/prune','args':{'session_id':sid}})\n"
            "continue_thread=threading.Thread(target=continue_call,name='continue'); continue_thread.start(); continuation_entered=continuation_in_lock.wait(5)\n"
            "prune_thread=threading.Thread(target=prune_call,name='prune'); prune_thread.start(); prune_blocked=prune_waiting.wait(5) and prune_thread.is_alive()\n"
            "release_continuation.set(); continue_thread.join(8); prune_thread.join(8); sup._resume_driven_conversation=original_resume\n"
            "new_rid=results.get('continue',{}).get('agent_run_id'); counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]]\n"
            "with sup._resume_locks_guard: lock_retained=sup._resume_locks.get(sid) is tracking_lock\n"
            "alive=[continue_thread.is_alive(),prune_thread.is_alive()]\n"
            "if new_rid:\n"
            " wait_idle(sup,new_rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':new_rid}})\n"
            "sup.shutdown(); out={'start':start,'closed':closed,'results':results,'continuation_entered':continuation_entered,'prune_blocked':prune_blocked,'counts':counts,'lock_retained':lock_retained,'alive':alive,'rid':rid}\n"
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["closed"]["status"], "OK")
        self.assertTrue(out["continuation_entered"])
        self.assertTrue(out["prune_blocked"])
        self.assertEqual(out["results"]["continue"]["status"], "OK")
        self.assertNotEqual(out["results"]["continue"]["agent_run_id"], out["rid"])
        self.assertEqual(out["results"]["prune"]["status"], "DENIED")
        self.assertEqual(out["results"]["prune"]["code"], "DENIED_SESSION_PRUNE_ACTIVE")
        self.assertNotIn("deleted", out["results"]["prune"])
        self.assertEqual(out["counts"], [1, 2])
        self.assertTrue(out["lock_retained"])
        self.assertEqual(out["alive"], [False, False])

    def test_denied_prune_retains_one_lock_for_two_continuation_callers_without_fork(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "import threading\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('first'),final_reply('continued')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first'}}); rid=start['agent_run_id']; sid=start['session_id']\n"
            "wait_idle(sup,rid); closed=sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "first_in_resume=threading.Event(); release_first=threading.Event(); allow_prune=threading.Event(); allow_second=threading.Event(); prune_queued=threading.Event(); second_queued=threading.Event(); results={}\n"
            "class OrderedRLock:\n"
            " def __init__(self): self.lock=threading.RLock()\n"
            " def __enter__(self):\n"
            "  name=threading.current_thread().name\n"
            "  if name=='prune':\n"
            "   prune_queued.set()\n"
            "   if not allow_prune.wait(5): raise RuntimeError('prune admission timed out')\n"
            "  if name=='continue_two':\n"
            "   second_queued.set()\n"
            "   if not allow_second.wait(5): raise RuntimeError('second continuation admission timed out')\n"
            "  self.lock.acquire(); return self\n"
            " def __exit__(self,*_args): self.lock.release()\n"
            "stable_lock=OrderedRLock()\n"
            "with sup._resume_locks_guard: sup._resume_locks[sid]=stable_lock\n"
            "original_resume=sup._resume_driven_conversation\n"
            "def blocked_first_resume(run_id,prompt,request_args=None):\n"
            " if threading.current_thread().name=='continue_one':\n"
            "  first_in_resume.set()\n"
            "  if not release_first.wait(5): raise RuntimeError('first continuation timed out')\n"
            " return original_resume(run_id,prompt,request_args)\n"
            "sup._resume_driven_conversation=blocked_first_resume\n"
            "def continue_one(): results['continue_one']=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'continue one'}})\n"
            "def prune_call(): results['prune']=sup._handle_control({'op':'session/prune','args':{'session_id':sid}})\n"
            "def continue_two(): results['continue_two']=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'continue two'}})\n"
            "first_thread=threading.Thread(target=continue_one,name='continue_one'); first_thread.start(); first_admitted=first_in_resume.wait(5)\n"
            "prune_thread=threading.Thread(target=prune_call,name='prune'); prune_thread.start(); prune_waiting=prune_queued.wait(5)\n"
            "second_thread=threading.Thread(target=continue_two,name='continue_two'); second_thread.start(); second_waiting=second_queued.wait(5)\n"
            "allow_prune.set(); release_first.set(); first_thread.join(8); prune_thread.join(8)\n"
            "with sup._resume_locks_guard: same_after_denial=sup._resume_locks.get(sid) is stable_lock\n"
            "allow_second.set(); second_thread.join(8); sup._resume_driven_conversation=original_resume\n"
            "with sup._resume_locks_guard: same_after_second=sup._resume_locks.get(sid) is stable_lock\n"
            "run_ids=[row[0] for row in db.fetch_all('SELECT id FROM agent_runs WHERE session_id=? ORDER BY created_at,id',(sid,))]\n"
            "new_rid=results.get('continue_one',{}).get('agent_run_id'); alive=[first_thread.is_alive(),prune_thread.is_alive(),second_thread.is_alive()]\n"
            "if new_rid:\n"
            " wait_idle(sup,new_rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':new_rid}})\n"
            "sup.shutdown(); out={'start':start,'closed':closed,'results':results,'first_admitted':first_admitted,'prune_waiting':prune_waiting,'second_waiting':second_waiting,'same_after_denial':same_after_denial,'same_after_second':same_after_second,'run_ids':run_ids,'alive':alive,'rid':rid}\n"
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["closed"]["status"], "OK")
        self.assertTrue(out["first_admitted"])
        self.assertTrue(out["prune_waiting"])
        self.assertTrue(out["second_waiting"])
        self.assertEqual(out["results"]["continue_one"]["status"], "OK")
        self.assertEqual(out["results"]["prune"]["code"], "DENIED_SESSION_PRUNE_ACTIVE")
        self.assertEqual(out["results"]["continue_two"]["status"], "DENIED")
        self.assertTrue(out["same_after_denial"])
        self.assertTrue(out["same_after_second"])
        self.assertEqual(len(out["run_ids"]), 2)
        self.assertIn(out["rid"], out["run_ids"])
        self.assertIn(out["results"]["continue_one"]["agent_run_id"], out["run_ids"])
        self.assertEqual(out["alive"], [False, False, False])

    def test_late_delete_failure_rolls_back_the_complete_closure(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "stamp='2026-07-20T00:00:00+00:00'; sid='as_rollback'; rid='ar_rollback'\n"
            "def seed(conn,attempt):\n"
            " conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) VALUES (?,?,?,?,?,?,?,?)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            " conn.execute(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id) VALUES (?,?,?,?,?,?,?,?,?)\",(rid,stamp,'other','app-server','completed','run','','h',sid))\n"
            " conn.execute(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",('rollback_final',stamp,rid,1,'finalization','close_ok','done','','h'))\n"
            " conn.execute(\"INSERT INTO user_instructions (id,created_at,session_id,seq,instruction,summary,content_hash) VALUES (?,?,?,?,?,?,?)\",('rollback_ui',stamp,sid,1,'instruction','instruction','h'))\n"
            "db.write_tx(seed); conn=db.connect(); conn.execute(\"CREATE TRIGGER fail_prune BEFORE DELETE ON agent_sessions WHEN OLD.id='as_rollback' BEGIN SELECT RAISE(ABORT, 'fixture failure'); END\"); conn.commit(); conn.close()\n"
            "sup=Supervisor(); result=sup._handle_control({'op':'session/prune','args':{'session_id':sid}})\n"
            "counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id=?',(rid,))[0],db.fetch_one('SELECT COUNT(*) FROM user_instructions WHERE session_id=?',(sid,))[0]]\n"
            "sup.shutdown(); out={'result':result,'counts':counts}\n"
        )
        self.assertEqual(out["result"]["status"], "ERROR")
        self.assertEqual(out["result"]["code"], "ERROR_SESSION_PRUNE_PERSISTENCE")
        self.assertEqual(out["counts"], [1, 1, 1, 1])

    def test_post_delete_count_mismatch_rolls_back_the_complete_closure(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "stamp='2026-07-20T00:00:00+00:00'; sid='as_mismatch'; rid='ar_mismatch'\n"
            "def seed(conn,attempt):\n"
            " conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) VALUES (?,?,?,?,?,?,?,?)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            " conn.execute(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id) VALUES (?,?,?,?,?,?,?,?,?)\",(rid,stamp,'other','app-server','completed','run','','h',sid))\n"
            " conn.execute(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",('mismatch_final',stamp,rid,1,'finalization','close_ok','done','','h'))\n"
            " conn.execute(\"INSERT INTO user_instructions (id,created_at,session_id,seq,instruction,summary,content_hash) VALUES (?,?,?,?,?,?,?)\",('mismatch_ui',stamp,sid,1,'instruction','instruction','h'))\n"
            "db.write_tx(seed); conn=db.connect(); conn.execute(\"CREATE TRIGGER refill_prune AFTER DELETE ON user_instructions WHEN OLD.session_id='as_mismatch' BEGIN INSERT INTO user_instructions (id,created_at,session_id,seq,instruction,summary,content_hash) VALUES ('refill_ui','2026-07-20T00:00:00+00:00','as_mismatch',2,'refill','refill','h'); END\"); conn.commit(); conn.close()\n"
            "sup=Supervisor(); result=sup._handle_control({'op':'session/prune','args':{'session_id':sid}})\n"
            "counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0],db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id=?',(rid,))[0],db.fetch_one('SELECT COUNT(*) FROM user_instructions WHERE session_id=?',(sid,))[0],db.fetch_one(\"SELECT COUNT(*) FROM user_instructions WHERE id='refill_ui'\")[0]]\n"
            "sup.shutdown(); out={'result':result,'counts':counts}\n"
        )
        self.assertEqual(out["result"]["status"], "ERROR")
        self.assertEqual(out["result"]["code"], "ERROR_SESSION_PRUNE_PERSISTENCE")
        self.assertEqual(out["counts"], [1, 1, 1, 1, 0])

class SessionListMetadataTestPart1:
    def test_history_metadata_uses_full_durable_run_edges_reply_time_and_error_facts(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sessions=[\n"
            " ('as_switch','2026-01-01T00:00:00Z','kaizen','orchestrate','none','closed','session','h','switch','local_llm'),\n"
            " ('as_recovered','2026-01-02T00:00:00Z','kaizen','orchestrate','none','closed','session','h','recovered','local_llm'),\n"
            " ('as_failed','2026-01-03T00:00:00Z','kaizen','orchestrate','none','failed','session','h','failed','local_llm'),\n"
            " ('as_timeout','2026-01-04T00:00:00Z','kaizen','orchestrate','none','failed','session','h','timeout','local_llm'),\n"
            " ('as_orphan','2026-01-05T00:00:00Z','kaizen','orchestrate','none','failed','session','h','orphan','local_llm'),\n"
            " ('as_denied','2026-01-06T00:00:00Z','kaizen','orchestrate','none','closed','session','h','denied','local_llm')]\n"
            "runs=[\n"
            " ('ar_switch_old','2026-01-01T00:00:00Z','other','app-server','completed','run','','h','as_switch','local_llm','none','plan','ollama.example/very-long-original-model:latest'),\n"
            " ('ar_switch_new','2026-01-01T00:01:00Z','other','app-server','completed','run','','h','as_switch','codex','subscription','ask','gpt-5.6-sol'),\n"
            " ('ar_recovered','2026-01-02T00:00:00Z','other','app-server','completed','run','','h','as_recovered','local_llm','none','plan','safe-model'),\n"
            " ('ar_failed','2026-01-03T00:00:00Z','other','app-server','failed','run','','h','as_failed','local_llm','none','plan','failed-model'),\n"
            " ('ar_timeout','2026-01-04T00:00:00Z','other','app-server','failed','run','','h','as_timeout','local_llm','none','plan','timeout-model'),\n"
            " ('ar_orphan','2026-01-05T00:00:00Z','other','app-server','failed','run','','h','as_orphan','local_llm','none','plan','orphan-model'),\n"
            " ('ar_denied','2026-01-06T00:00:00Z','other','app-server','completed','run','','h','as_denied','local_llm','none','plan','denied-model')]\n"
            "for index in range(201):\n"
            " stamp=f'2026-01-01T00:00:01.{index:03d}Z'\n"
            " runs.append((f'ar_switch_filler_{index:03d}',stamp,'other','app-server','completed','run','','h','as_switch','local_llm','none','plan',f'filler-{index:03d}'))\n"
            "events=[]\n"
            "def event(eid,stamp,rid,seq,kind,marker,code=None,body=''):\n"
            " events.append((eid,stamp,rid,seq,kind,marker,code,'event',body,'h'))\n"
            "event('e_old_profile','2026-01-01T00:00:00Z','ar_switch_old',1,'profile','point',body=json.dumps({'effective':{'platform':'ollama','model':'ollama.example/very-long-original-model:latest'}}))\n"
            "event('e_old_user','2026-01-01T00:00:01Z','ar_switch_old',2,'chat_message','point',body=json.dumps({'role':'user','text':'first question'}))\n"
            "event('e_old_reply','2026-01-01T00:00:02Z','ar_switch_old',3,'chat_message','point',body=json.dumps({'role':'assistant','text':'first reply'}))\n"
            "event('e_old_final','2026-01-01T00:00:03Z','ar_switch_old',4,'finalization','close_ok','success')\n"
            "event('e_new_profile','2026-01-01T00:01:00Z','ar_switch_new',1,'profile','point',body=json.dumps({'effective':{'model':'gpt-5.6-sol'}}))\n"
            "event('e_new_reply','2026-01-01T00:01:02Z','ar_switch_new',2,'chat_message','point',body=json.dumps({'role':'assistant','text':'latest reply'}))\n"
            "event('e_new_final','2026-01-01T00:01:03Z','ar_switch_new',3,'finalization','close_ok','success')\n"
            "event('e_tool_denial','2026-01-02T00:00:01Z','ar_recovered',1,'tool_call','close_fail','DENIED_TOOL_INPUT_INVALID')\n"
            "event('e_approval_denial','2026-01-02T00:00:02Z','ar_recovered',2,'approval','declined','MODE_CEILING:exec')\n"
            "event('e_recovered_final','2026-01-02T00:00:03Z','ar_recovered',3,'finalization','close_ok','success')\n"
            "event('e_failed_turn','2026-01-03T00:00:01Z','ar_failed',1,'turn','close_fail','BACKEND_ERROR')\n"
            "event('e_failed_final','2026-01-03T00:00:02Z','ar_failed',2,'finalization','close_fail','failed')\n"
            "event('e_timeout_final','2026-01-04T00:00:01Z','ar_timeout',1,'finalization','close_fail','timed_out')\n"
            "event('e_orphan_final','2026-01-05T00:00:01Z','ar_orphan',1,'finalization','close_fail','ORPHAN_SWEEP_FINALIZED')\n"
            "event('e_denied_turn','2026-01-06T00:00:01Z','ar_denied',1,'turn','close_canceled','DENIED_PERMISSION')\n"
            "event('e_denied_final','2026-01-06T00:00:02Z','ar_denied',2,'finalization','close_ok','success')\n"
            "def seed(conn,attempt):\n"
            " conn.executemany(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash,title,engine) VALUES (?,?,?,?,?,?,?,?,?,?)\",sessions)\n"
            " conn.executemany(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id,engine,auth_mode,permission_mode,model) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)\",runs)\n"
            " conn.executemany(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,code,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?,?)\",events)\n"
            "db.write_tx(seed)\n"
            "sup=Supervisor(); listed=sup._handle_control({'op':'session/list','args':{'controller':'driven','limit':100}})\n"
            "items={item['session_id']:item for item in listed['sessions']}\n"
            "sup.shutdown()\n"
            "out={'switch':items['as_switch'],'errors':{sid:items[sid]['has_errors'] for sid in items}}\n"
        )
        switch = out["switch"]
        self.assertEqual(switch["thread_id"], "as_switch")
        self.assertEqual(switch["created_at"], "2026-01-01T00:00:00Z")
        self.assertEqual(switch["started_by"], {
            "engine": "local_llm", "provider": "ollama",
            "model": "ollama.example/very-long-original-model:latest",
        })
        self.assertEqual(switch["current"], {
            "engine": "codex", "provider": "codex", "model": "gpt-5.6-sol",
        })
        self.assertEqual(switch["last_reply_at"], "2026-01-01T00:01:02Z")
        self.assertEqual(switch["runs_total"], 203)
        self.assertTrue(switch["runs_truncated"])
        self.assertFalse(switch["has_errors"])
        self.assertFalse(out["errors"]["as_recovered"])
        for session_id in ("as_failed", "as_timeout", "as_orphan", "as_denied"):
            self.assertTrue(out["errors"][session_id], session_id)
