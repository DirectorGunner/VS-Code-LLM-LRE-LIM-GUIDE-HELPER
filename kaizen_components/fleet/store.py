"""FleetStore: the fleet.db handle + coord append/register/heartbeat/digest.

The DAEMON-OWNED handle over ``fleet.db`` (the SEPARATE per-machine sqlite3 coordination DB,
replicated by explicit hub-style event exchange over control_http). A
daemon MAY hold this handle long-lived; direct-open is BREAK-GLASS only when no live daemon holds the
machine-wide holder record (holder.py). Ordering invariants encoded here:

- append is APPEND-ONLY and commits IMMEDIATELY, a coord tx never stays open;
- ``pull_and_reduce`` re-runs the PURE reducers FRESH after every hub ingestion, reduced coord
  state is NEVER cached across an ingest;
- the per-node ``max_seen_epoch`` is persisted in **kaizen.db** (never exchanged), never in
  fleet.db, so a hub restored from an old snapshot is detectable. The regression
  check is ENFORCED (``_check_epoch_regression``): on a hub-attached store, a reduced epoch below the stored
  max_seen_epoch ⇒ ``DENIED_EPOCH_REGRESSION`` (hub-restore suspected; re-bootstrap per
  vscode_ext/runbooks/hub.md),
  with a one-shot ``KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1`` operator override. A local store
  (labs/tests) never refuses.

Retry discipline mirrors :mod:`kaizen_components.db`'s connect/execute shape but is FLEET-LOCAL: it does
NOT import ``db.connect`` (that is bound to kaizen.db). ``db.set_setting`` IS imported for max_seen_epoch
(connect-per-call kaizen.db; fleet/* is import-guard allowlisted).
"""

from __future__ import annotations

from kaizen_components.language_text import word

from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from ..paths import FLEET_DB_PATH, shown_path
from . import holder
from .coordination_store.events_and_nodes import FleetStoreEventsAndNodes
from .coordination_store.sync_and_digest import FleetStoreSyncAndDigest
from .store_support import _now, identity


class FleetStore(FleetStoreEventsAndNodes, FleetStoreSyncAndDigest):
    """Held fleet database handle with immediate writes and fresh reducer projections."""

def daemon_is_live() -> bool:
    """True iff a live daemon on this machine holds the fleet.db handle.

    fleet.db is machine-wide, so the check reads the machine-wide holder record (holder.py) rather than any
    project's supervisor pidfile: a daemon of another project that holds the handle is found too. The pid+nonce
    liveness check also matches the nonce in the holder's private daemon pidfile."""
    return holder.holder_is_live()

def open_store_breakglass(**kwargs: Any) -> FleetStore:
    """Break-glass direct-open of fleet.db, ONLY when no live daemon holds the machine-wide holder record.
    Refuses with DENIED_FLEET_DAEMON_LIVE when a daemon is live, the daemon owns the
    handle and fleet ops must go through its loopback instead of a second opener."""
    if daemon_is_live():
        raise KaizenDenied(
            "DENIED_FLEET_DAEMON_LIVE",
            {
                "reason": word('runtime.manage.fleet_messages.store.held'),
                "required_action": word('runtime.manage.fleet_messages.store.loopback'),
            },
            exit_code=2,
        )
    _authority, release = holder.acquire_store_lock()
    try:
        return FleetStore(**kwargs, release_holder=release)
    except BaseException:
        release()
        raise


def open_store_readonly(**kwargs: Any) -> FleetStore:
    """Open an existing fleet plane read-only; never initialize or repair missing state."""
    db_path = Path(kwargs.get("db_path", FLEET_DB_PATH))
    if not db_path.is_file():
        raise KaizenDenied(
            "DENIED_FLEET_DB_MISSING",
            {"required_action": word('runtime.manage.fleet_messages.store.initialize')},
            exit_code=2,
        )
    sidecars = [
        shown_path(path)
        for suffix in ("-wal", "-shm", "-journal")
        if (path := Path(str(db_path) + suffix)).exists()
    ]
    if sidecars:
        raise KaizenDenied(
            "DENIED_FLEET_RECOVERY_REQUIRED",
            {
                "sidecars": sidecars,
                "required_action": word('runtime.manage.fleet_messages.store.recovery'),
            },
            exit_code=2,
        )
    options = dict(kwargs)
    options["readonly"] = True
    return FleetStore(**options)


__all__ = ["FleetStore", "daemon_is_live", "open_store_breakglass", "open_store_readonly"]

