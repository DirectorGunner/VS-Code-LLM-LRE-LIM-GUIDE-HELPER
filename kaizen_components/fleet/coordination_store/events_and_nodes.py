"""Bounded FleetStore class fragment."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.paths import shown_path

from pathlib import Path
from typing import Any, Callable, Self, TYPE_CHECKING

from ..store_support import (
    ATTEMPTS,
    COORD_EVENT_KIND_MARKERS,
    FLEET_DB_PATH,
    FLEET_DDL,
    FLEET_INDEXES,
    FLEET_SCHEMA_VERSION,
    KaizenDenied,
    _now,
    _parse_iso,
    _payload_redaction_fields,
    assert_redacted,
    fleet_sync,
    identity,
    is_retryable,
    platform,
    retry_delay,
    threading,
    time,
    timedelta,
    utc_text_hash,
    validate_record,
)

if TYPE_CHECKING:
    from kaizen_components.fleet.store_shared import FleetStoreShared
else:
    FleetStoreShared = object


class FleetStoreEventsAndNodes(FleetStoreShared):

    def __init__(
        self,
        db_path: Any = FLEET_DB_PATH,
        *,
        node: dict | None = None,
        logger: Any = None,
        readonly: bool = False,
        release_holder: Callable[[], Any] | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self._readonly = bool(readonly)
        # A daemon-held store owns the machine-wide holder record; close() releases it after the handle closes.
        self._release_holder = release_holder
        node = node or (
            identity.read_node_identity() if self._readonly else identity.load_or_mint_node_identity()
        )
        if not isinstance(node, dict) or not isinstance(node.get("node_id"), str) or not node["node_id"]:
            action = (
                word('runtime.manage.fleet_messages.identity.node')
                if self._readonly
                else word('runtime.fleet.required_action.provide_node_identity_dict')
            )
            raise KaizenDenied(
                "DENIED_FLEET_NODE_IDENTITY",
                {"required_action": action},
                exit_code=2,
            )
        self._node: dict[str, Any] = node
        stored_project = node.get("project")
        if self._readonly and not identity.valid_project(stored_project):
            raise KaizenDenied(
                "DENIED_FLEET_PROJECT_IDENTITY",
                {"required_action": word('runtime.manage.fleet_messages.identity.project')},
                exit_code=2,
            )
        self._project = dict(stored_project) if identity.valid_project(stored_project) else identity.project_id()
        self._logger = logger
        # the ThreadingHTTPServer's per-connection worker threads + loopback threads + the daemon
        # thread all reach this ONE shared sqlite3 connection. This RLock serializes every _write and
        # _read_all so concurrent control-service requests cannot interleave on the handle. RLock (not
        # Lock): append_coord_event holds it across a _write whose op body issues its own reads:
        # re-entrant by design.
        self._lock = threading.RLock()
        # Hub exchange (star on main): True only while a hub session is
        # attached, arming the epoch-regression refusal on ingested ledgers.
        self.hub_attached = False
        self._conn = self._connect()
        if self._readonly:
            try:
                self._validate_read_schema()
            except Exception:
                self.close()
                raise
        else:
            self._apply_schema()

    # --- identity passthroughs -----------------------------------------------------------------

    @property
    def node_id(self) -> str:
        return self._node["node_id"]

    @property
    def project(self) -> dict[str, str]:
        """The project projection captured when this store was explicitly opened."""
        return dict(self._project)

    # --- connection + retry (fleet-local; never imports db.connect) -----------------------------

    def _connect(self):
        """Open the fleet.db handle with the shipped retry backoff shape (Windows file-lock contention
        is transient). Fleet-local: uses fleet.sync.open_connection, not db.connect (kaizen.db-bound)."""
        last_error: Exception | None = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                opener = fleet_sync.open_readonly_connection if self._readonly else fleet_sync.open_connection
                return opener(self.db_path)
            except Exception as error:  # noqa: BLE001 (classify + retry transient lock/contention only)
                last_error = error
                if not is_retryable(error) or attempt == ATTEMPTS:
                    break
                time.sleep(retry_delay(attempt - 1))
        raise KaizenDenied(
            "DENIED_FLEET_DB_CONNECT_RETRY_EXHAUSTED",
            {
                "attempts": ATTEMPTS,
                "reason": str(last_error),
                "db_path": shown_path(Path(self.db_path)),
                "required_action": word('runtime.manage.fleet_messages.store.retry'),
            },
        ) from last_error

    def _write(self, operation: Any) -> Any:
        """Run ``operation(conn)`` inside a single BEGIN IMMEDIATE/COMMIT with the shipped retry
        backoff, a coord tx never outlives one call.

        Serialized under ``self._lock``: control-service worker threads share the single sqlite3
        connection, so a BEGIN/COMMIT block must never interleave with another thread's read/write."""
        if self._readonly:
            raise KaizenDenied(
                "DENIED_FLEET_READ_ONLY",
                {"required_action": word('runtime.fleet.required_action.open_fleet_store_through')},
                exit_code=2,
            )
        with self._lock:
            conn = self._conn
            assert conn is not None
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    result = operation(conn)
                    conn.execute("COMMIT")
                    return result
                except Exception as error:  # noqa: BLE001
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    if not is_retryable(error) or attempt == ATTEMPTS:
                        raise
                    time.sleep(retry_delay(attempt - 1))

    def _read_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        # Serialized under the same lock as _write so a read never races an in-flight tx on the
        # shared connection.
        with self._lock:
            conn = self._conn
            assert conn is not None
            return list(conn.execute(sql, params).fetchall())

    def _apply_schema(self) -> None:
        """Create fleet.db tables/indexes idempotently and stamp fleet_schema (version 1). One tx."""
        def op(conn: Any) -> None:
            for stmt in FLEET_DDL:
                conn.execute(stmt)
            for stmt in FLEET_INDEXES:
                conn.execute(stmt)
            conn.execute(
                "INSERT OR IGNORE INTO fleet_schema (id, fleet_schema_version, applied_at) VALUES (?, ?, ?)",
                ("current", FLEET_SCHEMA_VERSION, _now()),
            )

        self._write(op)

    def _validate_read_schema(self) -> None:
        """Deny a read when the existing fleet plane lacks a declared table; never repair it."""
        required = {
            "fleet_schema",
            "nodes",
            "projects",
            "coord_events",
            "remote_services",
            "remote_dispatches",
        }
        present = {
            str(row[0])
            for row in self._read_all("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        missing = sorted(required - present)
        if missing:
            raise KaizenDenied(
                "DENIED_FLEET_SCHEMA_UNAVAILABLE",
                {
                    "missing_objects": missing,
                    "required_action": word('runtime.manage.fleet_messages.store.schema'),
                },
                exit_code=2,
            )

    def close(self) -> None:
        """Idempotent close of the held handle, then release of the holder record when this store holds it."""
        conn = getattr(self, "_conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 (teardown must not raise)
                pass
            self._conn = None
        release = getattr(self, "_release_holder", None)
        if release is not None:
            self._release_holder = None
            try:
                release()
            except Exception:  # noqa: BLE001 (teardown must not raise)
                pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    # --- coord append (append-only; commits immediately) ----------------------------------------

    def append_coord_event(
        self,
        event_kind: str,
        marker: str,
        *,
        summary: str,
        scope_key: str | None = None,
        epoch: int | None = None,
        payload: dict | None = None,
        project_id: str | None = None,
        source_event_id: str | None = None,
    ) -> dict[str, Any]:
        """Append one coord_event. Validation order (structured refusals, exit-code-2 KaizenDenied):

        1. (kind x marker) pair against COORD_EVENT_KIND_MARKERS (DENIED_COORD_KIND_MARKER), the
           registry enum bounds each axis independently, so the PAIR is checked here;
        2. validate_record("coord_event", ...): shape/enum/summary;
        3. assert_redacted over ALL string fields (summary, scope_key, serialized payload VALUES) --
           the redaction pass-path: legit coord fields (MagicDNS/scope/sha/epoch) pass; a token or home
           path DENIES.

        Inside the serialized transaction, derive ``created_at`` strictly after this node's persisted
        maximum, then content_hash/sign the row core, INSERT with a node-tagged coord_id, and COMMIT
        immediately. source_event_id dupes are INSERT OR IGNORE (idempotent replay) and reported
        ``{deduped: true}``."""
        if event_kind not in COORD_EVENT_KIND_MARKERS or marker not in COORD_EVENT_KIND_MARKERS[event_kind]:
            raise KaizenDenied(
                "DENIED_COORD_KIND_MARKER",
                {
                    "event_kind": event_kind,
                    "marker": marker,
                    "allowed_markers": COORD_EVENT_KIND_MARKERS.get(event_kind, []),
                    "allowed_kinds": list(COORD_EVENT_KIND_MARKERS),
                    "required_action": word('runtime.fleet.required_action.use_allowed_event_kind'),
                },
                exit_code=2,
            )

        clean = {
            k: v
            for k, v in {
                "node_id": self.node_id,
                "project_id": project_id,
                "event_kind": event_kind,
                "marker": marker,
                "scope_key": scope_key,
                "epoch": epoch,
                "payload": payload if isinstance(payload, dict) else None,
                "summary": summary,
            }.items()
            if v not in (None, "")
        }
        validate_record("coord_event", clean)

        # Redaction pass-path: scan every string field plus each payload entry rendered as a
        # "key: value" pair (so a secret-y key like `password:` triggers assigned_secret even when the
        # value alone looks benign) AND the raw serialized value. Legit coord facts (MagicDNS name,
        # scope_key path-ish token, sha, epoch) are clean; a secret or personal path in the
        # summary/scope/payload denies with DENIED_TRACE_REDACTION.
        redaction_fields: dict[str, Any] = {"summary": summary}
        if scope_key:
            redaction_fields["scope_key"] = scope_key
        if isinstance(payload, dict):
            redaction_fields.update(_payload_redaction_fields(payload))
        assert_redacted(redaction_fields)

        payload_json = json_text(payload, sort_keys=True) if isinstance(payload, dict) else None
        record_id = identity.coord_id("ce", self.node_id)

        def op(conn: Any) -> dict[str, Any]:
            created = _now()
            latest_row = conn.execute(
                "SELECT MAX(created_at) FROM coord_events WHERE node_id = ?",
                (self.node_id,),
            ).fetchone()
            latest = latest_row[0] if latest_row else None
            created_dt = _parse_iso(created)
            latest_dt = _parse_iso(latest)
            if created_dt is None or (latest is not None and latest_dt is None):
                raise display.exception(AssertionError, 'runtime.manage.fleet_messages.event.timestamp')
            if latest_dt is not None and created_dt <= latest_dt:
                created = (latest_dt + timedelta(microseconds=1)).isoformat()

            content_hash = utc_text_hash(
                {
                    "node_id": self.node_id,
                    "project_id": project_id,
                    "event_kind": event_kind,
                    "marker": marker,
                    "scope_key": scope_key,
                    "epoch": epoch,
                    "payload_json": payload_json,
                    "created_at": created,
                }
            )
            # Rows are unsigned (errors-only integrity; content_hash catches corruption).
            # The sig column stays for schema stability and is always NULL on new rows.
            signature = None
            conn.execute(
                "INSERT OR IGNORE INTO coord_events "
                "(id, created_at, node_id, project_id, event_kind, marker, scope_key, epoch, "
                "payload_json, source_event_id, content_hash, sig) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id, created, self.node_id, project_id, event_kind, marker, scope_key, epoch,
                    payload_json, source_event_id, content_hash, signature,
                ),
            )
            inserted = int(conn.execute("SELECT changes()").fetchone()[0]) > 0
            if inserted:
                return {"inserted": True, "id": record_id, "created_at": created, "content_hash": content_hash, "sig": signature}
            if source_event_id:
                stored = conn.execute(
                    "SELECT id, created_at, content_hash, sig FROM coord_events WHERE source_event_id = ?",
                    (source_event_id,),
                ).fetchone()
            else:
                stored = conn.execute(
                    "SELECT id, created_at, content_hash, sig FROM coord_events WHERE id = ?",
                    (record_id,),
                ).fetchone()
            if not stored:
                raise display.exception(AssertionError, 'runtime.manage.fleet_messages.event.ignored')
            return {"inserted": False, "id": stored[0], "created_at": stored[1], "content_hash": stored[2], "sig": stored[3]}

        result = self._write(op)
        return {
            "status": "OK",
            "id": result["id"],
            "event_kind": event_kind,
            "marker": marker,
            "created_at": result["created_at"],
            "content_hash": result["content_hash"],
            "deduped": not result["inserted"],
        }

    # --- node registration + heartbeat ----------------------------------------------------------

    def register_node(self, role: str, tailnet_name: str | None = None, capabilities: dict | None = None) -> dict[str, Any]:
        """Upsert this node into ``nodes`` (keyed by node_id) and append a node (registered|updated)
        coord_event, the marker is chosen by whether a nodes row already existed. os/arch come from
        the platform module. tailnet_name defaults to the never-an-IP display name."""
        display = tailnet_name or identity.node_display_name()
        os_name = platform.system().lower() or None
        arch = platform.machine() or None
        caps_json = (
            json_text(capabilities, sort_keys=True) if isinstance(capabilities, dict) else None
        )
        now = _now()
        event_payload: dict[str, Any] = {"role": role, "tailnet_name": display}
        if isinstance(capabilities, dict):
            event_payload["capabilities"] = capabilities
        preview_updated = bool(self._read_all("SELECT 1 FROM nodes WHERE node_id = ?", (self.node_id,)))
        preview_marker = "updated" if preview_updated else "registered"
        preview_summary = f"Node {'updated' if preview_updated else 'registered'} as {role}."
        # Fail before advancing the mutable node row when the corresponding audit event would be denied.
        validate_record(
            "coord_event",
            {
                "node_id": self.node_id,
                "event_kind": "node",
                "marker": preview_marker,
                "payload": event_payload,
                "summary": preview_summary,
            },
        )
        assert_redacted({"summary": preview_summary, **_payload_redaction_fields(event_payload)})

        def op(conn: Any) -> dict[str, Any]:
            existing = conn.execute("SELECT node_id, registered_at FROM nodes WHERE node_id = ?", (self.node_id,)).fetchone()
            registered_at = existing[1] if existing and existing[1] else now
            conn.execute(
                "INSERT OR REPLACE INTO nodes "
                "(node_id, role, tailnet_name, os, arch, capabilities_json, pubkey, last_heartbeat, "
                "registered_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, "
                "(SELECT pubkey FROM nodes WHERE node_id = ?), "
                "(SELECT last_heartbeat FROM nodes WHERE node_id = ?), ?, ?)",
                (self.node_id, role, display, os_name, arch, caps_json, self.node_id, self.node_id, registered_at, now),
            )
            return {"existed": existing is not None}

        existed = self._write(op)["existed"]
        marker = "updated" if existed else "registered"
        summary = f"Node {'updated' if existed else 'registered'} as {role}."
        event = self.append_coord_event("node", marker, summary=summary, payload=event_payload)
        return {
            "status": "OK",
            "node_id": self.node_id,
            "role": role,
            "tailnet_name": display,
            "marker": marker,
            "coord_event_id": event["id"],
        }
