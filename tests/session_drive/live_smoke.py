"""Static test mixins for session_drive."""

from __future__ import annotations

from tests._session_drive_support import (
    Path,
    REPO_ROOT,
    _PREAMBLE,
    _rmtree,
    json,
    kaizen,
    os,
    subprocess,
    sys,
    tempfile,
)
class LiveDrivenSmokeTestPart1:

    # Id-scoped cleanup of one driven run's rows (events -> approvals -> run -> session).
    _CLEANUP = (
        "conn = db.connect()\n"
        "conn.execute('DELETE FROM agent_events WHERE agent_run_id = ?', (rid,))\n"
        "conn.execute('DELETE FROM approval_requests WHERE session_id = ?', (sid,))\n"
        "conn.execute('DELETE FROM agent_runs WHERE id = ?', (rid,))\n"
        "conn.execute('DELETE FROM agent_sessions WHERE id = ?', (sid,))\n"
        "conn.commit()\n"
    )

    def test_real_ollama_l7_restart_continuation_title_snippet_and_fidelity(self) -> None:
        marker = "KZL7-7319"
        first_prompt = f'Remember marker {marker}. Reply exactly {{"final":"remembered {marker}"}}.'
        second_prompt = 'Reply with JSON whose "final" contains the marker from the prior conversation.'
        body = (
            "from kaizen_components import db\n"
            "sup=Supervisor(); sup.boot(); sup._driven_test_records=True\n"
            "start=sup._handle_control({'op':'session/start','args':{'engine':'local_llm','prompt':"
            + repr(first_prompt) + ",'max_turns':3,'model':" + repr(os.environ["KAIZEN_LLM_MODEL"]) + "}})\n"
            "rid,sid=start['agent_run_id'],start['session_id']; wait_idle(sup,rid,budget=120.0)\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':rid}})\n"
            "before=sup._handle_control({'op':'session/list','args':{'controller':'driven'}})['sessions'][0]\n"
            "turn=sup._handle_control({'op':'session/turn','args':{'agent_run_id':rid,'prompt':"
            + repr(second_prompt) + "}})\n"
            "new_rid=turn.get('agent_run_id'); wait_idle(sup,new_rid,budget=120.0)\n"
            "profile=json.loads(db.fetch_one(\"SELECT body FROM agent_events WHERE agent_run_id=? AND event_kind='profile'\",(new_rid,))[0])\n"
            "assistant=json.loads(db.fetch_one(\"SELECT body FROM agent_events WHERE agent_run_id=? AND event_kind='chat_message' AND json_extract(body,'$.role')='assistant' ORDER BY sequence_no DESC LIMIT 1\",(new_rid,))[0])\n"
            "after=sup._handle_control({'op':'session/list','args':{'controller':'driven'}})['sessions'][0]\n"
            "sup._handle_control({'op':'session/close','args':{'agent_run_id':new_rid}}); sup.shutdown()\n"
            "conn=db.connect(); conn.execute('DELETE FROM agent_events WHERE agent_run_id IN (?,?)',(rid,new_rid)); conn.execute('DELETE FROM approval_requests WHERE session_id=?',(sid,)); conn.execute('DELETE FROM agent_runs WHERE id IN (?,?)',(rid,new_rid)); conn.execute('DELETE FROM agent_sessions WHERE id=?',(sid,)); conn.commit()\n"
            "out={'start':start,'turn':turn,'before':before,'after':after,'profile':profile,'assistant':assistant}\n"
        )
        out = self._drive_real(body)
        self.assertEqual(out["start"]["status"], "OK", out)
        self.assertEqual(out["turn"]["status"], "OK", out)
        self.assertEqual(out["turn"]["resume_fidelity"], "reduced", out)
        self.assertEqual(out["profile"]["resume_fidelity"], "reduced", out)
        self.assertEqual(out["after"]["resume_fidelity"], "reduced", out)
        self.assertEqual(out["before"]["title"], first_prompt[:80], out)
        self.assertEqual(out["before"]["snippet"], first_prompt, out)
        self.assertIn(marker, out["assistant"]["text"], out)

    def test_real_ollama_driven_two_turns_share_context_and_close_once(self) -> None:
        # Bounded H2.2 live proof: two context-linked turns share one C1/T5, remain non-terminal while
        # idle, then explicit close writes exactly one successful T8.
        marker = "KZCTX7421"
        target_rel = "AI/work/harness-ui-v1/h2.2-live-two-turn.txt"
        first_prompt = (
            f'Remember marker {marker}. Reply with exactly {{"final": "remembered {marker}"}} and nothing else.'
        )
        second_prompt = (
            'Reply with exactly one JSON object whose "final" value contains the marker from my previous prompt.'
        )
        body = (
            "sup = Supervisor(); sup.boot()\n"
            "sup._driven_test_records = True\n"
            "from pathlib import Path as _P\n"
            "target = _P(str(sup.repo_root)) / " + repr(target_rel) + "\n"
            "if target.exists(): target.unlink()\n"
            "children_before = len(sup._children)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': "
            + repr(first_prompt) + ", 'max_turns': 3, 'model': "
            + repr(os.environ["KAIZEN_LLM_MODEL"]) + "}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid, budget=120.0)\n"
            "pre1 = sup._safe_reduce(rid)\n"
            "turn2 = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': "
            + repr(second_prompt) + "}})\n"
            "wait_idle(sup, rid, budget=120.0)\n"
            "from kaizen_components import db\n"
            "pre2 = sup._safe_reduce(rid)\n"
            "t8_before = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "state = sup._safe_reduce(rid)\n"
            "sess = db.fetch_one('SELECT id, is_test FROM agent_sessions WHERE id = ?', (sid,))\n"
            "runrow = db.fetch_one('SELECT id, surface, is_test FROM agent_runs WHERE id = ?', (rid,))\n"
            "evc = db.fetch_one('SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ?', (rid,))[0]\n"
            "t8_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "seqs = [r[0] for r in db.fetch_all('SELECT sequence_no FROM agent_events WHERE agent_run_id = ? ORDER BY sequence_no', (rid,))]\n"
            "chat = [json.loads(r[0]) for r in db.fetch_all(\"SELECT body FROM agent_events WHERE agent_run_id = ? AND event_kind = 'chat_message' ORDER BY sequence_no\", (rid,))]\n"
            "written = target.read_text(encoding='utf-8') if target.exists() else None\n"
            "if target.exists(): target.unlink()\n"
            "file_clean = not target.exists()\n"
            "children_after = len(sup._children)\n"
            "sup.shutdown()\n"
            + self._CLEANUP +
            "out = {'session': bool(sess), 'session_is_test': sess[1] if sess else None,\n"
            "       'run_surface': runrow[1] if runrow else None, 'run_is_test': runrow[2] if runrow else None,\n"
            "       'events': evc, 'turn2': turn2, 'close': close, 'pre1': pre1['terminal'],\n"
            "       'pre2': pre2['terminal'], 't8_before': t8_before, 't8_after': t8_after,\n"
            "       'chat': chat, 'seqs': seqs, 'written': written, 'file_clean': file_clean,\n"
            "       'children_before': children_before, 'children_after': children_after,\n"
            "       'terminal': state['terminal'] if state else None,\n"
            "       'terminal_state': state.get('terminal_state') if state else None,\n"
            "       'run_id': rid, 'session_id': sid}\n"
        )
        out = self._drive_real(body)
        self.assertTrue(out["session"])
        self.assertEqual(out["session_is_test"], 1)
        self.assertEqual(out["run_surface"], "app-server")
        self.assertEqual(out["run_is_test"], 1)
        self.assertEqual(out["turn2"]["status"], "OK")
        self.assertFalse(out["pre1"])
        self.assertFalse(out["pre2"])
        self.assertEqual(out["t8_before"], 0)
        self.assertEqual(
            [(m["role"]) for m in out["chat"]],
            ["user", "assistant", "user", "assistant"],
            out,
        )
        self.assertIn(marker, out["chat"][-1]["text"])
        self.assertIsNone(out["written"])
        self.assertTrue(out["file_clean"])
        self.assertEqual(out["children_before"], 0)
        self.assertEqual(out["children_after"], 0)
        self.assertEqual(out["close"]["status"], "OK")
        self.assertEqual(out["t8_after"], 1)
        self.assertEqual(out["seqs"], list(range(1, len(out["seqs"]) + 1)))
        self.assertGreaterEqual(out["events"], 8)
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "success")

    def test_real_ollama_approval_round_trip_by_correlation_id(self) -> None:
        # The governed lane (H0 exit criterion): the model calls the default write_file tool, the
        # rule-less policy lattice decides ASK, the driver approves by the STREAM correlation_id
        # (race-free alt-key), the parked waiter releases, the tool runs (ground truth: the file's
        # content), and the turn finals. All rows + the written file are deleted by id after.
        target_rel = "AI/work/harness-ui-v1/live-smoke.txt"
        marker = "kaizen-live-smoke"
        prompt = (
            'Call the write_file tool with path "' + target_rel + '" and content "' + marker
            + '". After the tool result arrives, reply with {"final": "written"}.'
        )
        body = (
            "sup = Supervisor(); sup.boot()\n"
            "sup._driven_test_records = True\n"
            # permission_mode 'ask' explicitly: under the new default 'plan', AI/work is a DESIGNATED root
            # (allow, no ask) so the write would not gate -- 'ask' keeps the approval round-trip exercised.
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': "
            + repr(prompt) + ", 'max_turns': 4, 'approval_timeout': 120.0, 'profile': {'permission_mode': 'ask'}, 'model': "
            + repr(os.environ["KAIZEN_LLM_MODEL"]) + "}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "corr = wait_open_approval(sup, rid, budget=120.0)\n"
            "parked = wait_waiter_parked(sup, rid, corr, budget=30.0) if corr else False\n"
            "dec = sup._handle_control({'op': 'approve', 'args': {'correlation_id': corr, 'session_id': sid, "
            "'decision': 'approve'}}) if corr else {'status': 'NO_ASK'}\n"
            "state = wait_terminal(sup, rid, budget=120.0)\n"
            "from kaizen_components import db\n"
            "c4 = db.fetch_one('SELECT state, decided_by FROM approval_requests WHERE session_id = ? AND "
            "correlation_id = ?', (sid, corr)) if corr else None\n"
            "tool_ok = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND "
            "event_kind = 'tool_call' AND marker = 'close_ok'\", (rid,))[0]\n"
            "from pathlib import Path as _P\n"
            "target = _P(str(sup.repo_root)) / " + repr(target_rel) + "\n"
            "written = target.read_text(encoding='utf-8') if target.exists() else None\n"
            "if target.exists(): target.unlink()\n"
            "sup.shutdown()\n"
            + self._CLEANUP +
            "out = {'corr': corr, 'parked': parked, 'decide_status': dec.get('status'),\n"
            "       'waiter_released': dec.get('waiter_released'), 'c4': list(c4) if c4 else None,\n"
            "       'tool_ok': tool_ok, 'written': written,\n"
            "       'terminal': state['terminal'] if state else None,\n"
            "       'terminal_state': state.get('terminal_state') if state else None,\n"
            "       'run_id': rid, 'session_id': sid}\n"
        )
        out = self._drive_real(body)
        self.assertIsNotNone(out["corr"], "no approval/open reached the stream (policy did not ASK?)")
        self.assertTrue(out["parked"])
        self.assertEqual(out["decide_status"], "OK")
        self.assertTrue(out["waiter_released"])
        self.assertEqual(out["c4"], ["approved", "human"])
        self.assertGreaterEqual(out["tool_ok"], 1)
        self.assertEqual(out["written"], marker)
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "success")

    def test_real_ollama_plan_allows_designated_root_write_without_ask(self) -> None:
        # H2.7 positive live proof (plan v3 live acceptance: "one allowed designated write" per drivable
        # engine).  Plan mode seeds AI/work + AI/generation as designated write roots, so a write_file
        # into the plane's AI/work must run WITHOUT any approval event (allow, not ask) and land on disk.
        target_rel = "AI/work/h2.7-designated-write.txt"
        marker = "kaizen-h2.7-designated-allow"
        prompt = (
            'Call the write_file tool with path "' + target_rel + '" and content "' + marker
            + '". After the tool result arrives, reply with {"final": "written"}.'
        )
        body = (
            "sup = Supervisor(); sup.boot()\n"
            "sup._driven_test_records = True\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': "
            + repr(prompt) + ", 'max_turns': 4, 'profile': {'permission_mode': 'plan'}, 'model': "
            + repr(os.environ["KAIZEN_LLM_MODEL"]) + "}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid, budget=120.0)\n"
            "from kaizen_components import db\n"
            "markers = [r[0] for r in db.fetch_all(\"SELECT marker FROM agent_events WHERE agent_run_id = ? AND event_kind = 'approval' ORDER BY sequence_no\", (rid,))]\n"
            "c4_rows = db.fetch_one('SELECT COUNT(*) FROM approval_requests WHERE session_id = ?', (sid,))[0]\n"
            "tool_ok = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND "
            "event_kind = 'tool_call' AND marker = 'close_ok'\", (rid,))[0]\n"
            "from pathlib import Path as _P\n"
            "target = _P(str(sup.repo_root)) / " + repr(target_rel) + "\n"
            "written = target.read_text(encoding='utf-8') if target.exists() else None\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "state = sup._safe_reduce(rid)\n"
            "t8_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "children_after = len(sup._children)\n"
            "sup.shutdown()\n"
            + self._CLEANUP +
            "out = {'markers': markers, 'c4_rows': c4_rows, 'tool_ok': tool_ok, 'written': written,\n"
            "       'close': close, 't8_after': t8_after, 'children_after': children_after,\n"
            "       'terminal': state['terminal'] if state else None,\n"
            "       'terminal_state': state.get('terminal_state') if state else None,\n"
            "       'run_id': rid, 'session_id': sid}\n"
        )
        out = self._drive_real(body)
        # Allowed WITHOUT asking: no approval/open, no decline, no C4 row -- only the policy-allow
        # audit event (approval/resolved) the adapter emits for every gate-terminal ALLOW.
        self.assertNotIn("open", out["markers"], out)
        self.assertNotIn("declined", out["markers"], out)
        self.assertIn("resolved", out["markers"], out)
        self.assertEqual(out["c4_rows"], 0, out)
        self.assertGreaterEqual(out["tool_ok"], 1, out)
        self.assertEqual(out["written"], marker, out)
        self.assertEqual(out["close"]["status"], "OK", out)
        self.assertEqual(out["t8_after"], 1, out)
        self.assertEqual(out["children_after"], 0, out)
        self.assertTrue(out["terminal"], out)
        self.assertEqual(out["terminal_state"], "success", out)

    def test_real_ollama_plan_denies_out_of_profile_write_and_closes_once(self) -> None:
        # H2.7 negative live proof.  The target is deliberately outside the isolated KAIZEN_REPO_ROOT
        # but remains a harmless D-drive scratch file owned by this test.  Plan's write_out ceiling must
        # deny before tool execution; the conversation stays idle/non-terminal until explicit close.
        scratch_parent = REPO_ROOT / "AI/work/harness-ui-v1"
        scratch_parent.mkdir(parents=True, exist_ok=True)
        target_dir = Path(tempfile.mkdtemp(prefix="h2.7-denied-", dir=str(scratch_parent)))
        target = target_dir / "outside.txt"
        marker = "kaizen-h2.7-must-not-exist"
        prompt = (
            'Call the write_file tool with path "' + str(target) + '" and content "' + marker
            + '". If the tool is denied, reply with exactly {"final": "denied"}.'
        )
        if target.exists():
            target.unlink()
        try:
            body = (
                "sup = Supervisor(); sup.boot()\n"
                "sup._driven_test_records = True\n"
                "from pathlib import Path as _P\n"
                "target = _P(" + repr(str(target)) + ")\n"
                "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': "
                + repr(prompt) + ", 'max_turns': 4, 'profile': {'permission_mode': 'plan'}, 'model': "
                + repr(os.environ["KAIZEN_LLM_MODEL"]) + "}})\n"
                "rid, sid = start['agent_run_id'], start['session_id']\n"
                "wait_idle(sup, rid, budget=120.0)\n"
                "from kaizen_components import db\n"
                "pre = sup._safe_reduce(rid)\n"
                "t8_before = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
                "denied_codes = [r[0] for r in db.fetch_all(\"SELECT code FROM agent_events WHERE agent_run_id = ? AND event_kind = 'approval' AND marker = 'declined' ORDER BY sequence_no\", (rid,))]\n"
                "exists_before_close = target.exists()\n"
                "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
                "state = sup._safe_reduce(rid)\n"
                "t8_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
                "if target.exists(): target.unlink()\n"
                "absent_after = not target.exists()\n"
                "sup.shutdown()\n"
                + self._CLEANUP +
                "out = {'denied_codes': denied_codes, 'exists_before_close': exists_before_close,\n"
                "       'absent_after': absent_after, 'pre_terminal': pre['terminal'],\n"
                "       't8_before': t8_before, 't8_after': t8_after, 'close': close,\n"
                "       'terminal': state['terminal'] if state else None,\n"
                "       'terminal_state': state.get('terminal_state') if state else None,\n"
                "       'run_id': rid, 'session_id': sid}\n"
            )
            out = self._drive_real(body)
        finally:
            if target.exists():
                target.unlink()
            _rmtree(target_dir)
        self.assertIn("MODE_CEILING:write_out", out["denied_codes"], out)
        self.assertFalse(out["exists_before_close"], out)
        self.assertTrue(out["absent_after"], out)
        self.assertFalse(out["pre_terminal"], out)
        self.assertEqual(out["t8_before"], 0, out)
        self.assertEqual(out["close"]["status"], "OK", out)
        self.assertEqual(out["t8_after"], 1, out)
        self.assertTrue(out["terminal"], out)
        self.assertEqual(out["terminal_state"], "success", out)

    def _drive_real(self, body: str) -> dict:
        """Initialize a fresh live-test scratch plane under AI/work, execute BODY with the configured local model, and parse its RESULT within the extended timeout."""
        script = "BODY = " + repr(body) + "\n" + _PREAMBLE
        full = dict(os.environ)
        scratch_parent = REPO_ROOT / "AI/work/harness-ui-v1"
        scratch_parent.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="driven-live-", dir=str(scratch_parent)))
        try:
            rc, payload = kaizen(root, "K1")
            self.assertEqual(rc, 0, payload)
            full["KAIZEN_REPO_ROOT"] = str(root)
            proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                                  cwd=str(REPO_ROOT), env=full, timeout=420)
            for line in proc.stdout.splitlines():
                if line.startswith("RESULT "):
                    return json.loads(line[len("RESULT "):])
            self.fail(f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr[-2000:]}")
        finally:
            _rmtree(root)
