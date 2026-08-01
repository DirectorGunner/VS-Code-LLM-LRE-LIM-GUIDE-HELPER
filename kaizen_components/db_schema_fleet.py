"""Independent fleet.db schema and indexes."""

# --- v8 M9 fleet.db schema (SEPARATE synced coordination DB) ---------------------------------------
# FLEET_DDL/FLEET_INDEXES describe the DAEMON-OWNED fleet.db, applied by FleetStore -- NOT kaizen.db.
# They are DELIBERATELY not added to DDL, INDEXES, the schema_manifest tables list, or anything hashed
# by ddl_sha256: fleet.db has its own version stamp (fleet_schema, version 1) and is disposable
# (re-bootstrappable from the hub), so it must have ZERO impact on kaizen.db's manifest (a K1
# manifest_match invariant proves this). Tables per plan v8 §B.1/§4:
#   nodes/projects            -- fleet membership + project registry
#   coord_events              -- append-only coordination ledger (PK node-tagged; the reducer input)
#   remote_services/dispatches-- advertised endpoints + dispatched runs (M11+/M14 producers)
# leases are a REDUCER PROJECTION of coord_events (never a mutable mutex row) -- no leases table.
FLEET_SCHEMA_VERSION = 1
FLEET_DDL: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS fleet_schema (
        id TEXT PRIMARY KEY,
        fleet_schema_version INTEGER NOT NULL,
        applied_at TEXT NOT NULL
    )
    """,
    # One row per fleet node. tailnet_name is a MagicDNS name (never a raw IP/username); pubkey is
    # NULL until M11 (Ed25519 signing). capabilities_json carries has_gpu/model_endpoints/is_pinned.
    """
    CREATE TABLE IF NOT EXISTS nodes (
        node_id TEXT PRIMARY KEY,
        role TEXT,
        tailnet_name TEXT,
        os TEXT,
        arch TEXT,
        capabilities_json TEXT,
        pubkey TEXT,
        last_heartbeat TEXT,
        registered_at TEXT,
        updated_at TEXT
    )
    """,
    # Deterministic project registry (project_id derived per fleet.identity.project_id -> same id on
    # every mirror). hub_remote/sync_url are legacy hub-address columns kept for schema stability; the
    # CP-4 star exchange addresses the current main per session, never from these rows.
    """
    CREATE TABLE IF NOT EXISTS projects (
        project_id TEXT PRIMARY KEY,
        name TEXT,
        hub_remote TEXT,
        sync_url TEXT,
        registered_at TEXT
    )
    """,
    # Append-only coordination ledger -- the AUTHORITATIVE input the pure reducers fold (leases,
    # coordinator role). PK is node-tagged (fleet.identity.coord_id) so LWW sync only ever merges
    # DISTINCT rows. source_event_id is a nullable dedupe key (partial UNIQUE index below + INSERT OR
    # IGNORE => idempotent replay). sig is NULL until M11. content_hash covers the row core.
    """
    CREATE TABLE IF NOT EXISTS coord_events (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        node_id TEXT NOT NULL,
        project_id TEXT,
        event_kind TEXT NOT NULL,
        marker TEXT NOT NULL,
        scope_key TEXT,
        epoch INTEGER,
        payload_json TEXT,
        source_event_id TEXT,
        content_hash TEXT,
        sig TEXT
    )
    """,
    # Advertised model endpoints / compute / workspace workers (M11+/M13 producers).
    """
    CREATE TABLE IF NOT EXISTS remote_services (
        id TEXT PRIMARY KEY,
        node_id TEXT,
        kind TEXT,
        base_url TEXT,
        lanes_json TEXT,
        registered_at TEXT,
        updated_at TEXT
    )
    """,
    # Dispatched runs (target node, required leases, status) -- M14 remote-dispatch producer.
    """
    CREATE TABLE IF NOT EXISTS remote_dispatches (
        id TEXT PRIMARY KEY,
        created_at TEXT,
        target_node_id TEXT,
        required_leases_json TEXT,
        status TEXT,
        payload_json TEXT
    )
    """,
]
FLEET_INDEXES: list[str] = [
    "CREATE INDEX IF NOT EXISTS idx_coord_events_created ON coord_events(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_coord_events_kind ON coord_events(event_kind)",
    "CREATE INDEX IF NOT EXISTS idx_coord_events_node ON coord_events(node_id)",
    # Idempotent replay: a repeated source_event_id is a no-op under INSERT OR IGNORE. Partial so
    # locally-minted events (source_event_id NULL) never collide.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_coord_events_source ON coord_events(source_event_id) "
    "WHERE source_event_id IS NOT NULL",
]
