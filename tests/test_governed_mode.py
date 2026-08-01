"""Governed SAVMI task mode (D-v7-04): engine-written scope, turn ledger, Verify gate, free chat."""

from __future__ import annotations

import unittest

from test_session_drive import _DrivenSubprocess


class GovernedFlowTest(_DrivenSubprocess):
    def test_govern_start_turn_close_gate_and_verified_close(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('one'), final_reply('two')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'first'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"
            "govern = sup._handle_control({'op': 'session/govern', 'args': {'action': 'start', 'agent_run_id': rid,"
            " 'title': 'Governed fixture task', 'scope': 'exercise the governed flow',"
            " 'acceptance_criteria': 'one governed turn recorded and verified'}})\n"
            "task_id = govern.get('task_id')\n"
            "again = sup._handle_control({'op': 'session/govern', 'args': {'action': 'start', 'agent_run_id': rid,"
            " 'title': 'dup', 'acceptance_criteria': 'x'}})\n"
            "turn = sup._handle_control({'op': 'session/turn', 'args': {'agent_run_id': rid, 'prompt': 'second'}})\n"
            "wait_idle(sup, turn.get('agent_run_id') or rid)\n"
            "status = sup._handle_control({'op': 'session/govern', 'args': {'action': 'status',"
            " 'agent_run_id': turn.get('agent_run_id') or rid}})\n"
            "denied_close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': turn.get('agent_run_id') or rid}})\n"
            "closed_task = sup._handle_control({'op': 'session/govern', 'args': {'action': 'close',"
            " 'agent_run_id': turn.get('agent_run_id') or rid, 'conclusion': 'VERIFIED_ACCEPTABLE',"
            " 'summary': 'Governed fixture flow verified.'}})\n"
            "final_close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': turn.get('agent_run_id') or rid}})\n"
            "bindings = db.fetch_one('SELECT task_id FROM agent_sessions WHERE id = ?', (sid,))\n"
            "run_binding = db.fetch_one('SELECT task_id FROM agent_runs WHERE id = ?', (rid,))\n"
            "ledger = db.fetch_all('SELECT title FROM ledger_events WHERE task_id = ? ORDER BY created_at', (task_id,)) if task_id else []\n"
            "task_row = db.fetch_one('SELECT status FROM tasks WHERE id = ?', (task_id,)) if task_id else None\n"
            "verifs = db.fetch_all('SELECT conclusion FROM verification_events WHERE task_id = ?', (task_id,)) if task_id else []\n"
            "sup.shutdown()\n"
            "out = {'govern': govern, 'again': again, 'status': status, 'denied_close': denied_close,\n"
            "       'closed_task': closed_task, 'final_close': final_close, 'bindings': bindings,\n"
            "       'run_binding': run_binding, 'ledger': ledger, 'task_row': task_row, 'verifs': verifs}\n"
        )
        self.assertEqual(out["govern"]["status"], "OK", out["govern"])
        task_id = out["govern"]["task_id"]
        self.assertTrue(task_id.startswith("t_"))
        self.assertEqual(out["again"]["code"], "DENIED_GOVERNED_ALREADY")
        self.assertEqual(out["status"]["governed"], True)
        self.assertEqual(out["status"]["task_id"], task_id)
        self.assertFalse(out["status"]["verified"])
        self.assertEqual(out["denied_close"]["code"], "DENIED_GOVERNED_VERIFICATION_REQUIRED")
        self.assertEqual(out["closed_task"]["status"], "OK", out["closed_task"])
        self.assertEqual(out["closed_task"]["task_status"], "done")
        self.assertEqual(out["final_close"]["status"], "OK", out["final_close"])
        self.assertEqual(out["bindings"], [task_id])
        self.assertEqual(out["run_binding"], [task_id])
        titles = [row[0] for row in out["ledger"]]
        self.assertIn("governed conversation opened", titles)
        self.assertIn("governed turn ok", titles)
        self.assertEqual([row[0] for row in out["verifs"]], ["VERIFIED_ACCEPTABLE"])

    def test_free_chat_is_untouched_and_ungated(self) -> None:
        out = self.drive(
            "from kaizen_components import db\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]))\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi'}})\n"
            "rid, sid = start['agent_run_id'], start['session_id']\n"
            "wait_idle(sup, rid)\n"
            "status = sup._handle_control({'op': 'session/govern', 'args': {'action': 'status', 'agent_run_id': rid}})\n"
            "close = sup._handle_control({'op': 'session/close', 'args': {'agent_run_id': rid}})\n"
            "binding = db.fetch_one('SELECT task_id FROM agent_sessions WHERE id = ?', (sid,))\n"
            "tasks = db.fetch_one('SELECT COUNT(*) FROM tasks')\n"
            "ledger = db.fetch_one('SELECT COUNT(*) FROM ledger_events')\n"
            "sup.shutdown()\n"
            "out = {'status': status, 'close': close, 'binding': binding, 'tasks': tasks, 'ledger': ledger}\n"
        )
        self.assertEqual(out["status"], {"status": "OK", "governed": False,
                                         "agent_run_id": out["status"]["agent_run_id"]})
        self.assertEqual(out["close"]["status"], "OK", out["close"])
        self.assertEqual(out["binding"], [None])
        self.assertEqual(out["tasks"], [0])
        self.assertEqual(out["ledger"], [0])

    def test_close_action_refused_while_turn_runs(self) -> None:
        out = self.drive(
            "import threading\n"
            "hold = threading.Event()\n"
            "base = scripted_provider([final_reply('slow')])\n"
            "def prov(messages, **opts):\n"
            "    hold.wait(20.0)\n"
            "    return base(messages, **opts)\n"
            "prov.state = base.state\n"
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, prov)\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'go'}})\n"
            "rid = start['agent_run_id']\n"
            "deadline_sess = None\n"
            "import time as _t\n"
            "deadline = _t.monotonic() + 5.0\n"
            "while _t.monotonic() < deadline and deadline_sess is None:\n"
            "    deadline_sess = sup._get_driven(rid); _t.sleep(0.01)\n"
            "govern = sup._handle_control({'op': 'session/govern', 'args': {'action': 'start', 'agent_run_id': rid,"
            " 'title': 'Running-turn fixture', 'acceptance_criteria': 'refusal proven'}})\n"
            "refused = sup._handle_control({'op': 'session/govern', 'args': {'action': 'close', 'agent_run_id': rid,"
            " 'conclusion': 'VERIFIED_ACCEPTABLE', 'summary': 'too early.'}})\n"
            "hold.set()\n"
            "wait_idle(sup, rid)\n"
            "sup.shutdown()\n"
            "out = {'govern': govern, 'refused': refused}\n"
        )
        self.assertEqual(out["govern"]["status"], "OK", out["govern"])
        self.assertEqual(out["refused"]["code"], "DENIED_GOVERNED_TURN_ACTIVE")


if __name__ == "__main__":
    unittest.main()
