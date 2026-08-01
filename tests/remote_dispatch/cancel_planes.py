"""Static test mixins for remote_dispatch."""

from __future__ import annotations

class SupervisorCancelTestPart1:
    def test_cancel_force_finalizes_nonterminal_run(self) -> None:
        # A seeded non-terminal run (T5) with no live child -> cancel force-finalizes it truthfully.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "rid = open_run('cancel me')\n"
            "resp = sup._handle_control({'op': 'cancel', 'args': {'agent_run_id': rid}})\n"
            "from kaizen_components import agent_runs\n"
            "state = agent_runs.agent_run_inspect(SimpleNamespace(agent_run_id=rid))['state']\n"
            "sup.shutdown()\n"
            "out = {'resp': resp, 'terminal': state['terminal'], 'terminal_state': state['terminal_state']}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["resp"]["finalized"])
        self.assertEqual(out["resp"]["conclusion"], "canceled")
        self.assertTrue(out["terminal"])
        self.assertEqual(out["terminal_state"], "failure")  # canceled is a non-success finalize

    def test_cancel_unknown_run_denied(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'cancel', 'args': {'agent_run_id': 'nope'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["code"], "DENIED_AGENT_RUN_NOT_FOUND")

class SupervisorApproveTestPart1:
    def test_approve_decides_c4_row(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "sid = new_session()\n"  # unfenced session
            "aid = new_approval(sid)\n"
            "resp = sup._handle_control({'op': 'approve', 'args': {'approval_id': aid, 'decision': 'approve'}})\n"
            "row = db.fetch_one('SELECT state FROM approval_requests WHERE id = ?', (aid,))\n"
            "sup.shutdown()\n"
            "out = {'resp': resp, 'state': row[0]}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertEqual(out["state"], "approved")

    def test_approve_fenced_session_stale_epoch_refused(self) -> None:
        # The approval's session is fenced to a DIFFERENT node -> the fenced decide refuses
        # DENIED_STALE_FENCE (approval authority binds to the epoch-current controller).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "sid = new_session(owning_node='nSOMEOTHERNODE', node_epoch=3)\n"
            "aid = new_approval(sid)\n"
            "resp = sup._handle_control({'op': 'approve', 'args': {'approval_id': aid, 'decision': 'approve'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["code"], "DENIED_STALE_FENCE")

class SupervisorAttachTestPart1:
    def test_attach_over_loopback_takes_ownership(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "node = sup._fleet.node_id\n"
            "sid = new_session(owning_node='nOLDOWNER0001', node_epoch=2)\n"
            "resp = sup._handle_control({'op': 'attach', 'args': {'session_id': sid, 'expected_owning_node': 'nOLDOWNER0001', 'expected_node_epoch': 2}})\n"
            "row = db.fetch_one('SELECT owning_node, node_epoch FROM agent_sessions WHERE id = ?', (sid,))\n"
            "sup.shutdown()\n"
            "out = {'resp': resp, 'owner': row[0], 'epoch': row[1], 'node': node}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertEqual(out["owner"], out["node"])  # this daemon's node now owns it
        self.assertEqual(out["epoch"], 3)  # 2 + 1

class SupervisorDispatchPollTestPart1:
    def test_poll_with_runner_executes_self_dispatch_end_to_end(self) -> None:
        # A self-targeted dispatch (this node holds the lease + is the target) -> poll with an INJECTED
        # runner accepts/starts/runs/completes it end-to-end (the artifact is the runner's patch text).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components.fleet import coordination, dispatch_remote\n"
            "node = sup._fleet.node_id\n"
            "coordination.claim_coordinator(sup._fleet, summary='c')\n"
            "coordination.grant_lease(sup._fleet, 'p/main', node, summary='g',\n"
            "                         assumed_epoch=coordination.current_coordinator(sup._fleet)['epoch'])\n"
            "req = dispatch_remote.request_dispatch(sup._fleet, target_node=node, task='refactor', scope_key='p/main')\n"
            "did = req['dispatch_id']\n"
            "sup._dispatch_runner = lambda task, workdir: {'artifact_text': 'PATCH for ' + task, 'branch': 'kz/auto'}\n"
            "poll = sup._handle_control({'op': 'dispatch/poll', 'args': {}})\n"
            "reduced = dispatch_remote.current_dispatches(sup._fleet)[did]\n"
            "sup.shutdown()\n"
            "out = {'poll': poll, 'state': reduced['state'], 'artifact': reduced.get('artifact')}\n"
        )
        self.assertEqual(out["poll"]["status"], "OK")
        self.assertEqual(len(out["poll"]["executed"]), 1)
        self.assertEqual(out["poll"]["executed"][0]["state"], "completed")
        self.assertEqual(out["state"], "completed")
        self.assertEqual(out["artifact"]["branch"], "kz/auto")
        self.assertIsNotNone(out["artifact"]["sha"])

    def test_poll_no_runner_fails_truthfully(self) -> None:
        # DEFAULT runner is None -> the executor accepts/starts then fail_dispatch("no runner configured")
        # TRUTHFULLY (never a fabricated completion).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components.fleet import coordination, dispatch_remote\n"
            "node = sup._fleet.node_id\n"
            "coordination.claim_coordinator(sup._fleet, summary='c')\n"
            "coordination.grant_lease(sup._fleet, 'p/main', node, summary='g',\n"
            "                         assumed_epoch=coordination.current_coordinator(sup._fleet)['epoch'])\n"
            "did = dispatch_remote.request_dispatch(sup._fleet, target_node=node, task='t', scope_key='p/main')['dispatch_id']\n"
            "poll = sup._handle_control({'op': 'dispatch/poll', 'args': {}})\n"
            "reduced = dispatch_remote.current_dispatches(sup._fleet)[did]\n"
            "sup.shutdown()\n"
            "out = {'poll': poll, 'state': reduced['state'], 'executed': poll['executed']}\n"
        )
        self.assertEqual(out["state"], "failed")
        self.assertEqual(out["executed"][0]["reason"], "no runner configured")

class TwoPlaneDispatchLabTestPart1:

    def test_second_node_runs_dispatch_and_laptop_approves_apply(self) -> None:
        out = self.plane(
            "import shutil, subprocess, tempfile\n"
            "from pathlib import Path\n"
            "from kaizen_components.fleet import coordination, dispatch_remote, reducers\n"
            "from kaizen_components.fleet.store import FleetStore\n"
            "GIT = shutil.which('git')\n"
            "shared_db = str(Path(os.environ['KAIZEN_REPO_ROOT']) / 'AI' / 'db' / 'shared_fleet.db')\n"
            "nodeA = {'node_id': 'nLAPTOP000001', 'created_at': 't'}\n"
            "nodeB = {'node_id': 'nWORKER000001', 'created_at': 't'}\n"
            "# --- plane A (dispatcher): claim + grant self the lease, then dispatch to B ---\n"
            "sA = FleetStore(db_path=shared_db, node=nodeA)\n"
            "coordination.claim_coordinator(sA, summary='claim')\n"
            "coordination.grant_lease(sA, 'p/main', 'nLAPTOP000001', summary='grant',\n"
            "                         assumed_epoch=coordination.current_coordinator(sA)['epoch'])\n"
            "req = dispatch_remote.request_dispatch(sA, target_node='nWORKER000001', task='refactor', scope_key='p/main')\n"
            "did = req['dispatch_id']\n"
            "sA.close()\n"
            "# --- a scratch git repo B works in; the refactor edits a.txt and returns a real diff ---\n"
            "repoB = tempfile.mkdtemp(prefix='kz-lab-B-')\n"
            "checked_git(GIT, 'init', '-q', repoB)\n"
            "for k, v in (('user.email','t@t'),('user.name','t'),('commit.gpgsign','false')):\n"
            "    checked_git(GIT, '-C', repoB, 'config', k, v)\n"
            "Path(repoB, 'a.txt').write_text('one\\n'); checked_git(GIT, '-C', repoB, 'add', '-A')\n"
            "checked_git(GIT, '-C', repoB, 'commit', '-qm', 'init')\n"
            "Path(repoB, 'a.txt').write_text('one\\ntwo from worker\\n')\n"
            "patch_text = checked_git(GIT, '-C', repoB, 'diff').stdout\n"
            "checked_git(GIT, '-C', repoB, 'checkout', '--', 'a.txt')\n"
            "# --- plane B (target/worker): accept -> start -> complete with the patch metadata ---\n"
            "sB = FleetStore(db_path=shared_db, node=nodeB)\n"
            "dispatch_remote.accept_dispatch(sB, did)\n"
            "dispatch_remote.start_dispatch(sB, did)\n"
            "sha = dispatch_remote.sha256_text(patch_text)\n"
            "dispatch_remote.complete_dispatch(sB, did, artifact_name=did + '.patch', artifact_sha=sha, branch='kz/refactor')\n"
            "b_markers = [e['marker'] for e in sB.coord_events() if e['event_kind'] == 'dispatch']\n"
            "sB.close()\n"
            "# --- plane A reduces: sees completed + artifact; seed the laptop's C4 approval; apply ---\n"
            "sA2 = FleetStore(db_path=shared_db, node=nodeA)\n"
            "reduced = dispatch_remote.current_dispatches(sA2)[did]\n"
            "sid = new_session()\n"
            "aid = new_approval(sid, state='approved')\n"  # the laptop's LOCAL approval gating the apply
            "repoA = tempfile.mkdtemp(prefix='kz-lab-A-')\n"
            "checked_git(GIT, 'init', '-q', repoA)\n"
            "for k, v in (('user.email','t@t'),('user.name','t'),('commit.gpgsign','false')):\n"
            "    checked_git(GIT, '-C', repoA, 'config', k, v)\n"
            "Path(repoA, 'a.txt').write_text('one\\n'); checked_git(GIT, '-C', repoA, 'add', '-A')\n"
            "checked_git(GIT, '-C', repoA, 'commit', '-qm', 'init')\n"
            "patch_file = Path(repoA, 'from_worker.patch'); patch_file.write_text(patch_text)\n"
            "from kaizen_components import db\n"
            "def lookup(a):\n"
            "    r = db.fetch_one('SELECT id, session_id, state, decided_by FROM approval_requests WHERE id = ?', (a,))\n"
            "    return {'id': r[0], 'session_id': r[1], 'state': r[2], 'decided_by': r[3]} if r else None\n"
            "applied = dispatch_remote.apply_dispatch(sA2, coordination._default_git_runner(repoA), did, artifact_path=str(patch_file), approval_id=aid, approvals_lookup=lookup)\n"
            "a_content = Path(repoA, 'a.txt').read_text()\n"
            "all_markers = [e['marker'] for e in sA2.coord_events() if e['event_kind'] == 'dispatch']\n"
            "resolutions = [e for e in sA2.coord_events() if e['event_kind'] == 'resolution' and e['marker'] == 'recorded']\n"
            "sA2.close()\n"
            "shutil.rmtree(repoA, ignore_errors=True); shutil.rmtree(repoB, ignore_errors=True)\n"
            "out = {\n"
            "  'b_markers': b_markers,\n"
            "  'reduced_state': reduced['state'],\n"
            "  'reduced_artifact': reduced.get('artifact'),\n"
            "  'applied': applied['applied'],\n"
            "  'a_content_has_change': 'two from worker' in a_content,\n"
            "  'all_markers': all_markers,\n"
            "  'resolution_applied': resolutions[-1]['payload']['applied'] if resolutions else None,\n"
            "}\n"
        )
        # The worker (plane B) drove the full lifecycle.
        self.assertEqual(out["b_markers"], ["requested", "accepted", "started", "completed"])
        # Plane A reduces the shared ledger and sees the completion + artifact (basename + sha only).
        self.assertEqual(out["reduced_state"], "completed")
        self.assertEqual(out["reduced_artifact"]["branch"], "kz/refactor")
        self.assertIsNotNone(out["reduced_artifact"]["sha"])
        # The laptop approved locally, and the patch applied onto A's scratch repo (file changed).
        self.assertTrue(out["applied"])
        self.assertTrue(out["a_content_has_change"])
        self.assertEqual(out["resolution_applied"], True)
        # The full shared event trail on A: the dispatch lifecycle is complete.
        self.assertEqual(out["all_markers"], ["requested", "accepted", "started", "completed"])
