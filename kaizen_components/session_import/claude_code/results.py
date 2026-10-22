"""Bounded result projections with hashes of the complete source output elements."""

from __future__ import annotations

import re
from typing import Any

from kaizen_components.json_text import json_text
from ..parsed import redacted, sha256_text
from .content import part, visible_value

_OUTPUT_COLUMNS = (
    "claim", "severity", "verdict", "file", "line", "subplan", "question", "answer",
    "supersedes", "original", "replacement", "rationale", "risk", "summary", "evidence",
)
_TEXT_LIMIT = 4000


def _scalar(value: Any, row: dict[str, Any]) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if not isinstance(value, str):
        return None
    bounded = part(0, "text", value)
    row["truncated"] |= int(bounded.truncated or len(value) > _TEXT_LIMIT)
    return bounded.value[:_TEXT_LIMIT] if bounded.value is not None else None


def _kind(key: str) -> str:
    """Preserve safe native field identities; hash names that cannot safely be stored verbatim."""
    if len(key) <= 120 and not redacted(key) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9-]*", key):
        return key
    return "field:" + sha256_text(key)


def _body(value: Any, row: dict[str, Any]) -> str | None:
    # JSON scalar encoding distinguishes null, empty text, booleans, numbers and numeric text.
    encoded = json_text(value) if not isinstance(value, (dict, list)) else value
    bounded = part(0, "text", encoded)
    row["truncated"] |= int(bounded.truncated or
                            (bounded.value is not None and len(bounded.value) > _TEXT_LIMIT))
    return bounded.value[:_TEXT_LIMIT] if bounded.value is not None else None


def _output_row(kind: str, index: int, element: Any, field_name: str | None = None) -> dict[str, Any]:
    source = part(0, "text", element)
    row = {"output_kind": kind, "output_index": index, "body": None,
           "value_sha256": source.value_sha256, "value_bytes": source.value_bytes,
           "truncated": int(source.truncated)}
    retained, visible = visible_value(element, field_name)
    if not retained:
        return row
    if not isinstance(element, dict):
        row["body"] = _body(visible, row)
        return row
    for column in _OUTPUT_COLUMNS:
        value = visible.get(column)
        if column == "line":
            row[column] = value if isinstance(value, int) and not isinstance(value, bool) else None
        else:
            row[column] = _scalar(value, row)
    metadata = {key: value for key, value in visible.items() if key not in _OUTPUT_COLUMNS}
    if metadata:
        row["body"] = _body(metadata, row)
    # Structured known fields that cannot fit their scalar columns remain visible in the body.
    structured = {key: value for key, value in visible.items()
                  if key in _OUTPUT_COLUMNS and isinstance(value, (dict, list))}
    if visible.get("line") is not None and row["line"] is None:
        structured["line"] = visible["line"]
    if structured:
        row["body"] = _body({**metadata, **structured}, row)
    return row


def subagent_outputs(payload: Any) -> list[dict[str, Any]]:
    """Project each result field, preserving arbitrary result schemas and exact latest slots."""
    if not isinstance(payload, dict):
        return [_output_row("result:", 0, payload)] if isinstance(payload, str) else []
    rows = []
    for name, elements in payload.items():
        kind = _kind(name)
        if isinstance(elements, list):
            rows.extend(_output_row(kind, index, element, name) for index, element in enumerate(elements))
        else:
            rows.append(_output_row(kind, 0, elements, name))
    return rows


def output_shape(payload: Any) -> str | None:
    """Safe, bounded source field identities independent of whether array values are empty."""
    if not isinstance(payload, dict):
        return "string" if isinstance(payload, str) else None
    names = ",".join(sorted(_kind(name) for name in payload))
    return names[:4000] or None


__all__ = ["output_shape", "subagent_outputs"]
