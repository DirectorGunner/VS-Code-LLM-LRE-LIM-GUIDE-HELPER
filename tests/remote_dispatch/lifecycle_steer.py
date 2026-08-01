"""Static test mixins for remote_dispatch."""

from __future__ import annotations

from tests.remote_dispatch.support import (
    FleetStore,
    KaizenDenied,
    Path,
    _ACTIVE,
    _OBSERVE,
    _git,
    _held_lease,
    _node,
    _scratch_git_repo,
    _scratch_runner,
    dispatch_remote,
    json,
    reducers,
    shutil,
    subprocess,
)
class LifecycleHappyPathTestPart1:
    def test_request_accept_start_complete_advances_events_and_row(self) -> None:
        # The dispatcher (nA) holds the lease and dispatches to the TARGET (nB) -- but request/accept/etc
        # are node-scoped, so we drive both roles with distinct node identities against the SAME db file.
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nA000000000001")
        req = dispatch_remote.request_dispatch(
            dispatcher, target_node="nB000000000001", task="refactor", scope_key="p/main"
        )
        self.assertEqual(req["status"], "OK")
        did = req["dispatch_id"]
        # remote_dispatches row landed with status requested + target.
        row = dispatcher._read_all("SELECT target_node_id, status FROM remote_dispatches WHERE id = ?", (did,))[0]
        self.assertEqual(row, ("nB000000000001", "requested"))

        # The TARGET node (same db file, distinct identity) accepts -> starts -> completes.
        target = FleetStore(db_path=self.root / "fleet.db", node=_node("nB000000000001"))
        self.addCleanup(target.close)
        self.assertEqual(dispatch_remote.accept_dispatch(target, did)["state"], "accepted")
        self.assertEqual(dispatch_remote.start_dispatch(target, did)["state"], "started")
        done = dispatch_remote.complete_dispatch(target, did, artifact_name="d.patch", artifact_sha="deadbeef", branch="kz/x")
        self.assertEqual(done["state"], "completed")

        # Row status advanced to completed; the reducer agrees + carries the artifact.
        status = target._read_all("SELECT status FROM remote_dispatches WHERE id = ?", (did,))[0][0]
        self.assertEqual(status, "completed")
        reduced = dispatch_remote.current_dispatches(target)[did]
        self.assertEqual(reduced["state"], "completed")
        self.assertEqual(reduced["artifact"], {"artifact": "d.patch", "sha": "deadbeef", "branch": "kz/x"})
        # The dispatch event trail is present in order.
        markers = [e["marker"] for e in target.coord_events() if e["event_kind"] == "dispatch"]
        self.assertEqual(markers, ["requested", "accepted", "started", "completed"])

class DispatchUnleasedTestPart1:
    def test_request_without_lease_refused(self) -> None:
        # EXIT: dispatch WITHOUT holding the granted lease refuses DENIED_DISPATCH_UNLEASED.
        dispatcher = self.store("nA000000000001")  # no lease held
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.request_dispatch(dispatcher, target_node="nB", task="t", scope_key="p/main")
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_UNLEASED")
        self.assertEqual(ctx.exception.exit_code, 2)

    def test_request_when_another_node_holds_refused(self) -> None:
        # The scope is held by a DIFFERENT node -> this node cannot dispatch it.
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nOTHER00000001")  # grant to someone else
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.request_dispatch(dispatcher, target_node="nB", task="t", scope_key="p/main")
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_UNLEASED")

class NotTargetTestPart1:
    def test_accept_by_non_target_refused(self) -> None:
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nA000000000001")
        did = dispatch_remote.request_dispatch(dispatcher, target_node="nB000000000001", task="t", scope_key="p/main")["dispatch_id"]
        # A THIRD node (not the target) tries to accept -> DENIED_DISPATCH_NOT_TARGET.
        stranger = FleetStore(db_path=self.root / "fleet.db", node=_node("nC000000000001"))
        self.addCleanup(stranger.close)
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.accept_dispatch(stranger, did)
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_NOT_TARGET")

class IllegalTransitionTestPart1:
    def test_complete_before_accept_refused(self) -> None:
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nA000000000001")
        did = dispatch_remote.request_dispatch(dispatcher, target_node="nB000000000001", task="t", scope_key="p/main")["dispatch_id"]
        target = FleetStore(db_path=self.root / "fleet.db", node=_node("nB000000000001"))
        self.addCleanup(target.close)
        # complete before accept/start -> DENIED_DISPATCH_STATE (requested -> completed is illegal).
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.complete_dispatch(target, did, artifact_name="x.patch")
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_STATE")
        self.assertEqual(ctx.exception.exit_code, 2)

    def test_cancel_of_terminal_refused(self) -> None:
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nA000000000001")
        did = dispatch_remote.request_dispatch(dispatcher, target_node="nB000000000001", task="t", scope_key="p/main")["dispatch_id"]
        target = FleetStore(db_path=self.root / "fleet.db", node=_node("nB000000000001"))
        self.addCleanup(target.close)
        dispatch_remote.accept_dispatch(target, did)
        dispatch_remote.start_dispatch(target, did)
        dispatch_remote.fail_dispatch(target, did, "boom")
        # canceling a failed (terminal) dispatch is refused.
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.cancel_dispatch(target, did, reason="late")
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_STATE")

class ReducerDeterminismTestPart1:

    _EVENTS = [
        {"id": "e1", "created_at": "t1", "event_kind": "dispatch", "marker": "requested",
         "scope_key": "p/m", "payload": {"dispatch_id": "d1", "target_node": "nB", "origin_node": "nA"}},
        {"id": "e2", "created_at": "t2", "event_kind": "dispatch", "marker": "accepted", "payload": {"dispatch_id": "d1"}},
        {"id": "e3", "created_at": "t3", "event_kind": "dispatch", "marker": "started", "payload": {"dispatch_id": "d1"}},
        {"id": "e4", "created_at": "t4", "event_kind": "dispatch", "marker": "completed",
         "payload": {"dispatch_id": "d1", "artifact": "d1.patch", "sha": "abc123", "branch": "kz/b"}},
        # A stray LATER-created requested (a duplicate/reorder) must NOT reopen the completed dispatch.
        {"id": "e5", "created_at": "t99", "event_kind": "dispatch", "marker": "requested",
         "payload": {"dispatch_id": "d1", "target_node": "nB"}},
        # A second, independent dispatch that only ever reached 'accepted'.
        {"id": "f1", "created_at": "t5", "event_kind": "dispatch", "marker": "requested",
         "scope_key": "p/f", "payload": {"dispatch_id": "d2", "target_node": "nC", "origin_node": "nA"}},
        {"id": "f2", "created_at": "t6", "event_kind": "dispatch", "marker": "accepted", "payload": {"dispatch_id": "d2"}},
    ]

    def test_terminal_wins_and_shuffle_determinism(self) -> None:
        import random

        ref = reducers.reduce_dispatches(self._EVENTS)
        self.assertEqual(ref["d1"]["state"], "completed")  # terminal-wins over the stray later requested
        self.assertEqual(ref["d1"]["artifact"], {"artifact": "d1.patch", "sha": "abc123", "branch": "kz/b"})
        self.assertEqual(ref["d2"]["state"], "accepted")
        self.assertEqual(ref["d1"]["origin_node"], "nA")
        self.assertEqual(ref["d1"]["target_node"], "nB")
        for seed in range(250):
            doubled = list(self._EVENTS) + [e for e in self._EVENTS if random.Random(seed).random() < 0.5]
            random.Random(seed + 1).shuffle(doubled)
            self.assertEqual(reducers.reduce_dispatches(doubled), ref, f"non-deterministic at seed {seed}")

class CompletePayloadRedactionTestPart1:
    def test_completed_carries_basename_only_no_abs_path(self) -> None:
        # A completion given an ABSOLUTE artifact path must record ONLY the basename in the SYNCED event
        # (the redaction pass-path -- an absolute/home path would trip user_home_path).
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nA000000000001")
        did = dispatch_remote.request_dispatch(dispatcher, target_node="nB000000000001", task="t", scope_key="p/main")["dispatch_id"]
        target = FleetStore(db_path=self.root / "fleet.db", node=_node("nB000000000001"))
        self.addCleanup(target.close)
        dispatch_remote.accept_dispatch(target, did)
        dispatch_remote.start_dispatch(target, did)
        abs_path = str(self.root / "dispatch-artifacts" / f"{did}.patch")
        dispatch_remote.complete_dispatch(target, did, artifact_name=abs_path, artifact_sha="sha1")
        completed = [e for e in target.coord_events() if e["event_kind"] == "dispatch" and e["marker"] == "completed"][-1]
        # The synced payload carries the basename only -- never the absolute path.
        self.assertEqual(completed["payload"]["artifact"], f"{did}.patch")
        self.assertNotIn(str(self.root), json.dumps(completed["payload"]))

class ApplyTestPart1:
    def _requested_dispatch(self) -> tuple[FleetStore, str]:
        dispatcher = self.store("nA000000000001")
        _held_lease(dispatcher, "p/main", "nA000000000001")
        did = dispatch_remote.request_dispatch(dispatcher, target_node="nB000000000001", task="t", scope_key="p/main")["dispatch_id"]
        return dispatcher, did

    def _real_patch(self, repo: str) -> str:
        """Build a real unified diff against ``repo`` (edit a.txt, `git diff`, revert), returning the
        patch text -- the kind a dispatched refactor returns."""
        Path(repo, "a.txt").write_text("line one\nline two added\n", encoding="utf-8")
        diff = _git(repo, "diff").stdout
        _git(repo, "checkout", "--", "a.txt")  # restore clean tree; apply_dispatch re-applies the diff
        return diff

    def test_apply_unapproved_refused_tree_untouched(self) -> None:
        dispatcher, did = self._requested_dispatch()
        repo = _scratch_git_repo()
        self.addCleanup(shutil.rmtree, repo, ignore_errors=True)
        patch_text = self._real_patch(repo)
        patch_file = Path(repo, "change.patch")
        patch_file.write_text(patch_text, encoding="utf-8")
        # approvals_lookup returns a NON-approved record -> DENIED_DISPATCH_APPLY_UNAPPROVED, tree clean.
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.apply_dispatch(
                dispatcher, _scratch_runner(repo), did, artifact_path=str(patch_file),
                approval_id="apr1", approvals_lookup=lambda _id: {"id": "apr1", "state": "open"},
            )
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_APPLY_UNAPPROVED")
        self.assertEqual(Path(repo, "a.txt").read_text(encoding="utf-8"), "line one\n")  # untouched

    def test_apply_approved_applies_patch_and_records_resolution(self) -> None:
        dispatcher, did = self._requested_dispatch()
        repo = _scratch_git_repo()
        self.addCleanup(shutil.rmtree, repo, ignore_errors=True)
        patch_text = self._real_patch(repo)
        patch_file = Path(repo, "change.patch")
        patch_file.write_text(patch_text, encoding="utf-8")
        res = dispatch_remote.apply_dispatch(
            dispatcher, _scratch_runner(repo), did, artifact_path=str(patch_file),
            approval_id="apr1", approvals_lookup=lambda _id: {"id": "apr1", "state": "approved"},
        )
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["applied"])
        # The file content actually changed (the patch applied).
        self.assertIn("line two added", Path(repo, "a.txt").read_text(encoding="utf-8"))
        # A resolution/recorded {applied: true, basename, approval_id} was appended.
        recorded = [e for e in dispatcher.coord_events() if e["event_kind"] == "resolution" and e["marker"] == "recorded"]
        self.assertTrue(recorded)
        self.assertTrue(recorded[-1]["payload"]["applied"])
        self.assertEqual(recorded[-1]["payload"]["artifact"], "change.patch")
        self.assertEqual(recorded[-1]["payload"]["approval_id"], "apr1")

    def test_apply_corrupt_patch_fails_tree_clean(self) -> None:
        dispatcher, did = self._requested_dispatch()
        repo = _scratch_git_repo()
        self.addCleanup(shutil.rmtree, repo, ignore_errors=True)
        # A corrupt patch (garbage) -> git apply --check fails -> DENIED_DISPATCH_APPLY_FAILED, tree clean.
        patch_file = Path(repo, "bad.patch")
        patch_file.write_text("this is not a valid unified diff at all\n@@ nonsense @@\n", encoding="utf-8")
        with self.assertRaises(KaizenDenied) as ctx:
            dispatch_remote.apply_dispatch(
                dispatcher, _scratch_runner(repo), did, artifact_path=str(patch_file),
                approval_id="apr1", approvals_lookup=lambda _id: {"id": "apr1", "state": "approved"},
            )
        self.assertEqual(ctx.exception.code, "DENIED_DISPATCH_APPLY_FAILED")
        self.assertEqual(Path(repo, "a.txt").read_text(encoding="utf-8"), "line one\n")  # untouched

    def test_apply_uses_end_of_options_before_untrusted_artifact_path(self) -> None:
        dispatcher, did = self._requested_dispatch()
        calls: list[tuple[str, ...]] = []

        def fake_git(*args):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        dispatch_remote.apply_dispatch(
            dispatcher, fake_git, did, artifact_path="--unsafe-paths",
            approval_id="apr1", approvals_lookup=lambda _id: {"id": "apr1", "state": "approved"},
        )
        self.assertEqual(calls, [
            ("apply", "--check", "--", "--unsafe-paths"),
            ("apply", "--", "--unsafe-paths"),
        ])

class AttachSessionTestPart1:
    def test_stale_epoch_attach_refused(self) -> None:
        # EXIT: a fenced session (owning_node/node_epoch set); attach with expected_node_epoch = old-1
        # refuses DENIED_STALE_FENCE (from the concrete-epoch fence itself).
        out = self.plane(
            "sid = new_session(owning_node='nOWNER0000001', node_epoch=5)\n"
            "session_records.attach_session(sid, new_owning_node='nNEW00000001', expected_owning_node='nOWNER0000001', expected_node_epoch=4)\n"
            "out = {}\n"
        )
        self.assertEqual(out["_denied"], "DENIED_STALE_FENCE")
        self.assertEqual(out["_exit"], 2)

    def test_correct_epoch_flips_owner_and_bumps_epoch(self) -> None:
        out = self.plane(
            "sid = new_session(owning_node='nOWNER0000001', node_epoch=5)\n"
            "r = session_records.attach_session(sid, new_owning_node='nNEW00000001', expected_owning_node='nOWNER0000001', expected_node_epoch=5)\n"
            "row = db.fetch_one('SELECT owning_node, node_epoch FROM agent_sessions WHERE id = ?', (sid,))\n"
            "out = {'r': r, 'owner': row[0], 'epoch': row[1]}\n"
        )
        self.assertEqual(out["r"]["owning_node"], "nNEW00000001")
        self.assertEqual(out["r"]["node_epoch"], 6)  # bumped from 5
        self.assertEqual(out["owner"], "nNEW00000001")
        self.assertEqual(out["epoch"], 6)

    def test_unfenced_session_attaches_cleanly(self) -> None:
        # An UNFENCED session (owning_node NULL) attaches cleanly (the fence exempts a NULL-owner row).
        out = self.plane(
            "sid = new_session()\n"  # no owning_node -> NULL
            "r = session_records.attach_session(sid, new_owning_node='nNEW00000001', expected_owning_node='nANY0000001', expected_node_epoch=0)\n"
            "row = db.fetch_one('SELECT owning_node, node_epoch FROM agent_sessions WHERE id = ?', (sid,))\n"
            "out = {'owner': row[0], 'epoch': row[1]}\n"
        )
        self.assertEqual(out["owner"], "nNEW00000001")
        self.assertEqual(out["epoch"], 1)  # 0 + 1

    def test_missing_session_structured_not_found(self) -> None:
        out = self.plane(
            "session_records.attach_session('no-such-session', new_owning_node='nN', expected_owning_node='nO', expected_node_epoch=0)\n"
            "out = {}\n"
        )
        self.assertEqual(out["_denied"], "DENIED_SESSION_NOT_FOUND")

class DecideApprovalTestPart1:
    def test_decide_open_approval_approves(self) -> None:
        out = self.plane(
            "sid = new_session()\n"
            "aid = new_approval(sid)\n"
            "r = session_records.decide_approval(aid, 'approve')\n"
            "row = db.fetch_one('SELECT state, decided_by FROM approval_requests WHERE id = ?', (aid,))\n"
            "out = {'state': r['state'], 'row_state': row[0], 'decided_by': row[1]}\n"
        )
        self.assertEqual(out["state"], "approved")
        self.assertEqual(out["row_state"], "approved")
        self.assertEqual(out["decided_by"], "human")

    def test_decide_already_decided_refused(self) -> None:
        out = self.plane(
            "sid = new_session()\n"
            "aid = new_approval(sid, state='approved')\n"
            "session_records.decide_approval(aid, 'deny')\n"
            "out = {}\n"
        )
        self.assertEqual(out["_denied"], "DENIED_APPROVAL_ALREADY_DECIDED")

class D7CliTestPart1:

    def _claim_and_grant(self, scope: str) -> str:
        rc, p = self.kz("D4", "--action", "claim", "--summary", "Claim.", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        holder, epoch = p["holder"], p["epoch"]
        # grant is fence-guarded: the payload must declare the epoch the claim just reported.
        rc, p = self.kz("D5", "--action", "grant", "--scope", scope,
                        "--payload-json", json.dumps({"holder": holder, "assumed_epoch": epoch}),
                        "--summary", "Grant.", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        return holder

    def test_request_then_list(self) -> None:
        self._claim_and_grant("p/main")
        rc, p = self.kz("D7", "--action", "request", "--scope", "p/main",
                        "--payload-json", json.dumps({"target_node": "nTARGET00001", "task": "refactor"}),
                        "--summary", "Dispatch.", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        self.assertEqual(p.get("status"), "OK", p)
        self.assertEqual(p.get("state"), "requested", p)
        did = p["dispatch_id"]
        rc, p = self.kz("D7", "--action", "list", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        self.assertEqual(p.get("count"), 1, p)
        self.assertEqual(p["dispatches"][0]["dispatch_id"], did, p)
        self.assertEqual(p["dispatches"][0]["state"], "requested", p)

    def test_request_without_lease_refused(self) -> None:
        # No lease held on the scope -> DENIED_DISPATCH_UNLEASED (exit 2), surfaced via the CLI.
        rc, p = self.kz("D7", "--action", "request", "--scope", "p/unheld",
                        "--payload-json", json.dumps({"target_node": "nT", "task": "x"}),
                        "--summary", "Dispatch.", env=_OBSERVE)
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_DISPATCH_UNLEASED", p)

    def test_off_mode_inert(self) -> None:
        rc, p = self.kz("D7", "--action", "list")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_DIST_MODE_OFF", p)

    def test_off_mode_creates_no_fleet_db(self) -> None:
        self.kz("D7", "--action", "list")
        self.assertFalse((self.root / "AI" / "db" / "fleet.db").exists())

    def test_request_missing_fields_refused(self) -> None:
        self._claim_and_grant("p/main")
        rc, p = self.kz("D7", "--action", "request", "--scope", "p/main",
                        "--payload-json", json.dumps({"task": "no target"}), "--summary", "D.", env=_OBSERVE)
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_DISPATCH_FIELDS_REQUIRED", p)

    def test_action_required(self) -> None:
        rc, p = self.kz("D7", env=_ACTIVE)
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_DISPATCH_ACTION_REQUIRED", p)

class SupervisorSteerTestPart1:
    def test_steer_records_session_instruction(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "sid = new_session()\n"
            "resp = sup._handle_control({'op': 'steer', 'args': {'session_id': sid, 'instruction': 'focus on tests'}})\n"
            "tl = session_records.session_timeline(SimpleNamespace(session_id=sid))\n"
            "sup.shutdown()\n"
            "out = {'resp': resp, 'instructions': [i['instruction'] for i in tl['instructions']]}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertIn("focus on tests", out["instructions"])

    def test_steer_unknown_run_denied(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'steer', 'args': {'agent_run_id': 'no-such-run', 'instruction': 'hi'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["code"], "DENIED_AGENT_RUN_NOT_FOUND")
