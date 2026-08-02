"""Bounded top-level function fragments for kaizen_components.db."""

from __future__ import annotations

from ..db_support import (
    ATTEMPTS,
    DB_PATH,
    DB_ROOT,
    KaizenDenied,
    MANIFEST_ROOT,
    REFERENCES,
    TOOL_VERSION,
    _public_value,
    datetime,
    file_sha256,
    is_retryable,
    json,
    repo_relative,
    retry_delay,
    schema_manifest,
    time,
    timezone,
    with_retry,
)
from . import integrity_report
from . import schema_difference
from .schema_lifecycle import (
    connect,
    ensure_schema,
    now,
    schema_status,
)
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
            {"db_path": str(DB_PATH), "required_action": "run K1 to initialize the DB first"},
            exit_code=2,
        )
    if not status.get("schema_ok"):
        raise KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {
                "db_path": str(DB_PATH),
                "reason": status.get("reason", "schema_version/migration_id mismatch is a real migration, not drift"),
                "required_action": "this is a version/migration change, not additive drift; migrate the schema instead of restamping",
            },
            exit_code=2,
        )
    old_hash = status.get("manifest_hash")
    new_hash = status.get("expected_manifest_hash")
    if old_hash == new_hash:
        return {"restamped": False, "manifest_hash": new_hash, "note": "manifest already matches; nothing to do"}
    # ARC-067: a stamp that says "this database has the declared shape" must not be written over a
    # database that does not. Without this the divergent class would fail closed at the write gate and
    # then be opened by the very command the gate's own message used to recommend.
    divergence = read_retry(schema_difference.classify)
    if divergence.blocking:
        raise KaizenDenied(
            "DENIED_SCHEMA_DRIFT",
            {
                "db_path": str(DB_PATH),
                "divergent": [
                    row for row in schema_difference.conditions(divergence, now())
                    if row["code"] == schema_difference.SHAPE_DIVERGENT
                ],
                "required_action": (
                    "a declared object has a shape this engine did not declare; repair or migrate it "
                    "-- restamping would record a shape this database does not have"
                ),
            },
            exit_code=2,
        )
    integrity = integrity_scan()
    # Gated on the RECORD plane, not the full aggregate. The stamp describes the control database's
    # declared shape and claims nothing about the derived vector plane, which is rebuildable
    # (ARC-051) and not even in this database (ARC-053). Gating on the aggregate made an unrepaired
    # shard a permanent veto over the only manifest repair the engine ships, so a manifest-shifting
    # change deployed against a dirty shard left every write denied with no reachable way out.
    plane = integrity_report.record_plane(integrity)
    if not plane["ready"]:
        raise KaizenDenied(
            "DENIED_SCHEMA_INTEGRITY",
            {
                # The two aggregate counters keep the meaning they have always had -- the totals of
                # the whole scan -- so existing readers are unchanged; the reason travels beside them.
                "total_orphans": integrity["total_orphans"],
                "total_invariant_violations": integrity["total_invariant_violations"],
                "record_plane": plane,
                "required_action": (
                    "repair the record-plane integrity failures before restamping the additive "
                    "schema; the derived vector plane does not gate this stamp"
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
    must darken that section alone -- exactly as an unscanned shard does -- instead of taking down a
    scan whose other legs succeeded. The reason travels with the block so the failure stays visible.
    """
    try:
        difference = reader(schema_difference.classify)
    except Exception as error:  # noqa: BLE001 -- an unread catalogue is reported, never inferred
        return schema_difference.unevaluated(str(error))
    return schema_difference.section(difference, evaluated_at, identity_only=identity_only)
def schema_difference_report() -> dict[str, Any]:
    """K2's read-only ARC-067 classification: what differs, what blocks, and what the owner is told.

    Read-only by construction -- one ``sqlite_master`` sweep plus ``PRAGMA table_info`` on an ordinary
    read connection. It applies nothing and reconciles nothing; K1 owns both. Kept beside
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
    """Read-only cross-table, orchestration, and D15 model-I/O integrity scan.

    For each child (table, column) -> parent (table, column) in REFERENCES, count non-NULL
    child values with no matching parent row. Authorized additive manifest drift remains readable so
    a warm schema-v1 DB can pass ``K1 --integrity`` while its stamp is still moving; only the DIVERGENT
    class gates writes (ARC-067), and the ordinary K1 reconciles an identity-only difference itself.

    The result is ADDITIVE over the aggregate K1 has always returned: every historical top-level key
    keeps its meaning, and ``report_version``/``evaluated_at``/``scan_mode``/``domains``/``unmapped``
    arrive beside them (``integrity_report``). Consumers that gate one operation read their own domain
    block; only the operator's K1 output reads the aggregate.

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
    # Child-leak invariant: a terminal-SUCCESS agent run that still has an open child. Not a
    # REFERENCES orphan (which checks id existence); this is a structural consistency fault the
    # Q2/W2 completion gate prevents live, but crash-path/out-of-order-replay/pre-gate data can
    # still commit. Recomputed from agent_events. Lazy import avoids a db <-> agent_runs cycle.
    from ..agent_runs import find_child_leaks, reduce_run_conn
    from ..code_vectors.integrity import (
        scan_code_line_audit_invariants,
        scan_code_vector_shard_invariants,
    )
    from ..orchestration.model_io_protocol import scan_model_io_invariants
    from ..orchestration.provider_io_store import scan_provider_io_invariants

    if manifest_drift:
        def scan_child_leaks(conn: Any) -> dict[str, Any]:
            """Recompute child leaks on the already-open read connection while writes are drift-gated."""

            violations = []
            for (run_id,) in conn.execute("SELECT id FROM agent_runs WHERE is_test = 0").fetchall():
                state = reduce_run_conn(conn, run_id)
                if state["child_leak"]:
                    violations.append({"agent_run_id": run_id, "open_children": state["open_children"]})
            return {
                "invariant": "parent_completed_with_live_children",
                "violations": len(violations),
                "sample": violations[:6],
            }

        child_leaks = effective_read_retry(scan_child_leaks)
    else:
        child_leaks = find_child_leaks()
    model_io = effective_read_retry(scan_model_io_invariants)
    provider_io = effective_read_retry(scan_provider_io_invariants)
    code_line_audit = effective_read_retry(scan_code_line_audit_invariants)
    # The vector-plane invariants run through the code-vectors corpus funnel; boundary legs are
    # app-side diffs (ARC-053 partitioned integrity). Startup-safe issues NO vector op: ARC-063 bars
    # automatic startup from starting a stopped funnel and from prolonging a running one, and every
    # served op resets the funnel's idle clock (`vector_funnel.py` sets `last_op`) -- so "scan it when
    # one happens to be live" is barred too, and a liveness ping would inform nothing this mode is
    # allowed to report. The plane's presence is a registry read plus a stat; `None` results mean the
    # scan deliberately did not run.
    # The shard leg is wrapped because an explicit operator scan is the only thing that knows a
    # funnel appeared: a typed vector op spawns one on demand (`vector_store._spawn_funnel`) and no
    # caller below ever stops it, so a one-shot K1 used to leave a daemon holding the shard for its
    # whole idle timeout (CODEX INV-05).
    # Both modes are wrapped, so `startup-safe` states "started nothing" rather than omitting the
    # claim -- and if it ever regressed into starting one, the block would stop it.
    from .. import vector_store

    shard_present = True
    with vector_store.funnel_lifecycle("code-vectors") as funnel_lifecycle:
        if mode == "startup-safe":
            shard_present = integrity_report.code_vector_shard_present()
            code_vector_shard = None
        else:
            code_vector_shard = scan_code_vector_shard_invariants()
    evaluated_at = now()
    invariant_results = [
        child_leaks, model_io, provider_io, *code_line_audit, *(code_vector_shard or []),
    ]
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
        "note": "read-only reference and invariant scan; NULL optional references are valid; no FK constraints ship.",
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
    # ARC-067 schema-difference conditions ride the partitioned report rather than a status action of
    # some other plane: the Bell renders both, and each rendered condition must come from the
    # authority that owns the fact (UIX-063). They sit BESIDE `domains` because they are not
    # invariants over rows -- nothing here counts a violation of stored data.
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
) -> Any:
    """Run ``operation(conn, attempt)`` inside the shipped connect/BEGIN IMMEDIATE/COMMIT retry.

    ``session_fence`` (v8 M10b, additive; default None ⇒ byte-identical for every existing caller) is
    the node-aware epoch fence of plan §B.3. When given ``(session_id, expected_owning_node,
    expected_node_epoch)``, the wrapped op FIRST reads ``owning_node, node_epoch`` from ``agent_sessions``
    on THE WRITE CONN (no TOCTOU) and refuses ``DENIED_STALE_FENCE`` (exit 2) BEFORE the op runs when the
    row is fenced (``owning_node IS NOT NULL``) and disagrees with the caller:
    - ``owning_node != expected_owning_node`` ⇒ a foreign node owns this session (split-brain control);
    - ``expected_node_epoch is not None`` AND ``node_epoch != expected_node_epoch`` ⇒ a stale epoch.
      ``expected_node_epoch = None`` asserts ONLY the owning-node axis (the honest M10b v1 shape: the
      caller cannot know a cross-node epoch without a TOCTOU read; real cross-node epoch bumps arrive at
      M14 and will pass a concrete epoch).
    A row with ``owning_node IS NULL`` (unfenced legacy/off-mode row) is NOT checked (back-compat); a
    MISSING row is NOT checked here (the op's own not-found handling owns that)."""
    from .schema_lifecycle import _admit_write_connection

    def admitted(conn: Any, attempt: int) -> Any:
        _admit_write_connection(conn)
        return operation(conn, attempt)

    if session_fence is None:
        return with_retry(connect, admitted)

    session_id, expected_owning_node, expected_node_epoch = session_fence

    def fenced(conn: Any, attempt: int) -> Any:
        _admit_write_connection(conn)
        row = conn.execute(
            "SELECT owning_node, node_epoch FROM agent_sessions WHERE id = ? AND is_test = 0",
            (session_id,),
        ).fetchone()
        # Missing row => let the operation's own not-found path handle it. Unfenced (owning_node NULL)
        # legacy/off-mode row => no fence (back-compat: pre-M10b sessions carry no owner).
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
                            "this session is owned by another node/epoch; attach + bump the epoch "
                            "(cross-machine steer, M14) before mutating it -- a stale owner is split-brain control"
                        ),
                    },
                    exit_code=2,
                )
        return operation(conn, attempt)

    return with_retry(connect, fenced)
def fetch_one(sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
    """Ensure_schema + retry-wrapped single-row read; row tuple or None."""
    ensure_schema()
    return read_retry(lambda conn: conn.execute(sql, params).fetchone())
def fetch_all(sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """Ensure_schema + retry-wrapped read; list of row tuples."""
    ensure_schema()
    return read_retry(lambda conn: list(conn.execute(sql, params).fetchall()))
def read_retry(operation: Callable[[Any], Any]) -> Any:
    """Runs a read op on a fresh conn per attempt w/ backoff on retryable faults else DENIED_DB_READ_RETRY_EXHAUSTED (note F2 conn-held-across-sleep)."""
    last_error: Exception | None = None
    for attempt in range(1, ATTEMPTS + 1):
        from .schema_lifecycle import connect_readonly

        conn = connect_readonly()
        retry = False
        try:
            return operation(conn)
        except Exception as error:
            last_error = error
            if not is_retryable(error) or attempt == ATTEMPTS:
                break
            retry = True
        finally:
            conn.close()
        if retry:
            time.sleep(retry_delay(attempt - 1))
    raise KaizenDenied(
        "DENIED_DB_READ_RETRY_EXHAUSTED",
        {
            "attempts": ATTEMPTS,
            "reason": str(last_error),
            "retryable": bool(last_error and is_retryable(last_error)),
            "required_action": "standby for user or retry later; do not rewrite schema",
        },
    ) from last_error
def table_count(table: str) -> int:
    """COUNT(*) for a table name interpolated into SQL — trusted identifiers only."""
    row = fetch_one(f"SELECT COUNT(*) FROM {table}")
    return int(row[0]) if row else 0
def backup_db() -> dict[str, Any]:
    """Snapshot the control DB and every reachable shard without advancing or touching either.

    No ``ensure_schema``. K3 is the operation the write gate's own ``required_action`` sends the
    operator to when it refuses a behind schema or a drifted manifest, so gating K3 on that gate is
    a deadlock: the engine directs the operator to a backup its own write gate forbids. The three
    reaches are all closed here -- this call site, the corpus enumeration (``list_corpora`` ->
    ``fetch_all``), and the shard liveness probe (``funnel_is_live`` -> ``corpus_row`` ->
    ``fetch_one``) -- because closing only the first leaves the other two raising inside the shard
    loop on exactly the databases this operation exists to rescue.
    """
    from . import backup_snapshot

    out_dir = backup_snapshot.new_backup_dir(DB_ROOT / "backups")
    target = out_dir / DB_PATH.name
    control = backup_snapshot.snapshot_control_db(DB_PATH, target)
    # Per-corpus vector shards (ARC-053) snapshot alongside the control DB, enumerated from the
    # snapshot rather than the live database so the source is opened exactly once.
    corpora, registry_reason = backup_snapshot.snapshot_corpora(target)
    shard_files, shards_omitted = backup_snapshot.snapshot_shards(corpora, out_dir)
    files = [control["entry"], *shard_files]
    manifest: dict[str, Any] = {
        "version": backup_snapshot.MANIFEST_VERSION,
        "created_at": now(),
        "tool_version": TOOL_VERSION,
        "source_commit": backup_snapshot.source_commit(),
        # Rooted relative, never the absolute machine path v1 recorded: a backup that names a
        # machine cannot be verified or restored anywhere else.
        "source_db": repo_relative(DB_PATH),
        "backup_dir": repo_relative(out_dir),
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
        "backup_dir": repo_relative(out_dir),
        "files": files,
        "manifest": manifest_path,
        "manifest_sha256": manifest_sha256,
        "shards_omitted": shards_omitted,
        "journal_recovery": control["journal_recovery"],
    }
def export_manifest() -> dict[str, Any]:
    """Writes a timestamped manifest of schema status + per-table counts + file hashes to MANIFEST_ROOT.

    No ``ensure_schema``, for the reason task 2.1 removed it from K3 (``backup_db`` above). The write
    gate refuses a behind schema and a drifted manifest and sends the operator to a backup; K6 is the
    operation that says what is IN the database K3 just copied, so a K6 that cannot reach every
    database K3 reaches leaves the operator holding a rescue nothing describes.

    Every read here therefore goes through ``backup_snapshot``'s ``mode=ro`` opener, exactly as K3's
    do and for both of the same reasons: it advances no schema, and it neither writes
    ``PRAGMA journal_mode=WAL`` nor checkpoints the log away on close, which an ordinary ``connect()``
    does. That closes the three reaches this function had past the gate at its head -- ``schema_status``
    (``connect``), ``table_count`` (``fetch_one``) and ``list_corpora`` (``fetch_all``).

    An ABSENT database stays a refusal. That half of ``ensure_schema`` is not schema advancement but
    ``DENIED_DB_ABSENT``'s own rule, and K3 keeps it too (``snapshot_control_db``): a database missing
    where one was expected is a fault to report, never a thing to write a manifest about. Freeing this
    path grants no write access -- nothing below opens the control database for writing at all.
    """
    from . import backup_snapshot

    if not DB_PATH.exists():
        raise KaizenDenied(
            "DENIED_DB_ABSENT",
            {
                "db_path": str(DB_PATH),
                "required_action": (
                    "there is nothing to describe at this path; run K1 to create a database here "
                    "deliberately, and if a database existed at this path treat its absence as a "
                    "fault and confirm the workspace root and volume first"
                ),
            },
            exit_code=2,
        )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    counts, uncounted = backup_snapshot.read_only_table_counts(DB_PATH, schema_manifest()["tables"])
    # The corpus registry read is the second reach, and it is the one that used to raise inside the
    # shard loop rather than at the head of the function.
    corpora, registry_reason = backup_snapshot.snapshot_corpora(DB_PATH)
    files = []
    from kaizen_components.vector_registry import shard_file

    shard_paths = []
    for corpus in corpora:
        base = shard_file(corpus)
        shard_paths.extend([base, base.with_name(base.name + "-log"), base.with_name(base.name + "-wal")])
    for path in (DB_PATH, DB_PATH.with_name(DB_PATH.name + "-log"), DB_PATH.with_name(DB_PATH.name + "-wal"),
                 *shard_paths):
        if path.exists():
            files.append({"path": repo_relative(path), "sha256": file_sha256(path), "bytes": path.stat().st_size})
    manifest = {
        "created_at": now(),
        # The K3 manifest's schema block, read the same tolerant read-only way and reporting the same
        # fields, so the two manifests describing one database cannot disagree about its stamp. Its
        # ``snapshot_`` name is K3's caller's word for its argument; the reader is a path reader and
        # this one is pointed at the live database.
        "schema": backup_snapshot.snapshot_schema_status(DB_PATH),
        "table_counts": counts,
        "files": files,
    }
    if uncounted:
        manifest["table_counts_unreadable"] = uncounted
    if registry_reason:
        manifest["corpus_registry_unreadable"] = registry_reason
    path = MANIFEST_ROOT / f"kaizen-db-manifest-{stamp}.json"
    MANIFEST_ROOT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"manifest_path": repo_relative(path), "manifest": manifest}
