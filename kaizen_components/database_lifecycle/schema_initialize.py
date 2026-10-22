"""The reconcile: create, index, and stamp the control database in one transaction."""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word

from ..db_support import (
    ADDITIVE_COLUMNS,
    ADDITIVE_INDEX_SQL,
    DB_PATH,
    DDL,
    INDEXES,
    KaizenDenied,
    MIGRATION_ID,
    SCHEMA_VERSION,
    TOOL_VERSION,
    schema_manifest,
    seed_default_corpora,
    utc_text_hash,
    with_retry,
)
from . import schema_difference
from .schema_connections import _connect_initialize, now
from .schema_lifecycle import schema_status


def _apply_additive_columns(conn) -> None:
    """Add each declared additive column to its table. Idempotent: skips a column already present
    via PRAGMA table_info. These columns are how a table gains a column its CREATE DDL does not
    declare, so ddl_sha256 and the manifest are unchanged; a fresh DB gets them from this ALTER
    right after the CREATE, an existing DB from this ALTER on the next reconcile."""
    for table, column, coldef in ADDITIVE_COLUMNS:
        try:
            existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        except Exception:  # noqa: BLE001 (table missing/unreadable -> the CREATE DDL handles it)
            continue
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coldef}")
    # Additive indexes ride the same manifest-neutral path (see ADDITIVE_INDEX_SQL / FTS precedent).
    for stmt in ADDITIVE_INDEX_SQL:
        try:
            conn.execute(stmt)
        except Exception:  # noqa: BLE001 (target table missing -> the CREATE DDL handles it first)
            pass


def _stored_schema_identity(conn) -> tuple[int, str, str | None] | None:
    """Return the stamped identity without treating a missing row as a fresh database."""

    try:
        row = conn.execute(
            "SELECT schema_version,migration_id,manifest_hash FROM schema_version WHERE id='current'"
        ).fetchone()
    except Exception:  # noqa: BLE001 (the table is absent on a truly fresh database)
        return None
    if row is None:
        return None
    return int(row[0]), str(row[1]), row[2]


def _has_user_schema_objects(conn) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
        "AND type IN ('table','view','trigger','index') LIMIT 1"
    ).fetchone()
    return row is not None


def _execute_idempotent_ddl(conn: Any, statement: str) -> None:
    """Work around Turso builds that reject a second CREATE VIEW IF NOT EXISTS."""

    try:
        conn.execute(statement)
    except Exception as error:
        normalized = " ".join(statement.split())
        prefix = "CREATE VIEW IF NOT EXISTS "
        if not normalized.upper().startswith(prefix) or "already exists" not in str(error).lower():
            raise
        view_name = normalized[len(prefix):].split(maxsplit=1)[0]
        row = conn.execute(
            "SELECT type FROM sqlite_master WHERE name=?",
            (view_name,),
        ).fetchone()
        if not row or row[0] != "view":
            raise


def initialize(*, repair_empty_planning: bool = False) -> dict[str, Any]:
    """Reconcile: create/additive-alter/index then stamp, all inside ONE BEGIN IMMEDIATE transaction with the
    shipped retry (with_retry): concurrent reconcile processes serialize on the WAL write lock and every contender
    wins; per-step idempotency still holds for re-runs. Also seeds the default corpus registry rows. Returns
    schema_status().

    It also APPLIES and RECONCILES rather than leaving work for an operator: any declared column a warm table lacks
    is added, and the stored manifest identity is restamped inside this same transaction whenever every declared
    object is present with its declared shape. Both happen or neither does, a database carrying the stamp of a shape
    it does not have is exactly the state the stamp exists to rule out."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    applied_at = now()
    repairs: list[dict] = []

    def op(conn: Any, _attempt: int) -> None:
        prior_identity = _stored_schema_identity(conn)
        fresh = prior_identity is None and not _has_user_schema_objects(conn)
        current_identity = (
            prior_identity is not None
            and prior_identity[:2] == (SCHEMA_VERSION, MIGRATION_ID)
        )
        if prior_identity is None and not fresh:
            raise KaizenDenied(
                "DENIED_SCHEMA_LINEAGE_UNKNOWN",
                {
                    "stored_schema_identity": None,
                    "required_action": word('core.manage.database.lineage_unknown'),
                },
                exit_code=2,
            )
        if prior_identity is not None and not current_identity:
            raise KaizenDenied(
                "DENIED_SCHEMA_LINEAGE_UNSUPPORTED",
                {
                    "stored_schema_version": prior_identity[0],
                    "stored_migration_id": prior_identity[1],
                    "engine_schema_version": SCHEMA_VERSION,
                    "engine_migration_id": MIGRATION_ID,
                    "required_action": word('core.manage.database.lineage_unsupported'),
                },
                exit_code=2,
            )
        from ..planning_schema import planning_schema_is_current

        if repair_empty_planning:
            from .empty_planning import repair

            repairs[:] = repair(conn)

        # A database in the planning shape that predates the current one is refused: nothing in the
        # control database is uniquely unrebuildable (source files and conversation history
        # reconstruct it) so such a database is rebuilt, not converted.
        if current_identity and prior_identity is not None and not planning_schema_is_current(conn):
            raise KaizenDenied(
                "DENIED_SCHEMA_SHAPE_RETIRED",
                {
                    "stored_schema_version": prior_identity[0],
                    "stored_migration_id": prior_identity[1],
                    "engine_schema_version": SCHEMA_VERSION,
                    "migration_id": MIGRATION_ID,
                    "required_action": word('core.manage.database.retired_shape'),
                },
                exit_code=2,
            )
        for stmt in DDL:
            _execute_idempotent_ddl(conn, stmt)
        _apply_additive_columns(conn)
        from ..session_attachment_schema import validate_session_controllers

        validate_session_controllers(conn)
        from ..configuration_generations import sync_config_settings

        # Source-item sync/publication is explicit and never seeded by database reconciliation.
        # Configuration overlays remain a separate projection; a missing configuration yields no rows.
        sync_config_settings(conn, applied_at)
        for stmt in INDEXES:
            conn.execute(stmt)
        seed_default_corpora(conn, applied_at)
        from kaizen_components.manage.harness_registry import seed_known_harnesses
        from ..profile_registry import seed_default_profile

        seed_known_harnesses(conn, applied_at)
        seed_default_profile(conn, applied_at)
        # INSERT OR IGNORE instead of check-then-insert: two processes racing reconcile would
        # otherwise both see no row and collide on the PRIMARY KEY (UNIQUE violations are
        # not in is_retryable(), so the loser would fail hard instead of retrying).
        manifest_hash = utc_text_hash(schema_manifest())
        conn.execute(
            "INSERT OR IGNORE INTO schema_version "
            "(id, schema_version, migration_id, applied_at, tool_version, manifest_hash) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("current", SCHEMA_VERSION, MIGRATION_ID, applied_at, TOOL_VERSION, manifest_hash),
        )
        # In this order and inside this transaction: classify what the steps above could not reach,
        # apply the declared columns that live only inside a CREATE TABLE body, which CREATE TABLE IF
        # NOT EXISTS cannot add to a warm table and _apply_additive_columns does not walk, then
        # reconcile the stored identity. Object comparison is the authority and the hash is a fast
        # path: when no declared object differs, a hash that moved is an identity-INPUT change, and
        # refusing to restamp it would deny every write over a difference that is not one.
        difference = schema_difference.classify(conn)
        if schema_difference.apply_missing_columns(conn, difference):
            difference = schema_difference.classify(conn)
        stamp = conn.execute(
            "SELECT schema_version, migration_id, manifest_hash FROM schema_version WHERE id = 'current'"
        ).fetchone()
        identity_current = (
            stamp is not None and int(stamp[0]) == SCHEMA_VERSION and stamp[1] == MIGRATION_ID
        )
        if stamp is not None and stamp[2] != manifest_hash and identity_current and difference.reconcilable:
            # restamp_manifest's own UPDATE, deliberately: the version/migration pair already agrees
            # with this engine, and rewriting the whole row would move the stamp of a database
            # stamped NEWER than the engine reading it.
            conn.execute(
                "UPDATE schema_version SET manifest_hash = ?, tool_version = ? WHERE id = 'current'",
                (manifest_hash, TOOL_VERSION),
            )
        if identity_current and difference.reconcilable:
            from ..design_specs import recover_imports

            recover_imports(conn)

    with_retry(_connect_initialize, op)
    status = schema_status()
    return status | {"empty_planning_repairs": repairs} if repair_empty_planning else status
