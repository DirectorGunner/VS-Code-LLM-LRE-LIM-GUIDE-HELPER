"""Read one campaign's standing from the campaign database, and audit its finished rows against their files.

Status is one read snapshot: the campaign's stage, its task counts by shard, kind and state, its controllers with
whether each is live, the tasks they hold with their progress, its newest file results and its call totals by role.
The monitor, the engine's campaign command and ``manage engines reprose`` all read it, and reading it writes
nothing.

The audit walks the finished author tasks and checks each against the file it produced: the file must exist, and
its bytes must match the rendered hash and byte count of the task's completion record. The caller says where each
task's file is and adds the checks only the campaign's configuration can make, such as its current and superseded
pins, so this module knows nothing of campaign files.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any

from . import controllers as controller_rows
from . import records, tasks, units
from .connection import decode, now, reading


def _bound(stale_seconds: float | None) -> float:
    if stale_seconds is not None:
        return float(stale_seconds)
    from ..settings import load_settings

    return float(load_settings().stale_seconds)


def campaign_status(
    campaign_id: str, *, shard: int | None = None, stale_seconds: float | None = None, recent: int = 20,
    path: str | os.PathLike[str] | None = None,
) -> dict[str, Any] | None:
    """One campaign's standing, or None when it is not registered. With ``shard`` the counts, controllers, held
    tasks and results narrow to that shard, and tasks spanning the campaign stay in view.

    SELECT * FROM campaigns WHERE campaign_id = ?
    SELECT shard, kind, state, count(*) FROM tasks WHERE campaign_id = ? GROUP BY shard, kind, state
    SELECT * FROM controllers WHERE campaign_id = ? ORDER BY started_at DESC, controller_id
    SELECT * FROM tasks WHERE campaign_id = ? AND state = 'claimed' ORDER BY claimed_at
    SELECT * FROM events WHERE campaign_id = ? AND kind IN (<result events>) ORDER BY event_id DESC LIMIT ?
    SELECT role, count(*), ... FROM calls WHERE campaign_id = ? GROUP BY role
    SELECT t.shard, u.state, count(*) FROM units u JOIN tasks t ON t.task_id = u.task_id WHERE u.campaign_id = ?
        GROUP BY t.shard, u.state
    """

    stale = _bound(stale_seconds)
    stamp = now()
    with reading(path) as connection:
        campaign = connection.execute("SELECT * FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
        if campaign is None:
            return None
        rows = connection.execute(
            "SELECT shard, kind, state, count(*) AS tasks FROM tasks WHERE campaign_id = ? "
            "GROUP BY shard, kind, state", (campaign_id,)).fetchall()
        controller_list = connection.execute(
            "SELECT * FROM controllers WHERE campaign_id = ? ORDER BY started_at DESC, controller_id",
            (campaign_id,)).fetchall()
        held = connection.execute(
            "SELECT * FROM tasks WHERE campaign_id = ? AND state = 'claimed' ORDER BY claimed_at, task_id",
            (campaign_id,)).fetchall()
        results = connection.execute(
            f"SELECT * FROM events WHERE campaign_id = ? AND kind IN ({', '.join('?' for _ in records.RESULT_EVENTS)}) "
            "ORDER BY event_id DESC LIMIT ?", (campaign_id, *records.RESULT_EVENTS, max(0, int(recent)))).fetchall()
        usage = records.usage_from(connection, campaign_id)
        judged = units.counts_from(connection, campaign_id, shard=shard)
    in_scope = lambda value, kind="author": shard is None or kind != "author" or value == shard
    by_state = {state: 0 for state in tasks.STATES}
    by_kind: dict[str, dict[str, int]] = {}
    author = {state: 0 for state in tasks.STATES}
    for row in rows:
        if not in_scope(row["shard"], row["kind"]):
            continue
        by_state[row["state"]] += row["tasks"]
        by_kind.setdefault(row["kind"], {state: 0 for state in tasks.STATES})[row["state"]] += row["tasks"]
        if row["kind"] == "author":
            author[row["state"]] += row["tasks"]
    holding: dict[str, list[dict[str, Any]]] = {}
    for row in held:
        if not in_scope(row["shard"], row["kind"]):
            continue
        task = tasks.Task.from_row(row)
        detail = task.detail if isinstance(task.detail, dict) else {}
        holding.setdefault(str(task.controller_id), []).append({
            "task_id": task.task_id, "holder": task.holder, "kind": task.kind, "subject": task.subject,
            "shard": task.shard, "claimed_at": task.claimed_at, "lease_expires": task.lease_expires,
            "progress": detail.get("progress") if isinstance(detail.get("progress"), dict) else None,
        })
    shown_controllers = []
    for row in controller_list:
        if shard is not None and row["shard"] != shard:
            continue
        entry = {key: row[key] for key in row.keys()}
        for column in ("process_identity", "settings", "supervisor"):
            entry[column] = decode(entry[column])
        entry["stop_requested"] = bool(entry["stop_requested"])
        entry["live"] = row["state"] != "ended" and row["heartbeat_at"] > stamp - stale
        entry["stale"] = row["state"] != "ended" and not entry["live"]
        entry["held"] = holding.get(row["controller_id"], [])
        shown_controllers.append(entry)
    recent_results = []
    for row in results:
        detail = decode(row["detail"])
        if shard is not None and isinstance(detail, dict) and detail.get("kind", "author") == "author" \
                and detail.get("shard") not in (None, shard):
            continue
        recent_results.append({**dict(row), "detail": detail})
    remaining = author["ready"] + author["claimed"] + author["set_aside"]
    return {
        "campaign_id": campaign["campaign_id"], "name": campaign["name"], "skill": campaign["skill"],
        "shards": campaign["shards"], "stage": campaign["stage"], "approval": decode(campaign["approval"]),
        "shard": shard,
        "tasks": {"total": sum(by_state.values()), "by_state": by_state, "by_kind": by_kind},
        "authoring": {"total": sum(author.values()), "done": author["done"], "skipped": author["skipped"],
                      "set_aside": author["set_aside"], "claimed": author["claimed"], "ready": author["ready"],
                      "remaining": remaining},
        "controllers": shown_controllers,
        "live_controllers": sum(1 for entry in shown_controllers if entry["live"]),
        "held": [item for items in holding.values() for item in items],
        "recent_results": recent_results,
        "usage": usage,
        "units": judged["by_state"],
        "pass_two_files": judged["pass_two_files"],
        "read_at": stamp,
    }


def live_controllers(
    *, campaign_id: str | None = None, stale_seconds: float | None = None, path: str | os.PathLike[str] | None = None
) -> list[dict[str, Any]]:
    """The live controllers, of one campaign or of every campaign, for checks that refuse while work runs."""

    return controller_rows.live(campaign_id=campaign_id, stale_seconds=stale_seconds, path=path)


def audit(
    campaign_id: str, locate: Callable[[tasks.Task], Path | None], *, shard: int | None = None,
    accept: Callable[[tasks.Task], list[str]] | None = None, path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Check every finished author task of one campaign, or one shard, against the file it produced.

    ``locate`` names a task's file, or None when the campaign cannot place it. ``accept`` adds the problems only
    the campaign's configuration can find. A task passes when its file exists, its bytes match the record's
    ``rendered_sha256`` and ``rendered_bytes``, and ``accept`` finds nothing.
    """

    finished = tasks.listing(campaign_id, shard=shard, kinds=("author",), states=("done",), path=path)
    invalid: list[dict[str, Any]] = []
    for task in finished:
        problems: list[str] = []
        record = task.result if isinstance(task.result, dict) else {}
        if not record:
            problems.append("completion record is absent")
        target = locate(task)
        if target is None:
            problems.append("working file has no location")
        else:
            try:
                raw = Path(target).read_bytes()
            except FileNotFoundError:
                problems.append("working file is missing")
            except OSError as exc:
                problems.append(f"working file is unreadable: {type(exc).__name__}")
            else:
                if record.get("rendered_sha256") != sha256(raw).hexdigest():
                    problems.append("working file bytes differ from the completion record")
                if record.get("rendered_bytes") != len(raw):
                    problems.append("working file size differs from the completion record")
        if accept is not None:
            problems.extend(accept(task))
        if problems:
            invalid.append({"task_id": task.task_id, "shard": task.shard, "subject": task.subject,
                            "problems": problems})
    return {"campaign_id": campaign_id, "shard": shard, "checked": len(finished),
            "valid": len(finished) - len(invalid), "invalid": invalid}


__all__ = (
    "audit",
    "campaign_status",
    "live_controllers",
)
