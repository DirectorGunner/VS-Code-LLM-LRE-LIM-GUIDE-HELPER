"""The display row, the presentation limits and the record and text helpers behind the Reprose monitor's outcome
rows."""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import islice
from typing import Any, Mapping

from kaizen_components.json_text import json_text
from .monitor_text import bounded_display_text


MAX_PRESENTED_ROWS = 200
MAX_DETAIL_CHARS = 32 * 1024
MAX_DETAIL_DEPTH = 8
MAX_DETAIL_ITEMS = 128
MAX_DETAIL_NODES = 512
MAX_DETAIL_STRING_CHARS = 2_048
MAX_CELL_CHARS = 512
# Outcomes that need no attention: a finished file, and a controller that ended as its run asked.
SETTLED_OUTCOMES = frozenset({"completed", "complete", "file-limit"})


@dataclass(frozen=True, slots=True)
class DisplayRow:
    """One stable table row with its complete bounded copyable detail."""

    key: str
    cells: tuple[str, ...]
    detail: str = ""
    attention: bool = False

    def __post_init__(self) -> None:
        """Bound every table cell at the shared presentation boundary."""

        object.__setattr__(
            self,
            "cells",
            tuple(_cell_text(value, "") for value in self.cells),
        )


def _cell_text(value: Any, fallback: str = "-") -> str:
    """Return one bounded scalar without GUI-active control characters."""

    if value is None or (isinstance(value, str) and not value):
        rendered = fallback
    elif isinstance(value, str):
        rendered = value
    elif type(value) in {bool, int, float}:
        rendered = str(value)
    else:
        rendered = f"<{type(value).__name__}>"
    cleaned = "".join(
        "?"
        if unicodedata.category(character).startswith("C")
        or unicodedata.category(character) in {"Zl", "Zp"}
        else character
        for character in rendered
    )
    if len(cleaned) <= MAX_CELL_CHARS:
        return cleaned
    return cleaned[: MAX_CELL_CHARS - 3] + "..."


def _text(value: Any, fallback: str = "-") -> str:
    return _cell_text(value, fallback)


def _bounded_projection(
    value: Any,
    *,
    excluded_root_keys: frozenset[str] = frozenset(),
) -> tuple[Any, bool]:
    """Project JSON-like values and report whether the projection is lossless."""

    remaining = [MAX_DETAIL_NODES]
    complete = [True]

    def project(item: Any, depth: int) -> Any:
        if remaining[0] <= 0:
            complete[0] = False
            return "<detail node limit reached>"
        remaining[0] -= 1
        if item is None or type(item) in {bool, int, float}:
            return item
        if isinstance(item, str):
            if len(item) <= MAX_DETAIL_STRING_CHARS:
                return item
            complete[0] = False
            return item[:MAX_DETAIL_STRING_CHARS] + "..."
        if depth >= MAX_DETAIL_DEPTH:
            complete[0] = False
            return "<detail depth limit reached>"
        if isinstance(item, Mapping):
            if type(item) is not dict:
                complete[0] = False
            projected: dict[str, Any] = {}
            source = (
                (key, child)
                for key, child in item.items()
                if depth != 0 or key not in excluded_root_keys
            )
            rows = list(islice(source, MAX_DETAIL_ITEMS + 1))
            for key, child in rows[:MAX_DETAIL_ITEMS]:
                if isinstance(key, str):
                    name = key[:MAX_DETAIL_STRING_CHARS]
                    if len(key) > MAX_DETAIL_STRING_CHARS:
                        complete[0] = False
                else:
                    name = f"<{type(key).__name__}>"
                    complete[0] = False
                projected[name] = project(child, depth + 1)
            if len(rows) > MAX_DETAIL_ITEMS:
                complete[0] = False
                projected["<omitted>"] = "additional mapping items omitted"
            return projected
        if isinstance(item, (list, tuple)):
            if isinstance(item, tuple):
                complete[0] = False
            rows = item[: MAX_DETAIL_ITEMS + 1]
            projected_items = [project(child, depth + 1) for child in rows[:MAX_DETAIL_ITEMS]]
            if len(rows) > MAX_DETAIL_ITEMS:
                complete[0] = False
                projected_items.append("<additional sequence items omitted>")
            return projected_items
        complete[0] = False
        return f"<{type(item).__name__}>"

    return project(value, 0), complete[0]


def _bounded_json(
    value: Any,
    *,
    excluded_root_keys: frozenset[str] = frozenset(),
) -> str:
    try:
        rendered = json_text(_bounded_projection(
                value,
                excluded_root_keys=excluded_root_keys,
            )[0], indent=2, sort_keys=True)
    except (RecursionError, TypeError, ValueError):
        return "<structured detail could not be rendered safely>"
    return bounded_display_text(rendered, MAX_DETAIL_CHARS)


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else None
    except (OverflowError, ValueError):
        return None


def _flags(record: Mapping[str, Any]) -> str:
    """The facts a result or a controller end records beside its outcome: verdicts, an environment release and a
    release's reason."""

    values = []
    verdicts = record.get("verdicts")
    if type(verdicts) is int:
        values.append(f"verdicts={verdicts}")
    environment = record.get("environment")
    if type(environment) is bool:
        values.append(f"environment={str(environment).lower()}")
    if record.get("reason"):
        values.append(_text(record["reason"], ""))
    return _cell_text(", ".join(values) or "-")


def _needs_attention(outcome: str, record: Mapping[str, Any]) -> bool:
    if record.get("error"):
        return True
    return outcome.casefold() not in SETTLED_OUTCOMES


def _record_key(
    record: Mapping[str, Any],
    *,
    excluded_root_keys: frozenset[str] = frozenset(),
) -> str:
    raw = _bounded_json(
        record,
        excluded_root_keys=excluded_root_keys,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


__all__ = (
    "DisplayRow",
    "MAX_CELL_CHARS",
    "MAX_PRESENTED_ROWS",
)
