"""Bounded FleetStore class fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..store_support import (
    COORD_EVENT_KIND_MARKERS,
    KaizenDenied,
    _age_seconds,
    _now,
    _parse_iso,
    _payload_redaction_fields,
    assert_redacted,
    db,
    identity,
    json,
    os,
    utc_text_hash,
)

if TYPE_CHECKING:
    from kaizen_components.fleet.store_shared import FleetStoreShared
else:
    FleetStoreShared = object


class FleetStoreSyncAndDigest(FleetStoreShared):

    def heartbeat(self) -> dict[str, Any]:
        """Advance ``nodes.last_heartbeat`` and append a heartbeat/point coord_event (payload {ts})."""
        now = _now()

        def op(conn: Any) -> None:
            conn.execute("UPDATE nodes SET last_heartbeat = ?, updated_at = ? WHERE node_id = ?", (now, now, self.node_id))

        self._write(op)
        event = self.append_coord_event("heartbeat", "point", summary="Node heartbeat.", payload={"ts": now})
        return {"status": "OK", "node_id": self.node_id, "ts": now, "coord_event_id": event["id"]}

    # --- digest (pure reducers run FRESH; never cached) -----------------------------------------

    def _coord_event_rows(self) -> list[dict[str, Any]]:
        """Read canonical ``(created_at, id)`` order and decode payload JSON, using None when malformed."""
        rows = self._read_all(
            "SELECT id, created_at, node_id, project_id, event_kind, marker, scope_key, epoch, payload_json "
            "FROM coord_events ORDER BY created_at, id"
        )
        events: list[dict[str, Any]] = []
        for r in rows:
            payload = None
            if r[8]:
                try:
                    payload = json.loads(r[8])
                except ValueError:
                    payload = None
            events.append(
                {
                    "id": r[0], "created_at": r[1], "node_id": r[2], "project_id": r[3],
                    "event_kind": r[4], "marker": r[5], "scope_key": r[6], "epoch": r[7],
                    "payload": payload,
                }
            )
        return events

    def coord_events(self) -> list[dict[str, Any]]:
        """Public read of the canonical coord_event rows (the coordination engine's read path). A thin
        alias over the private reader so :mod:`fleet.coordination` never touches ``_coord_event_rows``
        directly."""
        return self._coord_event_rows()

    def ingest_foreign_events(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Hub exchange: insert ANOTHER node's ledger rows VERBATIM; id, node_id,
        created_at, and epoch are the origin's, never re-authored, so reducer attribution (the
        coordinator holder, heartbeat origins) survives replication. The node-tagged primary key
        makes replay idempotent (INSERT OR IGNORE); each row still passes the kind x marker gate and
        the payload redaction gate before insert, and content_hash is recomputed from the carried
        core so a transfer error surfaces as a changed hash downstream, never silent corruption."""
        appended = deduped = 0
        refused: list[dict[str, Any]] = []
        accepted: list[tuple[Any, ...]] = []
        for row in rows:
            row_id = str(row.get("id") or "")
            kind = str(row.get("event_kind") or "")
            marker = str(row.get("marker") or "")
            if not row_id or kind not in COORD_EVENT_KIND_MARKERS or marker not in COORD_EVENT_KIND_MARKERS[kind]:
                refused.append({"id": row_id, "code": "DENIED_COORD_KIND_MARKER"})
                continue
            payload = row.get("payload") if isinstance(row.get("payload"), dict) else None
            try:
                if payload:
                    assert_redacted(_payload_redaction_fields(payload))
            except KaizenDenied as denied:
                refused.append({"id": row_id, "code": denied.code})
                continue
            payload_json = json_text(payload, sort_keys=True) if payload else None
            content_hash = utc_text_hash({
                "node_id": row.get("node_id"),
                "project_id": row.get("project_id"),
                "event_kind": kind,
                "marker": marker,
                "scope_key": row.get("scope_key"),
                "epoch": row.get("epoch"),
                "payload_json": payload_json,
                "created_at": row.get("created_at"),
            })
            # source_event_id stays NULL on ingested copies: the verbatim node-tagged PK is the
            # global idempotency key, and reusing ids here could collide with the partial UNIQUE
            # index on origin-authored idempotency keys.
            accepted.append((
                row_id, row.get("created_at"), row.get("node_id"), row.get("project_id"),
                kind, marker, row.get("scope_key"), row.get("epoch"),
                payload_json, None, content_hash, None,
            ))

        def op(conn: Any) -> tuple[int, int]:
            inserted = 0
            for values in accepted:
                conn.execute(
                    "INSERT OR IGNORE INTO coord_events "
                    "(id, created_at, node_id, project_id, event_kind, marker, scope_key, epoch, "
                    "payload_json, source_event_id, content_hash, sig) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    values,
                )
                inserted += int(conn.execute("SELECT changes()").fetchone()[0])
            return inserted, len(accepted) - inserted

        if accepted:
            appended, deduped = self._write(op)
        return {"status": "OK", "appended": appended, "deduped": deduped, "refused": refused}

    def _digest_projection(self, limit: int | None = None) -> dict[str, Any]:
        """Return the fresh reducer projection without identity, database, or filesystem writes."""
        from .. import reducers

        events = self._coord_event_rows()
        reduced_nodes = reducers.reduce_nodes(events)
        coordinator = reducers.reduce_coordinator(events)
        # Expiry-aware digest: pass the store clock so a lease past its ttl reduces to 'expired'.
        leases = reducers.reduce_lease(events, now=_now())
        # fork / merge-conflict blocking spans, surfaced in the digest so an open
        # conflict blocks completion like an open approval. Additive key, older callers ignore it.
        conflicts = reducers.reduce_conflicts(events)
        # remote dispatch projection. Non-terminal dispatches are surfaced (open work
        # in flight across the fleet). Additive key, older callers ignore it.
        dispatches = reducers.reduce_dispatches(events)
        epoch = reducers.max_epoch(events)

        node_rows = {
            r[0]: r
            for r in self._read_all(
                "SELECT node_id, role, tailnet_name, last_heartbeat, registered_at FROM nodes"
            )
        }
        now_dt = _parse_iso(_now())
        node_ids = sorted(set(node_rows) | set(reduced_nodes))
        nodes: list[dict[str, Any]] = []
        for nid in node_ids:
            row = node_rows.get(nid)
            reduced = reduced_nodes.get(nid, {})
            last_heartbeat = (row[3] if row else None) or reduced.get("last_heartbeat")
            nodes.append(
                {
                    "node_id": nid,
                    "role": (row[1] if row else None) or reduced.get("role"),
                    "tailnet_name": (row[2] if row else None) or reduced.get("tailnet_name"),
                    "last_heartbeat": last_heartbeat,
                    "heartbeat_age_s": _age_seconds(last_heartbeat, now_dt),
                    "retired": bool(reduced.get("retired", False)),
                }
            )
        if limit is not None:
            nodes = nodes[: max(0, int(limit))]

        project = self.project
        return {
            "status": "OK",
            "project": project,
            "node_id": self.node_id,
            "nodes": nodes,
            "coordinator": coordinator,
            "leases": leases,
            "conflicts": {"open": conflicts["open"], "open_count": len(conflicts["open"])},
            "dispatches": {
                "open": [d for d in dispatches.values() if d.get("state") not in ("completed", "failed", "canceled")],
                "open_count": sum(
                    1 for d in dispatches.values() if d.get("state") not in ("completed", "failed", "canceled")
                ),
            },
            "max_epoch": epoch,
            "sync": self.hub_attached,
            "counts": {"coord_events": len(events), "nodes": len(node_ids), "nodes_returned": len(nodes)},
        }

    def digest(self, limit: int | None = None) -> dict[str, Any]:
        """Return a fresh projection and maintain the writer-owned max_seen_epoch."""
        if self._readonly:
            raise KaizenDenied(
                "DENIED_FLEET_READ_ONLY",
                {"required_action": word('runtime.fleet.required_action.call_digest_readonly_existing')},
                exit_code=2,
            )
        result = self._digest_projection(limit=limit)
        project_id = result["project"]["project_id"]
        epoch = result["max_epoch"]
        if self.hub_attached:
            self._check_epoch_regression(project_id, epoch)
        self._record_max_seen_epoch(project_id, epoch)
        return result

    def digest_readonly(self, limit: int | None = None) -> dict[str, Any]:
        """Return the fleet projection without max_seen_epoch, identity, schema, or journal mutation."""
        return self._digest_projection(limit=limit)

    # --- max_seen_epoch (kaizen.db db_settings; un-synced by construction) ----------------------

    def _record_max_seen_epoch(self, project_id: str, epoch: int) -> None:
        """Advance the per-node max-seen project epoch monotonically in kaizen.db, never fleet.db; _check_epoch_regression uses it to refuse restored/regressed fleet state."""
        if epoch < 0:
            return
        key = f"fleet_max_seen_epoch_{project_id}"
        try:
            current_raw = db.get_setting(key)
            current = int(current_raw) if current_raw else -1
        except (ValueError, KaizenDenied):
            current = -1
        if epoch > current:
            db.set_setting(key, str(epoch))

    def max_seen_epoch(self, project_id: str | None = None) -> int:
        """Read the stored ``max_seen_epoch`` for a project (-1 when unset)."""
        pid = project_id or identity.project_id()["project_id"]
        raw = db.get_setting(f"fleet_max_seen_epoch_{pid}")
        try:
            return int(raw) if raw else -1
        except ValueError:
            return -1

    def _check_epoch_regression(self, project_id: str, epoch: int) -> None:
        """Hub-restore epoch-regression REFUSAL.

        A hub file-restore silently rewinds fleet.db to an old snapshot with NO protocol error (P-C
        confirmed). The reducers are max-epoch-wins, and each node persists an un-synced
        ``max_seen_epoch`` in kaizen.db; so a reduced epoch BELOW a positive stored max_seen_epoch
        means the ledger regressed, refuse ``DENIED_EPOCH_REGRESSION`` (exit 2) and point at the
        re-bootstrap runbook. Called only on a SYNCED store (an unsynced local/lab store cannot regress
        from a hub it never pulls, so it never refuses).

        Escape hatch (one-shot, per-call so it naturally clears next session):
        ``KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1`` ⇒ instead of refusing, LOG + append a
        ``divergence/detected`` {accepted: true} coord_event AND reset the stored max_seen_epoch down to the
        reduced epoch (a deliberate operator acknowledgment of the rewind)."""
        stored = self.max_seen_epoch(project_id)
        if stored <= -1 or epoch >= stored:
            return
        accept = os.environ.get("KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION") == "1"
        if accept:
            if self._logger is not None:
                # The fleet/orchestration logger convention is a plain CALLABLE (the supervisor passes
                # its log method), never assume a logging.Logger.
                try:
                    self._logger(
                        f"fleet epoch regression ACCEPTED (operator override): stored={stored} "
                        f"reduced={epoch} project={project_id}"
                    )
                except Exception:  # noqa: BLE001 (logging must never break the accept path)
                    pass
            # Record the accepted divergence for the audit trail, then reset max_seen_epoch DOWN so the
            # re-bootstrapped-from-rewound-hub ledger becomes the new baseline (one-shot acknowledgment).
            try:
                self.append_coord_event(
                    "divergence",
                    "detected",
                    summary="Epoch regression accepted (operator override); max_seen_epoch reset to rewound ledger.",
                    payload={
                        "would_block": "DENIED_EPOCH_REGRESSION",
                        "accepted": True,
                        "stored_max_seen_epoch": int(stored),
                        "reduced_epoch": int(epoch),
                    },
                )
            except Exception:  # noqa: BLE001 (the accept must proceed even if the audit append fails)
                pass
            db.set_setting(f"fleet_max_seen_epoch_{project_id}", str(int(epoch)))
            return
        raise KaizenDenied(
            "DENIED_EPOCH_REGRESSION",
            {
                "stored_max_seen_epoch": int(stored),
                "reduced_epoch": int(epoch),
                "project_id": project_id,
                "required_action": (
                    word('runtime.fleet.required_action.hub_restore_suspected_verify')
                ),
            },
            exit_code=2,
        )

    # --- hub exchange surface (explicit event transfer) -----------------------------------------

    def push(self) -> dict[str, Any]:
        """Hub-style push is an explicit control_http event transfer (star on main); with no hub
        session attached this is the structured no-op the D-ops surface."""
        return {"sync": "off"}

    def checkpoint(self) -> dict[str, Any]:
        """WAL housekeeping on the local sqlite3 handle."""
        with self._lock:
            conn = self._conn
            assert conn is not None
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        return {"sync": "checkpointed"}

    def stats(self) -> dict[str, Any]:
        return {"sync": "on" if self.hub_attached else "off"}

    def pull_and_reduce(self, limit: int | None = None) -> dict[str, Any]:
        """Recompute the digest FRESH and re-record max_seen_epoch. Hub ingestion (the
        star exchange) appends fetched events BEFORE this runs; with no hub attached this is a
        plain fresh digest.

        BEFORE the digest, run the hub-restore regression check on a hub-attached store, an
        ingested ledger below the un-synced max_seen_epoch is a rewound hub and refuses
        DENIED_EPOCH_REGRESSION here. ``digest()`` repeats the check idempotently (monotonic
        max_seen_epoch; the accept path resets it), covering direct digests."""
        from .. import reducers

        with self._lock:
            if self.hub_attached:
                project = identity.project_id()
                reduced_epoch = reducers.max_epoch(self._coord_event_rows())
                self._check_epoch_regression(project["project_id"], reduced_epoch)
            digest = self.digest(limit=limit)
        return {"status": "OK", "pull": {"sync": "on" if self.hub_attached else "off"}, "digest": digest}
