"""Ledger content-integrity VERIFICATION pass (v8 M16 wire; CP-4 errors-only trust model).

Every coord_event carries ``content_hash`` (``utc_text_hash`` over the row core, stamped at append
and recomputed at hub ingestion). This module recomputes that hash from the STORED raw row fields
(``payload_json`` as stored bytes — never re-serialized from a parsed dict, so float/key-order
round-trips cannot false-positive) and compares it to the stored value. A mismatch means the row's
bytes were corrupted somewhere — disk, transfer, or a buggy writer — and is classified
``corrupted_content``. Signature verification is GONE per the CP-4 ruling: the private tailnet is
the trust boundary and the threat model is errors, never tampering.

READ-side audit ONLY (M16 decision): verification never gates a write. ``verify_ledger`` optionally
APPENDS one advisory ``divergence/detected {would_block: LEDGER_CONTENT_INVALID, event_id}`` per bad
row (record-only, deduped per event id, so a re-verification appends nothing new).

Hub rewind stays the un-synced ``max_seen_epoch`` watermark's concern (DENIED_EPOCH_REGRESSION), and
row DELETION is detectable by cross-replica diff (append-only node-tagged PKs never legitimately
vanish).
"""

from __future__ import annotations

from typing import Any

from ..hashing import utc_text_hash

# One advisory divergence per bad event id (dedupe key), mirroring M15's STALE_COORDINATOR posture.
_WOULD_BLOCK = "LEDGER_CONTENT_INVALID"

_ROW_SQL = (
    "SELECT id, created_at, node_id, project_id, event_kind, marker, scope_key, epoch, "
    "payload_json, content_hash FROM coord_events ORDER BY created_at, id"
)


def _recompute_hash(row: dict[str, Any]) -> str:
    """The EXACT append-time recipe (store.append_coord_event / ingest_foreign_events):
    utc_text_hash over the 8 core fields with payload_json as the STORED string."""
    return utc_text_hash(
        {
            "node_id": row["node_id"],
            "project_id": row["project_id"],
            "event_kind": row["event_kind"],
            "marker": row["marker"],
            "scope_key": row["scope_key"],
            "epoch": row["epoch"],
            "payload_json": row["payload_json"],
            "created_at": row["created_at"],
        }
    )


def _raw_rows(store: Any) -> list[dict[str, Any]]:
    """Return raw stored coord-event columns; hash verification depends on untouched payload JSON."""
    reader = getattr(store, "_read_all", None)
    if not callable(reader):
        raise TypeError("ledger verification requires a store raw-row reader")
    rows = reader(_ROW_SQL)
    cols = ("id", "created_at", "node_id", "project_id", "event_kind", "marker", "scope_key", "epoch", "payload_json", "content_hash")
    return [dict(zip(cols, row)) for row in rows]


def _existing_divergence_event_ids(store: Any) -> set[str]:
    """Event ids already carrying a LEDGER_CONTENT_INVALID advisory (the re-verification dedupe set)."""
    flagged: set[str] = set()
    for event in store.coord_events():
        if event.get("event_kind") != "divergence" or event.get("marker") != "detected":
            continue
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if payload.get("would_block") == _WOULD_BLOCK and payload.get("event_id"):
            flagged.add(str(payload["event_id"]))
    return flagged


def verify_ledger(store: Any, *, record: bool = False) -> dict[str, Any]:
    """Walk every coord_event raw row and classify it:

    - ``verified`` -- the recomputed content hash matches the stored ``content_hash``;
    - ``corrupted_content`` -- the recomputed hash differs, or the row carries no hash at all
      (row bytes were corrupted somewhere between append/ingest and this read).

    ``record=True`` appends ONE advisory ``divergence/detected {would_block: LEDGER_CONTENT_INVALID,
    event_id, node, reason}`` per corrupted row (deduped against prior advisories -- a
    re-verification appends nothing). NEVER a write gate; never raises on a bad row.

    Returns ``{status, checked, verified, corrupted_content: [ids], recorded: [advisory ids]}``."""
    rows = _raw_rows(store)
    verified = 0
    corrupted: list[str] = []

    for row in rows:
        row_id = str(row["id"])
        if not row["content_hash"] or _recompute_hash(row) != str(row["content_hash"]):
            corrupted.append(row_id)
        else:
            verified += 1

    recorded: list[str] = []
    if record and corrupted:
        already = _existing_divergence_event_ids(store)
        by_id = {str(r["id"]): r for r in rows}
        for event_id in corrupted:
            if event_id in already:
                continue
            bad = by_id.get(event_id, {})
            appended = store.append_coord_event(
                "divergence",
                "detected",
                summary=f"Ledger row {event_id} failed content-hash verification.",
                payload={
                    "would_block": _WOULD_BLOCK,
                    "event_id": event_id,
                    "node": bad.get("node_id"),
                    "reason": "corrupted_content",
                },
                source_event_id=f"ledger-verify:{event_id}:{_WOULD_BLOCK}",
            )
            recorded.append(appended["id"])

    return {
        "status": "OK",
        "checked": len(rows),
        "verified": verified,
        "corrupted_content": corrupted,
        "recorded": recorded,
    }
