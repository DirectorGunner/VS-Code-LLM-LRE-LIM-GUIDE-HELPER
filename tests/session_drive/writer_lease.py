"""Static test mixins for session_drive."""

from __future__ import annotations

class WriterLeaseConcurrencyTestPart2:

    def test_missing_kill_proof_after_false_close_requires_recovery(self) -> None:
        out = self.drive(
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "class UnprovenClose:\n"
            "    def bind_session(self,_sid): pass\n"
            "    def on_approval(self,_cb): pass\n"
            "    def start_session(self,**_kw): return {'status':'OK'}\n"
            "    def run_turn(self,_prompt): return TurnResult(status='OK',final_text='done')\n"
            "    def close(self): return {'status':'OK','closed':False}\n"
            "    def kill(self): return {'status':'OK'}\n"
            "sup=Supervisor(); sup.boot(); sup._adapter_factory=lambda *_a,**_k: UnprovenClose()\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); wait_idle(sup,start['agent_run_id'])\n"
            "closed=sup._handle_control({'op':'session/close','args':{'agent_run_id':start['agent_run_id']}}); state=sup._safe_reduce(start['agent_run_id'])\n"
            "retry=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'retry','profile':{'permission_mode':'ask'}}})\n"
            "out={'closed':closed,'terminal_state':state['terminal_state'],'retry':retry}\n"
        )
        self.assertEqual(out["closed"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertFalse(out["closed"]["closed"])
        self.assertFalse(out["closed"]["killed"])
        self.assertEqual(out["terminal_state"], "failure")
        self.assertEqual(out["retry"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")

class AdditiveSessionPreflightTestPart1:
    _UNCERTAIN_IMAGE_ADAPTER = (
        "from kaizen_components.orchestration.adapters import TurnResult\n"
        "from kaizen_components.orchestration.artifact_cache import ArtifactCacheError\n"
        "calls=[]\n"
        "class ImageAdapter:\n"
        "    def __init__(self): self.pending=[]\n"
        "    def bind_session(self,_sid): pass\n"
        "    def on_approval(self,_cb): pass\n"
        "    def start_session(self,**_kw): return {'status':'OK'}\n"
        "    def clear_next_turn_artifacts(self): self.pending=[]\n"
        "    def stage_attachment(self,content,**_kw): return {'bytes':len(content)}\n"
        "    def set_next_turn_artifacts(self,items): self.pending=list(items)\n"
        "    def run_turn(self,_prompt): calls.append(len(self.pending)); self.pending=[]; return TurnResult(status='OK',final_text='done')\n"
        "    def close(self): return {'status':'OK','closed':True}\n"
        "    def kill(self): self.pending=[]; return {'status':'OK','killed':True}\n"
        "adapter=ImageAdapter(); sup=Supervisor(); sup.boot(); sup._adapter_factory=lambda *_a,**_k:adapter; original_feature=sup._engine_feature; sup._engine_feature=lambda engine,feature: True if feature=='image_attachments' else original_feature(engine,feature)\n"
        "stored=sup._artifact_cache.store('images',b'\\x89PNG\\r\\n\\x1a\\nimage',scope_id='host',media_type='image/png',origin='host'); image={'id':'img','kind':'image','artifact_ref':stored.artifact_ref,'sha256':stored.sha256,'bytes':stored.bytes,'media_type':'image/png'}\n"
        "def uncertain_refs(*_a,**_kw): raise ArtifactCacheError('DENIED_ARTIFACT_WRITE','fixture',rollback_unproven=True)\n"
    )
    """Adapter fixture whose image-reference mutation reports unproven rollback recovery."""

    def test_start_image_rollback_uncertainty_terminalizes_before_provider_call(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n" + self._UNCERTAIN_IMAGE_ADAPTER +
            "before=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]; sup._artifact_cache.add_image_reference=uncertain_refs\n"
            "result=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','attachments':[image],'profile':{'permission_mode':'plan'}}}); after=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]; reduced=sup._safe_reduce(result['agent_run_id'])\n"
            "out={'result':result,'records':[before,after],'calls':calls,'pending':adapter.pending,'terminal':reduced['terminal'],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        before, after = out["records"]
        self.assertEqual([after_count - before_count for before_count, after_count in zip(before, after)], [1, 1])
        self.assertEqual(out["calls"], [])
        self.assertEqual(out["pending"], [])
        self.assertTrue(out["terminal"])
        self.assertTrue(out["recovery"])

    def test_live_image_rollback_uncertainty_terminalizes_before_next_provider_call(self) -> None:
        out = self.drive(
            self._UNCERTAIN_IMAGE_ADAPTER +
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'plan'}}}); rid=start['agent_run_id']; wait_idle(sup,rid); before=len(calls); sup._artifact_cache.add_image_reference=uncertain_refs\n"
            "result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'two','attachments':[image]}}); reduced=sup._safe_reduce(rid)\n"
            "out={'result':result,'calls':[before,len(calls)],'pending':adapter.pending,'terminal':reduced['terminal'],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["calls"][0], out["calls"][1])
        self.assertEqual(out["pending"], [])
        self.assertTrue(out["terminal"])
        self.assertTrue(out["recovery"])

    def test_resume_image_rollback_uncertainty_terminalizes_new_leg_before_provider_call(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n" + self._UNCERTAIN_IMAGE_ADAPTER +
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'plan'}}}); rid,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}}); before=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; before_calls=len(calls); sup._artifact_cache.add_image_reference=uncertain_refs\n"
            "result=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'resume','attachments':[image]}}); after=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; reduced=sup._safe_reduce(result['agent_run_id'])\n"
            "out={'result':result,'runs':[before,after],'calls':[before_calls,len(calls)],'pending':adapter.pending,'terminal':reduced['terminal'],'recovery':sup._writer_lease.recovery_required}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["runs"][1] - out["runs"][0], 1)
        self.assertEqual(out["calls"][0], out["calls"][1])
        self.assertEqual(out["pending"], [])
        self.assertTrue(out["terminal"])
        self.assertTrue(out["recovery"])

    def test_attachment_setter_and_second_stage_failures_clear_before_image_free_retry(self) -> None:
        out = self.drive(
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "seen=[]\n"
            "class ArtifactAdapter:\n"
            "    def __init__(self): self.pending=[]; self.mode='normal'; self.stage_count=0\n"
            "    def bind_session(self,_sid): pass\n"
            "    def on_approval(self,_cb): pass\n"
            "    def start_session(self,**_kw): return {'status':'OK'}\n"
            "    def clear_next_turn_artifacts(self): self.pending=[]\n"
            "    def stage_attachment(self,content,**_kw):\n"
            "        self.stage_count+=1\n"
            "        if self.mode=='fail_second' and self.stage_count==2: raise ValueError('second')\n"
            "        return {'sha256':str(len(content))}\n"
            "    def set_next_turn_artifacts(self,items):\n"
            "        self.pending=list(items)\n"
            "        if self.mode=='fail_set': raise ValueError('after set')\n"
            "    def run_turn(self,_prompt): seen.append(len(self.pending)); self.pending=[]; return TurnResult(status='OK',final_text='done')\n"
            "    def close(self): return {'status':'OK','closed':True}\n"
            "    def kill(self): self.pending=[]; return {'status':'OK','killed':True}\n"
            "adapter=ArtifactAdapter(); sup=Supervisor(); sup.boot(); sup._adapter_factory=lambda *_a,**_k: adapter\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'plan'}}}); rid=start['agent_run_id']; wait_idle(sup,rid); sess=sup._get_driven(rid); sess.image_attachments=True\n"
            "def image(content,item):\n"
            "    stored=sup._artifact_cache.store('images',content,scope_id='host',media_type='image/png',origin='host')\n"
            "    return {'id':item,'kind':'image','artifact_ref':stored.artifact_ref,'sha256':stored.sha256,'bytes':stored.bytes,'media_type':'image/png'}\n"
            "one=image(b'\\x89PNG\\r\\n\\x1a\\none','one'); two=image(b'\\x89PNG\\r\\n\\x1a\\ntwo','two')\n"
            "adapter.mode='fail_set'; first=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'image','attachments':[one]}}); pending_after_set=list(adapter.pending)\n"
            "adapter.mode='normal'; retry_one=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'clean-one'}}); wait_idle(sup,rid)\n"
            "adapter.mode='fail_second'; adapter.stage_count=0; second=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'images','attachments':[one,two]}}); pending_after_second=list(adapter.pending)\n"
            "adapter.mode='normal'; retry_two=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'clean-two'}}); wait_idle(sup,rid); sup.shutdown()\n"
            "out={'first':first,'second':second,'pending':[pending_after_set,pending_after_second],'retries':[retry_one['status'],retry_two['status']],'seen':seen}\n"
        )
        self.assertEqual(out["first"]["code"], "DENIED_ATTACHMENT_INVALID")
        self.assertEqual(out["second"]["code"], "DENIED_ATTACHMENT_INVALID")
        self.assertEqual(out["pending"], [[], []])
        self.assertEqual(out["retries"], ["OK", "OK"])
        self.assertEqual(out["seen"], [0, 0, 0])

    def test_invalid_and_unsupported_refs_are_zero_record_and_title_is_canonical(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup, scripted_provider([final_reply('ok')]))\n"
            "def counts(): return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "before=counts()\n"
            "bad=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','attachments':[{}]}})\n"
            "local=next(item for item in sup._capabilities if item.get('id')=='local_llm'); local['models'][0]['capabilities']=['completion']; local['platforms'][0]['models'][0]['capabilities']=['completion']\n"
            "valid_image={'id':'i','kind':'image','artifact_ref':'sha256:'+'a'*64,'sha256':'a'*64,'bytes':1,'media_type':'image/png'}\n"
            "dark=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','attachments':[valid_image]}})\n"
            "install_local_fixture_capability(sup)\n"
            "after=counts()\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'  Alpha   beta  ','title':'Alpha beta','client_features':{'diff_snapshots':True}}})\n"
            "wait_idle(sup,start['agent_run_id'])\n"
            "row=db.fetch_one('SELECT title,policy_snapshot FROM agent_sessions WHERE id=?',(start['session_id'],))\n"
            "event_before=db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id=?',(start['agent_run_id'],))[0]\n"
            "bad_turn=sup._handle_control({'op':'session/turn','args':{'agent_run_id':start['agent_run_id'],'prompt':'next','context_refs':[{}]}})\n"
            "event_after=db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id=?',(start['agent_run_id'],))[0]\n"
            "sup.shutdown(); out={'bad':bad['code'],'dark':dark['code'],'before':before,'after':after,'title':row[0],'features':json.loads(row[1]).get('client_features'),'bad_turn':bad_turn['code'],'events':[event_before,event_after]}\n"
        )
        self.assertEqual(out["bad"], "DENIED_ATTACHMENT_INVALID")
        self.assertEqual(out["dark"], "DENIED_ATTACHMENT_UNSUPPORTED")
        self.assertEqual(out["before"], out["after"])
        self.assertEqual(out["title"], "Alpha beta")
        self.assertEqual(out["features"], {"diff_snapshots": True})
        self.assertEqual(out["bad_turn"], "DENIED_CONTEXT_INVALID")
        self.assertEqual(out["events"][0], out["events"][1])

    def test_start_and_resume_multi_context_denial_publish_no_records_or_cache(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup,scripted_provider([final_reply('done')]))\n"
            "root=Path(sup.repo_root); (root/'valid.txt').write_text('valid',encoding='utf-8'); (root/'invalid.txt').write_bytes(b'invalid\\x00binary'); refs=[{'id':'valid','kind':'file','source_path':'valid.txt'},{'id':'invalid','kind':'file','source_path':'invalid.txt'}]\n"
            "def counts(): return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "def cache_state():\n"
            "    base=sup._artifact_cache.cache_root\n"
            "    return {str(path.relative_to(base)):path.read_bytes().hex() for path in base.rglob('*') if path.is_file()} if base.exists() else {}\n"
            "before_start,cache_before=counts(),cache_state(); denied_start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'bad','profile':{'permission_mode':'ask'},'context_refs':refs}}); after_start,cache_after=counts(),cache_state(); marker_start='__workspace_writer__' in json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one','profile':{'permission_mode':'ask'}}}); rid,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,rid); sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "before_resume=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; "
            "resume_cache_before=cache_state(); "
            "denied_resume=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'bad resume','context_refs':refs}}); "
            "after_resume=db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE session_id=?',(sid,))[0]; "
            "resume_cache_after=cache_state(); "
            "marker_resume='__workspace_writer__' in json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8')); "
            "sup.shutdown()\n"
            "out={'start':denied_start,'start_counts':[before_start,after_start],'start_cache':cache_before==cache_after,'start_marker':marker_start,'resume':denied_resume,'resume_runs':[before_resume,after_resume],'resume_cache':resume_cache_before==resume_cache_after,'resume_marker':marker_resume}\n"
        )
        self.assertEqual(out["start"]["code"], "DENIED_CONTEXT_INVALID")
        self.assertEqual(out["start_counts"][0], out["start_counts"][1])
        self.assertTrue(out["start_cache"])
        self.assertFalse(out["start_marker"])
        self.assertEqual(out["resume"]["code"], "DENIED_CONTEXT_INVALID")
        self.assertEqual(out["resume_runs"][0], out["resume_runs"][1])
        self.assertTrue(out["resume_cache"])
        self.assertFalse(out["resume_marker"])

    def test_session_list_emits_title_snippet_and_legacy_null(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup, scripted_provider([final_reply('ok')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'  Alpha   beta  '}})\n"
            "wait_idle(sup,start['agent_run_id'])\n"
            "listed=sup._handle_control({'op':'session/list','args':{'controller':'driven'}})\n"
            "entry=next(item for item in listed['sessions'] if item['session_id']==start['session_id'])\n"
            "db.write_tx(lambda conn,attempt: conn.execute('UPDATE agent_sessions SET title=NULL WHERE id=?',(start['session_id'],)))\n"
            "legacy=sup._handle_control({'op':'session/list','args':{'controller':'driven'}})\n"
            "legacy_entry=next(item for item in legacy['sessions'] if item['session_id']==start['session_id'])\n"
            "sup.shutdown(); out={'title':entry['title'],'snippet':entry['snippet'],'legacy_title':legacy_entry['title'],'truncated':listed['truncated']}\n"
        )
        self.assertEqual(out["title"], "Alpha beta")
        self.assertEqual(out["snippet"], "Alpha beta")
        self.assertIsNone(out["legacy_title"])
        self.assertFalse(out["truncated"])
