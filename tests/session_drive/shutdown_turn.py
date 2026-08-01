"""Static test mixins for session_drive."""

from __future__ import annotations

from tests._session_drive_support import (
    _NO_VENDOR_BINARIES,
)
class KillTestPart1:
    def test_kill_denies_waiters_kills_adapter_and_finalizes(self) -> None:
        # A turn parked on an approval (no allow rule, long timeout). kill denies the parked waiter,
        # kills the adapter, and finalizes canceled. The turn thread thereafter finds the run terminal.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import time\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('unreached')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go', 'approval_timeout': 30.0}})\n"
            "rid = start['agent_run_id']\n"
            "corr = wait_open_approval(sup, rid)\n"  # ensure the ask surfaced + C4 row exists
            "parked = wait_waiter_parked(sup, rid, corr)\n"  # ensure the adapter waiter is actually parked
            "kill = sup._handle_control({'op': 'session/kill', 'args': {'agent_run_id': rid}})\n"
            "state = wait_terminal(sup, rid)\n"
            "# The adapter is dead: a fresh start_turn on it refuses DENIED_KILLED.\n"
            "sess_gone = sup._get_driven(rid) is None\n"
            "sup.shutdown()\n"
            "out = {'corr_seen': bool(corr), 'parked': parked, 'kill': kill, 'terminal': state['terminal'],\n"
            "       'terminal_state': state['terminal_state'], 'sess_gone': sess_gone}\n"
        )
        self.assertTrue(out["corr_seen"])
        self.assertTrue(out["parked"])  # the adapter waiter was parked before kill
        self.assertEqual(out["kill"]["status"], "OK")
        self.assertTrue(out["kill"]["killed"])
        self.assertGreaterEqual(out["kill"]["waiters_denied"], 1)  # the parked ask failed closed
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "failure")  # canceled
        self.assertTrue(out["sess_gone"])  # deregistered

    def test_kill_unknown_run_denied(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'session/kill', 'args': {'agent_run_id': 'nope'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["code"], "DENIED_AGENT_RUN_NOT_DRIVEN")

class CursorPaginationTestPart1:
    def test_cursor_paginates_gaplessly(self) -> None:
        # Page the run's events with limit=2 following the cursor; assert the concatenation is the full
        # gapless-from-1 sequence with no gaps or overlaps.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi'}})\n"
            "rid = start['agent_run_id']\n"
            "wait_terminal(sup, rid)\n"
            "cursor = 0\n"
            "collected = []\n"
            "for _ in range(50):\n"
            "    ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': cursor, 'limit': 2}})\n"
            "    batch = [e['sequence_no'] for e in ev['events']]\n"
            "    if not batch:\n"
            "        break\n"
            "    collected += batch\n"
            "    cursor = ev['cursor']\n"
            "full = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "sup.shutdown()\n"
            "out = {'paged': collected, 'full': [e['sequence_no'] for e in full['events']]}\n"
        )
        self.assertEqual(out["paged"], out["full"])
        self.assertEqual(out["paged"], list(range(1, len(out["paged"]) + 1)))  # gapless from 1

class LongPollDeliveryTestPart1:
    def test_long_poll_returns_when_events_arrive_mid_poll(self) -> None:
        # A fake clock/sleep drives the poll loop deterministically. The _sleep hook itself appends one
        # event on its 2nd tick (no cross-thread race): the poll's next read sees it and returns non-empty
        # before the wait cap. This proves the long-poll delivers mid-poll (not just on the first read).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x'}})\n"
            "rid = start['agent_run_id']\n"
            "wait_terminal(sup, rid)\n"  # let the real turn finish so the ledger is stable
            "top = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})['cursor']\n"
            "# NOTE: the run is now terminal; force the events handler to long-poll by making _driven_terminal\n"
            "# report non-terminal until the event lands, via a poll_state flag the _sleep hook drives.\n"
            "fake = FakeClock()\n"
            "sup._clock = fake.clock\n"
            "ticks = {'n': 0}\n"
            "real_reduce = sup._safe_reduce\n"
            "def fake_reduce(arg):\n"
            "    st = real_reduce(arg)\n"
            "    if st is not None and not ticks.get('appended'):\n"
            "        st = dict(st); st['terminal'] = False; st['terminal_state'] = None\n"  # pretend live until the event lands
            "    return st\n"
            "sup._safe_reduce = fake_reduce\n"
            "def slp(dt):\n"
            "    fake.sleep(dt)\n"
            "    ticks['n'] += 1\n"
            "    if ticks['n'] == 2 and not ticks.get('appended'):\n"
            "        sup.funnel_event(rid, 'transport', 'point', summary='late event')\n"
            "        ticks['appended'] = True\n"
            "sup._sleep = slp\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': top, 'wait': 10.0}})\n"
            "sup._safe_reduce = real_reduce\n"
            "sup.shutdown()\n"
            "out = {'top': top, 'delivered': [[e['event_kind'], e['marker']] for e in ev['events']], 'cursor': ev['cursor'], 'ticks': ticks['n']}\n"
        )
        self.assertTrue(len(out["delivered"]) >= 1)
        self.assertIn(["transport", "point"], out["delivered"])
        self.assertEqual(out["cursor"], out["top"] + 1)
        self.assertEqual(out["ticks"], 2)  # delivered on the 2nd poll tick (mid-poll), not the first read

    def test_long_poll_terminal_run_returns_immediately(self) -> None:
        # A terminal run never waits: a long-poll on it (no new events) returns at once, terminal=True.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x'}})\n"
            "rid = start['agent_run_id']\n"
            "state = wait_terminal(sup, rid)\n"
            "top = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})['cursor']\n"
            "# wait>0 but the run is terminal -> immediate empty tail, terminal True.\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': top, 'wait': 5.0}})\n"
            "sup.shutdown()\n"
            "out = {'events': ev['events'], 'terminal': ev['terminal'], 'terminal_state': ev.get('terminal_state')}\n"
        )
        self.assertEqual(out["events"], [])
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "success")

class LongPollTimeoutTestPart1:
    def test_long_poll_times_out_returns_empty(self) -> None:
        # A NON-terminal driven run with no new events: the fake clock exhausts the capped wait and the
        # poll returns empty with the unchanged cursor (never blocks the driver on real time).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading, time\n"
            "# A provider that parks forever on the first call -> the run stays non-terminal for the poll.\n"
            "hold = threading.Event()\n"
            "base = scripted_provider([final_reply('unreached')])\n"
            "def prov(messages, **opts):\n"
            "    hold.wait(20.0)\n"
            "    return base(messages, **opts)\n"
            "prov.state = base.state\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x'}})\n"
            "rid = start['agent_run_id']\n"
            "# Wait for the run's stream to have its session/turn open events (turn in flight).\n"
            "deadline = time.monotonic() + 5.0\n"
            "sess = None\n"
            "while time.monotonic() < deadline and sess is None:\n"
            "    sess = sup._get_driven(rid); time.sleep(0.01)\n"
            "while time.monotonic() < deadline and sess.adapter._active_turn is None:\n"
            "    time.sleep(0.01)\n"
            "# Wait until the provider call is parked so every pre-call boundary event (turn open plus\n"
            "# the D15 query_configuration/user_message rows) has landed before the cursor is cut.\n"
            "while time.monotonic() < deadline and not prov.state['calls']:\n"
            "    time.sleep(0.01)\n"
            "top = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})['cursor']\n"
            "fake = FakeClock()\n"
            "sup._clock = fake.clock\n"
            "sup._sleep = fake.sleep\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': top, 'wait': 10.0}})\n"
            "elapsed = fake.t\n"
            "hold.set()\n"  # let the turn finish so shutdown joins cleanly
            "wait_terminal(sup, rid)\n"
            "sup.shutdown()\n"
            "out = {'events': ev['events'], 'cursor': ev['cursor'], 'top': top, 'terminal': ev['terminal'], 'elapsed': elapsed}\n"
        )
        self.assertEqual(out["events"], [])
        self.assertEqual(out["cursor"], out["top"])  # cursor unchanged on empty
        self.assertFalse(out["terminal"])
        # The poll respected the 25s server cap (min(wait=10, 25)=10), advanced by 0.5s sleeps.
        self.assertLessEqual(out["elapsed"], 25.0)
        self.assertGreaterEqual(out["elapsed"], 10.0)

class EngineGateTestPart1:
    def test_codex_claude_fail_closed_unknown_unknown_no_rows(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components import db\n"
            "def counts():\n"
            "    s = db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0]\n"
            "    r = db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]\n"
            "    return s, r\n"
            "before = counts()\n"
            "codex = sup._handle_control({'op': 'session/start', 'args': {'engine': 'codex', 'prompt': 'x'}})\n"
            "claude = sup._handle_control({'op': 'session/start', 'args': {'engine': 'claude', 'prompt': 'x'}})\n"
            "claude_cli = sup._handle_control({'op': 'session/start', 'args': {'engine': 'claude_cli', 'prompt': 'x'}})\n"
            "unknown = sup._handle_control({'op': 'session/start', 'args': {'engine': 'gpt-9000', 'prompt': 'x'}})\n"
            "after = counts()\n"
            "sup.shutdown()\n"
            "out = {'codex': codex['code'], 'claude': claude['code'], 'claude_cli': claude_cli['code'],\n"
            "       'unknown': unknown['code'], 'before': before, 'after': after}\n",
            env=_NO_VENDOR_BINARIES,
        )
        # Startup never probes vendor processes; both vendor lanes retain the exact pending gate.
        self.assertEqual(out["codex"], "CAPABILITY_DISCOVERY_PENDING")
        self.assertEqual(out["claude"], "CAPABILITY_DISCOVERY_PENDING")
        self.assertEqual(out["claude_cli"], "CAPABILITY_DISCOVERY_PENDING")
        self.assertEqual(out["unknown"], "DENIED_UNKNOWN_ENGINE")
        # THE gate invariant: a denied engine writes NO C1/T5 rows (the gate precedes any write).
        self.assertEqual(out["before"], out["after"])

class WorkspaceBindingTestPart1:
    def test_configured_workspace_mismatch_denies_before_gate_rows_or_adapter(self) -> None:
        out = self.drive(
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "repo=Path(os.environ['KAIZEN_REPO_ROOT']).resolve(); workspace=repo/'governed-workspace'; workspace.mkdir()\n"
            "sup=Supervisor(workspace_root=workspace); gate_calls=[]; adapter_calls=[]\n"
            "sup._gate_driven_engine=lambda engine: gate_calls.append(engine) or {'status':'DENIED','code':'GATE_CALLED'}\n"
            "sup._adapter_factory=lambda *_a,**_k: adapter_calls.append(True)\n"
            "counts=lambda:[db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0],db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]]\n"
            "before=counts()\n"
            "missing=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x'}})\n"
            "wrong=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','workspace_root':str(repo)}})\n"
            "relative=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'x','workspace_root':'governed-workspace'}})\n"
            "after=counts(); sup._capabilities=[]; sup._capabilities_built_at=time.monotonic(); caps=sup._handle_session_capabilities({}); status=sup.status_payload(); sup.shutdown()\n"
            "out={'missing':missing['code'],'wrong':wrong['code'],'relative':relative['code'],'before':before,'after':after,'gate_calls':gate_calls,'adapter_calls':adapter_calls,'targeting':caps['workspace_targeting'],'status_root':status['workspace_root']}\n"
        )
        self.assertEqual(out["missing"], "DENIED_WORKSPACE_ROOT_REQUIRED")
        self.assertEqual(out["wrong"], "DENIED_WORKSPACE_ROOT_MISMATCH")
        self.assertEqual(out["relative"], "DENIED_WORKSPACE_ROOT_INVALID")
        self.assertEqual(out["after"], out["before"])
        self.assertEqual(out["gate_calls"], [])
        self.assertEqual(out["adapter_calls"], [])
        self.assertTrue(out["targeting"]["available"])
        self.assertEqual(out["targeting"]["workspace_root"], out["status_root"])

class ArgValidationTestPart1:
    def test_invalid_args_denied_with_no_rows(self) -> None:
        # Each malformed arg (past a valid engine) is DENIED before any C1/T5 write, so the ledger stays
        # empty. Covers: non-string/blank prompt, non-string model, non-int/<1 max_turns, non-positive/
        # non-finite approval_timeout.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components import db\n"
            "def counts():\n"
            "    s = db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0]\n"
            "    r = db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0]\n"
            "    return s, r\n"
            "before = counts()\n"
            "def start(**extra):\n"
            "    a = {'engine': 'local_llm', 'prompt': 'go'}; a.update(extra)\n"
            "    return sup._handle_control({'op': 'session/start', 'args': a})\n"
            "blank_prompt = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': '   '}})\n"
            "nonstr_prompt = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 123}})\n"
            "bad_model = start(model=5)\n"
            "bad_mt_zero = start(max_turns=0)\n"
            "bad_mt_type = start(max_turns='two')\n"
            "bad_mt_bool = start(max_turns=True)\n"
            "bad_to_zero = start(approval_timeout=0)\n"
            "bad_to_neg = start(approval_timeout=-1.0)\n"
            "bad_to_type = start(approval_timeout='soon')\n"
            "bad_to_inf = start(approval_timeout=float('inf'))\n"
            "after = counts()\n"
            "sup.shutdown()\n"
            "out = {'blank_prompt': blank_prompt['code'], 'nonstr_prompt': nonstr_prompt['code'],\n"
            "       'bad_model': bad_model['code'], 'bad_mt_zero': bad_mt_zero['code'],\n"
            "       'bad_mt_type': bad_mt_type['code'], 'bad_mt_bool': bad_mt_bool['code'],\n"
            "       'bad_to_zero': bad_to_zero['code'], 'bad_to_neg': bad_to_neg['code'],\n"
            "       'bad_to_type': bad_to_type['code'], 'bad_to_inf': bad_to_inf['code'],\n"
            "       'before': before, 'after': after}\n"
        )
        # Blank/whitespace and non-string prompts are rejected as DENIED_PROMPT_INVALID.
        self.assertEqual(out["blank_prompt"], "DENIED_PROMPT_INVALID")
        self.assertEqual(out["nonstr_prompt"], "DENIED_PROMPT_INVALID")
        self.assertEqual(out["bad_model"], "DENIED_MODEL_INVALID")
        self.assertEqual(out["bad_mt_zero"], "DENIED_MAX_TURNS_INVALID")
        self.assertEqual(out["bad_mt_type"], "DENIED_MAX_TURNS_INVALID")
        self.assertEqual(out["bad_mt_bool"], "DENIED_MAX_TURNS_INVALID")
        self.assertEqual(out["bad_to_zero"], "DENIED_APPROVAL_TIMEOUT_INVALID")
        self.assertEqual(out["bad_to_neg"], "DENIED_APPROVAL_TIMEOUT_INVALID")
        self.assertEqual(out["bad_to_type"], "DENIED_APPROVAL_TIMEOUT_INVALID")
        self.assertEqual(out["bad_to_inf"], "DENIED_APPROVAL_TIMEOUT_INVALID")
        # No rows for any invalid input (validation precedes C1/T5).
        self.assertEqual(out["before"], out["after"])

class StartupFailureCompensationTestPart1:
    def test_start_session_failure_finalizes_failed_no_dangle(self) -> None:
        # Inject an _adapter_factory whose adapter.start_session raises AFTER the C1/T5 inserts. The
        # post-insert sequence is wrapped: the run is finalized 'failed' (not left dangling), no turn
        # thread is leaked, and the response is structured ERROR_SESSION_START. A subsequent session/events
        # on the run reports terminal.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "import threading\n"
            "from kaizen_components.orchestration.adapters import local_llm as L\n"
            "class BoomAdapter:\n"
            "    def __init__(self):\n"
            "        self._tools = {}\n"
            "    def bind_session(self, sid): pass\n"
            "    def on_approval(self, cb): pass\n"
            "    def start_session(self, cwd=None):\n"
            "        raise RuntimeError('boom during start_session')\n"
            "    def kill(self): return {'status': 'OK', 'killed': True}\n"
            "    def deny_all_waiters(self): return 0\n"
            "sup._adapter_factory = lambda arid, rec, kw: BoomAdapter()\n"
            "threads_before = set(t.name for t in threading.enumerate())\n"
            "resp = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = resp.get('agent_run_id')\n"
            "state = sup._safe_reduce(rid) if rid else None\n"
            "ev = sup._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}}) if rid else None\n"
            "leaked = [t.name for t in threading.enumerate() if t.name.startswith('driven-turn-') and t.name not in threads_before]\n"
            "sess_live = sup._get_driven(rid) is not None if rid else None\n"
            "sup.shutdown()\n"
            "out = {'resp': resp, 'terminal': state['terminal'] if state else None,\n"
            "       'terminal_state': state['terminal_state'] if state else None,\n"
            "       'ev_terminal': ev['terminal'] if ev else None, 'leaked': leaked, 'sess_live': sess_live}\n"
        )
        self.assertEqual(out["resp"]["status"], "ERROR")
        self.assertEqual(out["resp"]["code"], "ERROR_SESSION_START")
        self.assertTrue(out["resp"]["agent_run_id"])  # the C1/T5 rows existed; the run id is returned
        self.assertTrue(out["terminal"])              # finalized, not dangling
        self.assertEqual(out["terminal_state"], "failure")
        self.assertFalse(out["sess_live"])            # deregistered
        self.assertEqual(out["leaked"], [])           # no turn thread leaked
        self.assertTrue(out["ev_terminal"])           # session/events on it reports terminal

class MutationInterceptionProofTestPart1:
    def test_production_missing_or_raising_guard_setter_denies(self) -> None:
        out = self.drive(
            "class MissingGuard:\n"
            "    def bind_session(self,_sid): pass\n"
            "    def bind_model_io(self,_store,_run): pass\n"
            "    def on_approval(self,_cb): pass\n"
            "    def set_approval_broker(self,_cb): pass\n"
            "    def kill(self): return {'status':'OK','killed':True}\n"
            "class RaisingGuard(MissingGuard):\n"
            "    def set_mutation_guard(self,_cb): raise RuntimeError('no interception')\n"
            "sup=Supervisor(); sup.boot(); sup._build_driven_adapter=lambda *_a,**_k: MissingGuard()\n"
            "missing=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one'}})\n"
            "sup._build_driven_adapter=lambda *_a,**_k: RaisingGuard()\n"
            "raising=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'two'}})\n"
            "sup.shutdown(); out={'missing':missing,'raising':raising}\n"
        )
        self.assertEqual(out["missing"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(out["raising"]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")

class ApprovalBrokerBindingProofTestPart1:
    def test_production_missing_or_raising_broker_setter_denies(self) -> None:
        out = self.drive(
            "class MissingBroker:\n"
            "    def bind_session(self,_sid): pass\n"
            "    def bind_model_io(self,_store,_run): pass\n"
            "    def on_approval(self,_cb): pass\n"
            "    def set_mutation_guard(self,_cb): pass\n"
            "    def kill(self): return {'status':'OK','killed':True}\n"
            "class RaisingBroker(MissingBroker):\n"
            "    def set_approval_broker(self,_cb): raise RuntimeError('no broker')\n"
            "sup=Supervisor(); sup.boot(); sup._build_driven_adapter=lambda *_a,**_k: MissingBroker()\n"
            "missing=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'one'}})\n"
            "sup._build_driven_adapter=lambda *_a,**_k: RaisingBroker()\n"
            "raising=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':'two'}})\n"
            "sup.shutdown(); out={'missing':missing,'raising':raising}\n"
        )
        for result in (out["missing"], out["raising"]):
            self.assertEqual(result["status"], "DENIED")
            self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
            self.assertIn("approval broker", result["required_action"])

class LoopbackTokenTestPart1:
    def test_session_start_over_loopback_bad_token_refused(self) -> None:
        # Drive the REAL loopback transport (not the in-process handler) with a WRONG token: the server
        # refuses DENIED_LOOPBACK_AUTH before the handler sees session/start.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components.orchestration import loopback\n"
            "bad = loopback.send_request(sup.repo_root, sup.runtime_dir,\n"
            "    {'op': 'session/start', 'token': 'WRONG', 'args': {'engine': 'local_llm', 'prompt': 'x'}}, timeout=3)\n"
            "good = loopback.send_request(sup.repo_root, sup.runtime_dir,\n"
            "    {'op': 'ping', 'token': sup.token, 'args': {}}, timeout=3)\n"
            "sup.shutdown()\n"
            "out = {'bad': bad, 'good': good}\n"
        )
        self.assertEqual(out["bad"]["code"], "DENIED_LOOPBACK_AUTH")
        self.assertEqual(out["good"]["status"], "OK")

class ShutdownOpenTurnTestPart1:
    def test_shutdown_finalizes_an_open_driven_turn(self) -> None:
        # A turn parked on an approval; shutdown() denies the waiter, kills the adapter, joins, and
        # force-finalizes the non-terminal run. After shutdown the run is terminal (never left dangling).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "prov = scripted_provider([tool_reply('echo', path='x'), final_reply('unreached')])\n"
            "install_factory(sup, prov, engine=make_engine(), tools=echo_tools())\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go', 'approval_timeout': 30.0}})\n"
            "rid = start['agent_run_id']\n"
            "corr = wait_open_approval(sup, rid)\n"  # the ask surfaced
            "parked = wait_waiter_parked(sup, rid, corr)\n"  # the turn is parked on the ask
            "sup.shutdown()\n"  # teardown-with-open-turn
            "state = sup._safe_reduce(rid)\n"
            "out = {'corr_seen': bool(corr), 'parked': parked, 'terminal': state['terminal'], 'terminal_state': state['terminal_state']}\n"
        )
        self.assertTrue(out["corr_seen"])
        self.assertTrue(out["parked"])
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "failure")  # canceled by the shutdown force-finalize
