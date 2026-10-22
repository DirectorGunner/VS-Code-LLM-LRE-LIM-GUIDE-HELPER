"""Bounded top-level function fragments for kaizen_components.db."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from kaizen_components.language_text import word, command
from kaizen_components.denial_display import attach_denial

from ..db_support import (
    ATTEMPTS,
    BACKUP_ROOT,
    DB_PATH,
    KaizenDenied,
    REFERENCES,
    TOOL_VERSION,
    _public_value,
    is_retryable,
    retry_delay,
    time,
    with_retry,
)
from ..paths import shown_error, shown_path, stored_path
from . import integrity_report
from . import schema_difference
from .schema_connections import connect, now
from .schema_lifecycle import ensure_schema, schema_status
def restamp_manifest() -> dict[str, Any]:
    """Reconcile the stored DDL manifest hash to the current engine.

    Only allowed when schema_ok (version + migration id still match): that scopes this to
    benign additive DDL drift and refuses to paper over a real, unmigrated schema change. A changed
    hash is written only after the RECORD plane of the read-only integrity suite passes, leaving the
    old stamp visible on any orphan, event-chain, payload-integrity, or revision-reference failure in
    the control database. The derived vector plane is deliberately not a precondition: this stamp
    says nothing about it, and letting it veto the repair stranded a manifest-shifting change behind
    a shard rebuild.
    """
    status = schema_status()
    if not status.get("exists"):
        raise KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {"db_path": shown_path(DB_PATH), "required_action": word('runtime.database_lifecycle.required_action.run_manage_database_reconcile')},
            exit_code=2,
        )
    if not status.get("schema_ok"):
        raise KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {
                "db_path": shown_path(DB_PATH),
                "reason": status.get("reason", "schema_version/migration_id mismatch is a real migration, not drift"),
                "required_action": word('runtime.database_lifecycle.required_action.version_migration_change_additive'),
            },
            exit_code=2,
        )
    old_hash = status.get("manifest_hash")
    new_hash = status.get("expected_manifest_hash")
    if old_hash == new_hash:
        return {"restamped": False, "manifest_hash": new_hash, "note": word('runtime.database_lifecycle.answer.manifest_already_matches_nothing')}
    # A stamp that says "this database has the declared shape" must not be written over a
    # database that does not. Without this the divergent class fails closed at the write gate and is
    # then opened by the very command the gate's own message recommends.
    divergence = read_retry(schema_difference.classify)
    if divergence.blocking:
        raise KaizenDenied(
            "DENIED_SCHEMA_DRIFT",
            {
                "db_path": shown_path(DB_PATH),
                "divergent": [
                    row for row in schema_difference.conditions(divergence, now())
                    if row["code"] == schema_difference.SHAPE_DIVERGENT
                ],
                "required_action": (
                    word('runtime.database_lifecycle.required_action.declared_object_shape_engine')
                ),
            },
            exit_code=2,
        )
    integrity = integrity_scan()
    # Gated on the RECORD plane, not the full aggregate. The stamp describes the control database's
    # declared shape and claims nothing about the derived vector plane, which is rebuildable
    # and not even in this database. Gating on the aggregate made an unrepaired
    # shard a permanent veto over the only manifest repair the engine ships, so a manifest-shifting
    # change deployed against a dirty shard left every write denied with no reachable way out.
    plane = integrity_report.record_plane(integrity)
    if not plane["ready"]:
        raise KaizenDenied(
            "DENIED_SCHEMA_INTEGRITY",
            {
                # The two aggregate counters keep the meaning they have always had (the totals of
                # the whole scan) so existing readers are unchanged; the reason travels beside them.
                "total_orphans": integrity["total_orphans"],
                "total_invariant_violations": integrity["total_invariant_violations"],
                "record_plane": plane,
                "required_action": (
                    word('runtime.database_lifecycle.required_action.repair_record_plane_integrity')
                ),
            },
            exit_code=2,
        )
    write_tx(
        lambda conn, _a: conn.execute(
            "UPDATE schema_version SET manifest_hash = ?, tool_version = ? WHERE id = ?",
            (new_hash, TOOL_VERSION, "current"),
        )
    )
    return {"restamped": True, "old_manifest_hash": old_hash, "manifest_hash": new_hash, "integrity": integrity}
def _classified_schema(reader: Callable[[Any], Any], evaluated_at: str, *, identity_only: bool) -> dict[str, Any]:
    """One classification attempt, reported as unevaluated rather than raised on failure.

    A schema block is one section of a report several consumers read. A catalogue read that fails
    must darken that section alone (exactly as an unscanned shard does) instead of taking down a
    scan whose other legs succeeded. The reason travels with the block so the failure stays visible.
    """
    try:
        difference = reader(schema_difference.classify)
    except Exception as error:  # noqa: BLE001 (an unread catalogue is reported, never inferred)
        return schema_difference.unevaluated(shown_error(error))
    return schema_difference.section(difference, evaluated_at, identity_only=identity_only)
def schema_difference_report() -> dict[str, Any]:
    """Read-only schema classification: what differs, what blocks, and what the owner is told.

    Read-only by construction, one ``sqlite_master`` sweep plus ``PRAGMA table_info`` on an ordinary
    read connection. It applies nothing and reconciles nothing; `manage database reconcile` owns both. Kept beside
    ``schema_status`` rather than inside it because every write gate calls ``schema_status`` and would
    otherwise pay for a full object comparison on a database that has nothing to report.
    """
    status = schema_status()
    if not status.get("exists"):
        return schema_difference.section(schema_difference.EMPTY, now())
    return _classified_schema(
        read_retry, now(), identity_only=status.get("manifest_match") is False,
    )
def integrity_scan(*, mode: str = "operator-full") -> dict[str, Any]:
    """Read-only cross-table, orchestration, and model-I/O integrity scan.

    For each child (table, column) -> parent (table, column) in REFERENCES, count non-NULL
    child values with no matching parent row. Authorized additive manifest drift remains readable so
    a warm schema-v1 DB can pass the integrity scan while its stamp is still moving; only the DIVERGENT
    class gates writes, and the ordinary reconcile settles an identity-only difference itself.

    The result keeps every top-level key of the integrity aggregate and its meaning, and
    ``report_version``/``evaluated_at``/``scan_mode``/``domains``/``unmapped``
    arrive beside them (``integrity_report``). Consumers that gate one operation read their own domain
    block; only the operator's integrity output reads the aggregate.

    ``mode='startup-safe'`` is the daemon's boot scan: control-plane legs run exactly as before, and
    the derived vector plane is reached ONLY through a funnel that is already live. It is never
    started, so a stopped funnel stays stopped through boot and its plane reports ``not_evaluated``.
    """
    if mode not in integrity_report.SCAN_MODES:
        raise ValueError(f"unknown integrity scan mode: {mode!r}")
    effective_ensure_schema = _public_value("ensure_schema", ensure_schema)
    effective_read_retry = _public_value("read_retry", read_retry)
    effective_references = _public_value("REFERENCES", REFERENCES)
    manifest_drift = False
    try:
        effective_ensure_schema()
    except KaizenDenied as error:
        if error.code != "DENIED_SCHEMA_DRIFT":
            raise
        manifest_drift = True
    relationships: list[dict[str, Any]] = []
    total_orphans = 0
    for child_table, child_col, parent_table, parent_col in effective_references:
        join = (
            f"FROM {child_table} AS ct "
            f"LEFT JOIN {parent_table} AS pt ON ct.{child_col} = pt.{parent_col} "
            f"WHERE ct.{child_col} IS NOT NULL AND pt.{parent_col} IS NULL"
        )
        count = int(effective_read_retry(
            lambda conn, sql=f"SELECT COUNT(*) {join}": conn.execute(sql).fetchone()[0]
        ))
        rows = effective_read_retry(
            lambda conn, sql=f"SELECT ct.{child_col}, ct.rowid {join} ORDER BY ct.rowid LIMIT 5": list(
                conn.execute(
                    # rowid, not a literal "id" column: child tables need not be id-keyed
                    # (e.g. generative_run_routes is keyed by run_id), and every rowid table works.
                    sql
                ).fetchall()
            )
        )
        total_orphans += count
        entry: dict[str, Any] = {
            "child": f"{child_table}.{child_col}",
            "parent": f"{parent_table}.{parent_col}",
            "orphans": count,
        }
        if rows:
            entry["sample"] = [{"child_id": r[1], "missing_ref": r[0]} for r in rows]
            if count > len(rows):
                entry["sample_truncated"] = True
        relationships.append(entry)
    from ..code_vectors.integrity import (
        scan_code_line_audit_invariants,
        scan_code_vector_shard_invariants,
    )
    code_line_audit = effective_read_retry(scan_code_line_audit_invariants)
    # The vector-plane invariants run through the code-vectors corpus funnel; boundary legs are
    # app-side diffs (KAI-301 partitioned integrity). Startup-safe issues NO vector op: EXT-243 bars
    # automatic startup from starting a stopped funnel and from prolonging a running one, and every
    # served op resets the funnel's idle clock (`vector_funnel.py` sets `last_op`), so "scan it when
    # one happens to be live" is barred too, and a liveness ping would inform nothing this mode is
    # allowed to report. The plane's presence is a registry read plus a stat; `None` results mean the
    # scan deliberately did not run.
    # The shard leg is wrapped because an explicit operator scan is the only thing that knows a
    # funnel appeared: a typed vector op spawns one on demand (`vector_store._spawn_funnel`) and no
    # caller below ever stops it, so an unwrapped one-shot integrity scan leaves a daemon holding the shard for
    # its whole idle timeout.
    # Both modes are wrapped, so `startup-safe` states "started nothing" rather than omitting the
    # claim, and if it ever regressed into starting one, the block would stop it.
    from .. import vector_store

    shard_present = True
    with vector_store.funnel_lifecycle("code-vectors") as funnel_lifecycle:
        if mode == "startup-safe":
            shard_present = integrity_report.code_vector_shard_present()
            code_vector_shard = None
        else:
            code_vector_shard = scan_code_vector_shard_invariants()
    evaluated_at = now()
    invariant_results = [*code_line_audit, *(code_vector_shard or [])]
    total_violations = sum(int(item["violations"]) for item in invariant_results)
    report = {
        "ok": total_orphans == 0 and total_violations == 0,
        "total_orphans": total_orphans,
        "relationships_checked": len(effective_references),
        # Only surface relationships that actually have orphans, to keep the payload compact.
        "orphaned_relationships": [r for r in relationships if r["orphans"]],
        "invariants": [item for item in invariant_results if item["violations"]],
        "invariants_checked": invariant_results,
        "total_invariant_violations": total_violations,
        # What this scan did to the corpus funnel: which daemons it started, whether it authenticated
        # their shutdown, and whether the exit and cleanup were verified. A scan that started none
        # says so; it never stops a funnel it does not own.
        "funnel_lifecycle": funnel_lifecycle,
        "note": word('runtime.database_lifecycle.answer.read_reference_invariant_scan'),
    }
    report.update(integrity_report.partition(
        relationships=relationships,
        invariants=invariant_results,
        mode=mode,
        derived=integrity_report.derived_vector_plane(
            code_vector_shard, present=shard_present, evaluated_at=evaluated_at,
        ),
        evaluated_at=evaluated_at,
    ))
    # Schema-difference conditions ride the partitioned report rather than a status action of
    # some other plane: the Bell renders both, and each rendered condition must come from the
    # authority that owns the fact. They sit BESIDE `domains` because they are not
    # invariants over rows, nothing here counts a violation of stored data.
    report["schema"] = _classified_schema(
        effective_read_retry,
        evaluated_at,
        identity_only=schema_status().get("manifest_match") is False,
    )
    return report
def write_tx(
    operation: Callable[[Any, int], Any],
    *,
    session_fence: tuple[str, str | None, int | None] | None = None,
    session_import_providers: tuple[str, ...] | None = None,
    failure_cleanup: Callable[[Any, Exception], None] | None = None,
) -> Any:
    """Run ``operation(conn, attempt)`` inside the shipped connect/BEGIN IMMEDIATE/COMMIT retry.

    ``session_fence`` (additive; default None ⇒ byte-identical for every existing caller) is
    the node-aware epoch fence. When given ``(session_id, expected_owning_node,
    expected_node_epoch)``, the wrapped op FIRST reads ``owning_node, node_epoch`` from ``kaizen_agent_sessions``
    on THE WRITE CONN (no TOCTOU) and refuses ``DENIED_STALE_FENCE`` (exit 2) BEFORE the op runs when the
    row is fenced (``owning_node IS NOT NULL``) and disagrees with the caller:
    - ``owning_node != expected_owning_node`` ⇒ a foreign node owns this session (split-brain control);
    - ``expected_node_epoch is not None`` AND ``node_epoch != expected_node_epoch`` ⇒ a stale epoch.
      ``expected_node_epoch = None`` asserts ONLY the owning-node axis (the honest shape here: the
      caller cannot know a cross-node epoch without a TOCTOU read; cross-machine attach performs real
      cross-node epoch bumps and passes a concrete epoch).
    A row with ``owning_node IS NULL`` (unfenced, so it carries no owner) is NOT checked; a
    MISSING row is NOT checked here (the op's own not-found handling owns that)."""
    from ..paths import assert_selection_not_stale
    from .schema_lifecycle import _admit_write_connection
    from .write_sanitization import SanitizingConnection

    # Every durable write funnels through here, which makes it the one place that can catch a
    # process whose KAIZEN or DEVROOT changed after kaizen_components.paths was imported: such a
    # process is refused before it writes. Without it such a caller writes to the root resolved at
    # import and nothing complains, the recorded cause of 728 fixture rows landing in the live
    # control database.
    assert_selection_not_stale()

    def admit(conn: Any) -> None:
        if session_import_providers is None:
            _admit_write_connection(conn)
            return
        from ..session_import.schema_admission import admit_import

        if (not isinstance(session_import_providers, tuple) or not session_import_providers
                or any(provider not in ("claude", "codex") for provider in session_import_providers)):
            raise ValueError("session import admission requires a nonempty tuple of supported providers")
        for provider in session_import_providers:
            admit_import(conn, provider)

    def admitted(conn: Any, attempt: int) -> Any:
        admit(conn)
        # Every write call site binds parameters through the sanitizing
        # choke point; no operation ever sees the raw connection.
        return operation(SanitizingConnection(conn), attempt)

    cleanup_options = {"failure_cleanup": failure_cleanup} if failure_cleanup is not None else {}
    if session_fence is None:
        return with_retry(connect, admitted, **cleanup_options)

    session_id, expected_owning_node, expected_node_epoch = session_fence

    def fenced(conn: Any, attempt: int) -> Any:
        admit(conn)
        row = conn.execute(
            "SELECT owning_node, node_epoch FROM kaizen_agent_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        # Missing row => let the operation's own not-found path handle it. Unfenced (owning_node NULL)
        # row => no fence: such a session carries no owner.
        if row is not None and row[0] is not None:
            owning_node, node_epoch = row[0], row[1]
            epoch_mismatch = expected_node_epoch is not None and node_epoch != expected_node_epoch
            if owning_node != expected_owning_node or epoch_mismatch:
                raise KaizenDenied(
                    "DENIED_STALE_FENCE",
                    {
                        "session_id": session_id,
                        "owning_node": owning_node,
                        "node_epoch": node_epoch,
                        "expected_owning_node": expected_owning_node,
                        "expected_node_epoch": expected_node_epoch,
                        "required_action": (
                            word('core.manage.database.fence')
                        ),
                    },
                    exit_code=2,
                )
        return operation(SanitizingConnection(conn), attempt)

    return with_retry(connect, fenced, **cleanup_options)


def _missing_object_denial(conn: Any, error: Exception) -> None:
    """Turn SQLite's own "no such table" into the typed schema denial, or leave the error alone.

    Returns without raising when the failure names something the engine never declared, because a
    missing UNDECLARED object is a defective query rather than an unapplied schema, and reporting
    it as schema status would send the operator to reconcile a table nothing will ever create.
    """
    text = str(error)
    if "no such table" not in text and "no such column" not in text:
        return
    difference = schema_difference.classify(conn)
    if not difference.missing:
        return
    raise KaizenDenied(
        "DENIED_SCHEMA_STATUS",
        {
            "db_path": shown_path(DB_PATH),
            "missing_tables": list(difference.missing_tables),
            "missing_views": list(difference.missing_views),
            "missing_columns": [f"{table}.{column}" for table, column in difference.missing_columns],
            "sqlite_error": text,
            "required_action": (
                word('core.manage.database.read_missing', reconcile_command=command('manage', 'database', 'reconcile'))
            ),
        },
        exit_code=2,
    )
def _query_read(sql: str, params: tuple[Any, ...], extract: Callable[[Any], Any]) -> Any:
    """Run one query and diagnose a missing declared object only if that query fails."""
    if not DB_PATH.exists():
        raise KaizenDenied(
            "DENIED_DB_ABSENT",
            {
                "db_path": shown_path(DB_PATH),
                "required_action": (
                    word('core.manage.database.read_absent', reconcile_command=command('manage', 'database', 'reconcile'))
                ),
            },
            exit_code=2,
        )
    def operation(conn: Any) -> Any:
        try:
            return extract(conn.execute(sql, params))
        except KaizenDenied:
            raise
        except Exception as error:
            _missing_object_denial(conn, error)
            raise
    return read_retry(operation)
def fetch_one(sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
    """Return one row or None using a query-only connection."""
    return _query_read(sql, params, lambda cursor: cursor.fetchone())
def fetch_all(sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """Return rows using a query-only connection."""
    return _query_read(sql, params, lambda cursor: list(cursor.fetchall()))
def read_retry(operation: Callable[[Any], Any], *, database_path=None) -> Any:
    """Retry a read on fresh query-only connections; preserve typed operation denials."""
    last_error: Exception | None = None
    for attempt in range(1, ATTEMPTS + 1):
        from .schema_connections import connect_readonly

        conn = connect_readonly() if database_path is None else connect_readonly(database_path=database_path)
        retry = False
        try:
            return operation(conn)
        except KaizenDenied:
            raise
        except Exception as error:
            last_error = error
            if not is_retryable(error) or attempt == ATTEMPTS:
                break
            retry = True
        finally:
            conn.close()
        if retry:
            time.sleep(retry_delay(attempt - 1))
    raise attach_denial(KaizenDenied(
        "DENIED_DB_READ_RETRY_EXHAUSTED",
        {
            "attempts": ATTEMPTS,
            "reason": str(last_error),
            "retryable": bool(last_error and is_retryable(last_error)),
            "required_action": word('core.manage.database.read_retry'),
        },
    ), reason=last_error) from last_error
def table_count(table: str) -> int:
    """COUNT(*) for a table name interpolated into SQL: trusted identifiers only."""
    row = fetch_one(f"SELECT COUNT(*) FROM {table}")
    return int(row[0]) if row else 0
def backup_db() -> dict[str, Any]:
    """Snapshot the control DB and every reachable shard without advancing or touching either.

    No ``ensure_schema``. `manage database backup` is the operation the write gate's own
    ``required_action`` sends the operator to when it refuses a behind schema or a drifted
    manifest, so gating the backup on that gate is a deadlock: the engine directs the operator
    to a backup its own write gate forbids. The three
    reaches are all closed here: this call site, the corpus enumeration (``list_corpora`` ->
    ``fetch_all``), and the shard liveness probe (``funnel_is_live`` -> ``corpus_row`` ->
    ``fetch_one``), because closing only the first leaves the other two raising inside the shard
    loop on exactly the databases this operation exists to rescue.
    """
    from . import backup_snapshot

    out_dir = backup_snapshot.new_backup_dir(BACKUP_ROOT)
    target = out_dir / DB_PATH.name
    control = backup_snapshot.snapshot_control_db(DB_PATH, target)
    # Per-corpus vector shards snapshot alongside the control DB, enumerated from the
    # snapshot rather than the live database so the source is opened exactly once.
    corpora, registry_reason = backup_snapshot.snapshot_corpora(target)
    shard_files, shards_omitted = backup_snapshot.snapshot_shards(corpora, out_dir)
    from .spec_backup import snapshot_spec_bundles

    spec_files = snapshot_spec_bundles(target, out_dir)
    files = [control["entry"], *shard_files, *spec_files]
    manifest: dict[str, Any] = {
        "created_at": now(),
        "tool_version": TOOL_VERSION,
        "source_commit": backup_snapshot.source_commit(),
        # Rooted relative, never an absolute machine path: a backup that names a
        # machine cannot be verified or restored anywhere else.
        "source_db": stored_path(DB_PATH),
        "backup_dir": stored_path(out_dir),
        "control": {
            **{key: control["entry"][key] for key in ("path", "sha256", "bytes")},
            "classification": control["classification"],
            # Recorded rather than inferred: a hot rollback journal beside the source defeats every
            # read-only open of it, so a backup that exists at all past one was taken from a
            # database this operation had to let SQLite recover first. A later restore reading this
            # manifest must be able to tell that from a database that was simply clean.
            "journal_recovery": control["journal_recovery"],
        },
        "schema": backup_snapshot.snapshot_schema_status(target),
        "files": files,
        "shards_omitted": shards_omitted,
    }
    if registry_reason:
        manifest["corpus_registry_unreadable"] = registry_reason
    manifest_path, manifest_sha256 = backup_snapshot.write_manifest(out_dir, manifest)
    return {
        "backup_dir": stored_path(out_dir),
        "files": files,
        "manifest": manifest_path,
        "manifest_sha256": manifest_sha256,
        "shards_omitted": shards_omitted,
        "journal_recovery": control["journal_recovery"],
    }
