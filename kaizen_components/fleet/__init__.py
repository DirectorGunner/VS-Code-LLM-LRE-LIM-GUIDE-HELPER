"""Fleet distribution plane over a separate, append-only, per-machine coordination database.

- :mod:`coordination` manages leases, coordinators, and publication state.
- :mod:`control_http` serves tailnet fleet control requests (CP-4: plain JSON, no envelopes).
- :mod:`dispatch_remote` validates and dispatches remote work.
- :mod:`hub` exchanges events and submissions with the current main (star topology, SHA-256 checks).
- :mod:`identity` mints and loads node and project identity.
- :mod:`ledger_verify` verifies coordination-ledger content integrity (hash recomputation).
- :mod:`metrics` derives bounded fleet metrics.
- :mod:`mirror` maintains verified local mirrors.
- :mod:`net` probes tailnet connectivity.
- :mod:`reconcile` reconciles reduced coordination state.
- :mod:`records` implements fleet CLI record handlers.
- :mod:`reducers` deterministically folds coordination events.
- :mod:`store` owns the daemon-held fleet database handle.
- :mod:`sync` opens the plain sqlite3 WAL fleet.db handle.

``kaizen.db`` never leaves the machine; only append-only ``coord_events`` in ``fleet.db`` replicate
through the hub exchange. Fleet modules may use subprocesses and sockets by design and are
allowlisted by the record-handler import guard.
"""
