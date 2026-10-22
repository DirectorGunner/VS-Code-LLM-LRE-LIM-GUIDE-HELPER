"""The two search flags every read leaf admits and most stores cannot apply themselves.

`--query` keeps the rows whose text mentions the words and `--status` keeps the rows in one state. A
store with its own clause for either applies it natively and never reaches this module. Every other
search reads up to the configured scan ceiling and filters here, and the answer says how many rows
the filter saw, so a caller never mistakes a filtered page for the whole store.
"""

from __future__ import annotations

from typing import Any, overload

from .. import configuration_settings
from ..denials import KaizenDenied
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

SCAN_CEILING_KEY = "cli.search_scan_ceiling"
_STATE_KEYS = ("status", "state", "execution_state", "install_state")
_ROW_CONTAINERS = ("records", "harnesses", "recent", "matches", "nodes", "campaigns", "sessions")


@overload
def fetch_limit(options: dict, default: int, *, filtered: tuple[str, ...] = ...) -> int: ...
@overload
def fetch_limit(options: dict, default: None, *, filtered: tuple[str, ...] = ...) -> int | None: ...
def fetch_limit(options: dict, default: int | None, *,
                filtered: tuple[str, ...] = ("--query", "--status")) -> int | None:
    """The row cap handed to the store.

    When a flag this module applies after the read is present, the store reads up to the scan
    ceiling so the filter has rows to keep. Otherwise the caller's `--limit`, or the leaf's default.
    """

    from kaizen_components.savmi.request import _limit

    if any(options.get(flag) is not None for flag in filtered):
        return configuration_settings.integer(SCAN_CEILING_KEY, leaf="search")
    return _limit(options) or default


def _state(row: dict[str, Any]) -> str | None:
    for key in _STATE_KEYS:
        if row.get(key) is not None:
            return str(row[key])
    return None


def _mentions(row: dict[str, Any], needle: str) -> bool:
    return any(
        isinstance(value, (str, int, float)) and not isinstance(value, bool)
        and needle in str(value).casefold()
        for value in row.values()
    )


def read_filters(result: dict[str, Any], options: dict, *, query: bool = True,
                 status: bool = True) -> dict[str, Any]:
    """Apply the flags the store did not, then the row cap.

    `--query` is a case-insensitive match over every scalar of a row and `--status` an exact match on
    the row's state column. A leaf whose store applies one of them natively passes that flag as
    False so it is not applied twice. An answer with no row list cannot be filtered and says so.
    """

    wanted_query = options.get("--query") if query else None
    wanted_status = options.get("--status") if status else None
    if wanted_query is None and wanted_status is None:
        return result
    container = next((key for key in _ROW_CONTAINERS if isinstance(result.get(key), list)), None)
    if container is None:
        flags = [flag for flag, value in (("--query", wanted_query), ("--status", wanted_status))
                 if value is not None]
        action = display.text('core.shared_residual.filter_report')
        raise attach_denial(KaizenDenied("DENIED_FILTER_UNSUPPORTED",
            {"flags": flags, "required_action": action.canonical}, exit_code=2), required_action=action)
    rows = [row for row in result[container] if isinstance(row, dict)]
    scanned = len(rows)
    if wanted_status is not None:
        rows = [row for row in rows if _state(row) == wanted_status]
    if wanted_query:
        needle = wanted_query.casefold()
        rows = [row for row in rows if _mentions(row, needle)]
    from kaizen_components.savmi.request import _limit

    cap = _limit(options)
    if cap is not None:
        rows = rows[:cap]
    return {**result, container: rows, "count": len(rows), "filtered_from": scanned}
