"""Static test mixins for vendor_supervisor_integration."""

from __future__ import annotations

from tests.vendor_supervisor.support import (
    FAKE_CLAUDE_WORKER,
    Path,
    REPO_ROOT,
    _DEAD_OLLAMA,
    _PREAMBLE,
    _rmtree,
    json,
    kaizen,
    os,
    subprocess,
    sys,
    tempfile,
)
class FutureVendorLifecycleTestPart1:
    def test_boot_capability_build_is_the_first_cached_read(self) -> None:
        out = self.drive(
            "from unittest import mock\n"
            "sup = Supervisor(); sup.boot()\n"
            "stamp = sup._capabilities_built_at\n"
            "with mock.patch.object(sup, '_build_capabilities', side_effect=AssertionError('reprobe')):\n"
            "    caps = sup._handle_control({'op':'session/capabilities','args':{}})\n"
            "sup.shutdown()\n"
            "out = {'stamp': stamp, 'status': caps['status'], 'ids': [x['id'] for x in caps['engines']]}\n",
            env={**_DEAD_OLLAMA, "PATH": ""},
        )
        self.assertGreater(out["stamp"], 0.0)
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["ids"], ["local_llm", "codex", "claude"])

    def test_claude_provider_default_effort_is_valid_without_records_or_adapter_spawn(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "created=[]\n"
            "def factory(run_id, recorder, kwargs): created.append(run_id); raise AssertionError('adapter must not spawn')\n"
            "sup=Supervisor(); sup.policy=policy.build_engine_from_db(); sup._adapter_factory=factory\n"
            "sup._gate_domains={'model_provider_writes':{'evaluated':True,'ready':True}}\n"
            "sup._capabilities=[{'id':'claude','label':'Claude','drivable':True,\n"
            " 'availability':{'state':'available','code':None,'message':''},\n"
            " 'models':[{'id':'account-model','label':'Account Model','reasoning_efforts':['low','high']}],\n"
            " 'default_model':None,'default_reasoning_effort':'high','auth_modes':['subscription'],\n"
            " 'permission_modes':['plan'],'warnings':[]}]\n"
            "provider_default=sup._validate_profile('claude','account-model',{'permission_mode':'plan'},False)\n"
            "counts=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],\n"
            " db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "sup._capabilities[0]['models']=[{'id':'no-effort-model','label':'No Effort','reasoning_efforts':[]}]\n"
            "sup._capabilities[0]['default_reasoning_effort']=None\n"
            "valid_no_effort=sup._validate_profile('claude','no-effort-model',{'permission_mode':'plan'},False)\n"
            "bad_no_effort=sup._validate_profile('claude','no-effort-model',{'permission_mode':'plan','reasoning_effort':'high'},False)\n"
            "bad_id=sup._validate_profile('claude','missing-model',{'permission_mode':'plan'},False)\n"
            "sup._capabilities=[{'id':'codex','models':[{'id':'codex-model','reasoning_efforts':['high']}],\n"
            " 'default_model':None,'default_reasoning_effort':None,'auth_modes':['subscription'],\n"
            " 'permission_modes':['plan']}]\n"
            "codex=sup._validate_profile('codex','codex-model',{'permission_mode':'plan'},False)\n"
            "out={'provider_default':provider_default,'counts':counts,'created':len(created),'valid_no_effort':valid_no_effort,\n"
            " 'bad_no_effort':bad_no_effort,'bad_id':bad_id,'codex':codex}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertIsNone(out["provider_default"]["reasoning_effort"])
        self.assertEqual(out["provider_default"]["model"], "account-model")
        self.assertEqual(out["counts"], [0, 0, 0])
        self.assertEqual(out["created"], 0)
        self.assertIsNone(out["valid_no_effort"]["reasoning_effort"])
        self.assertEqual(out["bad_no_effort"]["code"], "DENIED_EFFORT_UNSUPPORTED")
        self.assertEqual(out["bad_id"]["code"], "DENIED_MODEL_UNAVAILABLE")
        self.assertIsNone(out["codex"]["reasoning_effort"])

    def test_claude_budget_denial_is_zero_record_and_runtime_exhaustion_terminal(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "class BudgetVendor:\n"
            "    def __init__(self): self._active=None\n"
            "    @property\n"
            "    def active_turn_id(self): return self._active\n"
            "    def open(self, profile, snapshot): return {'status':'OK','profile':dict(profile)}\n"
            "    def bind_session(self, session_id): self.session_id=session_id\n"
            "    def on_approval(self, callback): self.approval=callback\n"
            "    def on_delta(self, callback): self.delta=callback\n"
            "    def run_turn(self, prompt):\n"
            "        return TurnResult('FAILED', vendor_turn_id='budget-1', error_code='MODEL_CALL_BUDGET_EXHAUSTED', fatal=True)\n"
            "    def kill(self): return {'status':'OK','killed':True,'termination_proven':True}\n"
            "    def close(self): return {'status':'OK','closed':True,'termination_proven':True}\n"
            "created=[]\n"
            "def factory(run_id, recorder, kwargs):\n"
            "    adapter=BudgetVendor(); created.append(adapter); return adapter\n"
            "sup=Supervisor(); sup.policy=policy.build_engine_from_db(); sup._adapter_factory=factory\n"
            "sup._gate_domains={'model_provider_writes':{'evaluated':True,'ready':True}}\n"
            "sup._capabilities=[{'id':'claude','label':'Claude','drivable':True,\n"
            " 'availability':{'state':'available','code':None,'message':''},\n"
            " 'models':[{'id':'claude-test-model','label':'Claude Test Model','reasoning_efforts':['high'],'default_effort':'high'}],\n"
            " 'default_model':'claude-test-model','default_reasoning_effort':'high','auth_modes':['subscription'],\n"
            " 'permission_modes':['plan'],'warnings':[],'features':{'streaming':False}}]\n"
            "bad=sup._handle_control({'op':'session/start','args':{'engine':'claude','prompt':'x','max_turns':33,\n"
            " 'model':'claude-test-model','profile':{'permission_mode':'plan','reasoning_effort':'high'}}})\n"
            "zero=[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0],\n"
            " db.fetch_one('SELECT COUNT(*) FROM agent_events')[0]]\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'claude','prompt':'x','max_turns':2,\n"
            " 'model':'claude-test-model','profile':{'permission_mode':'plan','reasoning_effort':'high'}}})\n"
            "state=wait_terminal(sup,start['agent_run_id'])\n"
            "events=sup._handle_control({'op':'session/events','args':{'agent_run_id':start['agent_run_id'],'since':0}})\n"
            "out={'bad':bad,'zero':zero,'state':state,'wire_terminal':events['terminal'],\n"
            " 'wire_state':events.get('terminal_state'),'turn_state':events.get('turn_state')}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["bad"]["code"], "MODEL_CALL_BUDGET_EXHAUSTED")
        self.assertEqual(out["zero"], [0, 0, 0])
        self.assertTrue(out["state"]["terminal"])
        self.assertEqual(out["state"]["terminal_state"], "failure")
        self.assertTrue(out["wire_terminal"])
        self.assertEqual(out["wire_state"], "failure")
        self.assertEqual(out["turn_state"], "terminal")

    def test_vendor_profile_and_preflight_denials_leave_zero_rows(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "class Refusal(Exception):\n"
            "    def payload(self): return {'status': 'DENIED', 'code': 'DENIED_CREDENTIAL_FILE', 'required_action': 'repair credential file'}\n"
            "class FailingVendor:\n"
            "    def __init__(self, recorder, kwargs): self.killed = False; self.runtime = None\n"
            "    @property\n"
            "    def active_turn_id(self): return None\n"
            "    def open(self, profile, snapshot): self.runtime = self._kaizen_vendor_runtime; raise Refusal()\n"
            "    def kill(self): self.killed = True; return {'status': 'OK', 'killed': True}\n"
            "created = []\n"
            "def factory(run_id, recorder, kwargs): adapter = FailingVendor(recorder, kwargs); created.append(adapter); return adapter\n"
            "sup = Supervisor(); sup.policy = policy.build_engine_from_db(); sup._adapter_factory = factory\n"
            "sup._capabilities = [{'id': 'codex', 'label': 'Codex', 'drivable': True, 'availability': {'state': 'available', 'code': None, 'message': ''},\n"
            " 'models': [], 'default_model': None, 'default_reasoning_effort': None, 'auth_modes': ['subscription', 'api-key'], 'permission_modes': ['ask'], 'warnings': []}]\n"
            "bad_auth = sup._handle_control({'op': 'session/start', 'args': {'engine': 'codex', 'prompt': 'x', 'profile': {'permission_mode': 'ask', 'auth_mode': 'none'}}})\n"
            "bad_permission = sup._handle_control({'op': 'session/start', 'args': {'engine': 'codex', 'prompt': 'x', 'profile': {'permission_mode': 'plan'}}})\n"
            "preflight = sup._handle_control({'op': 'session/start', 'args': {'engine': 'codex', 'prompt': 'x', 'profile': {'permission_mode': 'ask'}}})\n"
            "counts = [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]\n"
            "intents = db.fetch_one('SELECT COUNT(*) FROM session_request_intents')[0]\n"
            "adapter = created[0]\n"
            "out = {'bad_auth': bad_auth['code'], 'bad_permission': bad_permission['code'], 'preflight': preflight['code'],\n"
            " 'counts': counts, 'intents': intents, 'killed': adapter.killed, 'runtime_exists': Path(adapter.runtime).exists(), 'gates': len(sup._session_policy_gates)}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["bad_auth"], "DENIED_PROFILE_UNSUPPORTED")
        self.assertEqual(out["bad_permission"], "DENIED_PROFILE_UNSUPPORTED")
        self.assertEqual(out["preflight"], "DENIED_CREDENTIAL_FILE")
        self.assertEqual(out["counts"], [0, 0])
        # ARC-068 phase one is durable BEFORE adapter.open, so "zero rows" has to hold for the intent
        # table too or the guarantee has merely moved. A preflight that refused in an orderly way and
        # PROVED its child reaped has no external effect left to reconcile, so it keeps nothing.
        self.assertEqual(out["intents"], 0)
        self.assertTrue(out["killed"])
        self.assertFalse(out["runtime_exists"])
        self.assertEqual(out["gates"], 0)

    def test_a_preflight_denial_without_proven_termination_keeps_its_intent(self) -> None:
        """The other direction of the same rule: unproven teardown must NOT lose the durable evidence.

        A child whose termination was never proven may still be running for a request that produced no
        record. The intent is then the only durable trace of it, and boot reconciliation is what answers
        for it -- so this path keeps the row that the clean-denial path above drops.
        """

        out = self.drive(
            "from kaizen_components import db\n"
            "class Refusal(Exception):\n"
            "    def payload(self): return {'status': 'DENIED', 'code': 'DENIED_CREDENTIAL_FILE', 'required_action': 'repair credential file'}\n"
            "class UnprovenVendor:\n"
            "    def __init__(self, recorder, kwargs): self.killed = False\n"
            "    @property\n"
            "    def active_turn_id(self): return None\n"
            "    def open(self, profile, snapshot): raise Refusal()\n"
            "    def kill(self): self.killed = True; return {'status': 'OK', 'killed': True, 'termination_proven': False}\n"
            "created = []\n"
            "def factory(run_id, recorder, kwargs): adapter = UnprovenVendor(recorder, kwargs); created.append(adapter); return adapter\n"
            "sup = Supervisor(); sup.policy = policy.build_engine_from_db(); sup._adapter_factory = factory\n"
            "sup._capabilities = [{'id': 'codex', 'label': 'Codex', 'drivable': True, 'availability': {'state': 'available', 'code': None, 'message': ''},\n"
            " 'models': [], 'default_model': None, 'default_reasoning_effort': None, 'auth_modes': ['subscription', 'api-key'], 'permission_modes': ['ask'], 'warnings': []}]\n"
            "denied = sup._handle_control({'op': 'session/start', 'args': {'engine': 'codex', 'prompt': 'x', 'client_request_id': 'start-unproven', 'profile': {'permission_mode': 'ask'}}})\n"
            "counts = [db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]\n"
            "row = db.fetch_one('SELECT client_request_id, operation FROM session_request_intents')\n"
            "receipts = db.fetch_one('SELECT COUNT(*) FROM session_request_receipts')[0]\n"
            "out = {'code': denied['code'], 'counts': counts, 'intent': list(row) if row else None,\n"
            " 'receipts': receipts, 'killed': created[0].killed}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertTrue(out["killed"])
        self.assertEqual(out["counts"], [0, 0])
        self.assertEqual(out["receipts"], 0)
        self.assertEqual(out["intent"], ["start-unproven", "session/start"])

    def test_future_compatible_codex_preflights_before_rows_and_cleans_gate(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.adapters import TurnResult\n"
            "class FakeVendor:\n"
            "    def __init__(self, recorder, kwargs):\n"
            "        self.recorder, self.kwargs = recorder, dict(kwargs)\n"
            "        self.open_counts, self.bind_counts, self.turn_counts = [], [], []\n"
            "        self.bound = None; self.closed = False; self.killed = False; self.runtime = None\n"
            "        self.snapshot = None; self._active = None; self._approval = None; self._child = None\n"
            "    @property\n"
            "    def active_turn_id(self): return self._active\n"
            "    @property\n"
            "    def hook_registration(self):\n"
            "        return {'gate_id': 'future-gate', 'profile_hash': self.snapshot.profile_hash}\n"
            "    def open(self, profile, snapshot):\n"
            "        self.snapshot = snapshot; self.runtime = self._kaizen_vendor_runtime\n"
            "        self.open_counts.append([db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]])\n"
            "        self.recorder({'event_kind': 'session', 'marker': 'open', 'summary': 'buffered preflight', 'payload': {}})\n"
            "        return {'status': 'OK', 'profile': dict(profile)}\n"
            "    def bind_session(self, session_id):\n"
            "        self.bound = session_id\n"
            "        self.bind_counts.append([db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id = ?', (session_id,))[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]])\n"
            "    def on_approval(self, cb): self._approval = cb\n"
            "    def run_turn(self, prompt):\n"
            "        self.turn_counts.append([db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]])\n"
            "        return TurnResult('OK', vendor_turn_id='vendor-' + str(len(self.turn_counts)), final_text='reply ' + prompt, fatal=False)\n"
            "    def steer(self, text): return {'status': 'OK'}\n"
            "    def interrupt(self): return {'status': 'OK'}\n"
            "    def close(self): self.closed = True; return {'status': 'OK', 'closed': True}\n"
            "    def kill(self): self.killed = True; return {'status': 'OK', 'killed': True}\n"
            "created = []\n"
            "def factory(run_id, recorder, kwargs):\n"
            "    adapter = FakeVendor(recorder, kwargs); created.append(adapter); return adapter\n"
            "sup = Supervisor(); sup.policy = policy.build_engine_from_db(); sup._adapter_factory = factory\n"
            "sup._capabilities = [\n"
            " {'id': 'codex', 'label': 'Codex', 'drivable': True, 'availability': {'state': 'available', 'code': None, 'message': ''},\n"
            "  'models': [{'id': 'future-model', 'label': 'future-model', 'reasoning_efforts': ['high'], 'default_effort': 'high'}],\n"
            "  'default_model': 'future-model', 'default_reasoning_effort': 'high', 'auth_modes': ['subscription', 'api-key'], 'permission_modes': ['ask'], 'warnings': []}\n"
            "]\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'codex', 'prompt': 'one', 'profile': {'permission_mode': 'ask'}}})\n"
            "rid = start['agent_run_id']; adapter = created[0]; wait_idle(sup, rid)\n"
            "gate = sup._handle_control({'op': 'session/policy-check', 'args': {'gate_id': 'future-gate', 'profile_hash': start['profile_hash'], 'payload': {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'git push origin main'}, 'cwd': str(sup.repo_root)}}})\n"
            "mismatch = sup._handle_control({'op': 'session/policy-check', 'args': {'gate_id': 'future-gate', 'profile_hash': 'wrong', 'payload': {}}})\n"
            "unknown = sup._handle_control({'op': 'session/policy-check', 'args': {'gate_id': 'missing', 'profile_hash': start['profile_hash'], 'payload': {}}})\n"
            "t8_before = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "turn = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'two'}}); wait_idle(sup, rid)\n"
            "events = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})['events']\n"
            "rows = [db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id = ?', (start['session_id'],))[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE id = ?', (rid,))[0]]\n"
            "intents_after = db.fetch_one('SELECT COUNT(*) FROM session_request_intents')[0]\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "after = sup._handle_control({'op': 'session/policy-check', 'args': {'gate_id': 'future-gate', 'profile_hash': start['profile_hash'], 'payload': {}}})\n"
            "runtime_exists = Path(adapter.runtime).exists()\n"
            "out = {'start': start, 'turn': turn, 'close': close, 'open_counts': adapter.open_counts, 'bind_counts': adapter.bind_counts, 'turn_counts': adapter.turn_counts,\n"
            " 'kwargs': sorted(adapter.kwargs), 'gate': gate['result'], 'mismatch': mismatch['code'], 'unknown': unknown['code'], 'after': after['code'],\n"
            " 'rows': rows, 'intents_after': intents_after, 't8_before': t8_before, 'first': [events[0]['event_kind'], events[0]['marker']], 'runtime_exists': runtime_exists, 'closed': adapter.closed}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["start"]["status"], "OK")
        self.assertEqual(out["start"]["profile"]["auth_mode"], "subscription")
        self.assertEqual(out["start"]["profile"]["model"], "future-model")
        self.assertEqual(out["open_counts"], [[0, 0]])
        self.assertEqual(out["bind_counts"], [[1, 1]])
        self.assertEqual(out["turn_counts"], [[1, 1], [1, 1]])
        self.assertNotIn("model", out["kwargs"])
        self.assertNotIn("max_turns", out["kwargs"])
        self.assertNotIn("tools", out["kwargs"])
        self.assertEqual(out["gate"], "deny")
        self.assertEqual(out["mismatch"], "DENIED_PROFILE_MISMATCH")
        self.assertEqual(out["unknown"], "DENIED_POLICY_GATE_UNAVAILABLE")
        self.assertEqual(out["after"], "DENIED_POLICY_GATE_UNAVAILABLE")
        self.assertEqual(out["rows"], [1, 1])
        # The claim removes the intent it superseded in the SAME transaction as C1/T5, so a start that
        # reached its records leaves phase one behind exactly as a clean denial does.
        self.assertEqual(out["intents_after"], 0)
        self.assertEqual(out["t8_before"], 0)
        self.assertEqual(out["first"], ["profile", "point"])
        self.assertFalse(out["runtime_exists"])
        self.assertTrue(out["closed"])

class RealClaudeAdapterDrivenLifecycleTestPart1:

    def _drive_claude(self, body: str) -> dict:
        """Builds a fresh K1-initialized scratch plane, runs a real ClaudeSdkAdapter against the hermetic JSONL worker, returns its RESULT payload, and removes the plane in finally."""
        script = "BODY = " + repr(body) + "\n" + _PREAMBLE
        full = dict(os.environ)
        # Scrub any ambient CLAUDE_CONFIG_DIR so subscription-mode env composition is deterministic.
        full.pop("CLAUDE_CONFIG_DIR", None)
        scratch_parent = REPO_ROOT / "AI/work/harness-ui-v1"
        scratch_parent.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="h2.4-fake-claude-", dir=str(scratch_parent)))
        try:
            rc, payload = kaizen(root, "K1")
            self.assertEqual(rc, 0, payload)
            full["KAIZEN_REPO_ROOT"] = str(root)
            full["KAIZEN_LLM_BASE_URL"] = "http://127.0.0.1:1/v1"
            proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                                  cwd=str(REPO_ROOT), env=full, timeout=180)
            for line in proc.stdout.splitlines():
                if line.startswith("RESULT "):
                    return json.loads(line[len("RESULT "):])
            self.fail(f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr[-2000:]}")
        finally:
            _rmtree(root)

    def test_two_turns_resume_one_c1_t5_and_close_writes_one_t8(self) -> None:
        body = (
            "import sys\n"
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "from kaizen_components.orchestration.adapters.claude_sdk import ClaudeSdkAdapter\n"
            "sup = Supervisor(); sup.boot()\n"
            "sup._driven_test_records = True\n"
            "FAKE = " + repr(FAKE_CLAUDE_WORKER) + "\n"
            "spawn_markers = []\n"
            "def factory(run_id, recorder, kwargs):\n"
            "    def tracked_spawner(*args, **spawn_kwargs):\n"
            "        child = kwargs['spawner'](*args, **spawn_kwargs)\n"
            "        spawn_markers.append(json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))['__workspace_writer__'])\n"
            "        return child\n"
            "    adapter = ClaudeSdkAdapter(worker_command=[sys.executable, FAKE], recorder=recorder,\n"
            "        logger=(lambda _m: None), spawner=tracked_spawner, env=kwargs['env'],\n"
            "        workspace_root=kwargs['workspace_root'], runtime_root=kwargs['runtime_root'])\n"
            "    return adapter\n"
            "sup._adapter_factory = factory\n"
            "sup._capabilities = [{'id': 'claude', 'label': 'Claude', 'drivable': True,\n"
            "    'availability': {'state': 'available', 'code': None, 'message': ''},\n"
            "    'models': [{'id': 'claude-test-model', 'label': 'Claude Test Model', 'reasoning_efforts': ['high'], 'default_effort': 'high'}],\n"
            "    'default_model': 'claude-test-model', 'default_reasoning_effort': 'high', 'auth_modes': ['subscription'],\n"
            "    'permission_modes': ['plan', 'ask', 'agent', 'full'], 'warnings': [],\n"
            "    'features': {'streaming': True, 'controlled_tools': True}}]\n"
            "children_before = len(sup._children)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'claude', 'prompt': 'one',\n"
            "    'model': 'claude-test-model', 'max_turns': 8, 'profile': {'permission_mode': 'ask', 'reasoning_effort': 'high'}}})\n"
            "assert start.get('status') == 'OK', start\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid, budget=60.0)\n"
            "pre1 = sup._safe_reduce(rid)\n"
            "t8_mid = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "turn2 = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'two'}})\n"
            "wait_idle(sup, rid, budget=60.0)\n"
            "counts = [db.fetch_one('SELECT COUNT(*) FROM agent_sessions WHERE id = ?', (sid,))[0],\n"
            "          db.fetch_one('SELECT COUNT(*) FROM agent_runs WHERE id = ?', (rid,))[0]]\n"
            "chat = [ (r[0], json.loads(r[1])) for r in db.fetch_all(\"SELECT marker, body FROM agent_events WHERE agent_run_id = ? AND event_kind = 'chat_message' ORDER BY sequence_no\", (rid,))]\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "state = sup._safe_reduce(rid)\n"
            "t8_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization' AND marker = 'close_ok'\", (rid,))[0]\n"
            "runtime_root = Path(str(sup.repo_root)) / 'AI' / 'work' / 'orchestration' / 'runtime' / 'claude-driving'\n"
            "leftover = sorted(p.name for p in runtime_root.iterdir()) if runtime_root.exists() else []\n"
            "children_after = len(sup._children)\n"
            "sup.shutdown()\n"
            "out = {'start_status': start['status'], 'turn2_status': turn2['status'], 'close_status': close['status'],\n"
            "    'counts': counts, 'pre1_terminal': pre1['terminal'], 't8_mid': t8_mid, 't8_after': t8_after,\n"
            "    'chat_roles': [(m, b['role']) for (m, b) in chat], 'chat_texts': [b['text'] for (_m, b) in chat],\n"
            "    'leftover': leftover, 'children_before': children_before, 'children_after': children_after,\n"
            "    'terminal': state['terminal'] if state else None, 'terminal_state': state.get('terminal_state') if state else None,\n"
            "    'spawn_markers': spawn_markers}\n"
        )
        out = self._drive_claude(body)
        self.assertEqual(out["start_status"], "OK", out)
        self.assertEqual(out["turn2_status"], "OK", out)
        self.assertEqual(out["close_status"], "OK", out)
        # Exactly one C1 + one T5 across both turns.
        self.assertEqual(out["counts"], [1, 1], out)
        # No T8 while idle; exactly one success T8 at close.
        self.assertFalse(out["pre1_terminal"], out)
        self.assertEqual(out["t8_mid"], 0, out)
        self.assertEqual(out["t8_after"], 1, out)
        # Two user + two assistant chat_message events in order.
        self.assertEqual(
            [role for (_m, role) in out["chat_roles"]],
            ["user", "assistant", "user", "assistant"],
            out,
        )
        self.assertEqual(out["chat_texts"][-1], "FAKE_CLAUDE_OK", out)
        # One SDK worker remains alive across both turns; the conversation does not respawn a CLI.
        # No leaked private runtime dir, no leaked children.
        self.assertEqual(out["leftover"], [], out)
        self.assertEqual(out["children_before"], 0, out)
        self.assertEqual(out["children_after"], 0, out)
        self.assertEqual(len(out["spawn_markers"]), 1, out)
        self.assertTrue(all(marker["child_pids"] for marker in out["spawn_markers"]), out)
        self.assertTrue(out["terminal"], out)
        self.assertEqual(out["terminal_state"], "success", out)

    def test_closed_vendor_conversation_proves_full_resumed_leg_metadata(self) -> None:
        body = (
            "import sys\n"
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.adapters.claude_sdk import ClaudeSdkAdapter\n"
            "sup = Supervisor(); sup.boot(); sup._driven_test_records = True\n"
            "FAKE = " + repr(FAKE_CLAUDE_WORKER) + "\n"
            "def factory(run_id, recorder, kwargs):\n"
            "    return ClaudeSdkAdapter(worker_command=[sys.executable, FAKE], recorder=recorder,\n"
            "        logger=(lambda _m: None), spawner=kwargs['spawner'], env=kwargs['env'],\n"
            "        workspace_root=kwargs['workspace_root'], runtime_root=kwargs['runtime_root'])\n"
            "sup._adapter_factory = factory\n"
            "sup._capabilities = [{'id':'claude','label':'Claude','drivable':True,\n"
            " 'availability':{'state':'available','code':None,'message':''},\n"
            " 'models':[{'id':'claude-test-model','label':'Claude Test Model','reasoning_efforts':['high'],'default_effort':'high'}],\n"
            " 'default_model':'claude-test-model','default_reasoning_effort':'high','auth_modes':['subscription'],\n"
            " 'permission_modes':['plan','ask','agent','full'],'warnings':[], 'features':{'streaming':True,'controlled_tools':True}}]\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'claude','prompt':'one',\n"
            " 'model':'claude-test-model','max_turns':3,'profile':{'permission_mode':'plan','reasoning_effort':'high'}}})\n"
            "assert start.get('status') == 'OK', start\n"
            "rid,sid=start['agent_run_id'],start['session_id']\n"
            "wait_idle(sup,rid,budget=60.0)\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "turn=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':'two'}})\n"
            "new_rid=turn['agent_run_id']; wait_idle(sup,new_rid,budget=60.0)\n"
            "profile=json.loads(db.fetch_one(\"SELECT body FROM agent_events WHERE agent_run_id=? AND event_kind='profile'\",(new_rid,))[0])\n"
            "entry=sup._handle_control({'op':'session/list','args':{'controller':'driven'}})['sessions'][0]\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':new_rid}}); sup.shutdown()\n"
            "out={'turn':turn,'profile':profile,'entry':entry}\n"
        )
        out = self._drive_claude(body)
        self.assertEqual(out["turn"]["status"], "OK", out)
        self.assertTrue(out["turn"]["transcript_seeded"], out)
        self.assertEqual(out["turn"]["resume_fidelity"], "reduced", out)
        self.assertEqual(out["turn"]["omitted_message_count"], 0, out)
        self.assertEqual(out["profile"]["resume_fidelity"], "reduced", out)
        self.assertEqual(out["entry"]["resume_fidelity"], "reduced", out)
        self.assertEqual(out["turn"]["profile"]["max_turns"], 3, out)
        self.assertEqual(out["profile"]["effective"]["max_turns"], 3, out)
        self.assertEqual(out["entry"]["profile"]["max_turns"], 3, out)
