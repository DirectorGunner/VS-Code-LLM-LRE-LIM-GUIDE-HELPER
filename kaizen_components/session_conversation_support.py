"""Shared field validation, provenance, turn fetch and record hashing for the session conversation records.

The turn and message record modules compose these on the caller's connection. Nothing here opens a
transaction or inserts a row.
"""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .planning_support import creator_provenance


_MAX_SEGMENT_CODEPOINTS = 16_384


_MAX_PAGE_SIZE = 256


_TURN_FIELDS = (
    "id",
    "session_id",
    "turn_number",
    "client_request_id",
    "request_sha256",
    "accepted_at",
    "completed_at",
    "turn_state",
    "terminal_code",
    "terminal_summary",
    "content_hash",
    "creator_model_execution_id",
    "machine_id_hash",
    "creator_kind",
)


_TURN_SELECT = ",".join(_TURN_FIELDS)


def _required_text(value: Any, field: str, *, maximum: int | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [field], "required_action": word('runtime.core.required_action.supply_nonblank', field=field)},
            exit_code=2,
        )
    normalized = value.strip()
    if maximum is not None and len(normalized) > maximum:
        raise KaizenDenied(
            "DENIED_FIELD_TOO_LARGE",
            {"field": field, "maximum_codepoints": maximum, "actual_codepoints": len(normalized)},
            exit_code=2,
        )
    return normalized


def _optional_text(value: Any, field: str, *, maximum: int) -> str | None:
    if value is None:
        return None
    return _required_text(value, field, maximum=maximum)


def _sha256(value: Any, field: str) -> str:
    normalized = _required_text(value, field)
    if len(normalized) != 64 or any(character not in "0123456789abcdef" for character in normalized):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": field, "expected": word('runtime.core.answer.lowercase_hexadecimal_characters')},
            exit_code=2,
        )
    return normalized


def _page(after_number: int, limit: int) -> tuple[int, int]:
    if type(after_number) is not int or after_number < 0:
        raise KaizenDenied(
            "DENIED_PAGE_BOUND",
            {"field": "after_number", "expected": word('runtime.core.answer.nonnegative_integer')},
            exit_code=2,
        )
    if type(limit) is not int or not 1 <= limit <= _MAX_PAGE_SIZE:
        raise KaizenDenied(
            "DENIED_PAGE_BOUND",
            {"field": "limit", "minimum": 1, "maximum": _MAX_PAGE_SIZE},
            exit_code=2,
        )
    return after_number, limit


def _provenance() -> dict[str, Any]:
    trusted = creator_provenance()
    return {
        "creator_model_execution_id": trusted.model_execution_id,
        "machine_id_hash": trusted.machine_id_hash,
        "creator_kind": trusted.creator_kind,
    }


def _fetch_turn_conn(conn: Any, turn_id: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {_TURN_SELECT} FROM session_turn WHERE id=?", (turn_id,)).fetchone()
    if row is None:
        return None
    record: dict[str, Any] = dict(zip(_TURN_FIELDS, row, strict=True))
    if record["content_hash"] != _turn_hash(record):
        raise KaizenDenied(
            "DENIED_SESSION_TURN_HASH_MISMATCH",
            {"turn_id": turn_id, "required_action": word('runtime.core.required_action.repair_purge_row')},
            exit_code=2,
        )
    return record


def _turn_hash(record: dict[str, Any]) -> str:
    return utc_text_hash(
        {
            "kind": "session_turn",
            **{field: record[field] for field in _TURN_FIELDS if field != "content_hash"},
        }
    )
