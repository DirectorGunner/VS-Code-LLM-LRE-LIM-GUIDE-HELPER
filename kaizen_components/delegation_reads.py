"""Read integrity facts and computed request/result state for delegation packets."""

from __future__ import annotations

import json
from typing import Any

from . import db
from .delegation_hashes import packet_hash
from .delegation_conversion import converted_originals, historical_evidence
from .delegation_sources import target_kind
from .denials import KaizenDenied
from .delegation_text import message
from .design_specs import read_spec
from .planning_support import page_limit
from .text_search import like_pattern


PACKET_COLUMNS = (
    "id", "created_at", "packet_type", "target_id", "request_id", "title", "summary",
    "body", "payload_json", "content_hash",
)


def packet_row(conn: Any, anchor: str) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {','.join(PACKET_COLUMNS)} FROM subagent_packets WHERE id=?", (anchor,),
    ).fetchone()
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {
            "id": anchor, "table": "subagent_packets",
            "required_action": message("packet_missing"),
        }, exit_code=2)
    return dict(zip(PACKET_COLUMNS, row, strict=True))


def _results(conn: Any, request_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id,created_at,title,summary FROM subagent_packets "
        "WHERE request_id=? AND packet_type='ingest' ORDER BY created_at DESC,id DESC", (request_id,),
    ).fetchall()
    return [dict(zip(("id", "created_at", "title", "summary"), row, strict=True)) for row in rows]


def _present(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if value is not None}


def packet_facts(conn: Any, record: dict[str, Any], originals: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compute state without treating a recorded result as verification approval."""
    facts: dict[str, Any] = {
        "content_hash_verified": packet_hash(record) == record["content_hash"],
        "target_exists": target_kind(conn, record["target_id"]) is not None,
    }
    evidence = historical_evidence(conn, record["id"], originals)
    if evidence:
        facts["historical_evidence"] = evidence
        if evidence.get("historical_unlinked"):
            facts["historical_unlinked"] = True
    if record["packet_type"] == "request":
        results = _results(conn, record["id"])
        facts.update(state="answered" if results else "unanswered", results=results)
    elif record["request_id"] is not None:
        parent = conn.execute(
            "SELECT id,packet_type,target_id,title,summary FROM subagent_packets WHERE id=?", (record["request_id"],),
        ).fetchone()
        facts["request_link_verified"] = bool(
            parent is not None and parent[1] == "request" and parent[2] == record["target_id"])
        if parent is not None:
            facts["request"] = {"id": parent[0], "title": parent[3], "summary": parent[4]}
            prior = historical_evidence(conn, parent[0], originals)
            if prior:
                facts["request_historical_evidence"] = prior
    return facts


def _payload(record: dict[str, Any]) -> dict[str, Any]:
    try:
        payload = json.loads(record["payload_json"])
    except (TypeError, ValueError):
        return {"payload_integrity_ok": False}
    if not isinstance(payload, dict):
        return {"payload_integrity_ok": False}
    return {"payload_integrity_ok": True, "payload": payload}


def _source_facts(conn: Any, payload: dict[str, Any]) -> dict[str, Any]:
    generated = payload.get("delegation")
    if not isinstance(generated, dict):
        return {}
    specs = generated.get("design_specs", [])
    if not isinstance(specs, list):
        return {"source_integrity_ok": False, "source_problems": [message("index_invalid")]}
    checks = []
    problems = _revision_problems(conn, generated.get("source_manifest"))
    for spec in specs:
        if not isinstance(spec, dict) or not all(key in spec for key in ("artifact_id", "sha256")):
            checks.append({"integrity_ok": False, "problems": [message("binding_invalid")]})
            continue
        try:
            binding = {key: spec[key] for key in ("artifact_id", "sha256")}
            checked = read_spec(conn, binding, include_core=False, strict=False)
        except KaizenDenied as denial:
            checked = {"integrity_ok": False, "problems": [denial.payload()]}
        checks.append({"plan_id": spec.get("plan_id"), **checked})
    result = {"source_integrity_ok": not problems and all(item["integrity_ok"] for item in checks),
              "source_integrity": checks}
    if problems:
        result["source_problems"] = problems
    return result


def _revision_problems(conn: Any, manifest: Any) -> list[dict[str, Any]]:
    if manifest is None:
        return []
    if not isinstance(manifest, dict) or not isinstance(manifest.get("plans"), list):
        return [{"code": "DENIED_DELEGATION_SOURCE_MANIFEST"}]
    expected = []
    if "program" in manifest:
        expected.append(("program", manifest["program"]))
    for plan in manifest["plans"]:
        if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list):
            return [{"code": "DENIED_DELEGATION_SOURCE_MANIFEST"}]
        expected.append(("plan", plan))
        expected.extend(("task", task) for task in plan["tasks"])
    problems = []
    for kind, item in expected:
        required = (f"{kind}_id", f"{kind}_revision_id", f"{kind}_revision_hash")
        if not isinstance(item, dict) or any(key not in item for key in required):
            problems.append({"code": "DENIED_DELEGATION_SOURCE_MANIFEST"})
            continue
        identity, revision_id, expected_hash = (item[key] for key in required)
        row = conn.execute(
            f"SELECT content_hash FROM {kind}_revision WHERE id=? AND {kind}_id=?", (revision_id, identity),
        ).fetchone()
        if row is None or row[0] != expected_hash:
            problems.append({"code": "DENIED_DELEGATION_SOURCE_INTEGRITY", "revision_id": revision_id})
    return problems


def read_packet(anchor: str) -> dict[str, Any]:
    def operation(conn: Any) -> dict[str, Any]:
        conn.execute("BEGIN")
        try:
            record = packet_row(conn, anchor)
            parsed = _payload(record)
            payload = parsed.pop("payload", {})
            facts = packet_facts(conn, record, converted_originals(conn))
            sources = {} if facts.get("historical_evidence") else _source_facts(conn, payload)
            if parsed["payload_integrity_ok"]:
                record = {**record, "payload": payload}
                del record["payload_json"]
            return {"status": "OK", "record": _present(record), **parsed,
                    **facts, **sources}
        finally:
            conn.execute("ROLLBACK")
    return db.read_retry(operation)


def open_requests(conn: Any, target_ids: set[str] | list[str]) -> list[dict[str, Any]]:
    """Return unanswered metadata for an already-resolved report hierarchy on its connection."""
    selected = sorted(set(target_ids))
    originals = converted_originals(conn) if selected else {}
    records = []
    for offset in range(0, len(selected), 500):
        batch = selected[offset:offset + 500]
        rows = conn.execute(
            "SELECT p.id,p.target_id,p.title,p.summary,p.created_at,p.payload_json FROM subagent_packets p "
            "WHERE p.packet_type='request' AND p.target_id IN (" + ",".join("?" for _ in batch) + ") "
            "AND NOT EXISTS (SELECT 1 FROM subagent_packets r WHERE r.request_id=p.id AND r.packet_type='ingest')",
            tuple(batch),
        ).fetchall()
        for row in rows:
            record: dict[str, Any] = dict(zip(("id", "target_id", "title", "summary", "created_at"), row[:5],
                                              strict=True))
            payload = _payload({"payload_json": row[5]}).get("payload", {})
            generated = payload.get("delegation", {})
            evidence = historical_evidence(conn, row[0], originals)
            if not evidence and isinstance(generated, dict) and generated.get("task_ids"):
                record["task_ids"] = generated["task_ids"]
            if evidence and evidence.get("historical_unlinked"):
                record["historical_unlinked"] = True
                record["historical_evidence"] = evidence
            records.append(record)
    return sorted(records, key=lambda item: (item["created_at"], item["id"]), reverse=True)


def search_packets(query: str | None = None, status: str | None = None,
                   anchor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    if status not in {None, "unanswered", "answered"}:
        raise KaizenDenied("DENIED_DELEGATION_STATUS", {
            "status_value": status, "required_action": message("search_status"),
        }, exit_code=2)
    bound = page_limit(limit, default=20)
    clauses = []
    parameters: list[Any] = []
    if anchor is not None:
        clauses.append("p.target_id=?")
        parameters.append(anchor)
    if query:
        clauses.append("(p.title LIKE ? ESCAPE '\\' OR p.summary LIKE ? ESCAPE '\\' OR p.body LIKE ? ESCAPE '\\')")
        parameters.extend([like_pattern(query)] * 3)
    if status is not None:
        clauses.extend(("p.packet_type='request'", ("NOT " if status == "unanswered" else "") +
                        "EXISTS (SELECT 1 FROM subagent_packets r WHERE r.request_id=p.id AND r.packet_type='ingest')"))
    sql = "SELECT " + ",".join("p." + name for name in PACKET_COLUMNS) + " FROM subagent_packets p"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY p.created_at DESC,p.id DESC LIMIT ?"
    parameters.append(bound)

    def operation(conn: Any) -> dict[str, Any]:
        conn.execute("BEGIN")
        try:
            records = []
            originals = converted_originals(conn)
            for row in conn.execute(sql, tuple(parameters)).fetchall():
                record: dict[str, Any] = dict(zip(PACKET_COLUMNS, row, strict=True))
                facts = packet_facts(conn, record, originals)
                facts.pop("results", None)
                metadata = _present({key: value for key, value in record.items()
                                     if key not in {"body", "payload_json"}})
                payload = _payload(record).get("payload", {})
                generated = payload.get("delegation", {})
                if not facts.get("historical_evidence") and isinstance(generated, dict) and generated.get("task_ids"):
                    metadata["task_ids"] = generated["task_ids"]
                records.append({**metadata, **facts})
            return {"status": "OK", "records": records}
        finally:
            conn.execute("ROLLBACK")
    return db.read_retry(operation)
