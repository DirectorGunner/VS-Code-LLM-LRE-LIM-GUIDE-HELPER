"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    Path,
    REPO_ROOT,
    argparse,
    json,
    mock,
    supervisor_module,
    tempfile,
    threading,
)
from tests._fixture_isolation import inherited_test_root
class SessionCliHelpTestPart1:
    def test_json_flag_survives_supported_subcommand_positions(self) -> None:
        from kaizen_components.orchestration.daemon_cli import build_daemon_parser

        parser = build_daemon_parser()
        for argv in (["status", "--json"], ["session", "--json", "capabilities"],
                     ["session", "capabilities", "--json"]):
            with self.subTest(argv=argv):
                self.assertTrue(parser.parse_args(argv).json)

    def test_session_help_exposes_turn_and_close(self) -> None:
        from kaizen_components.orchestration.daemon_cli import build_daemon_parser

        parser = build_daemon_parser()
        daemon_choices = next(
            action.choices for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        session_parser = daemon_choices["session"]
        session_choices = next(
            action.choices for action in session_parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        expected = {"capabilities", "start", "turn", "close", "list", "events", "steer", "interrupt", "kill"}
        self.assertTrue(expected <= set(session_choices))
        help_text = session_parser.format_help()
        self.assertIn("turn", help_text)
        self.assertIn("close", help_text)

    def test_hooks_provider_parser_defaults_choices_and_neutral_help(self) -> None:
        from kaizen_components.orchestration.daemon_cli import build_daemon_parser

        parser = build_daemon_parser()
        for command in ("install", "verify", "remove"):
            with self.subTest(command=command, provider="default"):
                self.assertEqual(parser.parse_args(["hooks", command]).provider, "claude")
            with self.subTest(command=command, provider="codex"):
                self.assertEqual(parser.parse_args(["hooks", command, "--provider", "codex"]).provider, "codex")
        with self.assertRaises(SystemExit) as invalid:
            parser.parse_args(["hooks", "verify", "--provider", "unknown"])
        self.assertEqual(invalid.exception.code, 2)

        daemon_choices = next(
            action.choices for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        hooks_parser = daemon_choices["hooks"]
        hooks_choices = next(
            action.choices for action in hooks_parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        help_text = parser.format_help() + hooks_parser.format_help()
        self.assertIn("workspace provider governor", help_text)
        self.assertNotIn("Claude governor", help_text)
        self.assertNotIn(".claude/settings.local.json", help_text)
        self.assertIn("Claude only", hooks_choices["install"].format_help())

    def test_hooks_provider_reaches_each_loopback_wire_without_codex_mode(self) -> None:
        from kaizen_components.orchestration import daemon_cli

        cases = (
            (["hooks", "install", "--json"], "hooks/install", {"provider": "claude", "mode": "hooked-strict"}),
            (["hooks", "install", "--provider", "claude", "--mode", "hooked-observe", "--json"],
             "hooks/install", {"provider": "claude", "mode": "hooked-observe"}),
            (["hooks", "install", "--provider", "codex", "--json"], "hooks/install", {"provider": "codex"}),
            (["hooks", "verify", "--json"], "hooks/verify", {"provider": "claude"}),
            (["hooks", "verify", "--provider", "codex", "--json"], "hooks/verify", {"provider": "codex"}),
            (["hooks", "remove", "--json"], "hooks/remove", {"provider": "claude"}),
            (["hooks", "remove", "--provider", "codex", "--json"], "hooks/remove", {"provider": "codex"}),
        )
        for argv, op, control_args in cases:
            with self.subTest(argv=argv), mock.patch.object(
                supervisor_module, "send_control", return_value={"status": "OK"},
            ) as send, mock.patch.object(daemon_cli, "emit", return_value=0):
                self.assertEqual(daemon_cli.daemon_main(argv), 0)
                send.assert_called_once_with(op=op, args=control_args)

        for mode in ("hooked-strict", "hooked-observe"):
            with self.subTest(provider="codex", rejected_mode=mode), mock.patch.object(
                supervisor_module, "send_control",
            ) as send, mock.patch.object(daemon_cli, "emit_error", return_value=2) as emit_error:
                rc = daemon_cli.daemon_main([
                    "hooks", "install", "--provider", "codex", "--mode", mode, "--json",
                ])
                self.assertEqual(rc, 2)
                send.assert_not_called()
                self.assertEqual(emit_error.call_args.args[0]["code"], "DENIED_HOOK_MODE_PROVIDER_INVALID")

    def test_approve_answers_file_reaches_the_exact_loopback_wire(self) -> None:
        from kaizen_components.orchestration import daemon_cli

        work = inherited_test_root()
        with tempfile.TemporaryDirectory(prefix="daemon-answers-", dir=work) as raw:
            answers = Path(raw) / "answers.json"
            answers.write_text(json.dumps({"reason": "  exact answer  "}), encoding="utf-8")
            with mock.patch.object(
                supervisor_module, "send_control", return_value={"status": "OK"},
            ) as send, mock.patch.object(daemon_cli, "emit", return_value=0):
                rc = daemon_cli.daemon_main([
                    "approve", "--correlation-id", "corr-1", "--session", "session-1",
                    "--decision", "approve", "--answers-json-file", str(answers), "--json",
                ])
            self.assertEqual(rc, 0)
            send.assert_called_once_with(op="approve", args={
                "decision": "approve",
                "correlation_id": "corr-1",
                "session_id": "session-1",
                "answers": {"reason": "  exact answer  "},
            })

    def test_approve_answers_file_rejects_non_utf8_non_object_and_oversize_before_loopback(self) -> None:
        from kaizen_components.orchestration import daemon_cli

        work = inherited_test_root()
        with tempfile.TemporaryDirectory(prefix="daemon-answers-invalid-", dir=work) as raw:
            root = Path(raw)
            cases = {
                "non-utf8": b"{\xff}",
                "non-object": b"[]",
                "invalid-json": b"{",
                "oversize": b"{" + b" " * (256 * 1024) + b"}",
            }
            for name, payload in cases.items():
                with self.subTest(name=name):
                    path = root / f"{name}.json"
                    path.write_bytes(payload)
                    with mock.patch.object(supervisor_module, "send_control") as send, mock.patch.object(
                        daemon_cli, "emit_error", return_value=2,
                    ) as emit_error:
                        rc = daemon_cli.daemon_main([
                            "approve", "--approval-id", "approval-1", "--decision", "approve",
                            "--answers-json-file", str(path), "--json",
                        ])
                    self.assertEqual(rc, 2)
                    send.assert_not_called()
                    self.assertEqual(emit_error.call_args.args[0]["code"], "DENIED_USER_INPUT_ANSWERS_INVALID")

class DrivenIdleOrphanSweepTestPart1:

    def test_swept_leg_finalizes_once_and_conversation_resumes_as_new_leg(self) -> None:
        out = self.drive(
            "import os\n"
            "from pathlib import Path\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration import supervisor as S\n"
            "repo=Path(os.environ['KAIZEN_REPO_ROOT']).resolve()\n"
            "for rel in ('AI/work','AI/generation'): (repo/rel).mkdir(parents=True)\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('one')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'model': 'fixture-model', 'prompt': 'first'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"  # turn completes to idle -- NO close, so the run stays non-terminal
            "idle_state = sup._safe_reduce(rid)\n"
            "fin_before = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "# Owner death: rewrite the run's ownership entry to a dead pid + foreign nonce (ledger #10\n"
            "# demands nonce inequality AND a dead pid before a sweep may fire).\n"
            "registry = json.loads(S.OWNERSHIP_FILE.read_text(encoding='utf-8'))\n"
            "registry[rid] = {'pid': 999999, 'nonce': 'deadnonce000'}\n"
            "S.OWNERSHIP_FILE.write_text(json.dumps(registry), encoding='utf-8')\n"
            "# A FRESH Supervisor (new nonce) runs the boot sweep directly. orphan_sweep (not boot) so no\n"
            "# single-instance claim collides with the still-live first daemon holding the pidfile.\n"
            "sweeper = Supervisor()\n"
            "install_factory(sweeper, scripted_provider([final_reply('resumed-two')]))\n"
            "swept = sweeper.orphan_sweep()\n"
            "swept_again = sweeper.orphan_sweep()\n"  # idempotent: the now-terminal run is not re-finalized
            "state = sweeper._safe_reduce(rid)\n"
            "fin_after = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "open_c4 = db.fetch_one(\"SELECT COUNT(*) FROM approval_requests WHERE session_id = ? AND state = 'open'\", (sid,))[0]\n"
            "ev = sweeper._handle_control({'op': 'session/events', 'args': {'agent_run_id': rid, 'since': 0}})\n"
            "snap_row = db.fetch_one('SELECT policy_snapshot, state FROM agent_sessions WHERE id = ?', (sid,))\n"
            "live_before_turn = len(sweeper._driven)\n"
            "resumable_before = sweeper._handle_control({'op': 'session/list', 'args': {'controller': 'driven'}})['sessions'][0]['resumable']\n"
            "# CONTINUATION: the same turn that previously refused now rehydrates a new linked leg.\n"
            "turn = sweeper._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'again'}})\n"
            "new_rid = turn.get('agent_run_id')\n"
            "wait_idle(sweeper, new_rid)\n"
            "adapter = sweeper._driven[new_rid].adapter\n"
            "seeded = [dict(m) for m in adapter.conversation_history]\n"
            "from kaizen_components.orchestration import policy as _pol\n"
            "rehydrated = _pol.snapshot_from_json(snap_row[0])\n"
            "snap_roots = sorted(rehydrated.designated_write_roots)\n"
            "chat = [json.loads(r[0]) for r in db.fetch_all(\"SELECT e.body FROM agent_events e \"\n"
            "    \"JOIN agent_runs r ON e.agent_run_id = r.id WHERE r.session_id = ? \"\n"
            "    \"AND e.event_kind = 'chat_message' ORDER BY r.created_at, r.id, e.sequence_no\", (sid,))]\n"
            "runs = [r[0] for r in db.fetch_all('SELECT id FROM agent_runs WHERE session_id = ? ORDER BY created_at, id', (sid,))]\n"
            "# The OLD leg is no longer the latest: turning it again refuses terminal (no forking).\n"
            "old_turn = sweeper._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'fork'}})\n"
            "close = sweeper._handle_control({'op': 'session/close', 'args': {'agent_run_id': new_rid}})\n"
            "resumable_after = sweeper._handle_control({'op': 'session/list', 'args': {'controller': 'driven'}})['sessions'][0]['resumable']\n"
            "new_state = sweeper._safe_reduce(new_rid)\n"
            "old_fin_final = db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'finalization'\", (rid,))[0]\n"
            "sup.shutdown()\n"
            "sweeper.shutdown()\n"
            "out = {'idle_terminal': idle_state['terminal'], 'fin_before': fin_before,\n"
            "       'swept': swept, 'swept_again': swept_again,\n"
            "       'terminal': state['terminal'], 'terminal_state': state['terminal_state'],\n"
            "       'open_children': state['open_children'], 'unresolved_approvals': state['unresolved_approvals'],\n"
            "       'fin_after': fin_after, 'open_c4': open_c4,\n"
            "       'ev_terminal': ev['terminal'], 'ev_seqs': [e['sequence_no'] for e in ev['events']],\n"
            "       'session_state': snap_row[1], 'live_before_turn': live_before_turn,\n"
            "       'turn': {k: turn.get(k) for k in ('status', 'code', 'agent_run_id', 'resumed_from', 'profile_hash')},\n"
            "       'start_hash': start['profile_hash'], 'seeded': seeded, 'snap_roots': snap_roots,\n"
            "       'snap_hash': rehydrated.profile_hash,\n"
            "       'chat': [(m['role'], m['text']) for m in chat], 'runs': runs, 'rid': rid,\n"
            "       'resumable_before': resumable_before, 'resumable_after': resumable_after,\n"
            "       'old_turn_code': old_turn.get('code'), 'close': close.get('status'),\n"
            "       'new_terminal_state': new_state.get('terminal_state') if new_state else None,\n"
            "       'old_fin_final': old_fin_final}\n"
        )
        # The turn reached idle without terminalizing: the sweep has a genuine non-terminal driven run.
        self.assertFalse(out["idle_terminal"])
        self.assertEqual(out["fin_before"], 0)
        # EXACTLY the one run swept, once; the second sweep is a no-op (run already terminal).
        self.assertEqual(len(out["swept"]["finalized"]), 1)
        self.assertEqual(out["swept"]["scanned"], 1)
        self.assertEqual(out["swept_again"]["finalized"], [])
        # Terminal + canceled (a non-success finalize reduces to terminal_state 'failure'); NO double T8.
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "failure")
        self.assertEqual(out["fin_after"], 1)
        self.assertEqual(out["open_children"], [])
        self.assertEqual(out["unresolved_approvals"], [])
        self.assertEqual(out["open_c4"], 0)
        # The swept leg stays replayable read-only, gapless from 1; the C1 envelope stays OPEN.
        self.assertTrue(out["ev_terminal"])
        self.assertEqual(out["ev_seqs"], list(range(1, len(out["ev_seqs"]) + 1)))
        self.assertEqual(out["session_state"], "open")
        self.assertEqual(out["live_before_turn"], 0)
        # session/list carries the AUTHORITATIVE continuation verdict: true for the swept conversation
        # AND still true after an explicit close (owner 2026-07-11: no conversation dead-ends -- a
        # closed conversation continues on the next send as another linked leg).
        self.assertTrue(out["resumable_before"])
        self.assertTrue(out["resumable_after"])
        # CONTINUATION: the turn resumed as a NEW linked leg under the SAME C1 + profile hash.
        self.assertEqual(out["turn"]["status"], "OK", out["turn"])
        self.assertEqual(out["turn"]["resumed_from"], out["rid"])
        self.assertNotEqual(out["turn"]["agent_run_id"], out["rid"])
        self.assertEqual(out["turn"]["profile_hash"], out["start_hash"])
        # Restart continuation is one bounded fixed frame followed by the new durable answer; the local
        # adapter is never seeded with an unbounded historical message array.
        self.assertEqual(len(out["seeded"]), 2)
        self.assertEqual(out["seeded"][0]["role"], "user")
        self.assertIn("KAIZEN_DURABLE_HISTORY_V1", out["seeded"][0]["content"])
        self.assertIn('"role":"user","text":"first"', out["seeded"][0]["content"])
        self.assertIn('"role":"assistant","text":"one"', out["seeded"][0]["content"])
        self.assertTrue(out["seeded"][0]["content"].endswith("again"))
        self.assertEqual(out["seeded"][1], {"role": "assistant", "content": "resumed-two"})
        # The C1 stored a complete, verbatim-rehydratable snapshot: plan roots materialized, hash
        # identity intact (the factory test seam deliberately runs its own engine; the REAL local and
        # vendor paths build from this snapshot via PolicyEngine.from_snapshot -- round-trip fidelity is
        # unit-locked by SnapshotSerializationTest).
        self.assertEqual(len(out["snap_roots"]), 2)
        self.assertEqual(out["snap_hash"], out["start_hash"])
        # One continuous durable transcript across both legs; exactly two linked runs, oldest first.
        self.assertEqual(
            out["chat"],
            [["user", "first"], ["assistant", "one"], ["user", "again"], ["assistant", "resumed-two"]],
        )
        self.assertEqual(len(out["runs"]), 2)
        self.assertEqual(out["runs"][0], out["rid"])
        # No forking an old leg; explicit close ends the conversation with one success T8 on the new leg
        # while the swept leg keeps exactly its single canceled T8.
        self.assertEqual(out["old_turn_code"], "DENIED_SESSION_TERMINAL")
        self.assertEqual(out["close"], "OK")
        self.assertEqual(out["new_terminal_state"], "success")
        self.assertEqual(out["old_fin_final"], 1)

class ClaudeContinuationAuthorityTestPart1:
    def test_only_committed_d15_payloads_seed_claude_and_bind_ordered_revision_ids(self) -> None:
        supervisor = supervisor_module.Supervisor.__new__(supervisor_module.Supervisor)
        rows = [
            (
                "mio-user",
                "run-initial",
                "outbound",
                "user_message",
                json.dumps({"prompt": "durable user", "contexts": [], "images": []}).encode(),
                json.dumps({"source_revision_id": "mio-revision"}),
                json.dumps({"effective": {}}),
            ),
            (
                "mio-system",
                "run-initial",
                "inbound",
                "sdk_message",
                json.dumps({"type": "system", "subtype": "init"}).encode(),
                "{}",
                json.dumps({"effective": {}}),
            ),
            (
                "mio-result",
                "run-initial",
                "inbound",
                "sdk_message",
                json.dumps({"type": "result", "result": "durable assistant"}).encode(),
                "{}",
                json.dumps({"effective": {}}),
            ),
        ]
        with mock.patch("kaizen_components.db.fetch_all", return_value=rows) as fetch:
            history = supervisor._driven_continuation_history("session-1", "claude")
        query = fetch.call_args.args[0]
        self.assertIn("m.delivery_state = 'committed'", query)
        self.assertNotIn("chat_message", query)
        self.assertEqual(history.messages, (
            {"role": "user", "text": "durable user"},
            {"role": "assistant", "text": "durable assistant"},
        ))
        self.assertEqual(history.ordered_payload_ids, ("mio-user", "mio-result"))
        self.assertEqual(history.ordered_revision_ids, ("mio-revision",))
        self.assertEqual(history.revision_ids_by_payload, ("mio-revision", None))
        self.assertEqual(history.invalid_message_count, 0)

    def test_only_first_user_in_proven_resumed_run_is_unwrapped(self) -> None:
        supervisor = supervisor_module.Supervisor.__new__(supervisor_module.Supervisor)
        wrapper = (
            "KAIZEN_GOVERNED_CONTEXT_V1\n[]\nEND_KAIZEN_GOVERNED_CONTEXT\n\nUSER_REQUEST\n"
            "KAIZEN_DURABLE_HISTORY_V1\nHISTORY_JSON\n[]\nEND_KAIZEN_DURABLE_HISTORY\n\n"
            "CURRENT_USER_REQUEST\ncurrent request"
        )
        resumed = json.dumps({"resume_fidelity": "reduced"})
        initial = json.dumps({"effective": {}})
        rows = [
            ("mio-literal", "run-initial", "outbound", "user_message", json.dumps({"prompt": wrapper}).encode(), "{}", initial),
            ("mio-resumed", "run-resumed", "outbound", "user_message", json.dumps({"prompt": wrapper}).encode(), "{}", resumed),
            ("mio-steer", "run-resumed", "outbound", "user_message", json.dumps({"prompt": wrapper}).encode(), "{}", resumed),
        ]
        with mock.patch("kaizen_components.db.fetch_all", return_value=rows):
            history = supervisor._driven_continuation_history("session-1", "claude")
        self.assertEqual(history.messages, (
            {"role": "user", "text": wrapper},
            {"role": "user", "text": "current request"},
            {"role": "user", "text": wrapper},
        ))

    def test_manifest_ids_are_sliced_to_the_exact_retained_suffix(self) -> None:
        history = supervisor_module._DurableContinuationHistory(
            messages=(
                {"role": "user", "text": "old"},
                {"role": "assistant", "text": "middle"},
                {"role": "user", "text": "new"},
            ),
            invalid_message_count=0,
            expired_artifacts=(),
            ordered_payload_ids=("mio-old", "mio-middle", "mio-new"),
            ordered_revision_ids=("rev-old", "rev-new"),
            revision_ids_by_payload=("rev-old", None, "rev-new"),
        )
        payload_ids, revision_ids = supervisor_module.Supervisor._retained_context_ids(history, 2)
        self.assertEqual(payload_ids, ("mio-middle", "mio-new"))
        self.assertEqual(revision_ids, ("rev-new",))

class AuditOutputModeTestPart1:
    def setUp(self) -> None:
        from kaizen_components.orchestration.session_drive import DrivenSession

        self.session = DrivenSession("session-audit", "run-audit", object(), "claude", 30.0)
        self.supervisor = supervisor_module.Supervisor.__new__(supervisor_module.Supervisor)
        self.supervisor._driven = {"run-audit": self.session}
        self.supervisor._driven_lock = threading.RLock()
        self.supervisor._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        self.supervisor._model_io_status = {"ready": True}

    def test_mode_is_per_conversation_and_frozen_during_turn(self) -> None:
        enabled = self.supervisor._handle_session_audit_mode({"agent_run_id": "run-audit", "enabled": True})
        self.assertEqual(enabled, {"status": "OK", "agent_run_id": "run-audit", "audit_output": True})
        self.assertTrue(self.session.audit_output)
        with self.session.lock:
            self.session.state = supervisor_module.TURN_RUNNING
        refused = self.supervisor._handle_session_audit_mode({"agent_run_id": "run-audit", "enabled": False})
        self.assertEqual(refused["code"], "DENIED_AUDIT_MODE_TURN_ACTIVE")
        self.assertTrue(self.session.audit_output)

    def test_disabled_gate_passes_original_without_opening_an_approval(self) -> None:
        result = self.supervisor._audit_adapter_approval(self.session, {"invalid": "ignored while disabled"})
        self.assertEqual(result.decision, "approved")
        self.assertIsNone(result.updated_input)
