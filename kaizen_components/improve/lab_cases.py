"""Cases owned by the improvement lab and consumed by its advisory judge."""

from __future__ import annotations

import json
from typing import Any

from kaizen_components.configuration_settings import integer
from kaizen_components.db import fetch_all, fetch_one, new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash, validate_text_fields
from kaizen_components.planning_support import optional_text, reject_unknown, require_all, required_text
from kaizen_components.savmi.catalogue import word
from kaizen_components.text_search import like_pattern

# The search row bound lives in configuration.toml so an operator can raise it without a code change.
_ROWS_LIMIT_KEY = "record_search.lab_case_rows_limit"
_COLUMNS = (
    "id", "created_at", "category", "scope", "status", "title", "summary", "body",
    "fixture_path", "expected_json", "content_hash",
)
_CREATE_FIELDS = {
    "title", "summary", "body", "category", "scope", "status", "path", "expected_json",
}


def create_lab_case(payload: dict[str, Any]) -> dict[str, Any]:
    """Record one lab case without creating a run, proposal, or learning record."""
    reject_unknown(payload, _CREATE_FIELDS)
    require_all(payload, "title", "summary")
    title = required_text(payload, "title")
    summary = required_text(payload, "summary")
    body = optional_text(payload, "body")
    validate_text_fields({"title": title, "summary": summary, "body": body}, record_type="lab_case")
    expected_json = optional_text(payload, "expected_json")
    if expected_json:
        try:
            json.loads(expected_json)
        except json.JSONDecodeError as error:
            raise KaizenDenied(
                "DENIED_EXPECTED_JSON_INVALID",
                {"required_action": word("lab.case.invalid_expected_json")}, exit_code=2,
            ) from error
    category = optional_text(payload, "category", "behavior") or "behavior"
    scope = optional_text(payload, "scope", "project") or "project"
    status = optional_text(payload, "status", "active") or "active"
    fixture_path = optional_text(payload, "path") or None
    record_id, created_at = new_id("qe"), now()
    content_hash = utc_text_hash({"id": record_id, "title": title, "summary": summary, "body": body})

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        conn.execute(
            f"INSERT INTO eval_cases ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)})",
            (record_id, created_at, category, scope, status, title, summary, body,
             fixture_path, expected_json or None, content_hash),
        )
        return {"status": "OK", "id": record_id, "content_hash": content_hash}

    return write_tx(operation)


def search_lab_cases(options: dict[str, Any]) -> dict[str, Any]:
    """Find lab cases using literal text and exact state/category filters before the cap."""
    raw_limit = options.get("--limit", 100)
    try:
        limit = int(raw_limit)
    except (TypeError, ValueError):
        limit = 0
    maximum = integer(_ROWS_LIMIT_KEY)
    if isinstance(raw_limit, (bool, float)) or not 1 <= limit <= maximum:
        raise KaizenDenied(
            "DENIED_LIMIT_INVALID",
            {"minimum": 1, "maximum": maximum,
             "required_action": word("lab.case.invalid_limit", maximum=maximum)}, exit_code=2,
        )
    conditions, parameters = [], []
    for option, column in (("--status", "status"), ("category", "category")):
        value = options.get(option)
        if value is not None:
            conditions.append(f"{column} = ?")
            parameters.append(value)
    query = options.get("--query")
    if query:
        fields = ("id", "title", "summary", "body", "category", "fixture_path", "expected_json")
        conditions.append("(" + " OR ".join(f"{field} LIKE ? ESCAPE '\\'" for field in fields) + ")")
        parameters.extend([like_pattern(query)] * len(fields))
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows = fetch_all(
        f"SELECT {', '.join(_COLUMNS)} FROM eval_cases{where} "
        "ORDER BY created_at DESC, id DESC LIMIT ?", (*parameters, limit),
    )
    records = [dict(zip(_COLUMNS, row)) for row in rows]
    return {"status": "OK", "records": records, "count": len(records)}


def return_lab_case(case_id: str) -> dict[str, Any]:
    """Return the exact stored case, preserving its identity and all recorded fields."""
    case_id = required_text({"id": case_id}, "id")
    row = fetch_one(f"SELECT {', '.join(_COLUMNS)} FROM eval_cases WHERE id = ?", (case_id,))
    if row is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": case_id, "required_action": word("lab.case.missing")}, exit_code=1,
        )
    return {"status": "OK", "record": dict(zip(_COLUMNS, row))}
