"""Bounded top-level function fragments for kaizen_components.db."""

from __future__ import annotations

from ..db_support import (
    ADDITIVE_COLUMNS,
    ADDITIVE_INDEX_SQL,
    ATTEMPTS,
    DB_PATH,
    DB_ROOT,
    DDL,
    INDEXES,
    LEGACY_TEST_GUARD_SQL,
    KaizenDenied,
    MIGRATION_ID,
    SCHEMA_VERSION,
    TOOL_VERSION,
    _PROVIDER_IO_COLUMNS,
    _PROVIDER_IO_LEGACY_TABLE,
    datetime,
    is_retryable,
    json,
    migrate_inventory_revision_schema,
    migrate_reranker_full_context_schema,
    retry_delay,
    schema_manifest,
    seed_default_corpora,
    sqlite3,
    time,
    timezone,
    utc_text_hash,
    uuid,
    with_retry,
)
from . import schema_difference
def now() -> str:
    """UTC ISO-8601 timestamp string (trivial/optional)."""
    return datetime.now(timezone.utc).isoformat()
def new_id(prefix: str) -> str:
    """Id format `<prefix>_<UTC YYYYMMDDHHMMSS>_<10 hex>`; durable-record primary keys."""
    return f"{prefix}_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:10]}"
def allocate_agent_event_sequence(conn: Any, agent_run_id: str) -> int:
    """Serialize one run's MAX+1 event allocation without adding a counter column or index."""

    updated = conn.execute(
        "UPDATE agent_runs SET session_id = session_id WHERE id = ? AND is_test = 0",
        (agent_run_id,),
    )
    if getattr(updated, "rowcount", 1) != 1:
        raise KaizenDenied(
            "DENIED_AGENT_RUN_NOT_FOUND",
            {"agent_run_id": agent_run_id, "required_action": "open the run before appending an event"},
            exit_code=1,
        )
    return int(conn.execute(
        "SELECT COALESCE(MAX(e.sequence_no), 0) FROM agent_events e "
        "WHERE e.agent_run_id = ? AND EXISTS ("
        "SELECT 1 FROM agent_runs r WHERE r.id = e.agent_run_id AND r.is_test = 0)",
        (agent_run_id,),
    ).fetchone()[0]) + 1
def _connect_write(*, create: bool):
    """Open the control database for writes without creating any parent directory."""

    last_error: Exception | None = None
    attempts_made = 0
    for attempt in range(1, ATTEMPTS + 1):
        attempts_made = attempt
        conn = None
        try:
            mode = "rwc" if create else "rw"
            uri = f"{DB_PATH.resolve(strict=False).as_uri()}?mode={mode}"
            conn = sqlite3.connect(uri, timeout=5.0, isolation_level=None, uri=True)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("PRAGMA temp_store=MEMORY")
            return conn
        except Exception as error:
            last_error = error
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if not is_retryable(error) or attempt == ATTEMPTS:
                break
            time.sleep(retry_delay(attempt - 1))
    raise KaizenDenied(
        "DENIED_DB_CONNECT_RETRY_EXHAUSTED",
        {
            "attempts": attempts_made,
            "reason": str(last_error),
            "retryable": bool(last_error and is_retryable(last_error)),
            "required_action": "standby for user or retry later; do not rewrite schema",
        },
    ) from last_error


def connect():
    """Open an existing control database for writes; K1 alone may create the database plane."""

    return _connect_write(create=False)


def _connect_initialize():
    """K1-only opener that may create the control database file in its already-created parent."""

    return _connect_write(create=True)


def connect_readonly():
    """Open the existing control database through SQLite ``mode=ro`` without journal mutation."""

    last_error: Exception | None = None
    attempts_made = 0
    for attempt in range(1, ATTEMPTS + 1):
        attempts_made = attempt
        conn = None
        try:
            uri = f"{DB_PATH.resolve(strict=False).as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, timeout=5.0, isolation_level=None, uri=True)
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA query_only=ON")
            return conn
        except Exception as error:
            last_error = error
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if not is_retryable(error) or attempt == ATTEMPTS:
                break
            time.sleep(retry_delay(attempt - 1))
    raise KaizenDenied(
        "DENIED_DB_READ_CONNECT_RETRY_EXHAUSTED",
        {
            "attempts": attempts_made,
            "reason": str(last_error),
            "retryable": bool(last_error and is_retryable(last_error)),
            "required_action": "confirm the existing control database is readable; do not create or rewrite it",
        },
    ) from last_error
def _apply_additive_columns(conn) -> None:
    """Add benign additive columns (is_test) to every root record table. Idempotent: skips a column
    already present via PRAGMA table_info. This is the sole source of is_test for most tables (it is
    NOT in their CREATE DDL, so ddl_sha256 / the manifest is unchanged); a fresh DB gets the column from
    this ALTER right after the CREATE, an existing DB from this ALTER on the next K1."""
    for table, column, coldef in ADDITIVE_COLUMNS:
        try:
            existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        except Exception:  # noqa: BLE001 -- table missing/unreadable -> the CREATE DDL handles it
            continue
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coldef}")
    # Additive indexes ride the same manifest-neutral path (see ADDITIVE_INDEX_SQL / FTS precedent).
    for stmt in ADDITIVE_INDEX_SQL:
        try:
            conn.execute(stmt)
        except Exception:  # noqa: BLE001 -- target table missing -> the CREATE DDL handles it first
            pass
def _stored_schema_version(conn) -> int | None:
    """The schema_version integer stamped in the DB, or None on a brand-new DB (table/row absent)."""
    try:
        row = conn.execute("SELECT schema_version FROM schema_version WHERE id = 'current'").fetchone()
    except Exception:  # noqa: BLE001 -- table not created yet on a fresh DB
        return None
    return int(row[0]) if row and row[0] is not None else None
def _provider_io_projection_text(conn, projected_event_id: str) -> str:
    row = conn.execute(
        "SELECT e.body FROM agent_events e WHERE e.id = ? AND EXISTS ("
        "SELECT 1 FROM agent_runs r WHERE r.id = e.agent_run_id AND r.is_test = 0)",
        (projected_event_id,),
    ).fetchone()
    if row and isinstance(row[0], str):
        try:
            body = json.loads(row[0])
        except (TypeError, ValueError):
            body = None
        if isinstance(body, dict):
            for key in ("text", "display_text"):
                if isinstance(body.get(key), str):
                    return body[key]
    return "[provider-visible content retained in exact capture]"
def _migrate_provider_io_entries(conn) -> None:
    """Rebuild the new capture table once so warm DBs accept neutral hooks and retain projections."""

    schema = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'provider_io_entries'"
    ).fetchone()
    legacy_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (_PROVIDER_IO_LEGACY_TABLE,),
    ).fetchone() is not None
    if schema is None and not legacy_exists:
        return
    info = conn.execute("PRAGMA table_info(provider_io_entries)").fetchall() if schema is not None else []
    display_info = next((row for row in info if row[1] == "display_text"), None)
    current = bool(
        schema
        and isinstance(schema[0], str)
        and "'claude-hook'" in schema[0]
        and "'codex-hook'" in schema[0]
        and display_info is not None
        and int(display_info[3]) == 1
    )
    if current and not legacy_exists:
        return
    provider_indexes = [stmt for stmt in INDEXES if "idx_provider_io_" in stmt]
    if not legacy_exists:
        for stmt in provider_indexes:
            index_name = stmt.split("idx_provider_io_", 1)[1].split()[0]
            conn.execute(f"DROP INDEX IF EXISTS idx_provider_io_{index_name}")
        conn.execute(f"ALTER TABLE provider_io_entries RENAME TO {_PROVIDER_IO_LEGACY_TABLE}")
    provider_ddl = next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS provider_io_entries" in stmt)
    conn.execute(provider_ddl)
    legacy_columns = {
        row[1] for row in conn.execute(f"PRAGMA table_info({_PROVIDER_IO_LEGACY_TABLE})").fetchall()
    }
    selected = [column for column in _PROVIDER_IO_COLUMNS if column in legacy_columns]
    rows = conn.execute(
        f"SELECT {','.join(selected)} FROM {_PROVIDER_IO_LEGACY_TABLE}"
    ).fetchall()
    placeholders = ",".join("?" for _ in _PROVIDER_IO_COLUMNS)
    for row in rows:
        values = dict(zip(selected, row, strict=True))
        display_text = values.get("display_text")
        if not isinstance(display_text, str):
            display_text = _provider_io_projection_text(conn, str(values["projected_event_id"]))
        values["display_text"] = display_text
        conn.execute(
            f"INSERT OR IGNORE INTO provider_io_entries ({','.join(_PROVIDER_IO_COLUMNS)}) "
            f"VALUES ({placeholders})",
            tuple(values.get(column) for column in _PROVIDER_IO_COLUMNS),
        )
    missing = conn.execute(
        f"SELECT COUNT(*) FROM {_PROVIDER_IO_LEGACY_TABLE} legacy "
        "LEFT JOIN provider_io_entries current ON current.id = legacy.id WHERE current.id IS NULL"
    ).fetchone()[0]
    if missing:
        raise RuntimeError("provider-I/O schema migration did not preserve every occurrence")
    conn.execute(f"DROP TABLE {_PROVIDER_IO_LEGACY_TABLE}")
    for stmt in provider_indexes:
        conn.execute(stmt)
def _drop_relocated_vector_tables(conn) -> None:
    """Concurrency-target v2: vector data lives in per-corpus Turso shards behind funnels (ARC-053/054);
    the relocated tables/views leave the control database. Vector rows are ARC-051 derived data and the
    evidence tier started fresh by owner ruling, so DROP is the whole migration — nothing copies.
    (Constants live in-function: the fragment assembler shares functions, not part-local globals.)"""
    relocated_views = (
        "verification_code_vector_build_status_view",
        "verification_code_vector_warning_view",
    )
    relocated_tables = (
        "chunk_embeddings",
        "verification_code_file_vector_profiles",
        "verification_code_line_vector_profiles",
        "verification_code_file_vector_status",
        "verification_code_file_vectors_float32",
        "verification_code_line_vectors_float32",
        "verification_code_file_vectors_float64",
        "verification_code_line_vectors_float64",
        "verification_code_vector_build_control",
        "verification_code_vector_storage_calibration",
        "verification_code_vector_capacity_projection",
        "__turso_internal_mvcc_meta",
    )
    for view in relocated_views:
        conn.execute(f"DROP VIEW IF EXISTS {view}")
    for table in relocated_tables:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
def _migrate(conn) -> None:
    """Run idempotent control-DB migrations; the inspected Q12 reset stays a separate lifecycle."""
    _migrate_provider_io_entries(conn)
    migrate_inventory_revision_schema(conn)
    migrate_reranker_full_context_schema(conn)
    inline_cols = {r[1] for r in conn.execute("PRAGMA table_info(evidence_chunks)").fetchall()}
    if "embedding" in inline_cols:
        conn.execute("ALTER TABLE evidence_chunks DROP COLUMN embedding")
    if "embedding_model" in inline_cols:
        conn.execute("ALTER TABLE evidence_chunks DROP COLUMN embedding_model")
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
def initialize(*, migrate_schema: bool = False) -> dict[str, Any]:
    """K1: create/additive-alter/index/migrate then stamp schema_version, all inside ONE
    BEGIN IMMEDIATE transaction with the shipped retry (with_retry): concurrent K1 processes
    serialize on the WAL write lock and every contender wins; per-step idempotency still holds
    for re-runs. Also seeds the default corpus registry rows (ARC-053). Returns schema_status().

    A stamped database BEHIND the engine's SCHEMA_VERSION is refused unless the caller passes
    ``migrate_schema``: a forward migration rewrites durable data and is the owner's decision, not a
    side effect of a routine check. Creating a fresh database and re-running against a current one
    both stay unflagged, since neither moves an existing database forward.

    Under ARC-067 this also APPLIES and RECONCILES rather than leaving work for an operator: any
    declared column a warm table lacks is added, and the stored manifest identity is restamped inside
    this same transaction whenever every declared object is present with its declared shape. Both
    happen or neither does -- a database carrying the stamp of a shape it does not have is exactly
    the state the stamp exists to rule out."""
    DB_ROOT.mkdir(parents=True, exist_ok=True)
    applied_at = now()

    def op(conn: Any, _attempt: int) -> None:
        prior_version = _stored_schema_version(conn)  # read BEFORE the DDL creates the table on a fresh DB
        if prior_version is not None and int(prior_version) < SCHEMA_VERSION and not migrate_schema:
            # Refuse BEFORE any DDL, additive column, index, or _migrate call: a refusal that has
            # already mutated the database is not a refusal.
            raise KaizenDenied(
                "DENIED_SCHEMA_FORWARD_REQUIRED",
                {
                    "stored_schema_version": int(prior_version),
                    "engine_schema_version": SCHEMA_VERSION,
                    "migration_id": MIGRATION_ID,
                    "required_action": "review the pending forward migration, back up with K3, then "
                                       "rerun K1 --migrate-schema to apply it",
                },
                exit_code=2,
            )
        for stmt in DDL:
            _execute_idempotent_ddl(conn, stmt)
        _apply_additive_columns(conn)  # ALTER existing tables that CREATE IF NOT EXISTS cannot touch
        for stmt in LEGACY_TEST_GUARD_SQL:
            conn.execute(stmt)
        for stmt in INDEXES:
            conn.execute(stmt)
        _migrate(conn)  # idempotent forward migrations (v2: vector tables relocate to corpus shards)
        seed_default_corpora(conn, applied_at)
        # INSERT OR IGNORE instead of check-then-insert: two processes racing K1 would
        # otherwise both see no row and collide on the PRIMARY KEY (UNIQUE violations are
        # not in is_retryable(), so the loser would fail hard instead of retrying).
        manifest_hash = utc_text_hash(schema_manifest())
        conn.execute(
            "INSERT OR IGNORE INTO schema_version "
            "(id, schema_version, migration_id, applied_at, tool_version, manifest_hash) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("current", SCHEMA_VERSION, MIGRATION_ID, applied_at, TOOL_VERSION, manifest_hash),
        )
        # Bring an older stamped row current AFTER a forward migration ran. The whole row moves here
        # because a forward migration is exactly what changes the version and migration id; the
        # narrower ARC-067 reconcile below never touches those two fields.
        if prior_version is not None and prior_version < SCHEMA_VERSION:
            conn.execute(
                "UPDATE schema_version SET schema_version = ?, migration_id = ?, applied_at = ?, "
                "tool_version = ?, manifest_hash = ? WHERE id = 'current'",
                (SCHEMA_VERSION, MIGRATION_ID, applied_at, TOOL_VERSION, manifest_hash),
            )
        # ARC-067, in this order and inside this transaction. Classify what the steps above could not
        # reach; apply the declared columns that live only inside a CREATE TABLE body, which
        # CREATE TABLE IF NOT EXISTS cannot add to a warm table and _apply_additive_columns does not
        # walk; then reconcile the stored identity. Object comparison is the authority and the hash
        # is a fast path: when no declared object differs, a hash that moved is an identity-INPUT
        # change, and refusing to restamp it would deny every write over a difference that is not one.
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

    with_retry(_connect_initialize, op)
    return schema_status()
def schema_status() -> dict[str, Any]:
    from kaizen_components.database_lifecycle.queries_and_integrity import read_retry

    """Read-only K2 status dict: version/migration/manifest flags + schema_ok/manifest_match gating; no writes."""
    exists = DB_PATH.exists()
    if not exists:
        return {
            "db_path": str(DB_PATH),
            "exists": False,
            "expected_schema_version": SCHEMA_VERSION,
            "expected_migration_id": MIGRATION_ID,
            "schema_ok": False,
        }
    row = read_retry(
        lambda conn: conn.execute(
            "SELECT schema_version, migration_id, applied_at, tool_version, manifest_hash "
            "FROM schema_version WHERE id = ?",
            ("current",),
        ).fetchone()
    )
    if row is None:
        return {
            "db_path": str(DB_PATH),
            "exists": True,
            "expected_schema_version": SCHEMA_VERSION,
            "expected_migration_id": MIGRATION_ID,
            "schema_ok": False,
            "reason": "schema_version row missing",
        }
    expected_manifest_hash = utc_text_hash(schema_manifest())
    return {
        "db_path": str(DB_PATH),
        "exists": True,
        "schema_version": row[0],
        "migration_id": row[1],
        "applied_at": row[2],
        "tool_version": row[3],
        "manifest_hash": row[4],
        "expected_schema_version": SCHEMA_VERSION,
        "expected_migration_id": MIGRATION_ID,
        # Diagnostic identity: write admission classifies live objects on the transaction's
        # connection. A manifest mismatch alone is identity drift, not evidence of shape drift.
        "expected_manifest_hash": expected_manifest_hash,
        "manifest_match": row[4] == expected_manifest_hash,
        "schema_ok": int(row[0]) == SCHEMA_VERSION and row[1] == MIGRATION_ID,
    }
def get_active_embedding_model(default: str | None = None) -> str | None:
    """The active embedding model recorded in db_settings (E4/O5 rank against this model's index),
    or ``default`` when unset. Stored fact, not an env guess: it survives across processes and
    embedder-config changes, so retrieval always targets the index the operator activated."""
    from kaizen_components.database_lifecycle.queries_and_integrity import fetch_one

    row = fetch_one("SELECT value FROM db_settings WHERE key = 'active_embedding_model'")
    return row[0] if row and row[0] else default
def set_active_embedding_model(model: str) -> None:
    """Point retrieval at ``model``'s index (B3 --activate / B7 --activate). Upsert on the kv row."""
    from kaizen_components.database_lifecycle.queries_and_integrity import write_tx

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES ('active_embedding_model', ?, ?)",
            (model, now()),
        )

    write_tx(op)
def get_setting(key: str, default: str | None = None) -> str | None:
    """Read a durable key/value setting (db_settings), or ``default`` when unset. Generic
    accessor for stored facts like the pinned MCP candidate (``active_comfy_mcp``)."""
    from kaizen_components.database_lifecycle.queries_and_integrity import fetch_one

    row = fetch_one("SELECT value FROM db_settings WHERE key = ?", (key,))
    return row[0] if row and row[0] else default
def set_setting(key: str, value: str) -> None:
    """Upsert a durable key/value setting (db_settings)."""
    from kaizen_components.database_lifecycle.queries_and_integrity import write_tx

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, now()),
        )

    write_tx(op)
def ensure_schema() -> None:
    """Write-gate: raises DENIED_DB_ABSENT / DENIED_SCHEMA_STATUS / DENIED_SCHEMA_DRIFT; reads stay open.

    Creating a database is K1's deliberate job, never a side effect of the first operation that
    happens to need one. A database that is absent where one was expected is a fault -- a wrong
    workspace root, an unmounted drive, an interrupted delete -- and silently standing up an empty
    replacement hides that fault behind a system that looks healthy while every prior record is
    gone. Report it instead, and let the owner decide whether to create or to investigate."""
    if not DB_PATH.exists():
        raise KaizenDenied(
            "DENIED_DB_ABSENT",
            {
                "db_path": str(DB_PATH),
                "required_action": (
                    "run K1 to create a database here deliberately; if a database existed at this "
                    "path, treat its absence as a fault and confirm the workspace root and volume "
                    "before creating an empty replacement"
                ),
            },
            exit_code=2,
        )
    from kaizen_components.database_lifecycle.queries_and_integrity import read_retry

    read_retry(_admit_write_connection)


def _admit_write_connection(conn: Any) -> schema_difference.SchemaDifference:
    """Classify and admit one live schema on the caller's connection.

    ``write_tx`` calls this after ``BEGIN IMMEDIATE`` and before the caller's operation, so the
    catalogue verdict and write share one connection and transaction. The manifest identity is
    diagnostic only: live declared objects are classified on every attempted write.
    """

    try:
        difference = schema_difference.classify(conn)
    except Exception as error:
        raise KaizenDenied(
            "DENIED_SCHEMA_CLASSIFICATION",
            {
                "reason": str(error),
                "db_path": str(DB_PATH),
                "required_action": "inspect with K2; do not write until the live schema can be classified",
            },
        ) from error
    if difference.blocking:
        raise KaizenDenied(
            "DENIED_SCHEMA_DRIFT",
            {
                "db_path": str(DB_PATH),
                "divergent": [
                    row for row in schema_difference.conditions(difference, now())
                    if row["code"] == schema_difference.SHAPE_DIVERGENT
                ],
                "required_action": (
                    "a declared object has a divergent live shape; inspect with K2, take a K3 backup, "
                    "then repair or migrate it before writing"
                ),
            },
            exit_code=2,
        )
    if difference.missing:
        raise KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {
                "db_path": str(DB_PATH),
                "missing_tables": list(difference.missing_tables),
                "missing_views": list(difference.missing_views),
                "missing_columns": [f"{table}.{column}" for table, column in difference.missing_columns],
                "required_action": "run K1 to apply the missing declared schema objects before writing",
            },
            exit_code=2,
        )
    try:
        stamp = conn.execute(
            "SELECT schema_version, migration_id FROM schema_version WHERE id = 'current'"
        ).fetchone()
    except Exception as error:
        stamp = None
        status_reason = str(error)
    else:
        status_reason = "schema_version row missing or incompatible"
    if stamp is None or int(stamp[0]) != SCHEMA_VERSION or stamp[1] != MIGRATION_ID:
        raise KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {
                "reason": status_reason,
                "db_path": str(DB_PATH),
                "required_action": "inspect with K2; run K1 only after reviewing any required migration",
            },
            exit_code=2,
        )
    return difference
