"""Static test mixins for policy."""

from __future__ import annotations

from tests._policy_target_support import (
    DESIGNATED,
    FakeAdapter,
    P,
    SCRATCH_PROTECTED,
    WS,
    _EXPECTED,
    _cell_actions,
    _run_policy_snippet,
    act,
    engine,
    mode_engine,
    rule,
    subprocess,
    sys,
)
class GatingIdempotencyTestPart1:
    def test_identical_thread_epoch_normalform_returns_same_object(self):
        eng = engine()
        a = act("exec", command="echo same", thread="t7", epoch=3)
        first = eng.decide(a, 3)
        second = eng.decide(a, 3)
        self.assertIs(first, second)  # SAME cached Decision object, re-assertable

    def test_whitespace_variants_share_a_decision(self):
        eng = engine()
        d1 = eng.decide(act("exec", command="echo   spaced", thread="t7", epoch=3), 3)
        d2 = eng.decide(act("exec", command="echo spaced", thread="t7", epoch=3), 3)
        self.assertIs(d1, d2)  # command-normal-form collapses whitespace

    def test_n_distinct_commands_get_n_independent_decisions(self):
        eng = engine()
        cmds = [f"echo item{i}" for i in range(5)]
        decisions = [eng.decide(act("exec", command=c, thread="batch", epoch=1), 1) for c in cmds]
        keys = {d.dedupe_key for d in decisions}
        self.assertEqual(len(keys), 5)  # per-item gating: no two items share a decision
        self.assertEqual(len({id(d) for d in decisions}), 5)

    def test_different_items_never_share_a_decision(self):
        eng = engine()
        a = act("file_write", targets=("c:\\a\\x",), thread="t", epoch=1)
        b = act("file_write", targets=("c:\\b\\y",), thread="t", epoch=1)
        self.assertNotEqual(a.dedupe_key(), b.dedupe_key())
        self.assertIsNot(eng.decide(a, 1), eng.decide(b, 1))

    def test_cross_actor_identical_key_never_shares_a_cached_decision(self):
        # Rule matching is engine-scoped, so two actors sharing a (thread=None, epoch, normal-form)
        # dedupe key must not share a cache entry: an engine-A allow leaking to engine B widens policy.
        eng = engine(rules=[rule("allow", "exec", "exact_command", "echo hi", engine="codex", rid="r_a")])
        a = act("exec", command="echo hi", engine="codex", session="sa", thread=None, epoch=1)
        b = act("exec", command="echo hi", engine="local-llm", session="sb", thread=None, epoch=1)
        self.assertEqual(a.dedupe_key(), b.dedupe_key())  # same contract key...
        da, db = eng.decide(a, 1), eng.decide(b, 1)
        self.assertEqual(da.result, "allow")
        self.assertEqual(db.result, "ask")  # ...but never a shared decision

class ChokepointStubTestPart1:
    def test_subagent_child_hits_the_same_invariants(self):
        # A child session (different session_id, same engine instance) is gated by the SAME invariants
        # as its parent -- inheritance is structural (the engine is per-daemon, not per-session).
        eng = engine(protected=[SCRATCH_PROTECTED])
        parent = eng.decide(act("file_write", targets=(SCRATCH_PROTECTED + "\\x",), session="parent"), 1)
        child = eng.decide(act("file_write", targets=(SCRATCH_PROTECTED + "\\x",), session="child_sub"), 1)
        self.assertEqual(parent.result, "deny")
        self.assertEqual(child.result, "deny")
        self.assertEqual(child.invariant_id, P.INV_PROTECTED_PATH)

    def test_fake_adapter_maps_vendor_request_to_decision(self):
        eng = engine(rules=[rule("allow", "exec", "exact_command", "safe cmd", rid="r_safe")])
        adapter = FakeAdapter(eng, current_epoch=1)
        allow = adapter.gate({"verb": "exec", "command": "safe cmd", "thread_id": "v1"})
        self.assertEqual(allow.result, "allow")
        deny = adapter.gate({"verb": "exec", "command": "git push", "thread_id": "v2"})
        self.assertEqual(deny.result, "deny")
        self.assertEqual(deny.invariant_id, P.INV_GIT_PUSH)

class ModeMatrixTestPart1:

    def test_full_matrix_default_cells(self):
        actions = _cell_actions()
        for mode, cells in _EXPECTED.items():
            # A fresh engine per cell so the per-cell dedupe cache never crosses actions.
            for cell, expected in cells.items():
                eng = mode_engine(mode)
                d = eng.decide(actions[cell](), 1)
                self.assertEqual(d.result, expected, f"{mode}/{cell}")

    def test_unknown_mode_falls_to_ask_posture(self):
        # An unrecognized mode string must degrade to the no-ceiling 'ask' posture, never a silent 'full'.
        eng = engine(mode="bogus", workspace=WS, designated=[DESIGNATED])
        self.assertEqual(eng.permission_mode, "ask")
        self.assertEqual(eng.decide(act("exec", command="ls"), 1).result, "ask")

class ModeCeilingTestPart1:

    def test_plan_ceiling_not_widened_by_explicit_allow(self):
        # An explicit exact_command allow over an exec cannot lift plan's exec ceiling.
        eng = mode_engine("plan", rules=[rule("allow", "exec", "exact_command", "ls -la", rid="r_ok")])
        d = eng.decide(act("exec", command="ls -la"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, "MODE_CEILING:exec")

    def test_plan_workspace_write_ceiling_not_widened_by_allow(self):
        # A path_prefix allow over a workspace path cannot lift plan's other-workspace-write ceiling.
        eng = mode_engine("plan", rules=[rule("allow", "file_write", "path_prefix", WS, rid="r_ws")])
        d = eng.decide(act("file_write", targets=(WS + "\\src\\x",)), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, "MODE_CEILING:write_workspace")

    def test_plan_designated_write_allowed_while_sibling_workspace_write_denied(self):
        # The named exit criterion: a designated-root write is Allow in plan while a sibling
        # non-designated workspace write DENIES (ceiling) -- same engine, two targets.
        eng = mode_engine("plan")
        allow = eng.decide(act("file_write", targets=(DESIGNATED + "\\out.txt",)), 1)
        deny = eng.decide(act("file_write", targets=(WS + "\\src\\out.txt",)), 1)
        self.assertEqual(allow.result, "allow")
        self.assertEqual(deny.result, "deny")
        self.assertEqual(deny.invariant_id, "MODE_CEILING:write_workspace")

    def test_explicit_deny_still_denies_designated_write_in_plan(self):
        # Precedence: an explicit owner deny outranks the mode's designated-write Allow default.
        eng = mode_engine("plan", rules=[rule("deny", "file_write", "path_prefix", DESIGNATED, rid="r_d")])
        d = eng.decide(act("file_write", targets=(DESIGNATED + "\\out.txt",)), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.rule_id, "r_d")

    def test_explicit_ask_still_asks_designated_write_in_plan(self):
        # An explicit owner ask outranks the designated-write Allow default (deny > ask > allow > default).
        eng = mode_engine("plan", rules=[rule("ask", "file_write", "path_prefix", DESIGNATED, rid="r_a")])
        d = eng.decide(act("file_write", targets=(DESIGNATED + "\\out.txt",)), 1)
        self.assertEqual(d.result, "ask")
        self.assertEqual(d.rule_id, "r_a")

class FullModeHonorsExplicitRulesTestPart1:

    def test_full_default_allows(self):
        eng = mode_engine("full")
        self.assertEqual(eng.decide(act("exec", command="rm -rf x"), 1).result, "allow")

    def test_full_honors_explicit_deny(self):
        eng = mode_engine("full", rules=[rule("deny", "exec", "exact_command", "danger", rid="r_d")])
        d = eng.decide(act("exec", command="danger"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.rule_id, "r_d")

    def test_full_honors_explicit_ask(self):
        # The named criterion: an explicit ask rule must STILL ask in full (not be swallowed by the
        # allow-by-default).
        eng = mode_engine("full", rules=[rule("ask", "exec", "exact_command", "review me", rid="r_a")])
        d = eng.decide(act("exec", command="review me"), 1)
        self.assertEqual(d.result, "ask")
        self.assertEqual(d.rule_id, "r_a")

    def test_full_still_honors_invariants(self):
        # git push is an invariant deny even in full.
        d = mode_engine("full").decide(act("git", targets=("push", "origin", "main")), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_GIT_PUSH)

    def test_full_still_honors_shipped_floor(self):
        d = engine(mode="full").decide(act("file_write", targets=("c:\\windows\\system32\\x.dll",)), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

class PolicySnapshotTestPart1:

    def _plan_snapshot(self, rules=None):
        return P.build_policy_snapshot(
            "codex", "plan", WS, [DESIGNATED], list(rules or []), protected_paths=[],
        )

    def test_two_snapshots_decide_the_same_action_differently(self):
        plan = self._plan_snapshot()
        full = P.build_policy_snapshot("codex", "full", WS, [DESIGNATED], [], protected_paths=[])
        a = act("exec", command="ls -la")
        self.assertEqual(plan.decide(a, 1).result, "deny")   # plan exec ceiling
        self.assertEqual(full.decide(a, 1).result, "allow")  # full default
        # Zero cross-leakage: re-deciding through plan again is unchanged.
        self.assertEqual(plan.decide(a, 1).result, "deny")

    def test_engine_from_snapshot_matches_snapshot_decide(self):
        plan = self._plan_snapshot()
        a = act("file_write", targets=(DESIGNATED + "\\x",))
        eng = P.PolicyEngine.from_snapshot(plan)
        self.assertEqual(eng.decide(a, 1).result, plan.decide(a, 1).result)
        self.assertEqual(eng.decide(a, 1).result, "allow")

    def test_mutating_source_rules_after_build_does_not_change_snapshot(self):
        # Build a snapshot from a rules list, THEN mutate the list -- the snapshot's decisions are frozen.
        src = [rule("deny", "exec", "exact_command", "ls -la", rid="r_deny")]
        snap = P.build_policy_snapshot("codex", "full", WS, [], src, protected_paths=[])
        a = act("exec", command="ls -la")
        self.assertEqual(snap.decide(a, 1).result, "deny")  # captured deny rule fires
        src.clear()                                          # later DB edit removes the rule
        src.append(rule("allow", "exec", "exact_command", "ls -la", rid="r_allow"))
        # Snapshot is immune: still deny (the materialized copy did not change).
        self.assertEqual(snap.decide(a, 1).result, "deny")

    def test_profile_hash_stable_across_construction_order(self):
        a = P.build_policy_snapshot("codex", "plan", WS, ["c:\\a", "c:\\b"], [], protected_paths=[])
        b = P.build_policy_snapshot("codex", "plan", WS, ["c:\\b", "c:\\a"], [], protected_paths=[])
        self.assertEqual(a.profile_hash, b.profile_hash)

    def test_profile_hash_changes_when_mode_changes(self):
        a = P.build_policy_snapshot("codex", "plan", WS, [DESIGNATED], [], protected_paths=[])
        b = P.build_policy_snapshot("codex", "full", WS, [DESIGNATED], [], protected_paths=[])
        self.assertNotEqual(a.profile_hash, b.profile_hash)

    def test_profile_hash_changes_when_designated_roots_change(self):
        a = P.build_policy_snapshot("codex", "plan", WS, [DESIGNATED], [], protected_paths=[])
        b = P.build_policy_snapshot("codex", "plan", WS, [DESIGNATED, "c:\\extra"], [], protected_paths=[])
        self.assertNotEqual(a.profile_hash, b.profile_hash)

    def test_profile_hash_changes_when_engine_changes(self):
        a = P.build_policy_snapshot("codex", "plan", WS, [DESIGNATED], [], protected_paths=[])
        b = P.build_policy_snapshot("claude", "plan", WS, [DESIGNATED], [], protected_paths=[])
        self.assertNotEqual(a.profile_hash, b.profile_hash)

    def test_profile_hash_changes_when_workspace_changes(self):
        a = P.build_policy_snapshot("codex", "plan", WS, [DESIGNATED], [], protected_paths=[])
        b = P.build_policy_snapshot("codex", "plan", "c:\\kaizen-scratch\\ws2", [], [], protected_paths=[])
        self.assertNotEqual(a.profile_hash, b.profile_hash)

    def test_profile_hash_changes_when_a_rule_changes(self):
        r1 = [rule("allow", "exec", "exact_command", "cmd a", rid="r1")]
        r2 = [rule("allow", "exec", "exact_command", "cmd b", rid="r1")]  # same id, different pattern
        a = P.build_policy_snapshot("codex", "plan", WS, [], r1, protected_paths=[])
        b = P.build_policy_snapshot("codex", "plan", WS, [], r2, protected_paths=[])
        self.assertNotEqual(a.profile_hash, b.profile_hash)

    def test_rule_order_does_not_change_hash(self):
        r_ab = [
            rule("allow", "exec", "exact_command", "cmd a", rid="ra"),
            rule("deny", "exec", "exact_command", "cmd b", rid="rb"),
        ]
        r_ba = list(reversed(r_ab))
        a = P.build_policy_snapshot("codex", "plan", WS, [], r_ab, protected_paths=[])
        b = P.build_policy_snapshot("codex", "plan", WS, [], r_ba, protected_paths=[])
        self.assertEqual(a.profile_hash, b.profile_hash)

    def test_snapshot_captures_shipped_floor_and_versions(self):
        snap = self._plan_snapshot()
        self.assertEqual(snap.permission_mode_version, P.PERMISSION_MODE_VERSION)
        self.assertEqual(snap.protected_path_version, P.PROTECTED_PATH_VERSION)
        # The shipped OS-root floor is captured in the snapshot's protected set.
        self.assertTrue(any("windows" in p for p in snap.protected_paths), snap.protected_paths)
        # And decisions off the snapshot enforce it.
        d = snap.decide(act("file_write", targets=("c:\\windows\\system32\\x.dll",)), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

    def test_snapshot_is_frozen(self):
        snap = self._plan_snapshot()
        with self.assertRaises(Exception):
            snap.permission_mode = "full"  # type: ignore[misc]

class ProtectedPathLoaderTestPart1:

    def test_x1_protected_path_loads_and_denies_write(self):
        rc, p = self.kz(
            "X1", "--title", "Scratch protected prefix",
            "--trigger", "protected-path",
            "--summary", "Guard prefix for the M3 test.",
            "--body", "c:\\kaizen-scratch\\protected",
        )
        self.assertEqual(rc, 0, p)
        result = _run_policy_snippet(
            self.root,
            "prot = P.load_protected_paths()\n"
            "eng = P.build_engine_from_db()\n"
            "a = P.RequestedAction(P.Actor('codex','s',1,'t'),'file_write',"
            "('c:\\\\kaizen-scratch\\\\protected\\\\x',),None,{})\n"
            "d = eng.decide(a, 1)\n"
            "print(json.dumps({'prot': prot, 'result': d.result, 'inv': d.invariant_id}))\n",
        )
        self.assertIn("c:\\kaizen-scratch\\protected", result["prot"])
        self.assertEqual(result["result"], "deny")
        self.assertEqual(result["inv"], "INV_PROTECTED_PATH")

class AuthorityRuleStoreTestPart1:

    def test_store_and_load_roundtrip(self):
        result = _run_policy_snippet(
            self.root,
            "rid = P.store_rule({'rule_type':'allow','verb':'exec','match_kind':'exact_command',"
            "'pattern':'echo ok','summary':'allow echo ok'})\n"
            "rules = P.load_rules()\n"
            "print(json.dumps({'rid': rid, 'count': len(rules), 'skipped': getattr(P.load_rules,'skipped',None)}))\n",
        )
        self.assertTrue(result["rid"].startswith("aurule_"), result)
        self.assertEqual(result["count"], 1, result)
        self.assertEqual(result["skipped"], 0, result)

    def test_loader_skips_an_invalid_row(self):
        # Insert a garbage row directly (separate process, releases the file handle), then load_rules
        # must survive and count it as skipped.
        db_path = self.root / "AI" / "db" / "kaizen.db"
        insert = (
            "import sqlite3, sys\n"
            "conn = sqlite3.connect(sys.argv[1])\n"
            "conn.execute(\"INSERT INTO authority_rules (id, created_at, updated_at, rule_type, verb, "
            "match_kind, pattern, engine, enabled, summary, content_hash, is_test) VALUES "
            "('bad_row','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00','NONSENSE','weird',"
            "'nope','','',1,'garbage','h',0)\")\n"
            "conn.commit(); conn.close()\n"
        )
        proc = subprocess.run([sys.executable, "-c", insert, str(db_path)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        result = _run_policy_snippet(
            self.root,
            "P.store_rule({'rule_type':'deny','verb':'net','match_kind':'exact_command',"
            "'pattern':'net exfil','summary':'deny exfil'})\n"
            "rules = P.load_rules()\n"
            "print(json.dumps({'count': len(rules), 'skipped': getattr(P.load_rules,'skipped',None)}))\n",
        )
        self.assertEqual(result["count"], 1, result)   # only the valid rule loads
        self.assertGreaterEqual(result["skipped"], 1, result)  # garbage row counted

class ApprovalPersistReplayTestPart1:

    def test_record_ask_creates_one_row_and_replay_surfaces_it(self):
        rc, s = self.kz("C1", "--summary", "Governed session for policy asks.")
        self.assertEqual(rc, 0, s)
        sid = s["id"]
        result = _run_policy_snippet(
            self.root,
            "eng = P.build_engine_from_db()\n"
            f"sid = {sid!r}\n"
            "a = P.RequestedAction(P.Actor('codex',sid,1,'tX'),'exec',(),"
            "'rm scratchfile',{})\n"
            "d = eng.decide(a, 1)\n"
            "r1 = eng.record_ask(d, sid)\n"
            "r2 = eng.record_ask(d, sid)\n"  # duplicate ask, same key -> no new row
            "fresh = P.build_engine_from_db()\n"
            "pending = fresh.replay_pending(sid)\n"
            "print(json.dumps({'ask': d.result, 'created1': r1['created'], 'created2': r2['created'],"
            " 'id1': r1['id'], 'id2': r2['id'], 'pending': len(pending), 'corr': pending[0]['correlation_id'] if pending else None}))\n",
        )
        self.assertEqual(result["ask"], "ask", result)
        self.assertTrue(result["created1"], result)
        self.assertFalse(result["created2"], result)          # idempotent: no duplicate open row
        self.assertEqual(result["id1"], result["id2"], result)
        self.assertEqual(result["pending"], 1, result)         # fresh engine re-surfaces it
        approval_id = result["id1"]

        # C5 confirms exactly one open approval, then C4 approves it.
        rc, tl = self.kz("C5", "--session-id", sid)
        self.assertEqual(rc, 0, tl)
        self.assertEqual(tl["counts"]["approvals"], 1, tl)
        rc, ap = self.kz("C4", "--id", approval_id, "--status", "approved",
                         "--payload-json", '{"decided_by":"human"}')
        self.assertEqual(rc, 0, ap)
        self.assertEqual(ap["state"], "approved", ap)

        # After approval the row is no longer pending.
        after = _run_policy_snippet(
            self.root,
            "eng = P.build_engine_from_db()\n"
            f"pending = eng.replay_pending({sid!r})\n"
            "print(json.dumps({'pending': len(pending)}))\n",
        )
        self.assertEqual(after["pending"], 0, after)
