"""Static test mixins for session_drive."""

from __future__ import annotations

from tests._session_drive_support import (
    _DEAD_OLLAMA,
    _NO_VENDOR_BINARIES,
    mock,
    os,
)
class ShutdownIdleSuccessTestPart1:

    def test_idle_successful_run_finalizes_success_at_shutdown(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.session_reads import session_list_read\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('all done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"  # turn completes to idle; NO close -> the run stays non-terminal
            "idle = sup._safe_reduce(rid)\n"
            "t8_before = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "sup.shutdown()\n"  # clean daemon shutdown over an idle-successful conversation
            "state = sup._safe_reduce(rid)\n"
            "t8_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "fin = db.fetch_one(\"SELECT marker, code FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))\n"
            "c1_state = db.fetch_one('SELECT state FROM agent_sessions WHERE id = ?', (sid,))[0]\n"
            "listed = session_list_read({'controller': 'driven', 'limit': 1})['sessions'][0]\n"
            "out = {'idle_terminal': idle['terminal'], 'idle_clean': idle['idle_clean_success'],\n"
            "       't8_before': t8_before, 't8_after': t8_after,\n"
            "       'terminal': state['terminal'], 'terminal_state': state['terminal_state'],\n"
            "       'fin_marker': fin[0], 'fin_code': fin[1], 'c1_state': c1_state,\n"
            "       'session_state': listed['state'], 'latest_terminal_state': listed['latest_terminal_state'],\n"
            "       'run_terminal_state': listed['runs'][-1]['terminal_state'], 'has_errors': listed['has_errors'],\n"
            "       'resumable': listed['resumable']}\n"
        )
        # The turn reached idle without terminalizing: a genuine idle-successful shutdown subject.
        self.assertFalse(out["idle_terminal"])
        self.assertTrue(out["idle_clean"])
        self.assertEqual(out["t8_before"], 0)
        # Exactly one T8, and it is a SUCCESS finalization (close_ok / code 'success') -- not canceled.
        self.assertEqual(out["t8_after"], 1)
        self.assertEqual(out["fin_marker"], "close_ok")
        self.assertEqual(out["fin_code"], "success")
        # Reducer + C7 projections all read completed/success (the truthful conversation outcome).
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "success")
        self.assertEqual(out["run_terminal_state"], "success")
        self.assertEqual(out["latest_terminal_state"], "success")
        self.assertEqual(out["c1_state"], "closed")
        self.assertEqual(out["session_state"], "closed")
        # ARC-035 preserved: a clean success finalization never trips has_errors.
        self.assertFalse(out["has_errors"])
        # A success finalization stays resumable exactly as an explicit close does (terminal + C1 kept).
        self.assertTrue(out["resumable"])

    def test_mid_turn_run_still_cancels_with_daemon_shutdown_at_shutdown(self) -> None:
        # A turn parked mid-generation on an approval is NOT idle-clean; shutdown must keep the canceled
        # path. Asserts the reducer terminal_state AND the C7 projections for the canceled outcome.
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.session_reads import session_list_read\n"
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('unreached')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go', 'approval_timeout': 30.0}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "corr = wait_open_approval(sup, rid)\n"
            "parked = wait_waiter_parked(sup, rid, corr)\n"
            "mid = sup._safe_reduce(rid)\n"
            "sup.shutdown()\n"
            "state = sup._safe_reduce(rid)\n"
            "fin = db.fetch_one(\"SELECT marker, code FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))\n"
            "c1_state = db.fetch_one('SELECT state FROM agent_sessions WHERE id = ?', (sid,))[0]\n"
            "listed = session_list_read({'controller': 'driven', 'limit': 1})['sessions'][0]\n"
            "out = {'parked': parked, 'mid_idle_clean': mid['idle_clean_success'],\n"
            "       'mid_open_turns': mid['open_turns'], 'terminal': state['terminal'],\n"
            "       'terminal_state': state['terminal_state'], 'fin_marker': fin[0], 'fin_code': fin[1],\n"
            "       'c1_state': c1_state, 'session_state': listed['state'],\n"
            "       'latest_terminal_state': listed['latest_terminal_state'], 'has_errors': listed['has_errors']}\n"
        )
        self.assertTrue(out["parked"])
        # Mid-turn: an open turn span and no idle-clean classification -> the canceled path applies.
        self.assertFalse(out["mid_idle_clean"])
        self.assertTrue(out["mid_open_turns"])
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "failure")  # canceled reduces to terminal_state failure
        self.assertEqual(out["fin_marker"], "close_canceled")
        self.assertEqual(out["fin_code"], "canceled")
        self.assertEqual(out["c1_state"], "canceled")
        self.assertEqual(out["session_state"], "canceled")
        self.assertEqual(out["latest_terminal_state"], "failure")
        # ARC-035: a mid-turn DAEMON_SHUTDOWN cancel is not a caused error -> has_errors stays false.
        self.assertFalse(out["has_errors"])

class DoubleApproveTestPart1:
    def test_second_approve_is_already_decided(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('done')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "corr = wait_open_approval(sup, rid)\n"
            "first = sup._handle_control({'op': 'approve', 'args': {'correlation_id': corr, 'session_id': sid, 'decision': 'approve'}})\n"
            "wait_terminal(sup, rid)\n"
            "second = sup._handle_control({'op': 'approve', 'args': {'correlation_id': corr, 'session_id': sid, 'decision': 'approve'}})\n"
            "sup.shutdown()\n"
            "out = {'first': first['status'], 'second': second}\n"
        )
        self.assertEqual(out["first"], "OK")
        self.assertEqual(out["second"]["code"], "DENIED_APPROVAL_ALREADY_DECIDED")

class ApprovalRestartOrphanTestPart1:
    def test_boot_reconciles_committed_open_without_live_waiter_once(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); install_factory(sup, scripted_provider([final_reply('idle')]))\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'go'}}); wait_idle(sup,start['agent_run_id'])\n"
            "opened=sup._approval_broker.open(session_id=start['session_id'],agent_run_id=start['agent_run_id'],correlation_id='restart-orphan',is_test=False)\n"
            "sup._loopback.stop(); sup._loopback=None; sup._release_single_instance()\n"
            "sweeper=Supervisor(); boot=sweeper.boot()\n"
            "row=db.fetch_one('SELECT state FROM approval_requests WHERE id=?',(opened['id'],))\n"
            "events=db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id=? AND source_event_id=?\",(start['agent_run_id'],'approval:'+opened['id']+':terminal'))[0]\n"
            "again=sweeper._approval_broker.reconcile_orphans(set())\n"
            "events_again=db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id=? AND source_event_id=?\",(start['agent_run_id'],'approval:'+opened['id']+':terminal'))[0]\n"
            "sweeper.shutdown(); out={'boot':boot['approvals_reconciled'],'state':row[0],'events':[events,events_again],'managed_again':again['managed']}\n"
        )
        self.assertTrue(out["boot"])
        self.assertEqual(out["state"], "denied")
        self.assertEqual(out["events"], [1, 1])
        self.assertEqual(out["managed_again"], 0)

class DrivenDefaultToolsTestPart1:
    def test_no_factory_driven_adapter_registers_default_tools(self) -> None:
        # The real driven lane advertises the exact provider-neutral five-tool surface and carries no
        # legacy ToolSpec runners (which would duplicate the gateway policy/broker path).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "adapter = sup._build_driven_adapter('ar_probe', {})\n"
            "sup.shutdown()\n"
            "out = {'gateway_mode': adapter._gateway_mode, 'tools': list(L.CANONICAL_TOOL_NAMES),\n"
            "       'legacy_tools': sorted(adapter._tools)}\n"
        )
        self.assertTrue(out["gateway_mode"])
        self.assertEqual(out["tools"], [
            "kaizen_read_file", "kaizen_list_files", "kaizen_search_text",
            "kaizen_run_process", "kaizen_propose_changes",
        ])
        self.assertEqual(out["legacy_tools"], [])

class DrivenCanonicalGatewayTestPart1:
    def test_plan_process_denial_is_durable_and_zero_approval_on_normal_local_lane(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "prov = scripted_provider([tool_reply('kaizen_run_process', executable=sys.executable, "
            "argv=['-c', \"print('MUST_NOT_RUN')\"], cwd='.', timeout_ms=5000), "
            "final_reply('structured denial observed')])\n"
            "L.default_chat_provider = lambda _model=None, **_kwargs: prov\n"
            "sup = Supervisor(); sup.boot()\n"
            "start = sup._handle_control({'op':'session/start','args':{'engine':'local_llm',"
            "'prompt':'attempt the bounded control process','profile':{'model':'fixture-model',"
            "'permission_mode':'plan'}}})\n"
            "rid = start['agent_run_id']; sid = start['session_id']; wait_idle(sup, rid)\n"
            "events = db.fetch_all(\"SELECT marker, correlation_id, code, body FROM agent_events "
            "WHERE agent_run_id = ? AND event_kind = 'tool_call' ORDER BY sequence_no\", (rid,))\n"
            "approvals = db.fetch_one('SELECT COUNT(*) FROM approval_requests WHERE session_id = ?', "
            "(sid,))[0]\n"
            "runtime_created = (Path(sup.repo_root) / 'AI' / 'runtime' / 'orchestration' / "
            "'tool-runtime').exists()\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}}); sup.shutdown()\n"
            "out = {'start':start,'events':[[r[0],r[1],r[2],json.loads(r[3])] for r in events],"
            "'approvals':approvals,'runtime_created':runtime_created}\n"
        )
        self.assertEqual(out["start"]["status"], "OK", out)
        self.assertEqual([event[0] for event in out["events"]], ["open", "close_fail"])
        self.assertEqual(out["events"][0][1], out["events"][1][1])
        self.assertEqual(out["events"][0][3]["name"], "kaizen_run_process")
        self.assertEqual(out["events"][0][3]["argv"], ["-c", "print('MUST_NOT_RUN')"])
        self.assertEqual(out["events"][0][3]["cwd"], ".")
        self.assertEqual(out["events"][0][3]["timeout_ms"], 5000)
        self.assertEqual(out["events"][1][2], "MODE_CEILING:exec")
        self.assertEqual(out["events"][1][3]["name"], "kaizen_run_process")
        self.assertEqual(out["approvals"], 0)
        self.assertFalse(out["runtime_created"])

class CapabilitiesShapeTestPart1:
    def test_capabilities_reports_three_wire_engines(self) -> None:
        # Three engines in canonical wire order; no claude_cli on the wire; local_llm is drivable; installed
        # vendor lanes remain fail-closed; only modes proven by each adapter are advertised.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "caps = sup._handle_control({'op': 'session/capabilities', 'args': {}})\n"
            "sup.shutdown()\n"
            "eng = {e['id']: e for e in caps['engines']}\n"
            "out = {'status': caps['status'], 'ids': [e['id'] for e in caps['engines']],\n"
            "       'local_drivable': eng['local_llm']['drivable'],\n"
            "       'codex': [eng['codex']['drivable'], eng['codex']['availability']['state'], eng['codex']['availability']['code'], eng['codex']['auth_modes']],\n"
            "       'claude': [eng['claude']['drivable'], eng['claude']['availability']['state']],\n"
            "       'perm_modes': eng['local_llm']['permission_modes'],\n"
            "       'features': [e['features'] for e in caps['engines']],\n"
            "       'workspace_targeting': caps['workspace_targeting'], 'workspace_root': str(sup.workspace_root)}\n",
            env={**_DEAD_OLLAMA, **_NO_VENDOR_BINARIES},
        )
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["ids"], ["local_llm", "codex", "claude"])  # wire ids only, no claude_cli
        self.assertTrue(out["local_drivable"])
        # Hermetic shape check (_NO_VENDOR_BINARIES): both vendor lanes report the missing-binary
        # fail-closed shape. Installed-binary behavior is proven in test_codex_live/test_claude_live.
        self.assertEqual(out["codex"][0], False)
        self.assertEqual(out["codex"][1], "discovering")
        self.assertEqual(out["codex"][2], "CAPABILITY_DISCOVERY_PENDING")
        self.assertEqual(out["codex"][3], ["subscription", "api-key"])
        self.assertEqual(out["claude"], [False, "discovering"])
        self.assertEqual(out["perm_modes"], ["plan", "ask", "agent", "full"])
        self.assertEqual(out["workspace_targeting"], {
            "available": True, "workspace_root": out["workspace_root"],
        })
        expected_features = {
            "streaming": False,
            "image_attachments": False,
            "governed_context": False,
            "diff_snapshots": False,
            "writer_leasing": True,
            "subscription_auth": False,
            "controlled_tools": False,
            "process_execution": False,
            "workflows": False,
            "audit_output": False,
        }
        local_features = {
            **expected_features,
            "streaming": True,
            "image_attachments": True,
            "governed_context": True,
            "diff_snapshots": True,
            "controlled_tools": True,
            "process_execution": True,
            "workflows": False,
        }
        claude_features = {**expected_features, "workflows": False}
        self.assertEqual(out["features"], [local_features, expected_features, claude_features])

class CapabilitiesDegradedTestPart1:
    def test_probe_failure_is_fail_closed_at_platform_boundary(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "caps = sup._handle_control({'op': 'session/capabilities', 'args': {'refresh': True}})\n"
            "sup.shutdown()\n"
            "loc = [e for e in caps['engines'] if e['id'] == 'local_llm'][0]\n"
            "out = {'state': loc['availability']['state'], 'drivable': loc['drivable'],\n"
            "       'models': loc['models'], 'warnings': len(loc['warnings'])}\n",
            env={**_DEAD_OLLAMA, "KAIZEN_TEST_LOCAL_CATALOG_FAILURE": "1"},
        )
        self.assertEqual(out["state"], "unavailable")
        self.assertTrue(out["drivable"])
        self.assertEqual(out["models"], [])
        self.assertGreaterEqual(out["warnings"], 1)

class ProfileStartTestPart1:
    def test_explicit_profile_persists_fields_and_emits_profile_first(self) -> None:
        # An explicit profile (model + permission_mode ask) persists to C1 + T5, the response carries the
        # effective profile + profile_hash, and profile/point is the FIRST stream event with a valid
        # JSON body carrying the profile_hash.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]), catalog_models=['qwen-test'])\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi',\n"
            "    'profile': {'model': 'qwen-test', 'permission_mode': 'ask'}}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_terminal(sup, rid)\n"
            "from kaizen_components import db, session_records\n"
            "srow = db.fetch_one('SELECT permission_mode, requested_model, profile_hash, auth_mode FROM agent_sessions WHERE id = ?', (sid,))\n"
            "rrow = db.fetch_one('SELECT session_id, engine, auth_mode, permission_mode, requested_model, profile_hash, model FROM agent_runs WHERE id = ?', (rid,))\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "first = ev['events'][0]\n"
            "import json as _j\n"
            "body = _j.loads(first['body'])\n"
            "out = {'start': start, 'srow': list(srow), 'rrow': list(rrow),\n"
            "       'first_kind': [first['event_kind'], first['marker']], 'body_hash': body.get('profile_hash'),\n"
            "       'body_eff': body.get('effective'), 'body_ver': body.get('permission_mode_version')}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["start"]["engine"], "local_llm")
        self.assertEqual(out["start"]["profile"]["permission_mode"], "ask")
        self.assertEqual(out["start"]["profile"]["model"], "qwen-test")
        self.assertTrue(out["start"]["profile_hash"])
        # C1 row: permission_mode, requested_model, profile_hash, auth_mode.
        self.assertEqual(out["srow"], ["ask", "qwen-test", out["start"]["profile_hash"], "none"])
        # T5 row: session_id link, wire engine, auth_mode, permission_mode, requested_model, profile_hash, effective model.
        self.assertEqual(out["rrow"][0], out["start"]["session_id"])
        self.assertEqual(out["rrow"][1], "local_llm")
        self.assertEqual(out["rrow"][2], "none")
        self.assertEqual(out["rrow"][3], "ask")
        self.assertEqual(out["rrow"][4], "qwen-test")
        self.assertEqual(out["rrow"][5], out["start"]["profile_hash"])
        self.assertEqual(out["rrow"][6], "qwen-test")
        # profile/point is the FIRST stream event, with a JSON body carrying the profile_hash + version.
        self.assertEqual(out["first_kind"], ["profile", "point"])
        self.assertEqual(out["body_hash"], out["start"]["profile_hash"])
        self.assertEqual(out["body_eff"]["permission_mode"], "ask")
        self.assertEqual(out["body_ver"], 1)

class LocalModelRequiredTestPart1:
    def test_unconfigured_missing_model_denied_before_records(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components import db\n"
            "def counts():\n"
            "    return [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]\n"
            "before = counts()\n"
            "response = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "legacy_space = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'model': '  ', 'prompt': 'go'}})\n"
            "profile_space = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'profile': {'model': ' model '}, 'prompt': 'go'}})\n"
            "after = counts()\n"
            "sup.shutdown()\n"
            "out = {'response': response, 'legacy_space': legacy_space, 'profile_space': profile_space, 'before': before, 'after': after}\n",
            env={**_DEAD_OLLAMA, "KAIZEN_LLM_MODEL": ""},
        )
        self.assertEqual(out["response"]["code"], "DENIED_MODEL_REQUIRED")
        self.assertEqual(out["response"]["field"], "model")
        self.assertEqual(out["legacy_space"]["code"], "DENIED_MODEL_INVALID")
        self.assertEqual(out["profile_space"]["code"], "DENIED_MODEL_INVALID")
        self.assertEqual(out["before"], out["after"])

class LocalModelCatalogValidationTestPart1:
    @staticmethod
    def supervisor(state: str):
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = object.__new__(Supervisor)
        sup._capability_for_engine = lambda _engine: {
            "availability": {"state": state},
            "models": [{"id": "catalog-model", "reasoning_efforts": []}],
            "default_platform": "ollama",
            "platforms": [{
                "id": "ollama",
                "availability": {"state": state},
                "models": [{"id": "catalog-model", "reasoning_efforts": []}],
            }],
            "permission_modes": ["plan", "ask", "agent", "full"],
        }
        return sup

    def test_available_catalog_requires_exact_model_and_unavailable_platform_fails_closed(self) -> None:
        with mock.patch.dict(os.environ, {"KAIZEN_LLM_MODEL": ""}, clear=False):
            available = self.supervisor("available")
            exact = available._validate_profile("local_llm", "catalog-model", None, False)
            missing = available._validate_profile("local_llm", "removed-model", None, False)
            unavailable = self.supervisor("unavailable")._validate_profile(
                "local_llm", "editable-model", None, False,
            )
        self.assertEqual(exact["model"], "catalog-model")
        self.assertEqual(missing["code"], "DENIED_MODEL_UNAVAILABLE")
        self.assertEqual(unavailable["code"], "DENIED_PLATFORM_UNAVAILABLE")

    def test_env_model_is_a_truthful_effective_compatibility_fallback(self) -> None:
        with mock.patch.dict(os.environ, {"KAIZEN_LLM_MODEL": "catalog-model"}, clear=False):
            resolved = self.supervisor("available")._validate_profile("local_llm", None, None, False)
        self.assertEqual(resolved["model"], "catalog-model")

class VendorModelCatalogValidationTestPart1:
    @staticmethod
    def supervisor(models: list[dict[str, object]]) -> Supervisor:
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = object.__new__(Supervisor)
        sup._capability_for_engine = lambda _engine: {
            "models": models,
            "default_model": models[0]["id"] if models else None,
            "permission_modes": ["plan", "ask", "agent", "full"],
            "auth_modes": ["subscription", "api-key"],
        }
        return sup

    def test_codex_requires_an_advertised_model_when_catalog_is_nonempty(self) -> None:
        supervisor = self.supervisor([{"id": "codex-a", "reasoning_efforts": ["high"]}])
        valid = supervisor._validate_profile(
            "codex", None, {"model": "codex-a", "reasoning_effort": "high", "auth_mode": "subscription"}, False,
        )
        stale = supervisor._validate_profile(
            "codex", None, {"model": "removed", "auth_mode": "subscription"}, False,
        )
        legacy_empty = self.supervisor([])._validate_profile(
            "codex", None, {"model": "legacy-typed", "auth_mode": "subscription"}, False,
        )
        self.assertEqual(valid["model"], "codex-a")
        self.assertEqual(stale["code"], "DENIED_MODEL_UNAVAILABLE")
        self.assertEqual(legacy_empty["model"], "legacy-typed")

    def test_full_opt_in_accepts_only_the_json_boolean_true(self) -> None:
        supervisor = self.supervisor([{"id": "codex-a", "reasoning_efforts": []}])
        profile = {"model": "codex-a", "permission_mode": "full", "auth_mode": "subscription"}
        truthy = supervisor._validate_profile("codex", None, profile, "true")
        literal = supervisor._validate_profile("codex", None, profile, True)
        self.assertEqual(truthy["code"], "DENIED_FULL_CONFIRMATION_REQUIRED")
        self.assertEqual(literal["permission_mode"], "full")
