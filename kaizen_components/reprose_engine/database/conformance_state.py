"""Queue current conformance work without replacing the campaign or reusing task identifiers."""

from __future__ import annotations

import os
from typing import Any

from . import campaigns, records, tasks
from .connection import decode, encode, transaction


def queue_refresh(
    campaign_id: str, implementation: str, *, path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Deactivate derived steps and queue a current audit while no worker holds campaign work.

    Author tasks, their units, call accounting and task IDs remain intact. A queued audit for the same current
    implementation is idempotent. No current candidate approval survives adjustment.
    """

    with transaction(path) as connection:
        row = connection.execute("SELECT stage FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
        if row is None:
            raise tasks.TaskRefused("The campaign is not registered", "unknown", {"campaign_id": campaign_id})
        pending = connection.execute(
            "SELECT task_id, state, detail FROM tasks WHERE campaign_id = ? AND kind = 'audit' "
            "AND subject = 'audit'", (campaign_id,),
        ).fetchone()
        if pending is not None and pending["state"] in ("ready", "claimed"):
            detail = decode(pending["detail"])
            if isinstance(detail, dict) and detail.get("current_engine") == implementation:
                return {"queued": False, "task_id": pending["task_id"], "inactive": 0}
        active = connection.execute(
            "SELECT count(*) FROM tasks WHERE campaign_id = ? AND state = 'claimed'", (campaign_id,),
        ).fetchone()[0]
        if active:
            raise tasks.TaskRefused("Finish active work before adjusting conformance", "work_active",
                                    {"campaign_id": campaign_id, "claimed": active})
        if row["stage"] == "deploying":
            raise tasks.TaskRefused("Finish the active deployment pass before adjusting conformance",
                                    "deployment_active", {"campaign_id": campaign_id})
        inactive = connection.execute(
            "UPDATE tasks SET state = 'skipped', result = NULL, patches = NULL, detail = ?, verdicts = 0, "
            "finished_at = NULL, claimed_at = NULL WHERE campaign_id = ? AND kind != 'author'",
            (encode({"inactive": True}), campaign_id),
        ).rowcount
        detail = encode({"current_engine": implementation})
        if pending is None:
            tasks.insert(connection, campaign_id, "audit", [(0, "audit", 0, None)],
                         details=[{"current_engine": implementation}])
        else:
            connection.execute("UPDATE tasks SET state = 'ready', detail = ? WHERE task_id = ?",
                               (detail, pending["task_id"]))
        ready = connection.execute(
            "SELECT task_id FROM tasks WHERE campaign_id = ? AND kind = 'audit' AND subject = 'audit'",
            (campaign_id,),
        ).fetchone()[0]
        connection.execute("UPDATE campaigns SET approval = NULL WHERE campaign_id = ?", (campaign_id,))
        campaigns.set_stage(connection, campaign_id, "conforming")
        records.add_event(connection, campaign_id, "conformance-adjusted",
                          {"inactive_steps": inactive, "audit_task": ready, "implementation": implementation})
    return {"queued": True, "task_id": ready, "inactive": inactive}
