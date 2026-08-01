"""Static test mixins for reconcile."""

from __future__ import annotations

class SupervisorReconcileLoopbackTestPart1:
    def test_status_routes_through_daemon(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'fleet/reconcile', 'args': {'action': 'status'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertTrue(out["resp"]["can_work_local"])

    def test_sweep_routes_through_daemon(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'fleet/reconcile', 'args': {'action': 'sweep'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertIn("stale", out["resp"])

    def test_reconcile_adopts_iso_scope_over_the_daemon_store(self) -> None:
        # Seed an iso hold on the daemon's fleet.db (via the daemon's node identity + sentinel), then
        # reconcile over loopback: the scope is adopted (no overlap on a single-node plane).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components.fleet import coordination\n"
            "store = sup._fleet\n"
            "node = store.node_id\n"
            "sentinel = coordination._iso_sentinel(store)\n"
            "coordination.claim_coordinator(store, isolated=True, summary='iso claim')\n"
            "store.append_coord_event('lease', 'granted', summary='iso lease', scope_key='p/iso', epoch=9, payload={'grant_seq': 1, 'holder': node, 'mode': 'advisory', 'ttl_s': 900, 'expires_at': '2099-01-01T00:00:00+00:00', 'iso': True, 'iso_sentinel': sentinel})\n"
            "resp = sup._handle_control({'op': 'fleet/reconcile', 'args': {'action': 'reconcile'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["status"], "OK")
        self.assertEqual(out["resp"]["adopted"], ["p/iso"])
        self.assertEqual(out["resp"]["conflicts"], [])

    def test_bad_action_refused_over_loopback(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'fleet/reconcile', 'args': {'action': 'bogus'}})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        self.assertEqual(out["resp"]["code"], "DENIED_RECONCILE_ACTION_REQUIRED")
