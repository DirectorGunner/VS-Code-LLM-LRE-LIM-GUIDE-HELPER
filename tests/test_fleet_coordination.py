"""Fleet coordination (v8 M10a): advisory leases + roaming coordinator + shadow handoff (gate F2).

Hermetic: NO sync server, NO network. FleetStore legs run in a SUBPROCESS pinned to a fresh scratch
KAIZEN_REPO_ROOT (same rationale as test_fleet_core: paths.REPO_ROOT is import-frozen, so a subprocess
carries its own plane and nothing leaks into other in-process suites). Shadow-handoff legs use SCRATCH
git repos + a scratch bare "hub" remote (M12 precedent: two scratch clones + scratch bare remote).

Coverage map (plan §B.2/§B.3/§B.4). M10a advisory/shadow behavior lives here; M10b enforcement (the
authoritative mutex, partition refusal, pinned-contested divergence, watermark regression, node fence)
lives in test_fleet_authoritative.py:
1. two-node convergence WITHOUT sync (cross-replay => identical lease/coordinator projections);
2. grantor-only refusals (DENIED_NOT_COORDINATOR) + holder-only release (DENIED_NOT_HOLDER);
3. grant_seq monotonic (renew bumps seq; highest wins) -- reducer detail also in test_fleet_reducers;
4. expiry (ttl grant + now beyond expires_at => expired; sweep_expired idempotent; expiry releases);
5. contested claim under a ROAMING coordinator (A granted, B claims => conflict/detected recorded,
   reducer still shows A) -- M10a semantics preserved; the PINNED-contested REFUSAL is M10b;
6. transfer (A->B: released+granted to_node B at epoch+1; replayed old-epoch grant does not displace);
7. epoch-fence ENFORCEMENT (M10b flipped the M10a record-and-proceed): a stale assumed_epoch STILL
   records the conflict/detected {DENIED_STALE_FENCE} audit event, THEN raises DENIED_STALE_FENCE.
   The fence is also ENGAGED, not merely implemented: assumed_epoch is REQUIRED on all four grantor
   mutations, a MISSING one records conflict/detected {DENIED_FENCE_EPOCH_REQUIRED} then raises it,
   and a two-node grant/renew/transfer/revoke lifecycle proves both refusals on both nodes;
8. shadow handoff on scratch repo+bare hub (default artifact; allow commit+push; dirty divergence; abort);
9. vocabulary discipline (every emitted (kind,marker) already in COORD_EVENT_KIND_MARKERS);
10. the STATIC half of the fence contract, from ``tests/fence_contract_cases/grantor_fence.py``: every
    behavioural case above passes assumed_epoch explicitly (``assumed_epoch=None`` included), so none
    of them observes the ABSENCE of a default. An AST sweep pins it -- re-adding ``= None`` to any
    grantor signature would otherwise leave this whole file green.

D4/D5 CLI round-trip + op-coverage live in test_fleet_ops.py; README/REGISTRY parity in
test_cli_wiring.py. This file drives the engine directly.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests._harness import REPO_ROOT, kaizen  # noqa: E402
from tests.fence_contract_cases.grantor_fence import GrantorEpochFencePart  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
)


# Runs inside the scratch-plane subprocess: builds FleetStore(s), exposes the coordination engine and a
# git-scratch helper, execs the per-test BODY (which sets `out`), and emits it. KaizenDenied is caught
# and surfaced as {"_denied": code, "_exit": exit_code}.
_PREAMBLE = r"""
import json, os, shutil, subprocess, sys
from contextlib import ExitStack
from pathlib import Path
from kaizen_components.fleet import identity, reducers, coordination as co
from kaizen_components.fleet.store import FleetStore
from kaizen_components.denials import KaizenDenied
from kaizen_components.workspace_allocation import allocate_test_component, cleanup_test_component, resolve_test_context

GIT = shutil.which("git")
context = resolve_test_context(Path.cwd())
resources = ExitStack()

def make_store(**kw):
    store = FleetStore(**kw)
    resources.callback(store.close)
    return store

def make_owned_directory(category, prefix):
    directory = allocate_test_component(context, category, prefix)
    resources.callback(cleanup_test_component, context, directory)
    return os.fspath(directory)

def epoch(store):
    # The reduced coordinator epoch -- the fence value every grantor mutation must DECLARE.
    return co.current_coordinator(store)['epoch']

def make_repo():
    repo = make_owned_directory("repositories", "coord-repo-")
    subprocess.run([GIT, "init", "-q", repo], capture_output=True, text=True)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        subprocess.run([GIT, "-C", repo, "config", k, v], capture_output=True, text=True)
    Path(repo, "a.txt").write_text("hi\n", encoding="utf-8")
    subprocess.run([GIT, "-C", repo, "add", "-A"], capture_output=True, text=True)
    subprocess.run([GIT, "-C", repo, "commit", "-qm", "init"], capture_output=True, text=True)
    return repo

def make_hub():
    hub = make_owned_directory("repositories", "coord-hub-")
    subprocess.run([GIT, "init", "--bare", "-q", hub], capture_output=True, text=True)
    return hub

def git_loglines(repo):
    r = subprocess.run([GIT, "-C", repo, "log", "--oneline"], capture_output=True, text=True)
    return len([l for l in r.stdout.splitlines() if l.strip()])

out = None
try:
    exec(BODY)
except KaizenDenied as e:
    out = {"_denied": e.code, "_exit": e.exit_code}
finally:
    resources.close()
print("RESULT " + json.dumps(out))
"""


class _ScratchSubprocess(unittest.TestCase):
    def setUp(self) -> None:
        self._test_context = resolve_test_context(REPO_ROOT)
        if self._test_context.outer:
            self.addCleanup(cleanup_test_context, self._test_context)
        self.root = self._initialized_root("coord-primary-")

    def _initialized_root(self, prefix: str) -> Path:
        root = allocate_test_component(self._test_context, "databases", prefix)
        self.addCleanup(cleanup_test_component, self._test_context, root)
        rc, payload = kaizen(root, "K1")
        self.assertEqual(rc, 0, f"K1 initialization failed for {prefix}: {payload}")
        return root

    def plane(self, body: str, *, env: dict | None = None, second_root: Path | None = None) -> dict:
        """Describe environment isolation, optional second root, trusted BODY execution, denial encoding, RESULT decoding, and failure behavior."""
        script = "BODY = " + repr(body) + "\n" + _PREAMBLE
        full_env = test_child_environment(self._test_context, base=os.environ)
        full_env["KAIZEN_REPO_ROOT"] = str(self.root)
        if second_root is not None:
            full_env["KZ_SECOND_ROOT"] = str(second_root)
        if env:
            full_env.update(env)
        proc = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, cwd=str(REPO_ROOT), env=full_env,
            timeout=60,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"scratch plane exited {proc.returncode}; stdout={proc.stdout!r}; stderr={proc.stderr!r}",
        )
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                return json.loads(line[len("RESULT "):])
        self.fail(f"no RESULT from subprocess.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")


class TwoReplicaConvergenceTest(_ScratchSubprocess):
    def test_local_event_timestamps_advance_when_wall_clock_stalls_or_regresses(self):
        out = self.plane(
            "from kaizen_components.fleet import store as store_module\n"
            "s = make_store()\n"
            "times = iter([\n"
            "  '2026-01-01T00:00:00.123456+00:00',\n"
            "  '2026-01-01T00:00:00.123456+00:00',\n"
            "  '2025-12-31T23:59:59.999999+00:00',\n"
            "  '2027-01-01T00:00:00+00:00',\n"
            "])\n"
            "store_module._now = lambda: next(times)\n"
            "returned = [\n"
            "  s.append_coord_event('heartbeat', 'point', summary=f'event {i}')['created_at']\n"
            "  for i in range(4)\n"
            "]\n"
            "out = {'returned': returned, 'persisted': [row['created_at'] for row in s.coord_events()]}\n"
        )
        expected = [
            "2026-01-01T00:00:00.123456+00:00",
            "2026-01-01T00:00:00.123457+00:00",
            "2026-01-01T00:00:00.123458+00:00",
            "2027-01-01T00:00:00+00:00",
        ]
        self.assertEqual(out["returned"], expected)
        self.assertEqual(out["persisted"], expected)

    def test_cross_replay_reduces_identically_on_both_replicas(self):
        second = self._initialized_root("coord-secondary-")
        out = self.plane(
            "import os\n"
            "dbA = os.path.join(os.environ['KAIZEN_REPO_ROOT'], 'AI', 'db', 'fleet.db')\n"
            "dbB = os.path.join(os.environ['KZ_SECOND_ROOT'], 'AI', 'db', 'fleet.db')\n"
            "sA = make_store(db_path=dbA); sB = make_store(db_path=dbB)\n"
            "co.claim_coordinator(sA, summary='claim')\n"
            "co.grant_lease(sA, 'p/main', sA.node_id, summary='g', assumed_epoch=epoch(sA))\n"
            "co.request_lease(sA, 'p/feat', summary='r')\n"
            "co.release_lease(sA, 'p/main', summary='rel')\n"
            "for r in sA.coord_events():\n"
            "    sB.append_coord_event(r['event_kind'], r['marker'], summary='replay', scope_key=r.get('scope_key'), epoch=r.get('epoch'), payload=r.get('payload'), source_event_id=r['id'])\n"
            "dA = sA.digest(); dB = sB.digest()\n"
            "# Drop the local row 'id' (a node-tagged PK, distinct per replica by construction) -- the\n"
            "# CONVERGENCE claim is on holder/epoch/state/grant_seq, not the internal winner row id.\n"
            "def strip_ids(leases):\n"
            "    return {k: {kk: vv for kk, vv in v.items() if kk != 'id'} for k, v in leases.items()}\n"
            "cA = {k: v for k, v in dA['coordinator'].items() if k != 'id'}\n"
            "cB = {k: v for k, v in dB['coordinator'].items() if k != 'id'}\n"
            "out = {\n"
            "  'coordA': cA, 'coordB': cB,\n"
            "  'leasesA': strip_ids(dA['leases']), 'leasesB': strip_ids(dB['leases']),\n"
            "  'a_is_holder': dA['coordinator']['holder'] == sA.node_id,\n"
            "}\n",
            second_root=second,
        )
        # Coordinator + lease projections are node-identity-independent (holder rides the payload) => the
        # two replicas reduce to IDENTICAL structure/state/epoch after cross-replay (modulo local row id).
        self.assertEqual(out["coordA"], out["coordB"])
        self.assertEqual(out["leasesA"], out["leasesB"])
        self.assertTrue(out["a_is_holder"])
        self.assertEqual(out["leasesA"]["p/main"]["state"], "free")  # released
        self.assertEqual(out["coordA"]["epoch"], 1)


class GrantorAndHolderGateTest(_ScratchSubprocess):
    def test_non_coordinator_grant_refused(self):
        # A well-formed fence declaration does not buy authority: the coordinator gate runs FIRST, so a
        # non-coordinator is told it lacks standing rather than being asked for a fresher epoch.
        out = self.plane("s = make_store(); co.grant_lease(s, 'p/s', s.node_id, summary='g', assumed_epoch=0); out = {}")
        self.assertEqual(out["_denied"], "DENIED_NOT_COORDINATOR")
        self.assertEqual(out["_exit"], 2)

    def test_non_coordinator_transfer_and_revoke_refused(self):
        out = self.plane("s = make_store(); co.transfer_coordinator(s, 'nOther', summary='t', assumed_epoch=0); out = {}")
        self.assertEqual(out["_denied"], "DENIED_NOT_COORDINATOR")
        out2 = self.plane("s = make_store(); co.revoke_lease(s, 'p/s', summary='rv', assumed_epoch=0); out = {}")
        self.assertEqual(out2["_denied"], "DENIED_NOT_COORDINATOR")

    def test_grant_allowed_after_claim(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "g = co.grant_lease(s, 'p/s', s.node_id, summary='g', assumed_epoch=epoch(s));"
            "out = {'status': g['status'], 'epoch': g['epoch'], 'seq': g['grant_seq']}"
        )
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["epoch"], 1)
        self.assertEqual(out["seq"], 1)

    def test_release_by_stranger_refused(self):
        # A holds the lease (payload.holder = a foreign node); THIS node is not the holder => release
        # refuses DENIED_NOT_HOLDER.
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "co.grant_lease(s, 'p/s', 'nSomeoneElse00', summary='g', assumed_epoch=epoch(s));"
            "co.release_lease(s, 'p/s'); out = {}"
        )
        self.assertEqual(out["_denied"], "DENIED_NOT_HOLDER")
        self.assertEqual(out["_exit"], 2)

    def test_release_nonexistent_lease_refused(self):
        out = self.plane("s = make_store(); co.release_lease(s, 'p/nope'); out = {}")
        self.assertEqual(out["_denied"], "DENIED_LEASE_NOT_HELD")


class GrantSeqTest(_ScratchSubprocess):
    def test_renew_bumps_seq_and_reducer_picks_highest(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "g1 = co.grant_lease(s, 'p/s', s.node_id, summary='g', assumed_epoch=epoch(s));"
            "r1 = co.renew_lease(s, 'p/s', summary='rn', assumed_epoch=epoch(s));"
            "r2 = co.renew_lease(s, 'p/s', summary='rn2', assumed_epoch=epoch(s));"
            "lease = co.current_leases(s)['p/s'];"
            "out = {'g1_seq': g1['grant_seq'], 'r1_seq': r1['grant_seq'], 'r2_seq': r2['grant_seq'], 'winner_seq': lease['grant_seq'], 'state': lease['state']}"
        )
        self.assertEqual(out["g1_seq"], 1)
        self.assertEqual(out["r1_seq"], 2)
        self.assertEqual(out["r2_seq"], 3)
        self.assertEqual(out["winner_seq"], 3)  # reducer picks the highest grant_seq at that epoch
        self.assertEqual(out["state"], "held")

    def test_renew_without_active_grant_refused(self):
        out = self.plane("s = make_store(); co.claim_coordinator(s, summary='c'); co.renew_lease(s, 'p/none', assumed_epoch=epoch(s)); out = {}")
        self.assertEqual(out["_denied"], "DENIED_LEASE_NOT_HELD")


class ExpiryTest(_ScratchSubprocess):
    def test_ttl_grant_expires_and_sweep_is_idempotent(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "g = co.grant_lease(s, 'p/s', s.node_id, ttl_s=1, summary='g', assumed_epoch=epoch(s));"
            "past = g['expires_at'];"
            "future = '2999-01-01T00:00:00+00:00';"
            "reduced = reducers.reduce_lease(s.coord_events(), now=future)['p/s'];"
            "sw1 = co.sweep_expired(s, now=future);"
            "sw2 = co.sweep_expired(s, now=future);"
            "expired_events = [r for r in s.coord_events() if r['event_kind']=='lease' and r['marker']=='expired'];"
            "out = {'state': reduced['state'], 'holder': reduced['holder'], 'sw1': len(sw1['swept']), 'sw2': len(sw2['swept']), 'n_expired': len(expired_events)}"
        )
        self.assertEqual(out["state"], "expired")
        self.assertIsNone(out["holder"])
        self.assertEqual(out["sw1"], 1)  # first sweep materializes one lease/expired
        self.assertEqual(out["sw2"], 0)  # idempotent: second sweep appends nothing
        self.assertEqual(out["n_expired"], 1)

    def test_expiry_releases_scope_for_new_grant(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "co.grant_lease(s, 'p/s', s.node_id, ttl_s=1, summary='g', assumed_epoch=epoch(s));"
            "future = '2999-01-01T00:00:00+00:00';"
            "co.sweep_expired(s, now=future);"
            "# after expiry+sweep the scope is free; a new grant takes it cleanly\n"
            "g2 = co.grant_lease(s, 'p/s', s.node_id, summary='g2', assumed_epoch=epoch(s));"
            "lease = co.current_leases(s)['p/s'];"
            "out = {'state': lease['state'], 'seq': lease['grant_seq'], 'holder_is_self': lease['holder'] == s.node_id}"
        )
        self.assertEqual(out["state"], "held")
        self.assertTrue(out["holder_is_self"])


class ContestedClaimTest(_ScratchSubprocess):
    def test_contested_claim_records_conflict_and_does_not_displace(self):
        # A (a foreign node, injected as a granted event) holds; THIS node claims => conflict recorded,
        # reducer still shows A, and the return says contested.
        out = self.plane(
            "s = make_store();"
            "# inject a foreign granted holder 'nAAAA' at epoch 1\n"
            "s.append_coord_event('coordinator', 'granted', summary='foreign grant', epoch=1, payload={'mode':'roaming','to_node':'nAAAA00000000'});"
            "r = co.claim_coordinator(s, summary='mine');"
            "coord = co.current_coordinator(s);"
            "conflicts = [c for c in s.coord_events() if c['event_kind']=='conflict' and c['marker']=='detected'];"
            "would = conflicts[0]['payload']['would_block'] if conflicts else None;"
            "out = {'contested': r['contested'], 'status': r['status'], 'holder': coord['holder'], 'would': would, 'n_conflict': len(conflicts)}"
        )
        self.assertTrue(out["contested"])
        self.assertEqual(out["status"], "RECORDED")
        self.assertEqual(out["holder"], "nAAAA00000000")  # reducer keeps the granted holder
        self.assertEqual(out["would"], "CONTESTED_CLAIM")
        self.assertEqual(out["n_conflict"], 1)


class TransferTest(_ScratchSubprocess):
    def test_transfer_moves_holder_and_old_epoch_replay_does_not_displace(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"  # self holds epoch 1
            "t = co.transfer_coordinator(s, 'nBBBB00000000', summary='xfer', assumed_epoch=epoch(s));"
            "coord = co.current_coordinator(s);"
            "# replay an OLD-epoch self-grant (epoch 1) far in the future -- must NOT win over epoch 2\n"
            "s.append_coord_event('coordinator', 'granted', summary='old replay', epoch=1, payload={'mode':'roaming'});"
            "coord2 = co.current_coordinator(s);"
            "out = {'to': t['to_node'], 'epoch': t['epoch'], 'holder': coord['holder'], 'holder2': coord2['holder'], 'epoch2': coord2['epoch']}"
        )
        self.assertEqual(out["to"], "nBBBB00000000")
        self.assertEqual(out["epoch"], 2)
        self.assertEqual(out["holder"], "nBBBB00000000")  # read from payload.to_node
        self.assertEqual(out["holder2"], "nBBBB00000000")  # old-epoch replay did not displace
        self.assertEqual(out["epoch2"], 2)

    def test_transfer_advances_past_the_ledger_high_watermark(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "# A higher bare claim is non-authoritative, but still advances the durable epoch watermark.\n"
            "s.append_coord_event('coordinator', 'claimed', summary='contested', epoch=7, payload={'mode':'roaming','to_node':'nOther000000'});"
            "before = co.current_coordinator(s);"
            "t = co.transfer_coordinator(s, 'nBBBB00000000', summary='xfer', assumed_epoch=epoch(s));"
            "after = co.current_coordinator(s);"
            "out = {'before_holder': before['holder'], 'before_epoch': before['epoch'], 'transfer_epoch': t['epoch'], 'after_holder': after['holder'], 'after_epoch': after['epoch']}"
        )
        self.assertEqual(out["before_epoch"], 1)
        self.assertEqual(out["transfer_epoch"], 8)
        self.assertEqual(out["after_epoch"], 8)
        self.assertEqual(out["after_holder"], "nBBBB00000000")


class EpochFenceEnforcementTest(_ScratchSubprocess):
    def test_stale_assumed_epoch_records_conflict_then_refuses(self):
        # M10b flipped the M10a record-and-proceed: a stale assumed_epoch STILL records the
        # conflict/detected audit event, THEN raises DENIED_STALE_FENCE, and the lease is NOT granted.
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"  # current epoch 1
            "denied = None\n"
            "try:\n"
            "    co.grant_lease(s, 'p/s', s.node_id, summary='g', assumed_epoch=0)\n"
            "except KaizenDenied as e:\n"
            "    denied = e.code\n"
            "conflicts = [c for c in s.coord_events() if c['event_kind']=='conflict' and c['marker']=='detected']\n"
            "would = conflicts[0]['payload']['would_block'] if conflicts else None\n"
            "leases = co.current_leases(s)\n"
            "out = {'denied': denied, 'would': would, 'n_conflict': len(conflicts), 'granted': 'p/s' in leases}\n"
        )
        self.assertEqual(out["denied"], "DENIED_STALE_FENCE")  # M10b: enforcement REFUSES
        self.assertEqual(out["would"], "DENIED_STALE_FENCE")  # the audit event was still written first
        self.assertEqual(out["n_conflict"], 1)
        self.assertFalse(out["granted"])  # the grant did NOT happen (refused before the append)

    def test_matching_assumed_epoch_records_no_conflict(self):
        out = self.plane(
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "co.grant_lease(s, 'p/s', s.node_id, summary='g', assumed_epoch=1);"  # matches current
            "conflicts = [c for c in s.coord_events() if c['event_kind']=='conflict'];"
            "out = {'n_conflict': len(conflicts)}"
        )
        self.assertEqual(out["n_conflict"], 0)


class TwoNodeEpochFenceLifecycleTest(_ScratchSubprocess):
    """The fence is ENGAGED, not merely implemented: a full two-node grant/renew/transfer/revoke
    lifecycle in which every leadership-sensitive mutation must DECLARE the coordinator epoch it
    believes it is acting under.

    A stale declaration refuses DENIED_STALE_FENCE and a MISSING one refuses
    DENIED_FENCE_EPOCH_REQUIRED -- both after appending the conflict/detected audit event, because a
    default that disables the check is indistinguishable in effect from having no check. Two real
    scratch planes with distinct node identities: A claims, grants and renews B's lease, then hands
    the role to B; B replays A's ledger and revokes under the NEW epoch. The refusals are asserted on
    BOTH nodes, so the fence is proven to travel with the role rather than with one store."""

    def test_two_node_grant_renew_transfer_revoke_refuses_stale_and_missing_epochs(self):
        second = self._initialized_root("coord-secondary-")
        out = self.plane(
            "import os\n"
            "dbA = os.path.join(os.environ['KAIZEN_REPO_ROOT'], 'AI', 'db', 'fleet.db')\n"
            "dbB = os.path.join(os.environ['KZ_SECOND_ROOT'], 'AI', 'db', 'fleet.db')\n"
            "sA = make_store(db_path=dbA, node={'node_id': 'nNodeA0000001'})\n"
            "sB = make_store(db_path=dbB, node={'node_id': 'nNodeB0000001'})\n"
            "def replay(src, dst):\n"
            "    for r in src.coord_events():\n"
            "        dst.append_coord_event(r['event_kind'], r['marker'], summary='replay', scope_key=r.get('scope_key'), epoch=r.get('epoch'), payload=r.get('payload'), source_event_id=r['id'])\n"
            "def refuse(call):\n"
            "    try:\n"
            "        call()\n"
            "        return 'NOT-RAISED'\n"
            "    except KaizenDenied as e:\n"
            "        return e.code\n"
            "def blocked(store):\n"
            "    counts = {}\n"
            "    for c in store.coord_events():\n"
            "        if c['event_kind'] == 'conflict' and c['marker'] == 'detected':\n"
            "            w = c['payload']['would_block']\n"
            "            counts[w] = counts.get(w, 0) + 1\n"
            "    return counts\n"
            "out = {}\n"
            "co.claim_coordinator(sA, summary='A claims the role.')\n"
            "eA = co.current_coordinator(sA)['epoch']\n"
            "out['epoch_a'] = eA\n"
            "# A grants and renews B's lease under its TRUE epoch -- the fenced path still works.\n"
            "out['grant'] = co.grant_lease(sA, 'p/two-node', sB.node_id, ttl_s=10**9, summary='A grants B.', assumed_epoch=eA)['status']\n"
            "out['renew'] = co.renew_lease(sA, 'p/two-node', ttl_s=10**9, summary='A renews B.', assumed_epoch=eA)['status']\n"
            "out['clean_conflicts'] = blocked(sA)\n"
            "# Every grantor mutation with a STALE epoch is refused.\n"
            "out['stale_grant'] = refuse(lambda: co.grant_lease(sA, 'p/stale', sB.node_id, summary='stale grant', assumed_epoch=eA - 1))\n"
            "out['stale_renew'] = refuse(lambda: co.renew_lease(sA, 'p/two-node', summary='stale renew', assumed_epoch=eA - 1))\n"
            "out['stale_revoke'] = refuse(lambda: co.revoke_lease(sA, 'p/two-node', summary='stale revoke', assumed_epoch=eA - 1))\n"
            "out['stale_transfer'] = refuse(lambda: co.transfer_coordinator(sA, sB.node_id, summary='stale transfer', assumed_epoch=eA - 1))\n"
            "# Every grantor mutation with a MISSING epoch is refused the same way.\n"
            "out['missing_grant'] = refuse(lambda: co.grant_lease(sA, 'p/missing', sB.node_id, summary='unfenced grant', assumed_epoch=None))\n"
            "out['missing_renew'] = refuse(lambda: co.renew_lease(sA, 'p/two-node', summary='unfenced renew', assumed_epoch=None))\n"
            "out['missing_revoke'] = refuse(lambda: co.revoke_lease(sA, 'p/two-node', summary='unfenced revoke', assumed_epoch=None))\n"
            "out['missing_transfer'] = refuse(lambda: co.transfer_coordinator(sA, sB.node_id, summary='unfenced transfer', assumed_epoch=None))\n"
            "out['blocked_a'] = blocked(sA)\n"
            "# Nothing leaked past a refusal: no scope was granted, the role never moved.\n"
            "leasesA = co.current_leases(sA)\n"
            "out['refused_scopes_absent'] = ('p/stale' not in leasesA) and ('p/missing' not in leasesA)\n"
            "out['still_a'] = co.current_coordinator(sA)['holder'] == sA.node_id\n"
            "# The role moves under a TRUE epoch; B replays the ledger and reduces itself the holder.\n"
            "t = co.transfer_coordinator(sA, sB.node_id, summary='A hands the role to B.', assumed_epoch=eA)\n"
            "out['transfer_epoch'] = t['epoch']\n"
            "replay(sA, sB)\n"
            "eB = co.current_coordinator(sB)['epoch']\n"
            "out['epoch_b'] = eB\n"
            "out['b_holds'] = co.current_coordinator(sB)['holder'] == sB.node_id\n"
            "# The fence travelled with the role: B's stale (A's old epoch) and unfenced revokes refuse.\n"
            "out['b_stale_revoke'] = refuse(lambda: co.revoke_lease(sB, 'p/two-node', summary='B stale revoke', assumed_epoch=eA))\n"
            "out['b_missing_revoke'] = refuse(lambda: co.revoke_lease(sB, 'p/two-node', summary='B unfenced revoke', assumed_epoch=None))\n"
            "out['blocked_b'] = blocked(sB)\n"
            "# The correctly fenced revoke closes the lifecycle.\n"
            "out['b_revoke'] = co.revoke_lease(sB, 'p/two-node', summary='B revokes the lease.', assumed_epoch=eB)['status']\n"
            "out['final_state'] = co.current_leases(sB)['p/two-node']['state']\n",
            second_root=second,
        )
        self.assertEqual(out.get("epoch_a"), 1, out)
        self.assertEqual(out["grant"], "OK", out)
        self.assertEqual(out["renew"], "OK", out)
        self.assertEqual(out["clean_conflicts"], {}, "a correctly fenced mutation records no conflict")

        for key in ("stale_grant", "stale_renew", "stale_revoke", "stale_transfer"):
            self.assertEqual(out[key], "DENIED_STALE_FENCE", f"{key}: {out}")
        for key in ("missing_grant", "missing_renew", "missing_revoke", "missing_transfer"):
            self.assertEqual(out[key], "DENIED_FENCE_EPOCH_REQUIRED", f"{key}: {out}")
        # Both refusal families are ledger-visible: one conflict/detected per refused mutation.
        self.assertEqual(
            out["blocked_a"], {"DENIED_STALE_FENCE": 4, "DENIED_FENCE_EPOCH_REQUIRED": 4}, out
        )
        self.assertTrue(out["refused_scopes_absent"], "a refused grant must append nothing")
        self.assertTrue(out["still_a"], "a refused transfer must not move the role")

        self.assertEqual(out["transfer_epoch"], 2, out)
        self.assertEqual(out["epoch_b"], 2, out)
        self.assertTrue(out["b_holds"], "the transfer must make B the reduced coordinator")
        self.assertEqual(out["b_stale_revoke"], "DENIED_STALE_FENCE", out)
        self.assertEqual(out["b_missing_revoke"], "DENIED_FENCE_EPOCH_REQUIRED", out)
        # B carries A's eight replayed conflicts plus the two it recorded itself.
        self.assertEqual(
            out["blocked_b"], {"DENIED_STALE_FENCE": 5, "DENIED_FENCE_EPOCH_REQUIRED": 5}, out
        )
        self.assertEqual(out["b_revoke"], "OK", out)
        self.assertEqual(out["final_state"], "free", out)


class ShadowHandoffTest(_ScratchSubprocess):
    def test_default_flags_write_patch_artifact_no_push_no_commit(self):
        out = self.plane(
            "repo = make_repo(); art = make_owned_directory('artifacts', 'handoff-');"
            "s = make_store(); co.claim_coordinator(s, summary='c'); co.grant_lease(s, 'p/main', s.node_id, summary='g', assumed_epoch=epoch(s));"
            "rec = co.HandoffEngine(s, repo, artifact_dir=art).shadow_handoff('p/main');"
            "markers = [r['marker'] for r in s.coord_events() if r['event_kind']=='handoff'];"
            "out = {'status': rec['status'], 'markers': markers, 'artifact': bool(rec['artifact']), 'pushed_sha': rec['pushed_sha'], 'loglines': git_loglines(repo)};"
        )
        self.assertEqual(out["status"], "OK")
        # started -> released -> completed in order, NO pushed event.
        self.assertEqual(out["markers"], ["started", "released", "completed"])
        self.assertTrue(out["artifact"])
        self.assertIsNone(out["pushed_sha"])
        self.assertEqual(out["loglines"], 1)  # no commit made (git log unchanged)

    def test_allow_flags_commit_and_push_confirmed(self):
        out = self.plane(
            "repo = make_repo(); hub = make_hub();"
            "s = make_store(); co.claim_coordinator(s, summary='c'); co.grant_lease(s, 'p/feat', s.node_id, summary='g', assumed_epoch=epoch(s));"
            "Path(repo, 'b.txt').write_text('change', encoding='utf-8');"
            "rec = co.HandoffEngine(s, repo, hub_remote=hub, allow_wip_commit=True, allow_push=True).shadow_handoff('p/feat');"
            "markers = [r['marker'] for r in s.coord_events() if r['event_kind']=='handoff'];"
            "out = {'status': rec['status'], 'markers': markers, 'wip_commit': bool(rec['wip_commit']), 'pushed_sha': bool(rec['pushed_sha']), 'loglines': git_loglines(repo)};"
        )
        self.assertEqual(out["status"], "OK")
        self.assertIn("pushed", out["markers"])  # a real, confirmed push emitted handoff/pushed
        self.assertTrue(out["wip_commit"])
        self.assertTrue(out["pushed_sha"])
        self.assertEqual(out["loglines"], 2)  # WIP commit exists on the branch

    def test_dirty_non_holder_records_divergence_without_raising(self):
        out = self.plane(
            "repo = make_repo(); art = make_owned_directory('artifacts', 'handoff-');"
            "s = make_store(); co.claim_coordinator(s, summary='c');"
            "# grant to a FOREIGN holder so THIS node is a non-holder; then dirty the tree\n"
            "co.grant_lease(s, 'p/main', 'nForeign00000', summary='g', assumed_epoch=epoch(s));"
            "Path(repo, 'dirty.txt').write_text('uncommitted', encoding='utf-8');"
            "rec = co.HandoffEngine(s, repo, artifact_dir=art).shadow_handoff('p/main');"
            "divs = [d for d in s.coord_events() if d['event_kind']=='divergence' and d['marker']=='detected'];"
            "reasons = [d['payload']['would_block'] for d in divs];"
            "out = {'status': rec['status'], 'reasons': reasons, 'divergences': rec['divergences']};"
        )
        self.assertEqual(out["status"], "OK")  # sequence completed; nothing raised
        self.assertIn("DIRTY_NON_HOLDER", out["reasons"])
        self.assertIn("DIRTY_NON_HOLDER", out["divergences"])

    def test_step_exception_aborts_truthfully(self):
        out = self.plane(
            "repo = make_owned_directory('repositories', 'coord-failure-')\n"
            "s = make_store()\n"
            "co.claim_coordinator(s, summary='c')\n"
            "co.grant_lease(s, 'p/x', s.node_id, summary='g', assumed_epoch=epoch(s))\n"
            "def bad(*a, **k):\n"
            "    raise RuntimeError('injected git failure')\n"
            "rec = co.HandoffEngine(s, repo, git_runner=bad).shadow_handoff('p/x')\n"
            "markers = [r['marker'] for r in s.coord_events() if r['event_kind']=='handoff']\n"
            "out = {'status': rec['status'], 'failed_step': rec.get('failed_step'), 'markers': markers, 'has_aborted_id': 'aborted_id' in rec}\n"
        )
        self.assertEqual(out["status"], "ABORTED")
        self.assertEqual(out["failed_step"], "snapshot")  # dies at the first git call
        self.assertEqual(out["markers"], ["started", "aborted"])
        self.assertTrue(out["has_aborted_id"])


class VocabularyDisciplineTest(_ScratchSubprocess):
    def test_every_emitted_kind_marker_is_registered(self):
        # Drive the full engine surface, then assert every emitted (kind, marker) is in the registry
        # matrix -- M10a adds PRODUCERS only, never a new (kind, marker) pair.
        out = self.plane(
            "from kaizen_components.schemas.registry import COORD_EVENT_KIND_MARKERS as M\n"
            "repo = make_repo(); art = make_owned_directory('artifacts', 'handoff-')\n"
            "s = make_store()\n"
            "co.claim_coordinator(s, summary='c')\n"
            "co.request_lease(s, 'p/main', summary='r')\n"
            "co.grant_lease(s, 'p/main', s.node_id, summary='g', assumed_epoch=epoch(s))\n"
            "co.renew_lease(s, 'p/main', summary='rn', assumed_epoch=epoch(s))\n"
            "# A stale-fence attempt RECORDS the conflict/detected then REFUSES (M10b), and a MISSING\n"
            "# epoch does the same; catch both so the drive continues -- the conflict family is produced\n"
            "# by the pre-raise audit append on either path.\n"
            "for bad in (0, None):\n"
            "    try:\n"
            "        co.grant_lease(s, 'p/other', s.node_id, summary='g2', assumed_epoch=bad)\n"
            "    except KaizenDenied:\n"
            "        pass\n"
            "co.grant_lease(s, 'p/other', s.node_id, summary='g2b', assumed_epoch=epoch(s))\n"  # a real grant
            "co.revoke_lease(s, 'p/other', summary='rv', assumed_epoch=epoch(s))\n"
            "co.transfer_coordinator(s, 'nZZZZ00000000', summary='xfer', assumed_epoch=epoch(s))\n"
            "co.HandoffEngine(s, repo, artifact_dir=art).shadow_handoff('p/main')\n"
            "pairs = sorted({(r['event_kind'], r['marker']) for r in s.coord_events()})\n"
            "bad = [p for p in pairs if p[0] not in M or p[1] not in M[p[0]]]\n"
            "out = {'pairs': pairs, 'bad': bad}\n"
        )
        self.assertEqual(out["bad"], [], f"unregistered (kind, marker) pairs emitted: {out['bad']}")
        # sanity: the drive really produced coordinator + lease + handoff + conflict families.
        kinds = {p[0] for p in out["pairs"]}
        for kind in ("coordinator", "lease", "handoff", "conflict"):
            self.assertIn(kind, kinds)


class GrantorEpochFenceTest(GrantorEpochFencePart, unittest.TestCase):
    """The fence is ENGAGED and ``assumed_epoch`` is REQUIRED, proven statically (task 1.13).

    Cases in ``tests/fence_contract_cases/grantor_fence.py``. Mounted here because this file owns the
    fence's behavioural proof, and mounted in a core-lane module as well: the sweep parses source and
    starts no subprocess, so the lane that runs on every change must be able to catch a reintroduced
    default without waiting for the owner-run slow lane.
    """


if __name__ == "__main__":
    unittest.main()
