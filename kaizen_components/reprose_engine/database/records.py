"""Record what happened in a campaign and what its model calls cost, and read them back.

Events are file results, controller starts and ends, supervisor decisions, reprocess requests and stop requests.
Calls are the model calls of runners, supervisors and the conformance roles, each recorded once it ends with its
model, effort, time, token counts, cost and outcome. These rows replace the ops, usage and telemetry files a
campaign's process folder held.

Writers that take a connection run inside the caller's transaction, and the others run their own. The statements
each runs are written in its body.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable
from typing import Any

from .connection import decode, encode, now, reading, transaction

ROLES = ("runner", "supervisor", "decompose", "repair", "review")
RESULT_EVENTS = ("task-done", "task-flagged", "task-rejected", "task-set-aside", "task-released", "lease-expired")
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens")


def add_event(
    connection: sqlite3.Connection, campaign_id: str, kind: str, detail: Any = None, *,
    controller_id: str | None = None, task_id: int | None = None, at: float | None = None,
) -> int:
    """Insert one event inside the caller's transaction and return its ID.

    INSERT INTO events (campaign_id, controller_id, task_id, at, kind, detail) VALUES (?, ?, ?, ?, ?, ?)
    """

    return connection.execute(
        "INSERT INTO events (campaign_id, controller_id, task_id, at, kind, detail) VALUES (?, ?, ?, ?, ?, ?)",
        (campaign_id, controller_id, task_id, now() if at is None else at, kind, encode(detail))).lastrowid or 0


def event(
    campaign_id: str, kind: str, detail: Any = None, *, controller_id: str | None = None, task_id: int | None = None,
    path: str | os.PathLike[str] | None = None,
) -> int:
    """Record one event in its own transaction and return its ID."""

    with transaction(path) as connection:
        return add_event(connection, campaign_id, kind, detail, controller_id=controller_id, task_id=task_id)


def _check_role(role: str) -> str:
    if role not in ROLES:
        raise ValueError(f"{role!r} is not a call role")
    return role


def _usage_values(usage: dict[str, Any] | None) -> tuple[Any, ...]:
    values = usage or {}
    counted = []
    for key in TOKENS:
        value = values.get(key)
        counted.append(int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None)
    return tuple(counted)


def add_call(
    connection: sqlite3.Connection | None, campaign_id: str, role: str, *, outcome: str,
    controller_id: str | None = None, task_id: int | None = None, model: str | None = None,
    effort: str | None = None, started_at: float | None = None, seconds: float | None = None,
    usage: dict[str, Any] | None = None, cost: float | None = None, archive: str | None = None,
    detail: Any = None, path: str | os.PathLike[str] | None = None,
) -> int:
    """Record one finished model call, inside the caller's transaction when a connection is given.

    INSERT INTO calls (campaign_id, controller_id, task_id, role, model, effort, started_at, seconds,
        input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens, cost, outcome, archive, detail)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    _check_role(role)
    stamp = now()
    begun = stamp - (seconds or 0.0) if started_at is None else started_at
    values = (campaign_id, controller_id, task_id, role, model, effort, begun, seconds, *_usage_values(usage), cost,
              outcome, archive, encode(detail))
    statement = (
        "INSERT INTO calls (campaign_id, controller_id, task_id, role, model, effort, started_at, seconds, "
        "input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens, cost, outcome, archive, detail) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    if connection is not None:
        return connection.execute(statement, values).lastrowid or 0
    with transaction(path) as own:
        return own.execute(statement, values).lastrowid or 0


def _event(row: sqlite3.Row) -> dict[str, Any]:
    values = dict(row)
    values["detail"] = decode(values["detail"])
    return values


def recent_events(
    campaign_id: str, *, kinds: Iterable[str] | None = None, controller_id: str | None = None, limit: int = 20,
    after: int | None = None, path: str | os.PathLike[str] | None = None,
) -> list[dict[str, Any]]:
    """One campaign's newest events, newest first, narrowed by kinds, controller and an event ID to start after.

    SELECT * FROM events WHERE campaign_id = ? [AND kind IN (...)] [AND controller_id = ?] [AND event_id > ?]
        ORDER BY event_id DESC LIMIT ?
    """

    clauses: list[str] = ["campaign_id = ?"]
    parameters: list[str | int] = [campaign_id]
    if kinds is not None:
        chosen = tuple(kinds)
        clauses.append(f"kind IN ({', '.join('?' for _ in chosen)})" if chosen else "0")
        parameters.extend(chosen)
    if controller_id is not None:
        clauses.append("controller_id = ?")
        parameters.append(controller_id)
    if after is not None:
        clauses.append("event_id > ?")
        parameters.append(after)
    with reading(path) as connection:
        rows = connection.execute(
            f"SELECT * FROM events WHERE {' AND '.join(clauses)} ORDER BY event_id DESC LIMIT ?",
            (*parameters, max(0, int(limit)))).fetchall()
    return [_event(row) for row in rows]


def recent_results(
    campaign_id: str, *, limit: int = 20, controller_id: str | None = None, path: str | os.PathLike[str] | None = None
) -> list[dict[str, Any]]:
    """One campaign's newest file results: finished, rejected, set aside, released and lapsed tasks."""

    return recent_events(campaign_id, kinds=RESULT_EVENTS, controller_id=controller_id, limit=limit, path=path)


def _call(row: sqlite3.Row) -> dict[str, Any]:
    values = dict(row)
    values["detail"] = decode(values["detail"])
    return values


def calls(
    campaign_id: str, *, roles: Iterable[str] | None = None, controller_id: str | None = None,
    limit: int | None = None, path: str | os.PathLike[str] | None = None,
) -> list[dict[str, Any]]:
    """One campaign's calls, oldest first, narrowed by roles and controller, the newest ``limit`` when given.

    SELECT * FROM calls WHERE campaign_id = ? [AND role IN (...)] [AND controller_id = ?] ORDER BY call_id
    """

    clauses, parameters = ["campaign_id = ?"], [campaign_id]
    if roles is not None:
        chosen = tuple(roles)
        clauses.append(f"role IN ({', '.join('?' for _ in chosen)})" if chosen else "0")
        parameters.extend(chosen)
    if controller_id is not None:
        clauses.append("controller_id = ?")
        parameters.append(controller_id)
    with reading(path) as connection:
        if limit is None:
            rows = connection.execute(f"SELECT * FROM calls WHERE {' AND '.join(clauses)} ORDER BY call_id",
                                      parameters).fetchall()
        else:
            rows = connection.execute(
                f"SELECT * FROM (SELECT * FROM calls WHERE {' AND '.join(clauses)} ORDER BY call_id DESC LIMIT ?) "
                "ORDER BY call_id", (*parameters, max(0, int(limit)))).fetchall()
    return [_call(row) for row in rows]


def usage_from(
    connection: sqlite3.Connection, campaign_id: str, *, controller_id: str | None = None
) -> dict[str, dict[str, Any]]:
    """One campaign's call totals by role, read on the caller's connection: calls, seconds, token counts and cost.
    Every role is present, zero or not.

    SELECT role, count(*), total(seconds), total(input_tokens), total(output_tokens), total(cache_read_tokens),
        total(cache_creation_tokens), total(cost), count(cost) FROM calls WHERE campaign_id = ?
        [AND controller_id = ?] GROUP BY role

    ``cost_calls`` counts the role's calls that reported a cost: a Codex call records tokens and no cost.
    """

    clauses, parameters = ["campaign_id = ?"], [campaign_id]
    if controller_id is not None:
        clauses.append("controller_id = ?")
        parameters.append(controller_id)
    totals = {role: {"calls": 0, "seconds": 0.0, **{key: 0 for key in TOKENS}, "cost": 0.0, "cost_calls": 0}
              for role in ROLES}
    rows = connection.execute(
        "SELECT role, count(*) AS calls, total(seconds) AS seconds, "
        "total(input_tokens) AS input_tokens, total(output_tokens) AS output_tokens, "
        "total(cache_read_tokens) AS cache_read_tokens, total(cache_creation_tokens) AS cache_creation_tokens, "
        f"total(cost) AS cost, count(cost) AS cost_calls FROM calls WHERE {' AND '.join(clauses)} GROUP BY role",
        parameters).fetchall()
    for row in rows:
        totals[row["role"]] = {
            "calls": row["calls"], "seconds": round(row["seconds"], 3),
            **{key: int(row[key]) for key in TOKENS}, "cost": round(row["cost"], 6), "cost_calls": row["cost_calls"],
        }
    return totals


def usage_totals(
    campaign_id: str, *, controller_id: str | None = None, path: str | os.PathLike[str] | None = None
) -> dict[str, dict[str, Any]]:
    """One campaign's call totals by role in its own read."""

    with reading(path) as connection:
        return usage_from(connection, campaign_id, controller_id=controller_id)


__all__ = (
    "RESULT_EVENTS",
    "ROLES",
    "TOKENS",
    "add_call",
    "add_event",
    "calls",
    "event",
    "recent_events",
    "recent_results",
    "usage_from",
    "usage_totals",
)
