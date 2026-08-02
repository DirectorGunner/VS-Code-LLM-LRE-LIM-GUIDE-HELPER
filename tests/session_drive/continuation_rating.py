"""Static test mixins for session_drive."""

from __future__ import annotations

from tests._session_drive_support import (
    json,
)
class BoundedContinuationMetadataTestPart1:
    def test_oversize_current_prompt_denies_before_new_run_or_event(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('one')]))\n"
            "start = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first'}})\n"
            "rid = start['agent_run_id']\n"
            "wait_idle(sup, rid)\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "before = [db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0], db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "denied = sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'😀' * 300000}})\n"
            "after = [db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0], db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "sup.shutdown()\n"
            "out={'code':denied.get('code'),'field':denied.get('field'),'before':before,'after':after}\n"
        )
        self.assertEqual(out["code"], "DENIED_CONTEXT_TOO_LARGE")
        self.assertEqual(out["field"], "prompt")
        self.assertEqual(out["after"], out["before"])

    def test_reduced_profile_and_list_restore_only_expired_reference_metadata(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('one'), final_reply('two')]))\n"
            "start = sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'first prompt'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"
            "digest='a' * 64\n"
            "selection={'id':'selection-1','kind':'selection','source_path':'src/app.py',"
            "'range':{'start':{'line':0,'character':0},'end':{'line':0,'character':3}},"
            "'snapshot_ref':'sha256:'+digest,'sha256':digest,'bytes':3,'encoding':'utf-8'}\n"
            "sup._record_chat_message(rid,'user','metadata marker',context_refs=(selection,))\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "turn=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'continue'}})\n"
            "new_rid=turn['agent_run_id']\n"
            "wait_idle(sup,new_rid)\n"
            "profile=json.loads(db.fetch_one(\"SELECT body FROM agent_events WHERE agent_run_id=? AND event_kind='profile'\",(new_rid,))[0])\n"
            "listed=sup._handle_control({'op':'session/list','args':{'controller':'driven','limit':1000}})\n"
            "entry=listed['sessions'][0]\n"
            "sup.shutdown()\n"
            "out={'turn':turn,'profile':profile,'entry':entry,'wire_bytes':len((json.dumps(listed,ensure_ascii=True)+'\\n').encode('utf-8'))}\n"
        )
        self.assertEqual(out["turn"]["resume_fidelity"], "reduced")
        self.assertEqual(out["profile"]["resume_fidelity"], "reduced")
        self.assertEqual(out["entry"]["resume_fidelity"], "reduced")
        self.assertEqual(out["profile"]["omitted_message_count"], 0)
        self.assertEqual(out["entry"]["omitted_message_count"], 0)
        self.assertEqual(out["profile"]["expired_artifacts"][0]["availability"], "expired")
        self.assertEqual(out["entry"]["expired_artifacts"], out["profile"]["expired_artifacts"])
        self.assertNotIn("snapshot_ref", json.dumps(out["entry"]["expired_artifacts"]))
        self.assertLess(out["wire_bytes"], 1 << 20)

class SessionListCostTestPart1:
    def test_limit_1000_is_batched_bounded_and_keeps_daemon_title_snippet(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "import time\n"
            "count=1000\n"
            "sessions=[]; runs=[]; events=[]\n"
            "for index in range(count):\n"
            " sid=f'as_{index:04d}'; rid=f'ar_{index:04d}'; stamp=f'2026-01-01T00:00:{index % 60:02d}Z'; prompt=f'Prompt {index}'\n"
            " sessions.append((sid,stamp,'kaizen','orchestrate','none','closed','session','h',prompt,'local_llm'))\n"
            " runs.append((rid,stamp,'other','app-server','completed','run','', 'h',sid,'local_llm','none','plan'))\n"
            " events.append((f'e_chat_{index}',stamp,rid,1,'chat_message','point','chat',json.dumps({'role':'user','text':prompt,'source':'driven'}),'h'))\n"
            " events.append((f'e_fin_{index}',stamp,rid,2,'finalization','close_ok','done','', 'h'))\n"
            "def seed(conn,attempt):\n"
            " conn.executemany(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash,title,engine) VALUES (?,?,?,?,?,?,?,?,?,?)\",sessions)\n"
            " conn.executemany(\"INSERT INTO agent_runs (id,created_at,agent_type,surface,state,summary,body,content_hash,session_id,engine,auth_mode,permission_mode) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)\",runs)\n"
            " conn.executemany(\"INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?)\",events)\n"
            "db.write_tx(seed)\n"
            "sup=Supervisor()\n"
            "calls=[]; one=db.fetch_one; many=db.fetch_all\n"
            "def counted_one(*args,**kwargs): calls.append('one'); return one(*args,**kwargs)\n"
            "def counted_many(*args,**kwargs): calls.append('many'); return many(*args,**kwargs)\n"
            "db.fetch_one=counted_one; db.fetch_all=counted_many\n"
            "started=time.perf_counter()\n"
            "try: listed=sup._handle_control({'op':'session/list','args':{'controller':'driven','limit':1000}})\n"
            "finally: db.fetch_one=one; db.fetch_all=many\n"
            "elapsed=time.perf_counter()-started\n"
            "wire=len((json.dumps(listed,ensure_ascii=True)+'\\n').encode('utf-8'))\n"
            "entry=listed['sessions'][0]\n"
            "sup.shutdown()\n"
            "out={'status':listed['status'],'calls':len(calls),'wire':wire,'elapsed':elapsed,\n"
            " 'returned':listed['sessions_returned'],'total':listed['sessions_total'],'truncated':listed['truncated'],\n"
            " 'title':entry['title'],'snippet':entry['snippet']}\n"
        )
        self.assertEqual(out["status"], "OK", out)
        self.assertLessEqual(out["calls"], 11, out)
        self.assertLess(out["wire"], (1 << 20) - 4096, out)
        self.assertLess(out["elapsed"], 5.0, out)
        self.assertGreater(out["returned"], 0, out)
        self.assertEqual(out["total"], 1000, out)
        self.assertEqual(out["title"], out["snippet"])

class SessionRatingTestPart1:
    def test_legacy_test_session_is_not_rateable(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.db_schema_additive import LEGACY_TEST_GUARD_SQL\n"
            "sid='as_legacy_test_rating'; stamp='2026-07-20T00:00:00+00:00'\n"
            "def seed(conn,attempt):\n"
            " conn.execute('DROP TRIGGER agent_sessions_reject_legacy_test_insert')\n"
            " conn.execute(\"INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash,is_test) VALUES (?,?,?,?,?,?,?,?,1)\",(sid,stamp,'kaizen','orchestrate','none','closed','session','h'))\n"
            " for statement in LEGACY_TEST_GUARD_SQL:\n"
            "  if 'agent_sessions_reject_legacy_test_insert' in statement: conn.execute(statement)\n"
            "db.write_tx(seed); sup=Supervisor()\n"
            "result=sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':'poor'}})\n"
            "row=db.fetch_one('SELECT user_rating,is_test FROM agent_sessions WHERE id=?',(sid,))\n"
            "sup.shutdown(); out={'result':result,'row':row}\n"
        )
        self.assertEqual(out["result"]["code"], "DENIED_SESSION_NOT_FOUND")
        self.assertEqual(out["row"], [None, 1])

    def test_set_overwrite_clear_reload_and_list_projection(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sid='as_rating_route'\n"
            "db.write_tx(lambda conn,attempt: conn.execute(\"INSERT INTO agent_sessions "
            "(id,created_at,controller,mode,auth_mode,state,summary,content_hash,title,engine) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)\",(sid,'2026-07-20T00:00:00+00:00','kaizen','orchestrate',"
            "'none','closed','s','h','rated thread','local_llm')))\n"
            "sup=Supervisor()\n"
            "poor=sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':'poor'}})\n"
            "row_poor=db.fetch_one('SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id=?',(sid,))\n"
            "sup.shutdown(); sup=Supervisor()\n"
            "reloaded=next(item for item in sup._handle_control({'op':'session/list','args':{'controller':'driven'}})['sessions'] if item['session_id']==sid)\n"
            "excellent=sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':'excellent'}})\n"
            "row_excellent=db.fetch_one('SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id=?',(sid,))\n"
            "cleared=sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':None}})\n"
            "row_clear=db.fetch_one('SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id=?',(sid,))\n"
            "listed_clear=next(item for item in sup._handle_control({'op':'session/list','args':{'controller':'driven'}})['sessions'] if item['session_id']==sid)\n"
            "sup.shutdown(); out={'poor':poor,'row_poor':row_poor,'reloaded':reloaded,"
            "'excellent':excellent,'row_excellent':row_excellent,'cleared':cleared,"
            "'row_clear':row_clear,'listed_clear':listed_clear}\n"
        )
        self.assertEqual(set(out["poor"]), {"status", "session_id", "rating", "rating_updated_at"})
        self.assertEqual(out["poor"]["status"], "OK")
        self.assertEqual(out["poor"]["session_id"], "as_rating_route")
        self.assertEqual(out["poor"]["rating"], "poor")
        self.assertIsInstance(out["poor"]["rating_updated_at"], str)
        self.assertEqual(out["row_poor"], ["poor", out["poor"]["rating_updated_at"]])
        self.assertEqual(out["reloaded"]["thread_rating"], "poor")
        self.assertEqual(out["reloaded"]["rating_updated_at"], out["poor"]["rating_updated_at"])
        self.assertEqual(out["excellent"]["rating"], "excellent")
        self.assertEqual(out["row_excellent"], ["excellent", out["excellent"]["rating_updated_at"]])
        self.assertEqual(out["cleared"], {
            "status": "OK", "session_id": "as_rating_route", "rating": None, "rating_updated_at": None,
        })
        self.assertEqual(out["row_clear"], [None, None])
        self.assertIsNone(out["listed_clear"]["thread_rating"])
        self.assertIsNone(out["listed_clear"]["rating_updated_at"])

    def test_malformed_unknown_and_database_failures_leave_rating_unchanged(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from unittest import mock\n"
            "sid='as_rating_denials'\n"
            "db.write_tx(lambda conn,attempt: conn.execute(\"INSERT INTO agent_sessions "
            "(id,created_at,controller,mode,auth_mode,state,summary,content_hash,user_rating,user_rating_updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)\",(sid,'2026-07-20T00:00:00+00:00','kaizen','orchestrate',"
            "'none','closed','s','h','acceptable','2026-07-20T00:00:01+00:00')))\n"
            "sup=Supervisor(); before=db.fetch_one('SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id=?',(sid,))\n"
            "cases=["
            "sup._handle_control({'op':'session/rating','args':{'session_id':sid}}),"
            "sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':'poor','extra':True}}),"
            "sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':'invalid'}}),"
            "sup._handle_control({'op':'session/rating','args':{'session_id':'x'*257,'rating':'poor'}}),"
            "sup._handle_control({'op':'session/rating','args':{'session_id':'as_missing','rating':'poor'}})]\n"
            "with mock.patch.object(db,'write_tx',side_effect=RuntimeError('private database failure')):\n"
            " error=sup._handle_control({'op':'session/rating','args':{'session_id':sid,'rating':'excellent'}})\n"
            "after=db.fetch_one('SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id=?',(sid,)); sup.shutdown()\n"
            "out={'before':before,'after':after,'cases':cases,'error':error}\n"
        )
        self.assertEqual(out["before"], ["acceptable", "2026-07-20T00:00:01+00:00"])
        self.assertEqual(out["after"], out["before"])
        self.assertEqual([item["status"] for item in out["cases"]], ["DENIED"] * 5)
        self.assertEqual([item["code"] for item in out["cases"]], [
            "DENIED_SESSION_RATING_FIELDS_REQUIRED",
            "DENIED_SESSION_RATING_FIELDS_REQUIRED",
            "DENIED_SESSION_RATING_INVALID",
            "DENIED_SESSION_RATING_SESSION_INVALID",
            "DENIED_SESSION_NOT_FOUND",
        ])
        self.assertEqual(out["error"]["status"], "ERROR")
        self.assertEqual(out["error"]["code"], "ERROR_SESSION_RATING_PERSISTENCE")
