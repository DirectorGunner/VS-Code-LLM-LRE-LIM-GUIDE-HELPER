"""Bounded top-level function fragments for kaizen_components.orchestration.provider_io_store."""

from __future__ import annotations

from ..provider_io_store_support import (
    _QUALIFIED_SELECT,
    hashlib,
)
from .record_capture import (
    _linked_event_violations,
    _row_dict,
)
def scan_provider_io_invariants(conn: Any, *, limit: int = 8) -> dict[str, Any]:
    """Verify exact bytes, event links, replay keys, and append-only replacement references."""

    violations: list[dict[str, Any]] = []
    rows = conn.execute(
        f"SELECT {_QUALIFIED_SELECT},e.rowid FROM provider_io_entries p "
        "JOIN agent_events e ON e.id = p.created_event_id "
        "JOIN agent_runs r ON r.id = p.agent_run_id "
        "JOIN agent_sessions s ON s.id = r.session_id "
        "WHERE r.is_test = 0 AND s.is_test = 0 ORDER BY e.rowid"
    ).fetchall()
    for raw in rows:
        entry = _row_dict(raw[:-1])
        ingestion_ordinal = int(raw[-1])
        payload = bytes(entry["payload"])
        codes: list[str] = []
        if len(payload) != entry["payload_bytes"]:
            codes.append("PROVIDER_IO_PAYLOAD_BYTES")
        if hashlib.sha256(payload).hexdigest() != entry["payload_sha256"]:
            codes.append("PROVIDER_IO_PAYLOAD_HASH")
        codes.extend(_linked_event_violations(conn, entry, payload))
        if (entry["capture_kind"] == "gap") != (entry["visibility"] == "capture_gap"):
            codes.append("PROVIDER_IO_GAP_VISIBILITY")
        if entry["supersedes_provider_io_id"]:
            prior = conn.execute(
                "SELECT p.session_id,e.rowid FROM provider_io_entries p "
                "JOIN agent_events e ON e.id = p.created_event_id "
                "JOIN agent_runs r ON r.id = p.agent_run_id "
                "JOIN agent_sessions s ON s.id = r.session_id "
                "WHERE p.id = ? AND r.is_test = 0 AND s.is_test = 0",
                (entry["supersedes_provider_io_id"],),
            ).fetchone()
            if prior is None or prior[0] != entry["session_id"] \
                    or int(prior[1]) >= ingestion_ordinal:
                codes.append("PROVIDER_IO_SUPERSEDES")
        for code in codes:
            violations.append({"code": code, "provider_io_id": entry["id"]})
    return {
        "invariant": "provider_io_exact_append_only",
        "violations": len(violations),
        "sample": violations[:limit],
    }
