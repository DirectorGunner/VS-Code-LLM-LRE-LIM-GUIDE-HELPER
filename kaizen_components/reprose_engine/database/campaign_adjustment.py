"""Replace current derived acceptance in a caller-owned campaign adjustment transaction."""

from __future__ import annotations

import sqlite3
from typing import Any

from . import campaigns, records, tasks, units
from .connection import decode, encode


def guarded_rows(connection: sqlite3.Connection, campaign_id: str) -> list[sqlite3.Row]:
    row = connection.execute("SELECT stage FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
    if row is None:
        raise tasks.TaskRefused("The campaign is not registered", "unknown", {"campaign_id": campaign_id})
    if row["stage"] == "deploying":
        raise tasks.TaskRefused("Finish active deployment before adjusting the engine", "deployment_active", {})
    active = connection.execute("SELECT count(*) FROM tasks WHERE campaign_id = ? AND state = 'claimed'",
                                (campaign_id,)).fetchone()[0]
    if active:
        raise tasks.TaskRefused("Finish claimed work before adjusting the engine", "work_active", {"claimed": active})
    return connection.execute("SELECT * FROM tasks WHERE campaign_id = ? AND kind = 'author'",
                              (campaign_id,)).fetchall()


def invalidate(connection: sqlite3.Connection, campaign_id: str, rows: list[sqlite3.Row],
               implementation: str) -> dict[str, Any]:
    """Keep candidate patches and accounting, clear acceptance, and wait for current author checks before audit."""

    queued = saved = 0
    for row in rows:
        if row["state"] == "skipped":
            continue
        patches = decode(row["patches"])
        if not isinstance(patches, list):
            patches = [patch for unit in connection.execute("SELECT patches FROM units WHERE task_id = ?",
                                                            (row["task_id"],)).fetchall()
                       for patch in (decode(unit["patches"]) or [])]
        saved += bool(patches)
        connection.execute(
            "UPDATE tasks SET state = 'ready', result = NULL, patches = ?, detail = ?, verdicts = 0, "
            "finished_at = NULL, claimed_at = NULL, holder = NULL, lease_expires = NULL WHERE task_id = ?",
            (encode(patches), encode({"current_engine": implementation}), row["task_id"]),
        )
        units.clear(connection, row["task_id"])
        queued += 1
    inactive = connection.execute(
        "UPDATE tasks SET state = 'skipped', result = NULL, patches = NULL, detail = ?, verdicts = 0, "
        "finished_at = NULL, claimed_at = NULL WHERE campaign_id = ? AND kind != 'author'",
        (encode({"inactive": True, "current_engine": implementation}), campaign_id),
    ).rowcount
    connection.execute("UPDATE campaigns SET approval = NULL WHERE campaign_id = ?", (campaign_id,))
    campaigns.set_stage(connection, campaign_id, "authoring")
    tasks._authored(connection, campaign_id)
    result = {"queued": queued, "saved_candidates": saved, "inactive": inactive}
    records.add_event(connection, campaign_id, "campaign-adjusted", {**result, "implementation": implementation})
    return result
