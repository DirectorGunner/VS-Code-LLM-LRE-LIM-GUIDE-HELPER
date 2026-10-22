"""Join, heartbeat, stop and end the controllers of the campaign database.

A controller is one process driving up to its worker count of runner processes on one campaign shard. It joins in
one transaction that adds up the workers of every live controller in the database and refuses, naming the
holders, when its own workers would pass ``max_total_workers``. A controller is live while its state is not ended
and its heartbeat is younger than ``stale_seconds``, so a crashed controller stops counting on its own, and its
workers' leases run out at the same moment.

The controller's ticker renews its heartbeat and its workers' leases every ``heartbeat_seconds`` and reads back
whether a stop was requested. A stop request is a column, so ``--shutdown`` drains every live controller of a
campaign without any file. Ending a controller returns whatever its workers still hold to ready.

A controller ID is ``<harness>-<pid>``. A later process that reuses the number replaces the row, and the tasks the
earlier process's workers held return to ready first, so the new workers can never finish work they did not claim.
Each function runs one transaction, or runs inside the caller's when it takes a connection, and the statements it
runs are written in its body.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from kaizen_components.message_display import text as owned_text
from kaizen_components.paths import shown_path
from kaizen_components.payload_display import owned_payload

from . import records, tasks
from .connection import DatabaseError, database_path, decode, encode, now, reading, transaction

STATES = ("running", "draining", "ended")


class BudgetDenied(DatabaseError):
    """A join would pass the worker budget. ``detail`` names the budget, the request, the holders and the database."""

    def __init__(self, message: str, detail: dict[str, Any]) -> None:
        super().__init__(message)
        self.detail = detail


class ControllerRefused(DatabaseError):
    """A controller operation was refused. ``reason`` is unregistered, unknown or workers."""

    def __init__(self, message: str, reason: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.detail = dict(detail or {})


def controller_id_for(harness: str, pid: int) -> str:
    """The ID of one controller process: ``<harness>-<pid>``."""

    return f"{harness}-{pid}"


def _engine(stale_seconds: float | None, max_total_workers: int | None) -> tuple[float, int]:
    """The stale bound and the worker budget: the given values, else the configured ones."""

    if stale_seconds is not None and max_total_workers is not None:
        return float(stale_seconds), int(max_total_workers)
    from ..settings import load_settings

    current = load_settings()
    return (float(current.stale_seconds if stale_seconds is None else stale_seconds),
            int(current.max_total_workers if max_total_workers is None else max_total_workers))


def _controller(row: sqlite3.Row) -> dict[str, Any]:
    values = dict(row)
    for column in ("process_identity", "launcher_binding", "settings", "supervisor"):
        values[column] = decode(values[column])
    values["stop_requested"] = bool(values["stop_requested"])
    return values


def live_rows(
    connection: sqlite3.Connection, *, campaign_id: str | None = None, stale_seconds: float | None = None,
    at: float | None = None,
) -> list[sqlite3.Row]:
    """The live controllers, of one campaign or of every campaign, inside the caller's transaction.

    SELECT * FROM controllers WHERE state != 'ended' AND heartbeat_at > ? [AND campaign_id = ?]
        ORDER BY controller_id
    """

    bound = (now() if at is None else at) - (_stale(stale_seconds))
    if campaign_id is None:
        return connection.execute(
            "SELECT * FROM controllers WHERE state != 'ended' AND heartbeat_at > ? ORDER BY controller_id",
            (bound,)).fetchall()
    return connection.execute(
        "SELECT * FROM controllers WHERE state != 'ended' AND heartbeat_at > ? AND campaign_id = ? "
        "ORDER BY controller_id", (bound, campaign_id)).fetchall()


def _stale(stale_seconds: float | None) -> float:
    if stale_seconds is not None:
        return float(stale_seconds)
    from ..settings import load_settings

    return float(load_settings().stale_seconds)


def join(
    controller_id: str, campaign_id: str, *, harness: str, pid: int, workers: int, shard: int = 0,
    process_identity: Any = None, launcher_binding: Any = None, settings: Any = None, supervisor: Any = None,
    max_total_workers: int | None = None, stale_seconds: float | None = None,
    path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Register one controller on one campaign shard under the worker budget, in one transaction.

    A campaign without a row refuses. The workers of every other live controller are added up, and a join that
    would pass ``max_total_workers`` refuses with the holders named. Otherwise the row is written, replacing an
    earlier process's row with the same ID after returning that process's held tasks to ready. A controller a
    launch started passes the launch binding it captured, which launch reconciliation reads to prove the launched
    process handed its ownership to this row; a rejoin replaces it with its own.

    SELECT 1 FROM campaigns WHERE campaign_id = ?
    SELECT * FROM controllers WHERE state != 'ended' AND heartbeat_at > ? ORDER BY controller_id
    INSERT INTO controllers (controller_id, campaign_id, shard, harness, pid, process_identity, launcher_binding,
        workers, state, stop_requested, heartbeat_at, started_at, ended_at, stop_reason, settings, supervisor)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running', 0, ?, ?, NULL, NULL, ?, ?)
        ON CONFLICT (controller_id) DO UPDATE SET <every column but the ID> = excluded.<column>
    """

    if type(workers) is not int or workers < 1:
        raise ControllerRefused(f"a controller needs a positive worker count, not {workers!r}", "workers",
                                {"workers": workers})
    stale, budget = _engine(stale_seconds, max_total_workers)
    target = database_path() if path is None else path
    with transaction(target) as connection:
        if connection.execute("SELECT 1 FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone() is None:
            raise ControllerRefused(f"campaign {campaign_id} is not registered", "unregistered",
                                    {"campaign_id": campaign_id})
        stamp = now()
        others = [row for row in live_rows(connection, stale_seconds=stale, at=stamp)
                  if row["controller_id"] != controller_id]
        held = sum(int(row["workers"]) for row in others)
        if held + workers > budget:
            holders = [{"owner": row["controller_id"], "workers": int(row["workers"]),
                        "campaign_id": row["campaign_id"]} for row in others]
            named = ", ".join(f"{row['owner']} x{row['workers']}" for row in holders)
            action = owned_text('runtime.lane.capacity_action')
            raise BudgetDenied(
                f"{workers} worker(s) requested with {max(0, budget - held)} of {budget} free; "
                f"holders: {named or 'none'}; capacity: configuration.toml reprose_engine.max_total_workers",
                owned_payload({
                    "budget": budget, "requested": workers, "held": held, "available": max(0, budget - held),
                    "holders": holders, "path": shown_path(Path(os.path.abspath(target))),
                    "required_action": action.canonical,
                }, required_action=action),
            )
        replaced = tasks.release_controller(connection, controller_id, environment=True, reason="controller-replaced")
        connection.execute(
            "INSERT INTO controllers (controller_id, campaign_id, shard, harness, pid, process_identity, "
            "launcher_binding, workers, state, stop_requested, heartbeat_at, started_at, ended_at, stop_reason, "
            "settings, supervisor) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running', 0, ?, ?, NULL, NULL, ?, ?) "
            "ON CONFLICT (controller_id) DO UPDATE SET campaign_id = excluded.campaign_id, shard = excluded.shard, "
            "harness = excluded.harness, pid = excluded.pid, process_identity = excluded.process_identity, "
            "launcher_binding = excluded.launcher_binding, workers = excluded.workers, state = excluded.state, "
            "stop_requested = excluded.stop_requested, heartbeat_at = excluded.heartbeat_at, "
            "started_at = excluded.started_at, ended_at = NULL, stop_reason = NULL, settings = excluded.settings, "
            "supervisor = excluded.supervisor",
            (controller_id, campaign_id, shard, harness, pid, encode(process_identity), encode(launcher_binding),
             workers, stamp, stamp, encode(settings), encode(supervisor)),
        )
        records.add_event(connection, campaign_id, "controller-joined",
                          {"shard": shard, "harness": harness, "pid": pid, "workers": workers, "budget": budget,
                           "held": held + workers, "released": replaced},
                          controller_id=controller_id, at=stamp)
        row = connection.execute("SELECT * FROM controllers WHERE controller_id = ?", (controller_id,)).fetchone()
    return {**_controller(row), "budget": budget, "held": held + workers}


def heartbeat(
    controller_id: str, *, lease_seconds: float | None = None, path: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Renew one controller's heartbeat and its workers' leases, and read back whether a stop was requested.

    An ended or unknown controller renews nothing and reads back its state, so its workers stop claiming.

    UPDATE controllers SET heartbeat_at = ? WHERE controller_id = ? AND state != 'ended'
        RETURNING state, stop_requested
    UPDATE tasks SET lease_expires = ? WHERE state = 'claimed' AND substr(holder, 1, length(?)) = ?
    """

    lease = _stale(lease_seconds)
    with transaction(path) as connection:
        stamp = now()
        rows = connection.execute(
            "UPDATE controllers SET heartbeat_at = ? WHERE controller_id = ? AND state != 'ended' "
            "RETURNING state, stop_requested", (stamp, controller_id)).fetchall()
        if not rows:
            current = connection.execute("SELECT state, stop_requested FROM controllers WHERE controller_id = ?",
                                         (controller_id,)).fetchone()
            return {"state": "unknown" if current is None else current["state"],
                    "stop_requested": True, "renewed": 0}
        renewed = tasks.renew(connection, controller_id, stamp + lease)
    return {"state": rows[0]["state"], "stop_requested": bool(rows[0]["stop_requested"]), "renewed": renewed}


def request_stop(
    *, campaign_id: str | None = None, controller_id: str | None = None, reason: str = "",
    path: str | os.PathLike[str] | None = None,
) -> list[str]:
    """Ask every controller of one campaign, or one controller, that has not ended to stop claiming. Each worker
    finishes its current task and claims nothing more, and the controller ends once its workers are idle.

    UPDATE controllers SET stop_requested = 1 WHERE state != 'ended' [AND campaign_id = ?] [AND controller_id = ?]
        RETURNING controller_id, campaign_id
    """

    if campaign_id is None and controller_id is None:
        raise ControllerRefused("a stop request names a campaign or a controller", "unknown")
    clauses, parameters = ["state != 'ended'"], []
    for column, value in (("campaign_id", campaign_id), ("controller_id", controller_id)):
        if value is not None:
            clauses.append(f"{column} = ?")
            parameters.append(value)
    with transaction(path) as connection:
        rows = connection.execute(
            f"UPDATE controllers SET stop_requested = 1 WHERE {' AND '.join(clauses)} "
            "RETURNING controller_id, campaign_id", parameters).fetchall()
        for row in rows:
            records.add_event(connection, row["campaign_id"], "stop-requested", {"reason": reason},
                              controller_id=row["controller_id"])
    return sorted(row["controller_id"] for row in rows)


def set_draining(controller_id: str, *, path: str | os.PathLike[str] | None = None) -> bool:
    """Mark one running controller draining: it claims nothing more and ends once its workers are idle.

    UPDATE controllers SET state = 'draining' WHERE controller_id = ? AND state = 'running'
    """

    with transaction(path) as connection:
        return connection.execute("UPDATE controllers SET state = 'draining' WHERE controller_id = ? "
                                  "AND state = 'running'", (controller_id,)).rowcount == 1


def update(
    controller_id: str, *, settings: Any = None, supervisor: Any = None, path: str | os.PathLike[str] | None = None
) -> None:
    """Replace one controller's effective settings or supervisor standing, whichever is given.

    UPDATE controllers SET settings = ? WHERE controller_id = ?
    UPDATE controllers SET supervisor = ? WHERE controller_id = ?
    """

    with transaction(path) as connection:
        if settings is not None:
            connection.execute("UPDATE controllers SET settings = ? WHERE controller_id = ?",
                               (encode(settings), controller_id))
        if supervisor is not None:
            connection.execute("UPDATE controllers SET supervisor = ? WHERE controller_id = ?",
                               (encode(supervisor), controller_id))


def end(
    controller_id: str, stop_reason: str, *, environment: bool = False, detail: Any = None,
    started_at: float | None = None, path: str | os.PathLike[str] | None = None,
) -> dict[str, Any] | None:
    """End one controller with its stop reason and return whatever its workers still hold to ready, counting an
    environment failure when the end was not clean. Ending an ended controller changes nothing.

    A caller ending another process's controller, such as a stop that proved the process tree absent, names the
    ``started_at`` of the row it read, so a row that a later process reusing the ID has joined since is left alone.

    UPDATE controllers SET state = 'ended', ended_at = ?, stop_reason = ? WHERE controller_id = ?
        AND state != 'ended' [AND started_at = ?] RETURNING *
    """

    guard, parameters = "", [now(), stop_reason, controller_id]
    if started_at is not None:
        guard = " AND started_at = ?"
        parameters.append(float(started_at))
    with transaction(path) as connection:
        rows = connection.execute(
            "UPDATE controllers SET state = 'ended', ended_at = ?, stop_reason = ? WHERE controller_id = ? "
            f"AND state != 'ended'{guard} RETURNING *", parameters).fetchall()
        if not rows:
            return None
        released = tasks.release_controller(connection, controller_id, environment=environment,
                                            reason=f"controller-{stop_reason}")
        records.add_event(connection, rows[0]["campaign_id"], "controller-ended",
                          {"stop_reason": stop_reason, "released": released, "detail": detail},
                          controller_id=controller_id)
    return _controller(rows[0])


def get(controller_id: str, *, path: str | os.PathLike[str] | None = None) -> dict[str, Any] | None:
    """One controller's row, or None."""

    with reading(path) as connection:
        row = connection.execute("SELECT * FROM controllers WHERE controller_id = ?", (controller_id,)).fetchone()
    return None if row is None else _controller(row)


def live(
    *, campaign_id: str | None = None, stale_seconds: float | None = None, path: str | os.PathLike[str] | None = None
) -> list[dict[str, Any]]:
    """The live controllers, of one campaign or of every campaign."""

    stale = _stale(stale_seconds)
    with reading(path) as connection:
        rows = live_rows(connection, campaign_id=campaign_id, stale_seconds=stale)
    return [_controller(row) for row in rows]


def listing(campaign_id: str | None = None, *, path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Every controller row, of one campaign or of every campaign, newest start first."""

    with reading(path) as connection:
        if campaign_id is None:
            rows = connection.execute("SELECT * FROM controllers ORDER BY started_at DESC, controller_id").fetchall()
        else:
            rows = connection.execute("SELECT * FROM controllers WHERE campaign_id = ? "
                                      "ORDER BY started_at DESC, controller_id", (campaign_id,)).fetchall()
    return [_controller(row) for row in rows]


__all__ = (
    "STATES",
    "BudgetDenied",
    "ControllerRefused",
    "controller_id_for",
    "end",
    "get",
    "heartbeat",
    "join",
    "listing",
    "live",
    "live_rows",
    "request_stop",
    "set_draining",
    "update",
)
