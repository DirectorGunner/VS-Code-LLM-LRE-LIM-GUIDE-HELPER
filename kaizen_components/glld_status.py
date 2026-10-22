"""Read-only, byte-bounded status projection over the GOTCHAs the lesson pipeline has promoted."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from .consumed_state import PLAN_TERMINAL_STATUSES
from .denials import KaizenDenied


TRANSPORT_MAX_BYTES = 8 * 1024 * 1024
CLOSED_PLAN_STATUSES = tuple(sorted(PLAN_TERMINAL_STATUSES))
# A GOTCHA is open until its fix resolves it or a later GOTCHA supersedes it.
OPEN_GOTCHA_TERMINAL_STATUSES = frozenset({"resolved", "superseded"})
# The two things a reader acts on: the GOTCHAs still open, and the open GOTCHAs whose named fix
# plan has closed, which want a revise to resolved or a new fix plan.
STATUS_SECTIONS = ("open_gotchas", "closed_plan_gotchas")
_SECTION_RANK = {name: rank for rank, name in enumerate(STATUS_SECTIONS)}
_CURSOR_VERSION = 1


@dataclass(frozen=True, slots=True)
class _Candidate:
    section: str
    created_at: str
    record_id: str
    record: dict[str, Any]

    @property
    def order_key(self) -> tuple[int, str, str]:
        return (_SECTION_RANK[self.section], self.created_at, self.record_id)


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cursor = conn.execute(sql, params)
    columns = tuple(column[0] for column in cursor.description or ())
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _collect_candidates(conn: Any) -> list[_Candidate]:
    terminal_placeholders = ",".join("?" for _ in OPEN_GOTCHA_TERMINAL_STATUSES)
    terminal = tuple(sorted(OPEN_GOTCHA_TERMINAL_STATUSES))
    open_gotchas = _rows(
        conn,
        "SELECT g.id, g.created_at, g.status, g.title, g.summary, g.body, g.source_learned_id, g.fix_plan_id, "
        "d.source_learning_id AS learning_id "
        "FROM gotcha g LEFT JOIN learned d ON d.id = g.source_learned_id "
        f"WHERE LOWER(TRIM(g.status)) NOT IN ({terminal_placeholders}) "
        "ORDER BY g.created_at, g.id",
        terminal,
    )
    closed_plan_gotchas = _rows(
        conn,
        "SELECT g.id, g.created_at, g.status, g.title, g.summary, g.body, g.source_learned_id, g.fix_plan_id, "
        "p.state AS fix_plan_state "
        "FROM gotcha g JOIN plans p ON p.id = g.fix_plan_id "
        "WHERE p.state IN ('completed', 'abandoned') "
        f"AND LOWER(TRIM(g.status)) NOT IN ({terminal_placeholders}) "
        "ORDER BY g.created_at, g.id",
        terminal,
    )

    candidates: list[_Candidate] = []
    for row in open_gotchas:
        record = {
            "id": row["id"],
            "created_at": row["created_at"],
            "status": row["status"],
            "title": row["title"],
            "summary": row["summary"],
            "body": row["body"],
            "source_learned_id": row["source_learned_id"],
            "learning_id": row["learning_id"],
            "fix_plan_id": row["fix_plan_id"],
        }
        candidates.append(_Candidate("open_gotchas", str(row["created_at"]), str(row["id"]), record))

    for row in closed_plan_gotchas:
        record = {
            "id": row["id"],
            "created_at": row["created_at"],
            "status": row["status"],
            "title": row["title"],
            "summary": row["summary"],
            "body": row["body"],
            "source_learned_id": row["source_learned_id"],
            "fix_plan_id": row["fix_plan_id"],
            "fix_plan_state": row["fix_plan_state"],
            "required_action": word('runtime.core.required_action.revise_gotcha_resolved_closed'),
        }
        candidates.append(
            _Candidate("closed_plan_gotchas", str(row["created_at"]), str(row["id"]), record)
        )

    return sorted(candidates, key=lambda item: item.order_key)


def _encode_cursor(candidate: _Candidate) -> str:
    fields = {
        "v": _CURSOR_VERSION,
        "section": candidate.section,
        "created_at": candidate.created_at,
        "id": candidate.record_id,
    }
    checksum = hashlib.sha256(
        json.dumps(
            fields,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
    ).hexdigest()
    raw = json.dumps(
        {**fields, "checksum": checksum},
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(raw: str | None) -> tuple[int, str, str] | None:
    if raw in (None, ""):
        return None
    try:
        if not isinstance(raw, str):
            raise TypeError
        padding = "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode((raw + padding).encode("ascii")))
        if set(payload) != {"v", "section", "created_at", "id", "checksum"}:
            raise ValueError
        if payload["v"] != _CURSOR_VERSION or payload["section"] not in _SECTION_RANK:
            raise ValueError
        if not isinstance(payload["created_at"], str) or not isinstance(payload["id"], str):
            raise TypeError
        checksum = payload.pop("checksum")
        expected_checksum = hashlib.sha256(
            json.dumps(
                payload,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("ascii")
        ).hexdigest()
        if not isinstance(checksum, str) or checksum != expected_checksum:
            raise ValueError
        return (_SECTION_RANK[payload["section"]], payload["created_at"], payload["id"])
    except (binascii.Error, TypeError, ValueError, UnicodeError, json.JSONDecodeError) as error:
        raise KaizenDenied(
            "DENIED_GLLD_STATUS_CURSOR_INVALID",
            {"required_action": word('runtime.core.required_action.resubmit_exact_continuation_cursor')},
            exit_code=2,
        ) from error


def _wire_size(payload: Mapping[str, Any]) -> int:
    return len(json_text(payload, indent=2).encode("utf-8")) + 1


def _finalize_wire_size(payload: dict[str, Any]) -> int:
    for _ in range(8):
        size = _wire_size(payload)
        if payload["transport"]["encoded_bytes"] == size:
            return size
        payload["transport"]["encoded_bytes"] = size
    raise RuntimeError("GLLD status encoded-size calculation did not converge")


def _page_payload(
    selected: Sequence[_Candidate],
    *,
    total_counts: Mapping[str, int],
    has_more: bool,
    cursor_applied: bool,
    max_bytes: int,
) -> dict[str, Any]:
    sections = {name: [] for name in STATUS_SECTIONS}
    for candidate in selected:
        sections[candidate.section].append(candidate.record)
    continuation_cursor = _encode_cursor(selected[-1]) if has_more and selected else None
    payload: dict[str, Any] = {
        "status": "OK",
        "sections": sections,
        "counts": {
            name: {"returned": len(sections[name]), "total": int(total_counts[name])}
            for name in STATUS_SECTIONS
        },
        "truncated": has_more,
        "continuation_cursor": continuation_cursor,
        "cursor_applied": cursor_applied,
        "transport": {
            "max_bytes": max_bytes,
            "encoded_bytes": 0,
            "encoding": "utf-8",
            "json_rendering": "indent=2;ensure_ascii=true",
        },
    }
    _finalize_wire_size(payload)
    return payload


def read_pipeline_status(
    conn: Any,
    *,
    continuation_cursor: str | None = None,
    max_bytes: int = TRANSPORT_MAX_BYTES,
) -> dict[str, Any]:
    """Project status from an injected connection without writes or derived-data builds.

    The response is keyset-paged in a fixed section/created_at/id order. ``max_bytes`` may be lowered
    by focused tests, but cannot exceed the subprocess transport's 8 MiB contract.
    """

    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 512 <= max_bytes <= TRANSPORT_MAX_BYTES:
        raise ValueError(f"max_bytes must be an integer from 512 through {TRANSPORT_MAX_BYTES}")
    after_key = _decode_cursor(continuation_cursor)
    all_candidates = _collect_candidates(conn)
    if after_key is not None and all(
        candidate.order_key != after_key for candidate in all_candidates
    ):
        raise KaizenDenied(
            "DENIED_GLLD_STATUS_CURSOR_INVALID",
            {"required_action": word('runtime.core.required_action.restart_pagination_first_page')},
            exit_code=2,
        )
    total_counts = {name: 0 for name in STATUS_SECTIONS}
    for candidate in all_candidates:
        total_counts[candidate.section] += 1
    candidates = [
        candidate for candidate in all_candidates if after_key is None or candidate.order_key > after_key
    ]
    if not candidates:
        payload = _page_payload(
            (),
            total_counts=total_counts,
            has_more=False,
            cursor_applied=after_key is not None,
            max_bytes=max_bytes,
        )
        if payload["transport"]["encoded_bytes"] > max_bytes:
            raise ValueError("max_bytes is too small for the empty GLLD status envelope")
        return payload

    def render(prefix_length: int) -> dict[str, Any]:
        return _page_payload(
            candidates[:prefix_length],
            total_counts=total_counts,
            has_more=prefix_length < len(candidates),
            cursor_applied=after_key is not None,
            max_bytes=max_bytes,
        )

    whole = render(len(candidates))
    if whole["transport"]["encoded_bytes"] <= max_bytes:
        return whole

    low, high = 0, len(candidates)
    while low < high:
        middle = (low + high + 1) // 2
        if render(middle)["transport"]["encoded_bytes"] <= max_bytes:
            low = middle
        else:
            high = middle - 1
    if low == 0:
        first = candidates[0]
        raise KaizenDenied(
            "DENIED_GLLD_STATUS_ITEM_TOO_LARGE",
            {
                "section": first.section,
                "id": first.record_id,
                "max_bytes": max_bytes,
                "required_action": word('runtime.core.required_action.inspect_named_record_directly'),
            },
            exit_code=2,
        )
    return render(low)


__all__ = [
    "CLOSED_PLAN_STATUSES",
    "OPEN_GOTCHA_TERMINAL_STATUSES",
    "STATUS_SECTIONS",
    "TRANSPORT_MAX_BYTES",
    "read_pipeline_status",
]
