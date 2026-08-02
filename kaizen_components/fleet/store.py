"""FleetStore: the fleet.db handle + coord append/register/heartbeat/digest (v8 M9, plan §B.1 / §3.2).

The DAEMON-OWNED handle over ``fleet.db`` (the SEPARATE per-machine sqlite3 coordination DB; CP-4
replaced turso.sync merge replication with explicit hub-style event exchange over control_http). A
daemon MAY hold this handle long-lived; direct-open is BREAK-GLASS only when no live daemon holds the
pidfile (failure register #21). Ordering invariants encoded here:

- append is APPEND-ONLY and commits IMMEDIATELY -- a coord tx never stays open;
- ``pull_and_reduce`` re-runs the PURE reducers FRESH after every hub ingestion -- reduced coord
  state is NEVER cached across an ingest (ledger #24);
- the per-node ``max_seen_epoch`` watermark is persisted in **kaizen.db** (never exchanged), never in
  fleet.db -- so a hub restored from an old snapshot is detectable. M10b ENFORCES the regression
  check (``_check_epoch_regression``): on a hub-attached store, a reduced epoch below the stored
  watermark ⇒ ``DENIED_EPOCH_REGRESSION`` (hub-restore suspected; re-bootstrap per
  extension/runbooks/hub.md),
  with a one-shot ``KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1`` operator override. A local store
  (labs/tests) never refuses.

Retry discipline mirrors :mod:`kaizen_components.db`'s connect/execute shape but is FLEET-LOCAL: it does
NOT import ``db.connect`` (that is bound to kaizen.db). ``db.set_setting`` IS imported for the watermark
(connect-per-call kaizen.db; fleet/* is import-guard allowlisted).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from ..paths import FLEET_DB_PATH
from .coordination_store.events_and_nodes import FleetStoreEventsAndNodes
from .coordination_store.sync_and_digest import FleetStoreSyncAndDigest
from .store_support import _now, identity


class FleetStore(FleetStoreEventsAndNodes, FleetStoreSyncAndDigest):
    """Held fleet database handle with immediate writes and fresh reducer projections."""

def daemon_is_live() -> bool:
    """True iff a live supervisor daemon currently holds the workspace pidfile.

    Uses the supervisor's PIDFILE + the pid+nonce liveness idiom (same false-orphan guard: a reused pid
    is only 'live' if the pidfile is well-formed and the process exists). Imported lazily to avoid a
    load-order cycle and to keep a plain FleetStore construction free of supervisor imports."""
    from ..orchestration import children
    from ..orchestration.supervisor import PIDFILE

    if not PIDFILE.is_file():
        return False
    try:
        data = json.loads(PIDFILE.read_text(encoding="utf-8"))
        pid = int(data["pid"])
    except (ValueError, KeyError, OSError):
        return False
    return children.pid_alive(pid)

def open_store_breakglass(**kwargs: Any) -> FleetStore:
    """Break-glass direct-open of fleet.db, ONLY when no live daemon holds the pidfile (failure
    register #21). Refuses with DENIED_FLEET_DAEMON_LIVE when a daemon is live -- the daemon owns the
    handle and D*-ops must go through its loopback instead of a second opener."""
    if daemon_is_live():
        raise KaizenDenied(
            "DENIED_FLEET_DAEMON_LIVE",
            {
                "reason": "a live supervisor daemon holds the fleet.db handle",
                "required_action": "route the op through the daemon loopback; do not open a second fleet.db handle",
            },
            exit_code=2,
        )
    return FleetStore(**kwargs)


def open_store_readonly(**kwargs: Any) -> FleetStore:
    """Open an existing fleet plane read-only; never initialize or repair missing state."""
    db_path = Path(kwargs.get("db_path", FLEET_DB_PATH))
    if not db_path.is_file():
        raise KaizenDenied(
            "DENIED_FLEET_DB_MISSING",
            {"required_action": "run an explicit fleet write/start operation to initialize the fleet plane"},
            exit_code=2,
        )
    sidecars = [
        str(path)
        for suffix in ("-wal", "-shm", "-journal")
        if (path := Path(str(db_path) + suffix)).exists()
    ]
    if sidecars:
        raise KaizenDenied(
            "DENIED_FLEET_RECOVERY_REQUIRED",
            {
                "sidecars": sidecars,
                "required_action": "run an explicit fleet recovery/start operation before existing-only reads",
            },
            exit_code=2,
        )
    options = dict(kwargs)
    options["readonly"] = True
    return FleetStore(**options)


__all__ = ["FleetStore", "daemon_is_live", "open_store_breakglass", "open_store_readonly"]

