"""The judged authoring units of author tasks, which the two passes keep so that nothing accepted is authored twice.

A row holds one unit's latest verdict: accepted with the patches that passed, flagged with the findings of its latest
refusal for pass two, or set aside as a source defect for the owner. A task's rows are replaced as one inside the
task's own transaction when its claim ends, and between attempts of a pass-two claim.
"""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Iterable, Mapping

from .connection import decode, encode, now, reading, transaction

STATES = ("accepted", "flagged", "set_aside")
PASSES = (1, 2)
PASS_TWO = 2


def _check_row(row: Mapping[str, Any]) -> None:
    if row.get("state") not in STATES or row.get("pass_number") not in PASSES or type(row.get("attempts")) is not int:
        raise sqlite3.IntegrityError(f"unit row {row.get('unit_id')!r} has an invalid state, pass or attempt count")


def replace_rows(
    connection: sqlite3.Connection, campaign_id: str, task_id: int, rows: Iterable[Mapping[str, Any]],
) -> int:
    """Replace one task's unit rows inside the caller's transaction, and return how many it holds.

    DELETE FROM units WHERE task_id = ?
    INSERT INTO units (campaign_id, task_id, unit_id, position, state, pass_number, attempts, codes, findings,
        patches, updated_at) VALUES (...)
    """

    values = list(rows)
    for row in values:
        _check_row(row)
    stamp = now()
    connection.execute("DELETE FROM units WHERE task_id = ?", (task_id,))
    connection.executemany(
        "INSERT INTO units (campaign_id, task_id, unit_id, position, state, pass_number, attempts, codes, findings, "
        "patches, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(campaign_id, task_id, row["unit_id"], row["position"], row["state"], row["pass_number"], row["attempts"],
          encode(list(row.get("codes") or [])), encode(list(row.get("findings") or [])),
          encode(list(row.get("patches") or [])), stamp) for row in values],
    )
    return len(values)


def replace(
    campaign_id: str, task_id: int, rows: Iterable[Mapping[str, Any]], *, path: str | os.PathLike[str] | None = None,
) -> int:
    """Replace one task's unit rows in their own transaction, as a pass-two claim does between its attempts."""

    with transaction(path) as connection:
        return replace_rows(connection, campaign_id, task_id, rows)


def clear(connection: sqlite3.Connection, task_id: int) -> int:
    """Forget one task's units inside the caller's transaction, as reprocessing a file does.

    DELETE FROM units WHERE task_id = ?
    """

    return connection.execute("DELETE FROM units WHERE task_id = ?", (task_id,)).rowcount


def _row(row: sqlite3.Row) -> dict[str, Any]:
    values = dict(row)
    for column in ("codes", "findings", "patches"):
        values[column] = decode(values[column]) or []
    return values


def listing(task_id: int, *, path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """One task's unit rows in file order, each with its codes, findings and patches decoded."""

    with reading(path) as connection:
        rows = connection.execute("SELECT * FROM units WHERE task_id = ? ORDER BY position, unit_id",
                                  (task_id,)).fetchall()
    return [_row(row) for row in rows]


def file_counts(task_id: int, *, path: str | os.PathLike[str] | None = None) -> dict[str, int]:
    """One task's units by state, every state present."""

    with reading(path) as connection:
        rows = connection.execute("SELECT state, count(*) AS units FROM units WHERE task_id = ? GROUP BY state",
                                  (task_id,)).fetchall()
    counted = {state: 0 for state in STATES}
    for row in rows:
        counted[row["state"]] = row["units"]
    return counted


def counts_from(connection: sqlite3.Connection, campaign_id: str, *, shard: int | None = None) -> dict[str, Any]:
    """One campaign's units by state, narrowed to one shard's files when given, and its files in pass two by state.

    SELECT t.shard, u.state, count(*) FROM units u JOIN tasks t ON t.task_id = u.task_id WHERE u.campaign_id = ?
        GROUP BY t.shard, u.state
    SELECT shard, state, count(*) FROM tasks WHERE campaign_id = ? AND kind = 'author'
        AND json_extract(detail, '$.pass') = 2 GROUP BY shard, state
    """

    by_state = {state: 0 for state in STATES}
    for row in connection.execute(
            "SELECT t.shard AS shard, u.state AS state, count(*) AS units FROM units u JOIN tasks t "
            "ON t.task_id = u.task_id WHERE u.campaign_id = ? GROUP BY t.shard, u.state", (campaign_id,)).fetchall():
        if shard is None or row["shard"] == shard:
            by_state[row["state"]] += row["units"]
    pass_two: dict[str, int] = {}
    for row in connection.execute(
            "SELECT shard, state, count(*) AS tasks FROM tasks WHERE campaign_id = ? AND kind = 'author' "
            "AND json_extract(detail, '$.pass') = ? GROUP BY shard, state", (campaign_id, PASS_TWO)).fetchall():
        if shard is None or row["shard"] == shard:
            pass_two[row["state"]] = pass_two.get(row["state"], 0) + row["tasks"]
    return {"by_state": by_state, "pass_two_files": pass_two}


def counts(
    campaign_id: str, *, shard: int | None = None, path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """One campaign's unit counts in their own read."""

    with reading(path) as connection:
        return counts_from(connection, campaign_id, shard=shard)


__all__ = (
    "PASSES",
    "PASS_TWO",
    "STATES",
    "clear",
    "counts",
    "counts_from",
    "file_counts",
    "listing",
    "replace",
    "replace_rows",
)
