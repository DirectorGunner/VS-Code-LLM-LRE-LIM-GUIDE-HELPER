"""Static test mixins for reconcile."""

from __future__ import annotations

from tests._reconcile_target_support import (
    FakeStore,
    FleetStore,
    KaizenDenied,
    _ACTIVE,
    _NOW,
    _OBSERVE,
    _OLD,
    _grant_to,
    _heartbeat_at,
    coordination,
    reconcile,
    reducers,
)
class SweepStaleNodeTestPart1:
    def test_stale_node_lease_reclaimed_and_dispatch_canceled(self) -> None:
        # EXIT (plan §5.3 M15): "dead node's runs finalized by survivor" -- the LEDGER-visible state (its
        # lease + its targeted dispatch) is finalized by the survivor.
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nDead00000002", _OLD)
        _heartbeat_at(store, "nSurvivor0001", _NOW)  # survivor is fresh
        # The dead node HOLDS a lease.
        _grant_to(store, "p/alpha", "nDead00000002", grantor="nSurvivor0001", epoch=1)
        # A non-terminal dispatch TARGETS the dead node (fleet.db remote_dispatches row + coord event).
        store.seed_dispatch("d1", target_node="nDead00000002", scope_key="p/alpha")

        result = reconcile.sweep_stale_nodes(store, now=_NOW)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(len(result["stale"]), 1)
        entry = result["stale"][0]
        self.assertEqual(entry["node"], "nDead00000002")
        self.assertEqual(entry["leases_reclaimed"], ["p/alpha"])
        self.assertEqual(entry["dispatches_canceled"], ["d1"])
        self.assertGreater(entry["age_s"], 0)
        # The lease/expired frees the scope: reduce_lease now shows it FREE.
        leases = coordination.current_leases(store, now=_NOW)
        self.assertEqual(leases["p/alpha"]["state"], "free")
        # The lease/expired carries the reclamation provenance + reuses the sweep_expired grant_seq shape.
        expired = [e for e in store.coord_events() if e["event_kind"] == "lease" and e["marker"] == "expired"]
        self.assertEqual(len(expired), 1)
        self.assertEqual(expired[0]["payload"]["reclaimed_from"], "nDead00000002")
        self.assertEqual(expired[0]["payload"]["reason"], "heartbeat-stale")
        self.assertIn("grant_seq", expired[0]["payload"])
        # The dispatch is canceled (terminal).
        canceled = [e for e in store.coord_events() if e["event_kind"] == "dispatch" and e["marker"] == "canceled"]
        self.assertEqual(len(canceled), 1)

class SweepFalseOrphanGuardTestPart1:

    def test_age_below_stale_after_untouched(self) -> None:
        store = FakeStore("nSurvivor0001")
        # heartbeat 100s ago; stale_after=900 -> not stale.
        recent = "2026-07-09T11:58:20+00:00"  # 100s before _NOW
        _heartbeat_at(store, "nMaybe00000002", recent)
        _grant_to(store, "p/alpha", "nMaybe00000002", grantor="nSurvivor0001", epoch=1)
        result = reconcile.sweep_stale_nodes(store, now=_NOW, stale_after_s=900, skew_margin_s=120)
        self.assertEqual(result["stale"], [])
        self.assertFalse([e for e in store.coord_events() if e["event_kind"] == "lease" and e["marker"] == "expired"])

    def test_age_inside_skew_margin_untouched(self) -> None:
        # THE MARGIN CASE (explicit): age is PAST stale_after but INSIDE stale_after + skew_margin -> NOT
        # stale (the skew tolerance).
        store = FakeStore("nSurvivor0001")
        # age = 960s: > stale_after(900) but < 900+120=1020 -> inside the margin, untouched.
        margin_hb = "2026-07-09T11:44:00+00:00"  # 960s before _NOW
        _heartbeat_at(store, "nSkew00000002", margin_hb)
        _grant_to(store, "p/alpha", "nSkew00000002", grantor="nSurvivor0001", epoch=1)
        result = reconcile.sweep_stale_nodes(store, now=_NOW, stale_after_s=900, skew_margin_s=120)
        self.assertEqual(result["stale"], [])

    def test_age_past_margin_is_stale(self) -> None:
        # Just past the margin (age = 1080s > 1020) -> stale (the boundary is exclusive-above).
        store = FakeStore("nSurvivor0001")
        past_hb = "2026-07-09T11:42:00+00:00"  # 1080s before _NOW
        _heartbeat_at(store, "nGone00000002", past_hb)
        _grant_to(store, "p/alpha", "nGone00000002", grantor="nSurvivor0001", epoch=1)
        result = reconcile.sweep_stale_nodes(store, now=_NOW, stale_after_s=900, skew_margin_s=120)
        self.assertEqual([s["node"] for s in result["stale"]], ["nGone00000002"])

    def test_self_never_swept(self) -> None:
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nSurvivor0001", _OLD)  # even a STALE self is not swept (fail-safe)
        _grant_to(store, "p/self", "nSurvivor0001", grantor="nSurvivor0001", epoch=1)
        result = reconcile.sweep_stale_nodes(store, now=_NOW, stale_after_s=900, skew_margin_s=120)
        self.assertEqual(result["stale"], [])

    def test_no_heartbeat_ever_untouched(self) -> None:
        # A node registered but NEVER heartbeat -> unknown, not dead -> untouched.
        store = FakeStore("nSurvivor0001")
        store.inject("node", "registered", node_id="nSilent00000002", payload={"role": "worker", "tailnet_name": "n"}, created_at=_OLD)
        _grant_to(store, "p/alpha", "nSilent00000002", grantor="nSurvivor0001", epoch=1)
        result = reconcile.sweep_stale_nodes(store, now=_NOW, stale_after_s=900, skew_margin_s=120)
        self.assertEqual(result["stale"], [])
        self.assertFalse([e for e in store.coord_events() if e["event_kind"] == "lease" and e["marker"] == "expired"])

    def test_retired_node_untouched(self) -> None:
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nRetired00002", _OLD)
        store.inject("node", "retired", node_id="nRetired00002", created_at=_OLD)  # already terminal
        _grant_to(store, "p/alpha", "nRetired00002", grantor="nSurvivor0001", epoch=1)
        result = reconcile.sweep_stale_nodes(store, now=_NOW, stale_after_s=900, skew_margin_s=120)
        self.assertEqual(result["stale"], [])

class SweepIdempotentTestPart1:
    def test_second_sweep_appends_nothing(self) -> None:
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nDead00000002", _OLD)
        _grant_to(store, "p/alpha", "nDead00000002", grantor="nSurvivor0001", epoch=1)
        store.seed_dispatch("d1", target_node="nDead00000002", scope_key="p/alpha")
        reconcile.sweep_stale_nodes(store, now=_NOW)
        count_after_first = len(store.coord_events())
        # A second sweep: the lease is now free, the dispatch terminal -> nothing new appended.
        result2 = reconcile.sweep_stale_nodes(store, now=_NOW)
        self.assertEqual(len(store.coord_events()), count_after_first)
        # The node still reports as stale, but with nothing left to reclaim.
        entry = [s for s in result2["stale"] if s["node"] == "nDead00000002"][0]
        self.assertEqual(entry["leases_reclaimed"], [])
        self.assertEqual(entry["dispatches_canceled"], [])

class SweepStaleCoordinatorTestPart1:
    def test_stale_coordinator_records_divergence_but_role_not_displaced(self) -> None:
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nCoord00000002", _OLD)
        _heartbeat_at(store, "nSurvivor0001", _NOW)
        # The stale node is the reduced coordinator.
        store.inject("coordinator", "claimed", node_id="nCoord00000002", epoch=3, payload={"mode": "roaming"})
        store.inject("coordinator", "granted", node_id="nCoord00000002", epoch=3, payload={"mode": "roaming"})
        coord_before = reducers.reduce_coordinator(store.coord_events())
        self.assertEqual(coord_before["holder"], "nCoord00000002")

        result = reconcile.sweep_stale_nodes(store, now=_NOW)
        entry = [s for s in result["stale"] if s["node"] == "nCoord00000002"][0]
        self.assertTrue(entry["was_coordinator"])
        # A STALE_COORDINATOR divergence was recorded...
        divs = [e for e in store.coord_events() if e["event_kind"] == "divergence" and (e.get("payload") or {}).get("would_block") == "STALE_COORDINATOR"]
        self.assertEqual(len(divs), 1)
        self.assertEqual(divs[0]["payload"]["node"], "nCoord00000002")
        # ...but the role was NEVER auto-seized: the reduced coordinator is unchanged (still the stale node).
        coord_after = reducers.reduce_coordinator(store.coord_events())
        self.assertEqual(coord_after["holder"], "nCoord00000002")
        self.assertEqual(coord_after["epoch"], 3)

    def test_stale_coordinator_divergence_deduped_on_resweep(self) -> None:
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nCoord00000002", _OLD)
        store.inject("coordinator", "claimed", node_id="nCoord00000002", epoch=3, payload={"mode": "roaming"})
        store.inject("coordinator", "granted", node_id="nCoord00000002", epoch=3, payload={"mode": "roaming"})
        reconcile.sweep_stale_nodes(store, now=_NOW)
        divs1 = [e for e in store.coord_events() if (e.get("payload") or {}).get("would_block") == "STALE_COORDINATOR"]
        reconcile.sweep_stale_nodes(store, now=_NOW)
        divs2 = [e for e in store.coord_events() if (e.get("payload") or {}).get("would_block") == "STALE_COORDINATOR"]
        self.assertEqual(len(divs1), 1)
        self.assertEqual(len(divs2), 1)  # deduped: no second divergence at the same node+epoch

class SweepKaizenDbBoundaryTestPart1:
    def test_sweep_touches_only_fleet_db_never_a_kaizen_db_table(self) -> None:
        # STRUCTURAL PROOF (§3.2 boundary): the sweep finalizes SHARED (fleet.db) coordination state only.
        # The FakeStore models ONLY fleet.db (coord_events + remote_dispatches); it has NO kaizen.db handle
        # and NO agent_runs/approval_requests table. A full sweep -- reclaiming a lease + canceling a
        # targeted dispatch + recording a stale-coordinator divergence -- completes over it, and every
        # _read_all the sweep issued hit ONLY remote_dispatches (never agent_runs / approval_requests /
        # any kaizen.db table). A dead node's agent_runs live in ITS un-synced kaizen.db, out of reach.
        store = FakeStore("nSurvivor0001")
        _heartbeat_at(store, "nDead00000002", _OLD)
        _grant_to(store, "p/alpha", "nDead00000002", grantor="nSurvivor0001", epoch=1)
        store.seed_dispatch("d1", target_node="nDead00000002", scope_key="p/alpha")
        # Make the dead node the coordinator too, so all three reclamation legs fire.
        store.inject("coordinator", "granted", node_id="nDead00000002", epoch=2, payload={"mode": "roaming"})
        result = reconcile.sweep_stale_nodes(store, now=_NOW)
        self.assertEqual(result["status"], "OK")
        self.assertEqual([s["node"] for s in result["stale"]], ["nDead00000002"])
        entry = result["stale"][0]
        self.assertEqual(entry["leases_reclaimed"], ["p/alpha"])
        self.assertEqual(entry["dispatches_canceled"], ["d1"])
        self.assertTrue(entry["was_coordinator"])
        # Every DB read the sweep made hit ONLY fleet.db tables (nodes, remote_dispatches) -- NEVER a
        # kaizen.db table (agent_runs / approval_requests / agent_sessions). A dead node's agent_runs are
        # structurally out of reach (its own un-synced kaizen.db).
        self.assertTrue(store.reads)  # the sweep did read fleet.db
        for sql in store.reads:
            self.assertTrue(("remote_dispatches" in sql) or ("FROM nodes" in sql), sql)
            self.assertNotIn("agent_runs", sql)
            self.assertNotIn("approval_requests", sql)
            self.assertNotIn("agent_sessions", sql)

class SweepRealStoreTestPart1:
    def test_stale_node_reclaimed_via_real_reduced_heartbeat(self) -> None:
        # A REAL FleetStore: the survivor grants a lease to a second node identity, seeds that node an OLD
        # heartbeat via the coord ledger (reduce_nodes reads it), and sweeps it stale. Uses now= far in
        # the future so the seeded heartbeat is unambiguously stale.
        survivor = self.store("nSurvivor00001")
        coordination.claim_coordinator(survivor, summary="claim")
        # A far-future TTL so the lease is still HELD at now=2030 (staleness is about the HEARTBEAT, not
        # the lease expiry -- a huge ttl decouples the two so the reclaim path sees a held lease).
        coordination.grant_lease(survivor, "p/alpha", "nDead000000002", ttl_s=10**9, summary="grant",
                                 assumed_epoch=coordination.current_coordinator(survivor)["epoch"])
        # Seed the dead node's registration + an OLD heartbeat (a distinct identity over the same db file).
        dead = FleetStore(db_path=self.root / "fleet.db", node={"node_id": "nDead000000002", "created_at": "t"})
        self.addCleanup(dead.close)
        dead.append_coord_event("node", "registered", summary="Dead node.", payload={"role": "worker", "tailnet_name": "n"})
        dead.append_coord_event("heartbeat", "point", summary="Old heartbeat.", payload={"ts": _OLD})

        result = reconcile.sweep_stale_nodes(survivor, now="2030-01-01T00:00:00+00:00", stale_after_s=900, skew_margin_s=120)
        stale_nodes = [s["node"] for s in result["stale"]]
        self.assertIn("nDead000000002", stale_nodes)
        entry = [s for s in result["stale"] if s["node"] == "nDead000000002"][0]
        self.assertEqual(entry["leases_reclaimed"], ["p/alpha"])
        # The scope reduces free after the reclamation.
        self.assertEqual(coordination.current_leases(survivor, now="2030-01-01T00:00:00+00:00")["p/alpha"]["state"], "free")

class IsoShippedFlowTestPart1:

    SCOPE = "p/kz/taskA/nIso000000001/iso"

    def test_iso_self_grant_via_shipped_flow_is_discoverable_and_adopts(self) -> None:
        s = self.store("nIso000000001")
        coordination.claim_coordinator(s, isolated=True, summary="Iso role claim.")
        coordination.grant_lease(s, self.SCOPE, "nIso000000001", ttl_s=10**9, summary="Iso self grant.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        self.assertEqual(reconcile._my_iso_scopes(s), [self.SCOPE])
        result = reconcile.reconcile(s)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["adopted"], [self.SCOPE])

    def test_grant_to_other_node_under_iso_coordinator_not_stamped(self) -> None:
        s = self.store("nIso000000001")
        coordination.claim_coordinator(s, isolated=True, summary="Iso role claim.")
        coordination.grant_lease(s, self.SCOPE, "nPeer00000002", ttl_s=900, summary="Grant to peer.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        self.assertEqual(reconcile._my_iso_scopes(s), [])

    def test_grant_under_normal_coordinator_not_stamped(self) -> None:
        s = self.store("nIso000000001")
        coordination.claim_coordinator(s, summary="Normal role claim.")
        coordination.grant_lease(s, self.SCOPE, "nIso000000001", ttl_s=900, summary="Normal self grant.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        self.assertEqual(reconcile._my_iso_scopes(s), [])

    def test_renew_under_iso_coordinator_keeps_scope_discoverable(self) -> None:
        s = self.store("nIso000000001")
        coordination.claim_coordinator(s, isolated=True, summary="Iso role claim.")
        coordination.grant_lease(s, self.SCOPE, "nIso000000001", ttl_s=10**9, summary="Iso self grant.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        coordination.renew_lease(s, self.SCOPE, ttl_s=10**9, summary="Iso renew.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        self.assertEqual(reconcile._my_iso_scopes(s), [self.SCOPE])
        # The WINNING (renewal, grant_seq 2) grant itself carries the sentinel.
        grants = [e for e in s.coord_events() if e["event_kind"] == "lease" and e["marker"] == "granted"]
        winning = max(grants, key=lambda e: int((e.get("payload") or {}).get("grant_seq") or 0))
        self.assertEqual(int(winning["payload"]["grant_seq"]), 2)
        self.assertTrue(winning["payload"]["iso"])

    def test_coordinator_going_isolated_reclaims_into_iso_epoch(self) -> None:
        # Case (i): the roaming coordinator IS the node that loses the hub (default holder = interacted
        # node). Re-claiming itself isolated mints a FRESH iso epoch so subsequent self-grants stamp.
        s = self.store("nIso000000001")
        first = coordination.claim_coordinator(s, summary="Normal claim.")
        r = coordination.claim_coordinator(s, isolated=True, summary="Going isolated.")
        self.assertTrue(r["iso"])
        self.assertGreater(r["epoch"], first["epoch"])
        coordination.grant_lease(s, self.SCOPE, "nIso000000001", ttl_s=10**9, summary="Iso self grant.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        self.assertEqual(reconcile._my_iso_scopes(s), [self.SCOPE])

class IsolatedRoleFallbackTestPart1:

    def test_isolated_claim_assumes_role_over_roaming_holder(self) -> None:
        s = self.store("nIso000000001")
        away = FleetStore(db_path=self.root / "fleet.db", node={"node_id": "nAway00000002", "created_at": "t"})
        self.addCleanup(away.close)
        coordination.claim_coordinator(away, summary="Away node claims first.")
        r = coordination.claim_coordinator(s, isolated=True, summary="Iso fallback claim.")
        self.assertEqual(r["status"], "OK")
        self.assertTrue(r["contested"])
        self.assertTrue(r["iso"])
        self.assertEqual(r["holder"], "nIso000000001")
        coord = coordination.current_coordinator(s)
        self.assertEqual(coord["holder"], "nIso000000001")
        self.assertTrue(coord.get("iso"))
        # The contest is a durable audit record.
        assumed = [
            e for e in s.coord_events()
            if e["event_kind"] == "conflict" and (e.get("payload") or {}).get("iso_assumed")
        ]
        self.assertEqual(len(assumed), 1)
        self.assertEqual(assumed[0]["payload"]["current_holder"], "nAway00000002")
        # And the point of the fallback: fresh iso scope grants now work + are discoverable.
        coordination.grant_lease(s, "p/kz/t/nIso/iso", "nIso000000001", ttl_s=10**9, summary="Iso grant.",
                                 assumed_epoch=coordination.current_coordinator(s)["epoch"])
        self.assertEqual(reconcile._my_iso_scopes(s), ["p/kz/t/nIso/iso"])

    def test_isolated_claim_on_reachable_hub_refused(self) -> None:
        # A SYNCED store whose pull SUCCEEDS is not isolated: the iso claim must not mint iso authority.
        store = FakeStore("nIso000000001", synced=True)  # default pull_and_reduce succeeds
        store.inject("coordinator", "granted", node_id="nAway00000002", epoch=1, payload={"mode": "roaming"})
        with self.assertRaises(KaizenDenied) as ctx:
            coordination.claim_coordinator(store, isolated=True, summary="Not actually isolated.")
        self.assertEqual(ctx.exception.code, "DENIED_NOT_ISOLATED")

    def test_isolated_claim_verified_by_failing_pull_assumes(self) -> None:
        store = FakeStore("nIso000000001", synced=True)
        store.inject("coordinator", "granted", node_id="nAway00000002", epoch=1, payload={"mode": "roaming"})

        def boom(limit=None):  # noqa: ANN001, ARG001
            raise RuntimeError("partition")

        store.pull_and_reduce = boom  # type: ignore[assignment]
        r = coordination.claim_coordinator(store, isolated=True, summary="Verified isolated.")
        self.assertEqual(r["status"], "OK")
        self.assertTrue(r["iso"])

    def test_isolated_claim_against_pinned_holder_refused(self) -> None:
        store = FakeStore("nIso000000001", synced=False)  # probe skips; the PIN is the refusal
        store.inject("coordinator", "granted", node_id="nAway00000002", epoch=1, payload={"mode": "pinned"})
        with self.assertRaises(KaizenDenied) as ctx:
            coordination.claim_coordinator(store, isolated=True, summary="Iso vs pin.")
        self.assertEqual(ctx.exception.code, "DENIED_COORD_DIVERGED")

class D9CliTestPart1:

    def test_status_round_trips(self) -> None:
        rc, registered = self.kz(
            "D1", "--payload-json", '{"role":"worker"}', "--summary", "Register status fixture.", env=_OBSERVE
        )
        self.assertEqual(rc, 0, registered)
        rc, p = self.kz("D9", "--action", "status", "--summary", "Status.", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        self.assertEqual(p.get("status"), "OK", p)
        self.assertIn("can_work_local", p)
        self.assertTrue(p["can_work_local"])
        self.assertIn("iso_scopes", p)

    def test_sweep_round_trips(self) -> None:
        rc, p = self.kz("D9", "--action", "sweep", "--summary", "Sweep.", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        self.assertEqual(p.get("status"), "OK", p)
        self.assertIn("stale", p)
        self.assertIn("untouched", p)

    def test_reconcile_default_action_round_trips(self) -> None:
        # Default action is reconcile; a fresh plane has no iso scopes -> adopts nothing, no conflict.
        rc, p = self.kz("D9", "--summary", "Reconcile.", env=_OBSERVE)
        self.assertEqual(rc, 0, p)
        self.assertEqual(p.get("status"), "OK", p)
        self.assertEqual(p.get("adopted"), [], p)
        self.assertEqual(p.get("conflicts"), [], p)

    def test_off_mode_inert(self) -> None:
        rc, p = self.kz("D9", "--action", "status")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_DIST_MODE_OFF", p)

    def test_off_mode_creates_no_fleet_db(self) -> None:
        self.kz("D9", "--action", "sweep")
        self.assertFalse((self.root / "AI" / "db" / "fleet.db").exists())

    def test_bad_action_refused(self) -> None:
        rc, p = self.kz("D9", "--action", "bogus", "--summary", "x.", env=_ACTIVE)
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_RECONCILE_ACTION_REQUIRED", p)
