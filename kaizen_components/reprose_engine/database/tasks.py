"""Claim, hold, finish and return the tasks of the campaign database.

A worker claims one task in one transaction and finishes it in another, so nothing stands between workers but
these short statements. A claimed task is held under a lease that its controller's ticker renews. A lease older
than its expiry returns the task to ready at the next claim in its campaign, counted as an environment failure.

File outcomes never stop other work. A verifier rejection adds one verdict and returns the task to ready behind
fresh work, and two verdicts set it aside. A task whose packet cannot be built is set aside at once. Pass one of an
author task may instead flag the file's refused units, kept in the units table, and return the task to ready behind
every fresh file for pass two. A set-aside task waits for the owner's reprocess or for conformance to skip it.

Author tasks belong to their shard. Every other kind spans the whole campaign, so a worker of any shard can claim
it. The transaction that leaves no author task unfinished, every one done or skipped, inserts the campaign's audit
task and moves it to ``conforming``, and starting conformance early skips the unfinished author tasks in one
transaction. A conformance step finishes with the tasks that follow it, inserted in the same transaction once every
task of the step's group is done, so the steps chain without a coordinator. Each function runs one transaction, or
runs inside the caller's when it takes a connection, and the statements it runs are written in its body.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import serialization
from . import records, units
from .connection import DatabaseError, decode, encode, now, reading, transaction

STATES = ("ready", "claimed", "done", "set_aside", "skipped")
KINDS = ("author", "audit", "decompose", "prepare", "repair", "review", "stage", "deploy")
SET_ASIDE_VERDICTS = 2


class TaskRefused(DatabaseError):
    """A task operation was refused. ``reason`` is unknown, lost (the holder no longer holds the task), holder,
    kind, state or follow (a step's follow-up that is not one), and ``detail`` holds the facts behind it."""

    def __init__(self, message: str, reason: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.detail = dict(detail or {})


@dataclass(frozen=True)
class Task:
    """One task row, with its JSON columns decoded."""

    task_id: int
    campaign_id: str
    shard: int
    kind: str
    subject: str
    position: int
    state: str
    verdicts: int
    environment_failures: int
    holder: str | None
    lease_expires: float | None
    claimed_at: float | None
    finished_at: float | None
    input_sha256: str | None
    result: Any
    patches: Any
    detail: Any

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Task":
        values = dict(row)
        for column in ("result", "patches", "detail"):
            values[column] = decode(values[column])
        return cls(**values)

    @property
    def controller_id(self) -> str | None:
        """The controller whose worker holds the task, or None."""

        return None if self.holder is None else self.holder.rsplit("/", 1)[0]


def holder_for(controller_id: str, worker: int | str) -> str:
    """The holder name of one worker of one controller: ``<controller_id>/<worker>``."""

    if not isinstance(controller_id, str) or not controller_id or "/" in controller_id:
        raise TaskRefused(f"{controller_id!r} is not a controller ID", "holder", {"controller_id": controller_id})
    return f"{controller_id}/{worker}"


def _check_holder(holder: object) -> str:
    if not isinstance(holder, str) or "/" not in holder or holder.startswith("/") or holder.endswith("/"):
        raise TaskRefused(f"{holder!r} is not a worker holder", "holder", {"holder": holder})
    return holder


def _check_kinds(kinds: Iterable[str]) -> tuple[str, ...]:
    chosen = tuple(kinds)
    if not chosen or any(kind not in KINDS for kind in chosen):
        raise TaskRefused(f"task kinds {chosen!r} are not all task kinds", "kind", {"kinds": list(chosen)})
    return chosen


def insert(
    connection: sqlite3.Connection, campaign_id: str, kind: str, rows: Iterable[tuple[int, str, int, str | None]],
    *, details: Sequence[Any] | None = None,
) -> int:
    """Insert ready tasks inside the caller's transaction: one per (shard, subject, position, input sha256) row.

    INSERT INTO tasks (campaign_id, shard, kind, subject, position, input_sha256, detail) VALUES (?, ?, ?, ?, ?, ?, ?)
    """

    _check_kinds((kind,))
    values = list(rows)
    if details is not None and len(details) != len(values):
        raise TaskRefused("each inserted task needs its detail", "kind", {"tasks": len(values)})
    connection.executemany(
        "INSERT INTO tasks (campaign_id, shard, kind, subject, position, input_sha256, detail) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(campaign_id, shard, kind, subject, position, digest, encode(details[index]) if details is not None else None)
         for index, (shard, subject, position, digest) in enumerate(values)],
    )
    return len(values)


def _authored(connection: sqlite3.Connection, campaign_id: str) -> bool:
    """When no author task of a campaign is left unfinished, insert its audit task and move it to ``conforming``,
    inside the caller's transaction. Whether the audit task was created.

    SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'author' AND state NOT IN ('done', 'skipped')
    INSERT OR IGNORE INTO tasks (campaign_id, shard, kind, subject, position) VALUES (?, 0, 'audit', 'audit', 0)
    """

    from . import campaigns
    left = connection.execute(
        "SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'author' AND state NOT IN ('done', 'skipped')",
        (campaign_id,)).fetchone()[0]
    if left:
        return False
    resumed = connection.execute(
        "UPDATE tasks SET state = 'ready', detail = json_remove(detail, '$.inactive') "
        "WHERE campaign_id = ? AND kind = 'audit' AND subject = 'audit' AND state = 'skipped' "
        "AND coalesce(json_extract(detail, '$.inactive'), 0) = 1", (campaign_id,),
    ).rowcount
    created = connection.execute(
        "INSERT OR IGNORE INTO tasks (campaign_id, shard, kind, subject, position) VALUES (?, 0, 'audit', 'audit', 0)",
        (campaign_id,)).rowcount
    if created or resumed:
        campaigns.set_stage(connection, campaign_id, "conforming")
        records.add_event(connection, campaign_id, "steps-queued", {"tasks": [["audit", "audit"]]})
    return bool(created or resumed)


def _check_follow(follow: Any) -> None:
    """Refuse a step's follow-up unless it holds ``group`` (None, or the ``kinds`` and subject ``prefix`` of the
    tasks that must all be done first), ``tasks`` as [kind, subject, detail] for steps other than author and deploy,
    and ``stage`` (None or a campaign stage)."""

    from . import campaigns

    def refuse(problem: str) -> TaskRefused:
        return TaskRefused(f"a step's follow-up {problem}", "follow", {"problem": problem})

    def step(item: Any) -> bool:
        return (isinstance(item, (list, tuple)) and len(item) == 3 and item[0] in KINDS
                and item[0] not in ("author", "deploy") and isinstance(item[1], str) and bool(item[1]))

    if not isinstance(follow, dict) or set(follow) != {"group", "tasks", "stage"}:
        raise refuse("holds group, tasks and stage")
    group = follow["group"]
    if group is not None and not (
            isinstance(group, dict) and set(group) == {"kinds", "prefix"} and isinstance(group["prefix"], str)
            and isinstance(group["kinds"], (list, tuple)) and group["kinds"]
            and all(kind in KINDS for kind in group["kinds"])):
        raise refuse("group names its kinds and subject prefix")
    if not isinstance(follow["tasks"], list) or not all(step(item) for item in follow["tasks"]):
        raise refuse("tasks are steps with their subjects")
    if follow["stage"] is not None and follow["stage"] not in campaigns.STAGES:
        raise refuse("stage is a campaign stage")


def _follow(connection: sqlite3.Connection, campaign_id: str, follow: dict[str, Any]) -> list[list[str]]:
    """Insert the tasks that follow a finished step once every task of its group is done, and move the campaign to the
    stage the follow-up names, inside the caller's transaction. An inactive derived step is reactivated under its
    existing ID when current conformance queues it. Other existing tasks stay unchanged.

    SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind IN (...) AND substr(subject, 1, length(?)) = ?
        AND state != 'done'
    SELECT coalesce(max(position) + 1, 0) FROM tasks WHERE campaign_id = ? AND kind = ?
    INSERT OR IGNORE INTO tasks (campaign_id, shard, kind, subject, position, detail) VALUES (?, 0, ?, ?, ?, ?)
    """

    from . import campaigns
    group = follow["group"]
    if group is not None:
        marks = ", ".join("?" for _ in group["kinds"])
        waiting = connection.execute(
            f"SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind IN ({marks}) "
            "AND substr(subject, 1, length(?)) = ? AND state != 'done' "
            "AND NOT (state = 'skipped' AND coalesce(json_extract(detail, '$.inactive'), 0) = 1)",
            (campaign_id, *group["kinds"], group["prefix"], group["prefix"])).fetchone()[0]
        if waiting:
            return []
    inserted = []
    for kind, subject, detail in follow["tasks"]:
        resumed = connection.execute(
            "UPDATE tasks SET state = 'ready', detail = ?, finished_at = NULL, claimed_at = NULL "
            "WHERE campaign_id = ? AND shard = 0 AND kind = ? AND subject = ? AND state = 'skipped' "
            "AND coalesce(json_extract(detail, '$.inactive'), 0) = 1",
            (encode(detail), campaign_id, kind, subject),
        ).rowcount
        if resumed:
            inserted.append([kind, subject])
            continue
        position = connection.execute("SELECT coalesce(max(position) + 1, 0) FROM tasks WHERE campaign_id = ? "
                                      "AND kind = ?", (campaign_id, kind)).fetchone()[0]
        if connection.execute(
                "INSERT OR IGNORE INTO tasks (campaign_id, shard, kind, subject, position, detail) "
                "VALUES (?, 0, ?, ?, ?, ?)", (campaign_id, kind, subject, position, encode(detail))).rowcount:
            inserted.append([kind, subject])
    if follow["stage"] is not None:
        campaigns.set_stage(connection, campaign_id, follow["stage"])
    if inserted:
        records.add_event(connection, campaign_id, "steps-queued", {"tasks": inserted})
    return inserted


def _scope(kinds: tuple[str, ...]) -> str:
    """The WHERE clause of one worker's scope: its shard's author tasks, and every other kind campaign-wide."""

    marks = ", ".join("?" for _ in kinds)
    return f"campaign_id = ? AND kind IN ({marks}) AND (kind != 'author' OR shard = ?)"


def expire(connection: sqlite3.Connection, campaign_id: str, at: float) -> list[int]:
    """Return every claimed task of one campaign whose lease has run out to ready, counting an environment failure
    and dropping its recorded progress.

    SELECT task_id, holder, kind, subject, shard, detail FROM tasks WHERE campaign_id = ? AND state = 'claimed'
        AND lease_expires < ?
    UPDATE tasks SET state = 'ready', holder = NULL, lease_expires = NULL,
        environment_failures = environment_failures + 1, detail = ? WHERE task_id = ?
    """

    lapsed = connection.execute(
        "SELECT task_id, holder, kind, subject, shard, detail FROM tasks WHERE campaign_id = ? AND state = 'claimed' "
        "AND lease_expires < ?", (campaign_id, at)).fetchall()
    for row in lapsed:
        connection.execute(
            "UPDATE tasks SET state = 'ready', holder = NULL, lease_expires = NULL, "
            "environment_failures = environment_failures + 1, detail = ? WHERE task_id = ?",
            (_merged(row, progress=None), row["task_id"]))
        records.add_event(connection, campaign_id, "lease-expired",
                          {"holder": row["holder"], "kind": row["kind"], "subject": row["subject"],
                           "shard": row["shard"]},
                          controller_id=row["holder"].rsplit("/", 1)[0], task_id=row["task_id"], at=at)
    return [row["task_id"] for row in lapsed]


def _next(connection: sqlite3.Connection, campaign_id: str, shard: int, kinds: tuple[str, ...]) -> sqlite3.Row | None:
    """SELECT task_id FROM tasks WHERE <scope> AND state = 'ready' ORDER BY verdicts > 0, position, task_id LIMIT 1"""

    return connection.execute(
        f"SELECT task_id FROM tasks WHERE {_scope(kinds)} AND state = 'ready' "
        "ORDER BY verdicts > 0, position, task_id LIMIT 1", (campaign_id, *kinds, shard)).fetchone()


def claim(
    campaign_id: str, holder: str, *, lease_seconds: float, shard: int = 0, kinds: Iterable[str] = ("author",),
    path: str | os.PathLike[str] | None = None,
) -> Task | None:
    """Claim the next ready task of one worker's scope, or None when nothing is claimable.

    In one transaction: lapsed leases of the campaign return to ready and the first ready task is taken: tasks
    without verdicts first, so every fresh file comes before a file flagged for pass two, then in manifest order.

    UPDATE tasks SET state = 'claimed', holder = ?, lease_expires = ?, claimed_at = ? WHERE task_id = ?
        AND state = 'ready' RETURNING *
    """

    _check_holder(holder)
    chosen = _check_kinds(kinds)
    if type(lease_seconds) not in (int, float) or lease_seconds <= 0:
        raise TaskRefused(f"lease of {lease_seconds!r} seconds", "holder", {"lease_seconds": lease_seconds})
    with transaction(path) as connection:
        stamp = now()
        expire(connection, campaign_id, stamp)
        found = _next(connection, campaign_id, shard, chosen)
        if found is None:
            return None
        row = connection.execute(
            "UPDATE tasks SET state = 'claimed', holder = ?, lease_expires = ?, claimed_at = ? "
            "WHERE task_id = ? AND state = 'ready' RETURNING *",
            (holder, stamp + lease_seconds, stamp, found["task_id"])).fetchall()[0]
    return Task.from_row(row)


def renew(connection: sqlite3.Connection, controller_id: str, expires: float) -> int:
    """Renew the leases of every task one controller's workers hold, inside the caller's transaction.

    UPDATE tasks SET lease_expires = ? WHERE state = 'claimed' AND substr(holder, 1, length(?)) = ?
    """

    prefix = holder_for(controller_id, "")
    return connection.execute(
        "UPDATE tasks SET lease_expires = ? WHERE state = 'claimed' AND substr(holder, 1, length(?)) = ?",
        (expires, prefix, prefix)).rowcount


def _held(connection: sqlite3.Connection, task_id: int, holder: str) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
    if row is None:
        raise TaskRefused(f"task {task_id} does not exist", "unknown", {"task_id": task_id})
    if row["state"] != "claimed" or row["holder"] != holder:
        raise TaskRefused(f"task {task_id} is no longer held by {holder}", "lost",
                          {"task_id": task_id, "holder": holder, "state": row["state"],
                           "current_holder": row["holder"]})
    return row


def _merged(row: sqlite3.Row, **changes: Any) -> str | None:
    detail = decode(row["detail"])
    base = detail if isinstance(detail, dict) else {}
    merged = {**base, **{key: value for key, value in changes.items()}}
    return encode({key: value for key, value in merged.items() if value is not None} or None)


def progress(
    task_id: int, holder: str, progress_detail: dict[str, Any], *, path: str | os.PathLike[str] | None = None
) -> None:
    """Record a claimed task's progress, such as spans done and spans total, for status to show.

    UPDATE tasks SET detail = ? WHERE task_id = ?
    """

    _check_holder(holder)
    with transaction(path) as connection:
        row = _held(connection, task_id, holder)
        connection.execute("UPDATE tasks SET detail = ? WHERE task_id = ?",
                           (_merged(row, progress=dict(progress_detail)), task_id))


def finish(
    task_id: int, holder: str, result: dict[str, Any], *, patches: Any = None,
    output: tuple[Path, bytes] | None = None, follow: dict[str, Any] | None = None,
    unit_rows: Iterable[Mapping[str, Any]] | None = None, path: str | os.PathLike[str] | None = None,
) -> Task:
    """Finish one claimed task with its completion record, and write its output file, in one transaction. With
    ``unit_rows``, the file's judged units replace its rows in the same transaction.

    The output, when given, is the file the task produces: it is replaced atomically inside the transaction, so a
    finished row and its file never disagree. A task its holder no longer holds refuses and nothing is written. An
    output that cannot be written raises OSError and leaves the task claimed. The last unfinished author task
    queues the audit, and a conformance step's ``follow``, when given, inserts the tasks that follow it once its
    group is done (``_follow``).

    UPDATE tasks SET state = 'done', holder = NULL, lease_expires = NULL, finished_at = ?, result = ?, patches = ?,
        detail = ? WHERE task_id = ? RETURNING *
    """

    _check_holder(holder)
    if follow is not None:
        _check_follow(follow)
    with transaction(path) as connection:
        row = _held(connection, task_id, holder)
        if output is not None:
            serialization.atomic_bytes(Path(output[0]), output[1])
        stamp = now()
        finished = connection.execute(
            "UPDATE tasks SET state = 'done', holder = NULL, lease_expires = NULL, finished_at = ?, result = ?, "
            "patches = ?, detail = ? WHERE task_id = ? RETURNING *",
            (stamp, encode(result), encode(patches), _merged(row, progress=None), task_id)).fetchall()[0]
        if unit_rows is not None:
            units.replace_rows(connection, row["campaign_id"], task_id, unit_rows)
        records.add_event(connection, row["campaign_id"], "task-done",
                          {"kind": row["kind"], "subject": row["subject"], "shard": row["shard"], "holder": holder,
                           "verdicts": row["verdicts"]},
                          controller_id=holder.rsplit("/", 1)[0], task_id=task_id, at=stamp)
        if row["kind"] == "author":
            _authored(connection, row["campaign_id"])
        if follow is not None:
            _follow(connection, row["campaign_id"], follow)
    return Task.from_row(finished)


def reject(
    task_id: int, holder: str, rejection: dict[str, Any], *, path: str | os.PathLike[str] | None = None
) -> Task:
    """Record one verifier rejection: one more verdict, and the task returns to ready behind fresh work, or is set
    aside at the second verdict.

    UPDATE tasks SET state = ?, verdicts = verdicts + 1, holder = NULL, lease_expires = NULL, detail = ?
        WHERE task_id = ? RETURNING *
    """

    _check_holder(holder)
    with transaction(path) as connection:
        row = _held(connection, task_id, holder)
        state = "set_aside" if row["verdicts"] + 1 >= SET_ASIDE_VERDICTS else "ready"
        changed = connection.execute(
            "UPDATE tasks SET state = ?, verdicts = verdicts + 1, holder = NULL, lease_expires = NULL, detail = ? "
            "WHERE task_id = ? RETURNING *",
            (state, _merged(row, progress=None, rejection=dict(rejection)), task_id)).fetchall()[0]
        records.add_event(connection, row["campaign_id"], "task-rejected" if state == "ready" else "task-set-aside",
                          {"kind": row["kind"], "subject": row["subject"], "shard": row["shard"], "holder": holder,
                           "verdicts": row["verdicts"] + 1, "rejection": dict(rejection)},
                          controller_id=holder.rsplit("/", 1)[0], task_id=task_id)
    return Task.from_row(changed)


def flag(
    task_id: int, holder: str, flagging: dict[str, Any], unit_rows: Iterable[Mapping[str, Any]], *,
    path: str | os.PathLike[str] | None = None,
) -> Task:
    """End pass one of a claimed author task with its units judged: the accepted units keep their patches and the
    flagged ones their findings in the units table, and the task returns to ready for pass two behind every fresh
    file, with one verdict and its detail naming the pass and the flagging.

    UPDATE tasks SET state = 'ready', verdicts = max(verdicts, 1), holder = NULL, lease_expires = NULL, detail = ?
        WHERE task_id = ? RETURNING *
    """

    _check_holder(holder)
    rows = list(unit_rows)
    counted = {state: sum(1 for item in rows if item["state"] == state) for state in units.STATES}
    with transaction(path) as connection:
        row = _held(connection, task_id, holder)
        detail = _merged(row, progress=None, rejection=None, pass_one={**dict(flagging), "units": counted},
                         **{"pass": units.PASS_TWO})
        changed = connection.execute(
            "UPDATE tasks SET state = 'ready', verdicts = max(verdicts, 1), holder = NULL, lease_expires = NULL, "
            "detail = ? WHERE task_id = ? RETURNING *", (detail, task_id)).fetchall()[0]
        units.replace_rows(connection, row["campaign_id"], task_id, rows)
        records.add_event(connection, row["campaign_id"], "task-flagged",
                          {"kind": row["kind"], "subject": row["subject"], "shard": row["shard"], "holder": holder,
                           "units": counted, "flagging": dict(flagging)},
                          controller_id=holder.rsplit("/", 1)[0], task_id=task_id)
    return Task.from_row(changed)


def set_aside(
    task_id: int, holder: str, refusal: dict[str, Any], *, unit_rows: Iterable[Mapping[str, Any]] | None = None,
    path: str | os.PathLike[str] | None = None,
) -> Task:
    """Set one claimed task aside at once, as for a file whose packet the engine cannot build, or for a file whose
    units pass two could not all accept; with ``unit_rows`` the file's judged units replace its rows.

    UPDATE tasks SET state = 'set_aside', verdicts = max(verdicts, 2), holder = NULL, lease_expires = NULL,
        detail = ? WHERE task_id = ? RETURNING *
    """

    _check_holder(holder)
    with transaction(path) as connection:
        row = _held(connection, task_id, holder)
        changed = connection.execute(
            "UPDATE tasks SET state = 'set_aside', verdicts = max(verdicts, ?), holder = NULL, lease_expires = NULL, "
            "detail = ? WHERE task_id = ? RETURNING *",
            (SET_ASIDE_VERDICTS, _merged(row, progress=None, rejection=dict(refusal)), task_id)).fetchall()[0]
        if unit_rows is not None:
            units.replace_rows(connection, row["campaign_id"], task_id, unit_rows)
        records.add_event(connection, row["campaign_id"], "task-set-aside",
                          {"kind": row["kind"], "subject": row["subject"], "shard": row["shard"], "holder": holder,
                           "rejection": dict(refusal)},
                          controller_id=holder.rsplit("/", 1)[0], task_id=task_id)
    return Task.from_row(changed)


def retire(
    campaign_id: str, subject: str, retirement: dict[str, Any], *, path: str | os.PathLike[str] | None = None
) -> Task | None:
    """Set one ready or set-aside author task aside for good, as the supervisor does for a file whose further attempts
    are pointless: its verdicts reach the set-aside bound and it stays set aside until it is reprocessed,
    and the retirement joins its detail. None when the campaign has no author task for the subject; a claimed, done
    or skipped task is refused.

    UPDATE tasks SET state = 'set_aside', verdicts = max(verdicts, ?), detail = ? WHERE task_id = ? RETURNING *
    """

    with transaction(path) as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE campaign_id = ? AND kind = 'author' AND subject = ? ORDER BY shard, task_id "
            "LIMIT 1", (campaign_id, subject)).fetchone()
        if row is None:
            return None
        if row["state"] not in ("ready", "set_aside"):
            raise TaskRefused(f"task {subject!r} is {row['state']} and cannot be retired", "state",
                              {"subject": subject, "state": row["state"]})
        changed = connection.execute(
            "UPDATE tasks SET state = 'set_aside', verdicts = max(verdicts, ?), detail = ? WHERE task_id = ? "
            "RETURNING *",
            (SET_ASIDE_VERDICTS, _merged(row, progress=None, retirement=dict(retirement)),
             row["task_id"])).fetchall()[0]
        controller_id = retirement.get("controller_id")
        records.add_event(connection, campaign_id, "task-retired",
                          {"kind": "author", "subject": subject, "shard": row["shard"], "retirement": dict(retirement)},
                          controller_id=controller_id if isinstance(controller_id, str) else None,
                          task_id=row["task_id"])
    return Task.from_row(changed)


def release(
    task_id: int, holder: str, *, environment: bool = True, reason: str = "", path: str | os.PathLike[str] | None = None
) -> Task:
    """Return one claimed task to ready, counting an environment failure unless the release was a clean stop.

    UPDATE tasks SET state = 'ready', holder = NULL, lease_expires = NULL,
        environment_failures = environment_failures + ?, detail = ? WHERE task_id = ? RETURNING *
    """

    _check_holder(holder)
    with transaction(path) as connection:
        row = _held(connection, task_id, holder)
        changed = connection.execute(
            "UPDATE tasks SET state = 'ready', holder = NULL, lease_expires = NULL, "
            "environment_failures = environment_failures + ?, detail = ? WHERE task_id = ? RETURNING *",
            (1 if environment else 0, _merged(row, progress=None), task_id)).fetchall()[0]
        records.add_event(connection, row["campaign_id"], "task-released",
                          {"kind": row["kind"], "subject": row["subject"], "shard": row["shard"], "holder": holder,
                           "environment": environment, "reason": reason},
                          controller_id=holder.rsplit("/", 1)[0], task_id=task_id)
    return Task.from_row(changed)


def release_controller(
    connection: sqlite3.Connection, controller_id: str, *, environment: bool, reason: str
) -> list[int]:
    """Return every task one controller's workers hold to ready, dropping its recorded progress, inside the caller's
    transaction.

    SELECT task_id, campaign_id, holder, kind, subject, shard, detail FROM tasks WHERE state = 'claimed'
        AND substr(holder, 1, length(?)) = ?
    UPDATE tasks SET state = 'ready', holder = NULL, lease_expires = NULL,
        environment_failures = environment_failures + ?, detail = ? WHERE task_id = ?
    """

    prefix = holder_for(controller_id, "")
    held = connection.execute(
        "SELECT task_id, campaign_id, holder, kind, subject, shard, detail FROM tasks WHERE state = 'claimed' "
        "AND substr(holder, 1, length(?)) = ?", (prefix, prefix)).fetchall()
    for row in held:
        connection.execute(
            "UPDATE tasks SET state = 'ready', holder = NULL, lease_expires = NULL, "
            "environment_failures = environment_failures + ?, detail = ? WHERE task_id = ?",
            (1 if environment else 0, _merged(row, progress=None), row["task_id"]))
        records.add_event(connection, row["campaign_id"], "task-released",
                          {"kind": row["kind"], "subject": row["subject"], "shard": row["shard"],
                           "holder": row["holder"], "environment": environment, "reason": reason},
                          controller_id=controller_id, task_id=row["task_id"])
    return [row["task_id"] for row in held]


def skip(
    connection: sqlite3.Connection, campaign_id: str, *, kinds: Iterable[str] = ("author",), reason: str
) -> int:
    """Mark every ready or set-aside task of the given kinds skipped, inside the caller's transaction. Claimed tasks
    are left to their holders. Skipping author tasks queues the audit when none is left unfinished.

    UPDATE tasks SET state = 'skipped', finished_at = ? WHERE campaign_id = ? AND kind IN (...)
        AND state IN ('ready', 'set_aside')
    """

    chosen = _check_kinds(kinds)
    marks = ", ".join("?" for _ in chosen)
    count = connection.execute(
        f"UPDATE tasks SET state = 'skipped', finished_at = ? WHERE campaign_id = ? AND kind IN ({marks}) "
        "AND state IN ('ready', 'set_aside')", (now(), campaign_id, *chosen)).rowcount
    if count:
        records.add_event(connection, campaign_id, "tasks-skipped", {"kinds": list(chosen), "tasks": count,
                                                                     "reason": reason})
    if "author" in chosen:
        _authored(connection, campaign_id)
    return count


def finish_subject(
    campaign_id: str, subject: str, holder: str, result: dict[str, Any], *, shard: int = 0, kind: str = "author",
    patches: Any = None, output: tuple[Path, bytes] | None = None, path: str | os.PathLike[str] | None = None,
) -> Task:
    """Claim and finish one named task in one transaction, for work done outside a worker, such as the campaign
    command's ``integrate``. Lapsed leases of the campaign return to ready first. A task another holder claims, or
    one already done, refuses, and nothing is written. The last unfinished author task queues the audit.

    UPDATE tasks SET state = 'done', holder = NULL, lease_expires = NULL, claimed_at = ?, finished_at = ?,
        result = ?, patches = ?, detail = NULL WHERE task_id = ? AND state IN ('ready', 'set_aside', 'skipped')
        RETURNING *
    """

    _check_holder(holder)
    _check_kinds((kind,))
    with transaction(path) as connection:
        stamp = now()
        expire(connection, campaign_id, stamp)
        row = connection.execute(
            "SELECT * FROM tasks WHERE campaign_id = ? AND shard = ? AND kind = ? AND subject = ?",
            (campaign_id, shard, kind, subject)).fetchone()
        if row is None:
            raise TaskRefused(f"campaign {campaign_id} has no {kind} task for {subject} in shard {shard}", "unknown",
                              {"campaign_id": campaign_id, "shard": shard, "kind": kind, "subject": subject})
        if row["state"] not in ("ready", "set_aside", "skipped"):
            raise TaskRefused(f"{subject} is {row['state']} and cannot be finished here", "state",
                              {"task_id": row["task_id"], "state": row["state"], "holder": row["holder"]})
        if output is not None:
            serialization.atomic_bytes(Path(output[0]), output[1])
        finished = connection.execute(
            "UPDATE tasks SET state = 'done', holder = NULL, lease_expires = NULL, claimed_at = ?, finished_at = ?, "
            "result = ?, patches = ?, detail = NULL WHERE task_id = ? AND state IN ('ready', 'set_aside', 'skipped') "
            "RETURNING *", (stamp, stamp, encode(result), encode(patches), row["task_id"])).fetchall()[0]
        records.add_event(connection, campaign_id, "task-done",
                          {"kind": kind, "subject": subject, "shard": shard, "holder": holder,
                           "verdicts": row["verdicts"], "previous_state": row["state"]},
                          controller_id=holder.rsplit("/", 1)[0], task_id=row["task_id"], at=stamp)
        if kind == "author":
            _authored(connection, campaign_id)
    return Task.from_row(finished)


def skip_subject(
    campaign_id: str, subject: str, *, reason: str, result: dict[str, Any] | None = None, shard: int = 0,
    kind: str = "author", path: str | os.PathLike[str] | None = None,
) -> Task:
    """Mark one named ready or set-aside task skipped with its reason and, when given, the result that shows it, in
    one transaction, for work done outside a worker, such as a deploy task whose live file changed since approval
    while the others deploy. Lapsed leases of the campaign return to ready first. A task another holder claims, or
    one already done or skipped, refuses, and nothing is written.

    UPDATE tasks SET state = 'skipped', finished_at = ?, result = ? WHERE task_id = ?
        AND state IN ('ready', 'set_aside') RETURNING *
    """

    _check_kinds((kind,))
    with transaction(path) as connection:
        stamp = now()
        expire(connection, campaign_id, stamp)
        row = connection.execute(
            "SELECT * FROM tasks WHERE campaign_id = ? AND shard = ? AND kind = ? AND subject = ?",
            (campaign_id, shard, kind, subject)).fetchone()
        if row is None:
            raise TaskRefused(f"campaign {campaign_id} has no {kind} task for {subject} in shard {shard}", "unknown",
                              {"campaign_id": campaign_id, "shard": shard, "kind": kind, "subject": subject})
        if row["state"] not in ("ready", "set_aside"):
            raise TaskRefused(f"{subject} is {row['state']} and cannot be skipped", "state",
                              {"task_id": row["task_id"], "state": row["state"], "holder": row["holder"]})
        skipped = connection.execute(
            "UPDATE tasks SET state = 'skipped', finished_at = ?, result = ? WHERE task_id = ? "
            "AND state IN ('ready', 'set_aside') RETURNING *", (stamp, encode(result), row["task_id"])).fetchall()[0]
        records.add_event(connection, campaign_id, "task-skipped",
                          {"kind": kind, "subject": subject, "shard": shard, "previous_state": row["state"],
                           "reason": reason, "result": result},
                          task_id=row["task_id"], at=stamp)
        if kind == "author":
            _authored(connection, campaign_id)
    return Task.from_row(skipped)


def start_conformance(campaign_id: str, *, path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Start one campaign's conformance before its authoring ends, in one transaction: its ready and set-aside author
    tasks are skipped and, when no author task is still claimed, its audit task is queued. A claimed author task
    finishes first, and the last of them queues the audit. Returns the tasks skipped, the author tasks still claimed
    and whether the audit task exists.

    SELECT 1 FROM campaigns WHERE campaign_id = ?
    SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'author' AND state = 'claimed'
    SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'audit'
    """

    with transaction(path) as connection:
        if connection.execute("SELECT 1 FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone() is None:
            raise TaskRefused(f"campaign {campaign_id} is not registered", "unknown", {"campaign_id": campaign_id})
        skipped = skip(connection, campaign_id, kinds=("author",), reason="conformance-started")
        claimed = connection.execute("SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'author' "
                                     "AND state = 'claimed'", (campaign_id,)).fetchone()[0]
        audit = connection.execute("SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'audit'",
                                   (campaign_id,)).fetchone()[0]
    return {"campaign_id": campaign_id, "skipped": skipped, "claimed": claimed, "audit": bool(audit)}


def reprocess(
    campaign_id: str, subject: str, *, shard: int = 0, kind: str = "author", reason: str = "",
    path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Return one done, set-aside or skipped task to ready, fresh, and record its previous result as an event.

    Fresh means without what running it recorded: its result, patches, verdicts, progress, rejection, pass and
    units. The rest of its detail stays, since a conformance step's detail is its input.

    SELECT * FROM tasks WHERE campaign_id = ? AND shard = ? AND kind = ? AND subject = ?
    UPDATE tasks SET state = 'ready', verdicts = 0, result = NULL, patches = NULL, finished_at = NULL,
        claimed_at = NULL, detail = ? WHERE task_id = ?
    """

    _check_kinds((kind,))
    with transaction(path) as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE campaign_id = ? AND shard = ? AND kind = ? AND subject = ?",
            (campaign_id, shard, kind, subject)).fetchone()
        if row is None:
            raise TaskRefused(f"campaign {campaign_id} has no {kind} task for {subject} in shard {shard}", "unknown",
                              {"campaign_id": campaign_id, "shard": shard, "kind": kind, "subject": subject})
        if row["state"] not in ("done", "set_aside", "skipped"):
            raise TaskRefused(f"{subject} is {row['state']} and cannot be reprocessed", "state",
                              {"task_id": row["task_id"], "state": row["state"]})
        previous = {"state": row["state"], "verdicts": row["verdicts"], "finished_at": row["finished_at"],
                    "result": decode(row["result"]), "detail": decode(row["detail"])}
        connection.execute(
            "UPDATE tasks SET state = 'ready', verdicts = 0, result = NULL, patches = NULL, finished_at = NULL, "
            "claimed_at = NULL, detail = ? WHERE task_id = ?",
            (_merged(row, progress=None, rejection=None, pass_one=None, **{"pass": None}), row["task_id"]))
        units.clear(connection, row["task_id"])
        records.add_event(connection, campaign_id, "task-reprocessed",
                          {"kind": kind, "subject": subject, "shard": shard, "reason": reason, "previous": previous},
                          task_id=row["task_id"])
    return {"task_id": row["task_id"], "campaign_id": campaign_id, "shard": shard, "kind": kind, "subject": subject,
            "previous": previous}


def get(task_id: int, *, path: str | os.PathLike[str] | None = None) -> Task | None:
    """One task by its ID, or None."""

    with reading(path) as connection:
        row = connection.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
    return None if row is None else Task.from_row(row)


def find(
    campaign_id: str, subject: str, *, shard: int = 0, kind: str = "author", path: str | os.PathLike[str] | None = None
) -> Task | None:
    """One campaign's task for one subject, or None."""

    with reading(path) as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE campaign_id = ? AND shard = ? AND kind = ? AND subject = ?",
            (campaign_id, shard, kind, subject)).fetchone()
    return None if row is None else Task.from_row(row)


def listing(
    campaign_id: str, *, shard: int | None = None, kinds: Iterable[str] | None = None,
    states: Iterable[str] | None = None, path: str | os.PathLike[str] | None = None,
) -> list[Task]:
    """One campaign's tasks in shard, kind and position order, narrowed by shard, kinds and states when given."""

    clauses: list[str] = ["campaign_id = ?"]
    parameters: list[str | int] = [campaign_id]
    if shard is not None:
        clauses.append("shard = ?")
        parameters.append(shard)
    for column, values in (("kind", kinds), ("state", states)):
        if values is not None:
            chosen = tuple(values)
            clauses.append(f"{column} IN ({', '.join('?' for _ in chosen)})" if chosen else "0")
            parameters.extend(chosen)
    with reading(path) as connection:
        rows = connection.execute(
            f"SELECT * FROM tasks WHERE {' AND '.join(clauses)} ORDER BY shard, kind, position, task_id",
            parameters).fetchall()
    return [Task.from_row(row) for row in rows]


def counts(campaign_id: str, *, path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """One campaign's task counts: by state, and by shard, kind and state, every state present, zero or not; and its
    judged units by state and its files in pass two by state."""

    with reading(path) as connection:
        rows = connection.execute(
            "SELECT shard, kind, state, count(*) AS tasks FROM tasks WHERE campaign_id = ? GROUP BY shard, kind, state",
            (campaign_id,)).fetchall()
        judged = units.counts_from(connection, campaign_id)
    by_state = {state: 0 for state in STATES}
    by_shard: dict[int, dict[str, dict[str, int]]] = {}
    for row in rows:
        by_state[row["state"]] += row["tasks"]
        kinds = by_shard.setdefault(row["shard"], {})
        kinds.setdefault(row["kind"], {state: 0 for state in STATES})[row["state"]] += row["tasks"]
    return {"total": sum(by_state.values()), "by_state": by_state, "by_shard": by_shard,
            "units": judged["by_state"], "pass_two_files": judged["pass_two_files"]}


__all__ = (
    "KINDS",
    "SET_ASIDE_VERDICTS",
    "STATES",
    "Task",
    "TaskRefused",
    "claim",
    "counts",
    "expire",
    "find",
    "finish",
    "finish_subject",
    "flag",
    "get",
    "holder_for",
    "insert",
    "listing",
    "progress",
    "reject",
    "release",
    "release_controller",
    "renew",
    "reprocess",
    "retire",
    "set_aside",
    "skip",
    "skip_subject",
    "start_conformance",
)
