"""Static test mixins for approval_broker."""

from __future__ import annotations

from tests.approval_broker.support import (
    json,
)
class ApprovalBrokerTestPart2:

    def test_transaction_deduplicates_and_warm_schema_preserves_legacy_duplicates(self) -> None:
        """Deduplicate transactional requests while preserving legacy warm-schema rows."""
        sid, run_id = self._session_run()
        out = self._run(
            "import json\n"
            "from kaizen_components import db\n"
            "from kaizen_components.db_schema_additive import LEGACY_TEST_GUARD_SQL\n"
            "from kaizen_components.orchestration.approvals import ApprovalBroker\n"
            f"sid={sid!r}; rid={run_id!r}\n"
            "broker=ApprovalBroker()\n"
            "one=broker.open(session_id=sid,agent_run_id=rid,correlation_id='same',is_test=False)\n"
            "two=broker.open(session_id=sid,agent_run_id=rid,correlation_id='same',is_test=False)\n"
            "count=db.fetch_one(\"SELECT COUNT(*) FROM approval_requests WHERE session_id=? AND correlation_id=? AND state='open'\",(sid,'same'))[0]\n"
            "open_events=db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id=? AND correlation_id=? AND marker='open'\",(rid,'same'))[0]\n"
            "stamp=db.now()\n"
            "def seed(conn,attempt):\n"
            "    conn.execute('DROP TRIGGER approval_requests_reject_legacy_test_insert')\n"
            "    for aid in ('apr_legacy_dup_1','apr_legacy_dup_2'):\n"
            "        conn.execute(\"INSERT INTO approval_requests (id,created_at,updated_at,session_id,correlation_id,request_type,state,decided_by,rule_id,summary,content_hash,is_test) VALUES (?,?,?,?,?,'tool_approval','open',NULL,NULL,'legacy duplicate',?,1)\",(aid,stamp,stamp,sid,'legacy-dup','hash-'+aid))\n"
            "    for statement in LEGACY_TEST_GUARD_SQL:\n"
            "        if 'approval_requests_reject_legacy_test_insert' in statement: conn.execute(statement)\n"
            "db.write_tx(seed)\n"
            "warm=db.initialize()\n"
            "legacy_count=db.fetch_one(\"SELECT COUNT(*) FROM approval_requests WHERE session_id=? AND correlation_id=? AND state='open'\",(sid,'legacy-dup'))[0]\n"
            "conn=db.connect(); index_row=conn.execute(\"SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_approval_requests_open_correlation'\").fetchone(); conn.close()\n"
            "print('RESULT '+json.dumps({'one':one,'two':two,'count':count,'open_events':open_events,'warm':warm,'legacy_count':legacy_count,'index_row':index_row}))\n"
        )
        self.assertEqual(out["one"]["id"], out["two"]["id"])
        self.assertFalse(out["one"]["deduplicated"])
        self.assertTrue(out["two"]["deduplicated"])
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["open_events"], 1)
        self.assertTrue(out["warm"]["schema_ok"])
        self.assertEqual(out["legacy_count"], 2)
        self.assertIsNone(out["index_row"])

    def test_negotiated_dedup_requires_same_immutable_manifest(self) -> None:
        """Deduplicate negotiated requests only when immutable manifests match."""
        sid, run_id = self._session_run()
        out = self._run(
            "import json\n"
            "from datetime import datetime, timedelta, timezone\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.approvals import ApprovalBroker, canonical_snapshot_set_sha256\n"
            f"sid={sid!r}; rid={run_id!r}\n"
            "def body(proposed):\n"
            "    before='1'*64; side=lambda h: {'artifact_ref':'sha256:'+h,'sha256':h,'bytes':1,'encoding':'utf-8','media_type':None}\n"
            "    value={'approval_revision':1,'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat().replace('+00:00','Z'),'snapshot_set_sha256':'0'*64,'file_changes':[{'change_id':'c1','path':'a.txt','kind':'modify','old_path':None,'preview_mode':'text','preview_reason':None,'before':side(before),'proposed':side(proposed)}]}\n"
            "    value['snapshot_set_sha256']=canonical_snapshot_set_sha256(value); return value\n"
            "broker=ApprovalBroker()\n"
            "one=broker.open(session_id=sid,agent_run_id=rid,correlation_id='same-negotiated',body=body('2'*64),negotiated=True,is_test=False)\n"
            "same=broker.open(session_id=sid,agent_run_id=rid,correlation_id='same-negotiated',body=body('2'*64),negotiated=True,is_test=False)\n"
            "conflict=broker.open(session_id=sid,agent_run_id=rid,correlation_id='same-negotiated',body=body('3'*64),negotiated=True,is_test=False)\n"
            "state=db.fetch_one('SELECT state FROM approval_requests WHERE id=?',(one['id'],))[0]\n"
            "rows=db.fetch_one(\"SELECT COUNT(*) FROM approval_requests WHERE session_id=? AND correlation_id='same-negotiated'\",(sid,))[0]\n"
            "events=db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id=? AND correlation_id='same-negotiated'\",(rid,))[0]\n"
            "print('RESULT '+json.dumps({'one':one,'same':same,'conflict':conflict,'state':state,'rows':rows,'events':events}))\n"
        )
        self.assertEqual(out["same"]["id"], out["one"]["id"])
        self.assertTrue(out["same"]["deduplicated"])
        self.assertEqual(out["conflict"]["code"], "DENIED_APPROVAL_CONFLICT")
        self.assertFalse(out["conflict"]["retryable"])
        self.assertEqual(out["conflict"]["required_action"], "rerun_turn")
        self.assertFalse(out["conflict"]["waiter_should_park"])
        self.assertEqual(out["state"], "open")
        self.assertEqual(out["rows"], 1)
        self.assertEqual(out["events"], 1)

    def test_terminal_body_presentation_matches_the_actual_decision(self) -> None:
        sid, run_id = self._session_run()
        out = self._run(
            "import json\n"
            "from kaizen_components import db\n"
            "from kaizen_components.denials import KaizenDenied\n"
            "from kaizen_components.orchestration.approvals import ApprovalBroker\n"
            f"sid={sid!r}; rid={run_id!r}; broker=ApprovalBroker()\n"
            "plain=broker.open(session_id=sid,agent_run_id=rid,correlation_id='plain-deny',is_test=False)\n"
            "coded=broker.open(session_id=sid,agent_run_id=rid,correlation_id='coded-deny',is_test=False)\n"
            "approve=broker.open(session_id=sid,agent_run_id=rid,correlation_id='invalid-approve',is_test=False)\n"
            "plain_result=broker.resolve(plain['id'],rid,'deny')\n"
            "coded_result=broker.resolve(coded['id'],rid,'deny',denial_code='DENIED_APPROVAL_TIMEOUT')\n"
            "try:\n"
            "    broker.resolve(approve['id'],rid,'approve',denial_code='DENIED_APPROVAL_TIMEOUT')\n"
            "except KaizenDenied as error:\n"
            "    invalid={'code':error.code,'exit_code':error.exit_code}\n"
            "rows=db.fetch_all(\"SELECT correlation_id,marker,body FROM agent_events WHERE agent_run_id=? AND source_event_id LIKE 'approval:%:terminal' ORDER BY correlation_id\",(rid,))\n"
            "print('RESULT '+json.dumps({'plain':plain_result,'coded':coded_result,'invalid':invalid,'rows':rows}))\n"
        )
        bodies = {correlation: (marker, json.loads(body)) for correlation, marker, body in out["rows"]}
        self.assertEqual(bodies["plain-deny"], ("declined", {"decision": "denied"}))
        self.assertEqual(bodies["coded-deny"], (
            "declined",
            {"decision": "denied", "denial_code": "DENIED_APPROVAL_TIMEOUT", "presentation": "timed_out"},
        ))
        self.assertEqual(out["invalid"], {"code": "DENIED_APPROVAL_DECISION_INVALID", "exit_code": 2})

    def test_same_session_correlation_is_managed_independently_per_run(self) -> None:
        """Manage identical session correlations independently for each run."""
        sid, first_run = self._session_run()
        rc, second = self.kz(
            "T5", "--summary", "Second broker test run.", "--payload-json",
            json.dumps({
                "agent_type": "other", "surface": "vscode-extension", "session_id": sid,
                "engine": "local_llm",
            }),
        )
        self.assertEqual(rc, 0, second)
        second_run = second["id"]
        out = self._run(
            "import json\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.approvals import ApprovalBroker\n"
            f"sid={sid!r}; first={first_run!r}; second={second_run!r}\n"
            "broker=ApprovalBroker()\n"
            "one=broker.open(session_id=sid,agent_run_id=first,correlation_id='cross-run',is_test=False)\n"
            "two=broker.open(session_id=sid,agent_run_id=second,correlation_id='cross-run',is_test=False)\n"
            "one_again=broker.open(session_id=sid,agent_run_id=first,correlation_id='cross-run',is_test=False)\n"
            "two_again=broker.open(session_id=sid,agent_run_id=second,correlation_id='cross-run',is_test=False)\n"
            "rows=db.fetch_all(\"SELECT id,state FROM approval_requests WHERE session_id=? AND correlation_id='cross-run' ORDER BY id\",(sid,))\n"
            "events=[db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id=? AND correlation_id='cross-run' AND marker='open'\",(rid,))[0] for rid in (first,second)]\n"
            "managed=[broker.get(one['id'])['active']['agent_run_id'],broker.get(two['id'])['active']['agent_run_id']]\n"
            "resolved=broker.resolve(one['id'],first,'approve'); states=db.fetch_all(\"SELECT id,state FROM approval_requests WHERE session_id=? AND correlation_id='cross-run' ORDER BY id\",(sid,))\n"
            "print('RESULT '+json.dumps({'one':one,'two':two,'one_again':one_again,'two_again':two_again,'rows':rows,'events':events,'managed':managed,'resolved':resolved,'states':states}))\n"
        )
        self.assertNotEqual(out["one"]["id"], out["two"]["id"])
        self.assertFalse(out["one"]["deduplicated"])
        self.assertFalse(out["two"]["deduplicated"])
        self.assertEqual(out["one_again"]["id"], out["one"]["id"])
        self.assertEqual(out["two_again"]["id"], out["two"]["id"])
        self.assertTrue(out["one_again"]["deduplicated"])
        self.assertTrue(out["two_again"]["deduplicated"])
        self.assertEqual(len(out["rows"]), 2)
        self.assertEqual(out["events"], [1, 1])
        self.assertEqual(out["managed"], [first_run, second_run])
        self.assertEqual(out["resolved"]["status"], "OK")
        states = dict(out["states"])
        self.assertEqual(states[out["one"]["id"]], "approved")
        self.assertEqual(states[out["two"]["id"]], "open")

    def test_unmanaged_same_correlation_never_captures_broker_waiter(self) -> None:
        """Keep unmanaged matching correlations from capturing broker waiters."""
        sid, run_id = self._session_run()
        rc, legacy = self.kz(
            "C4", "--session-id", sid, "--summary", "Legacy direct approval.",
            "--payload-json", json.dumps({"request_type": "tool_approval", "correlation_id": "shared"}),
        )
        self.assertEqual(rc, 0, legacy)
        out = self._run(
            "import json\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.approvals import ApprovalBroker\n"
            f"sid={sid!r}; rid={run_id!r}; legacy_id={legacy['id']!r}\n"
            "released=[]; broker=ApprovalBroker(lambda s,r,c,d: released.append([c,d]) is None)\n"
            "opened=broker.open(session_id=sid,agent_run_id=rid,correlation_id='shared',is_test=False)\n"
            "before=db.fetch_one(\"SELECT COUNT(*) FROM approval_requests WHERE session_id=? AND correlation_id='shared' AND state='open'\",(sid,))[0]\n"
            "legacy_info=broker.get(legacy_id); managed_info=broker.get(opened['id'])\n"
            "resolved=broker.resolve(opened['id'],rid,'approve')\n"
            "states=db.fetch_all(\"SELECT id,state FROM approval_requests WHERE session_id=? AND correlation_id='shared' ORDER BY id\",(sid,))\n"
            "events=db.fetch_all(\"SELECT source_event_id,marker FROM agent_events WHERE agent_run_id=? AND correlation_id='shared' ORDER BY sequence_no\",(rid,))\n"
            "print('RESULT '+json.dumps({'opened':opened,'before':before,'legacy_info':legacy_info,'managed_info':managed_info,'resolved':resolved,'states':states,'events':events,'released':released}))\n"
        )
        self.assertNotEqual(out["opened"]["id"], legacy["id"])
        self.assertFalse(out["opened"]["deduplicated"])
        self.assertEqual(out["before"], 2)
        self.assertFalse(out["legacy_info"]["broker_managed"])
        self.assertTrue(out["managed_info"]["broker_managed"])
        self.assertEqual(out["resolved"]["status"], "OK")
        self.assertEqual(dict(out["states"])[legacy["id"]], "open")
        self.assertEqual(dict(out["states"])[out["opened"]["id"]], "approved")
        self.assertEqual([event[1] for event in out["events"]], ["open", "resolved"])
        self.assertTrue(all(event[0].startswith(f"approval:{out['opened']['id']}:") for event in out["events"]))
        self.assertEqual(out["released"], [["shared", "approved"]])

    def test_reconcile_closes_only_broker_managed_orphans(self) -> None:
        """Close only broker-managed orphan approvals during reconciliation."""
        sid, run_id = self._session_run()
        rc, unmanaged = self.kz(
            "C4", "--session-id", sid, "--summary", "Legacy unmanaged.",
            "--payload-json", json.dumps({"request_type": "tool_approval", "correlation_id": "unmanaged"}),
        )
        self.assertEqual(rc, 0, unmanaged)
        out = self._run(
            "import json\n"
            "from datetime import datetime, timedelta, timezone\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.approvals import ApprovalBroker, canonical_snapshot_set_sha256\n"
            f"sid={sid!r}; rid={run_id!r}; unmanaged={unmanaged['id']!r}\n"
            "released=[]\n"
            "broker=ApprovalBroker(lambda s,r,c,d: released.append([c,d]) is None)\n"
            "h='1'*64; side={'artifact_ref':'sha256:'+h,'sha256':h,'bytes':1,'encoding':'utf-8','media_type':None}\n"
            "expired={'approval_revision':1,'expires_at':(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat().replace('+00:00','Z'),'snapshot_set_sha256':'0'*64,'file_changes':[{'change_id':'c1','path':'a.txt','kind':'modify','old_path':None,'preview_mode':'text','preview_reason':None,'before':side,'proposed':side}]}\n"
            "expired['snapshot_set_sha256']=canonical_snapshot_set_sha256(expired)\n"
            "old=broker.open(session_id=sid,agent_run_id=rid,correlation_id='expired',body=expired,negotiated=True,is_test=False)\n"
            "fresh=broker.open(session_id=sid,agent_run_id=rid,correlation_id='fresh',is_test=False)\n"
            "active=broker.get(old['id'])['active']; active['body']['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat().replace('+00:00','Z')\n"
            "db.write_tx(lambda conn,attempt: conn.execute('UPDATE agent_events SET body=? WHERE agent_run_id=? AND source_event_id=?',(json.dumps(active['body'],sort_keys=True,separators=(',',':')),rid,active['source_event_id'])))\n"
            "result=broker.reconcile_orphans(set())\n"
            "states=db.fetch_all('SELECT correlation_id,state FROM approval_requests WHERE session_id=? ORDER BY correlation_id',(sid,))\n"
            "markers=db.fetch_all(\"SELECT correlation_id,marker,code FROM agent_events WHERE agent_run_id=? AND source_event_id LIKE 'approval:%:terminal' ORDER BY correlation_id\",(rid,))\n"
            "print('RESULT '+json.dumps({'result':result,'states':states,'markers':markers,'released':released,'unmanaged':unmanaged,'old':old['id'],'fresh':fresh['id']}))\n"
        )
        self.assertEqual(out["result"]["managed"], 2)
        self.assertEqual(dict(out["states"]), {"expired": "denied", "fresh": "denied", "unmanaged": "open"})
        marker_map = {row[0]: row[1:] for row in out["markers"]}
        self.assertEqual(marker_map["expired"], ["timed_out", "DENIED_APPROVAL_TIMEOUT"])
        self.assertEqual(marker_map["fresh"], ["declined", "DENIED_APPROVAL_STALE_RERUN_REQUIRED"])
        stale = next(item for item in out["result"]["outcomes"] if item["id"] == out["fresh"])
        self.assertEqual(stale["result"]["status"], "DENIED")
        self.assertEqual(stale["result"]["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertFalse(stale["result"]["retryable"])
        self.assertNotIn("unmanaged", marker_map)
        self.assertEqual(sorted(out["released"]), [["expired", "denied"], ["fresh", "denied"]])
