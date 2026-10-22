# Kaizen Fleet Coordination Schema

Every table the fleet daemon declares, projected from the DDL FleetStore applies. The pages under `docs/CLI/` document what the CLI accepts; this documents what it stores. A hand edit is a defect.

Projected from the declarations, never from a live database: a schema read out of one machine's database would document that machine rather than the engine.

Fleet schema version `1`, stamped in the `fleet_schema` row.

This store is **not a source of record**. It is disposable and re-bootstrappable from the hub, which is why its schema is deliberately excluded from the control database's `schema_manifest` and from `ddl_sha256`: an integrity-check manifest-match invariant proves that a present or absent `fleet.db` cannot move `kaizen.db`'s manifest.

Leases are a **reducer projection over `coord_events`**, never a mutable mutex row. There is no `leases` table and one must not be added: the append-only ledger is what makes a lease decision reproducible after a partition.

The control store is documented in `docs/DB_SCHEMA_KAIZEN.md` and the vector shards in `docs/DB_SCHEMA_VECTOR.md`.


## Fleet coordination store

`db/fleet.db` in the tool root. It describes the machine rather than a project, so it stays in `$KAIZEN/db` when kaizen.py runs for a project. Owned by the fleet daemon (`FleetStore`), one per machine, never shared across machines or network filesystems.

Tables: 6.

### `coord_events`

| Column | Type and constraints |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `node_id` | TEXT NOT NULL |
| `project_id` | TEXT |
| `event_kind` | TEXT NOT NULL |
| `marker` | TEXT NOT NULL |
| `scope_key` | TEXT |
| `epoch` | INTEGER |
| `payload_json` | TEXT |
| `source_event_id` | TEXT |
| `content_hash` | TEXT |
| `sig` | TEXT |

Indexes:

- `idx_coord_events_created` on (created_at)
- `idx_coord_events_kind` on (event_kind)
- `idx_coord_events_node` on (node_id)
- `idx_coord_events_source` on (source_event_id), unique

### `fleet_schema`

| Column | Type and constraints |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `fleet_schema_version` | INTEGER NOT NULL |
| `applied_at` | TEXT NOT NULL |

### `nodes`

| Column | Type and constraints |
| --- | --- |
| `node_id` | TEXT PRIMARY KEY |
| `role` | TEXT |
| `tailnet_name` | TEXT |
| `os` | TEXT |
| `arch` | TEXT |
| `capabilities_json` | TEXT |
| `pubkey` | TEXT |
| `last_heartbeat` | TEXT |
| `registered_at` | TEXT |
| `updated_at` | TEXT |

### `projects`

| Column | Type and constraints |
| --- | --- |
| `project_id` | TEXT PRIMARY KEY |
| `name` | TEXT |
| `hub_remote` | TEXT |
| `sync_url` | TEXT |
| `registered_at` | TEXT |

### `remote_dispatches`

| Column | Type and constraints |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT |
| `target_node_id` | TEXT |
| `required_leases_json` | TEXT |
| `status` | TEXT |
| `payload_json` | TEXT |

### `remote_services`

| Column | Type and constraints |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `node_id` | TEXT |
| `kind` | TEXT |
| `base_url` | TEXT |
| `lanes_json` | TEXT |
| `registered_at` | TEXT |
| `updated_at` | TEXT |

