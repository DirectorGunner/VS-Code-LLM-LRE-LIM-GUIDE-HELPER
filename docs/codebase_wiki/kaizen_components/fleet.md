# `kaizen_components/fleet`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Fleet distribution plane over a separate, append-only, per-machine coordination database.

## Folders

- [`kaizen_components/fleet/control_endpoints`](fleet/control_endpoints.md): Static implementation modules for control_http.
- [`kaizen_components/fleet/coordination_leases`](fleet/coordination_leases.md): Static implementation modules for coordination.
- [`kaizen_components/fleet/coordination_store`](fleet/coordination_store.md): Static FleetStore mixins.
- [`kaizen_components/fleet/languages`](fleet/languages.md): Language text owned by kaizen_components/fleet.

## Files

- `__init__.py`: Fleet distribution plane over a separate, append-only, per-machine coordination database.
- `control_http.py`: HTTP control service over the private tailnet.
- `control_http_support.py`: HTTP control service over the private tailnet.
- `coordination.py`: Coordination engine over a FleetStore.
- `coordination_support.py`: Coordination engine over a FleetStore.
- `dispatch_remote.py`: Remote-dispatch lifecycle engine over a FleetStore.
- `holder.py`: Machine-wide fleet ownership, held by an OS lock for the database handle's lifetime.
- `hub.py`: Hub-style fleet exchange: star on the current main over control_http.
- `identity.py`: Per-node identity + deterministic project id + node-tagged coord ids.
- `ledger_verify.py`: Ledger content-integrity VERIFICATION pass.
- `metrics.py`: Built-in fleet metrics (metrics BEFORE external observability; OTEL-for-Kaizen stays deferred owner-gated).
- `mirror.py`: Git mirroring + strict conflict handling.
- `net.py`: Read-only tailnet probes.
- `reconcile.py`: Offline resilience + cross-machine orphan recovery.
- `records.py`: Fleet record handlers behind `manage fleet`: payload dict in, dict out.
- `reducers.py`: PURE reducers over coord_event row dicts.
- `store.py`: FleetStore: the fleet.db handle + coord append/register/heartbeat/digest.
- `store_shared.py`: The members the FleetStore parts share, declared once so a type checker can follow them from part to part.
- `store_support.py`: Shared static dependencies for FleetStore mixins.
- `sync.py`: fleet.db connection opener: plain stdlib sqlite3 WAL.

## Command areas whose handler reaches this folder

- [`kaizen.py manage fleet`](../../CLI/MANAGE/fleet/CLI_MANAGE_fleet.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 139
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 10
- [`kaizen_components/orchestration`](orchestration.md): 5
- [`kaizen_components/schemas`](schemas.md): 4
- [`kaizen_components/orchestration/loopback_transport`](orchestration/loopback_transport.md): 1

## Calls from other folders, as caller and callee pairs

- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): 36
- [`tests/records`](../tests/records.md): 13
- [`tests`](../tests.md): 12
- [`kaizen_components/manage`](manage.md): 3
- [`kaizen_components/session_record_store`](session_record_store.md): 1
