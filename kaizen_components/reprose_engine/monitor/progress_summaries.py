"""Summaries of a campaign's standing in the campaign database for the progress reader: UTC stamps, bounded health
warnings, task counts, finished files, activity lines, outcome records and the merged controller view."""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Iterable
from typing import Mapping
from typing import Sequence
from .controller_bounds import MAX_AGGREGATE_CLAIMS
from .controller_files import _controller_process_health
from .progress_models import CompletionView


MAX_HEALTH_WARNINGS = 32
# The ended and stale controllers the view lists beside every live one, and the ended ones the outcomes show.
MAX_SHOWN_CONTROLLERS = 32
# How the outcomes name each result event.
RESULT_OUTCOMES = {
    "task-done": "completed",
    "task-rejected": "rejected",
    "task-set-aside": "set-aside",
    "task-released": "released",
    "lease-expired": "lease-expired",
}
# The statuses of a controller whose workers hold live work, by precedence.
WORKING_STATUSES = ("running", "draining", "stopping")


def _stamp(seconds: Any) -> str | None:
    """A time in UTC seconds as a second-resolution UTC stamp, or None when it is not a time."""

    if type(seconds) not in (int, float):
        return None
    try:
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def _count(values: Mapping[str, Any], key: str) -> int:
    value = values.get(key)
    return value if type(value) is int and value >= 0 else 0


def _bounded_health_warnings(*groups: Sequence[str]) -> tuple[str, ...]:
    unique = list(dict.fromkeys(message for group in groups for message in group))
    shown = unique[: MAX_HEALTH_WARNINGS - 1]
    hidden = len(unique) - len(shown)
    if hidden:
        shown.append(f"{hidden} additional monitor data-health warnings omitted")
    return tuple(shown)


def _subject(kind: Any, subject: Any) -> str:
    """A task's subject as the monitor names it: an author task's file, else the task's kind and subject."""

    return str(subject) if kind == "author" else f"{kind}: {subject}"


def _detail(event: Mapping[str, Any]) -> Mapping[str, Any]:
    detail = event.get("detail")
    return detail if isinstance(detail, Mapping) else {}


def task_counts(status: Mapping[str, Any]) -> dict[str, int]:
    """Every state's count for each task kind in the status's scope, keyed ``"<kind> <state>"``."""

    return {
        f"{kind} {state}": count
        for kind, states in sorted(status["tasks"]["by_kind"].items())
        for state, count in states.items()
    }


def completions(status: Mapping[str, Any], limit: int) -> list[CompletionView]:
    """The finished author tasks among the status's results, newest first, at most ``limit``."""

    found: list[CompletionView] = []
    for event in status["recent_results"]:
        detail = _detail(event)
        if (event.get("kind") != "task-done" or detail.get("kind", "author") != "author"
                or not isinstance(detail.get("subject"), str) or type(event.get("at")) not in (int, float)):
            continue
        found.append(CompletionView(detail["subject"], str(detail.get("holder") or ""), float(event["at"])))
    return found[:limit]


def _message(event: Mapping[str, Any]) -> str:
    """An event's facts on one line: its message when it carries one, else its plain fields."""

    detail = event.get("detail")
    if isinstance(detail, Mapping):
        message = detail.get("message")
        text = message if isinstance(message, str) else " ".join(
            f"{key}={value}" for key, value in sorted(detail.items())
            if type(value) in (str, int, float, bool)
        )
    else:
        text = "" if detail is None else str(detail)
    controller = event.get("controller_id")
    return f"{controller}: {text}" if controller else text


def activity(events: Iterable[Mapping[str, Any]], status: Mapping[str, Any], limit: int) -> list[dict[str, Any]]:
    """The newest events in the status's scope, oldest first, as the time, type and message the activity shows.

    ``events`` come newest first. With a shard in scope, an event a controller recorded belongs to it when that
    controller works the shard, and an event without a controller when it names that shard or none.
    """

    shard = status.get("shard")
    controllers = {row.get("controller_id") for row in status["controllers"]}
    kept: list[Mapping[str, Any]] = []
    for event in events:
        if len(kept) >= limit:
            break
        if shard is not None:
            controller = event.get("controller_id")
            if controller is not None and controller not in controllers:
                continue
            if controller is None and _detail(event).get("shard") not in (None, shard):
                continue
        kept.append(event)
    return [
        {"time": _stamp(event.get("at")), "type": str(event.get("kind") or ""), "message": _message(event)}
        for event in reversed(kept)
    ]


def results(status: Mapping[str, Any], roots: Mapping[int, str]) -> tuple[dict[str, Any], ...]:
    """The status's file results and its newest ended controllers as outcome records, newest first.

    A file result names its worker, its task's subject and what its event recorded: the verdicts, a rejection's
    findings, attempt and error, and a release's reason. ``roots`` maps a shard to its shown root, which an author
    task's result names as its campaign root.
    """

    timed: list[tuple[float, dict[str, Any]]] = []
    for event in status["recent_results"]:
        detail = _detail(event)
        kind = detail.get("kind", "author")
        name = str(event.get("kind") or "")
        record: dict[str, Any] = {
            "at": _stamp(event.get("at")), "event": name, "outcome": RESULT_OUTCOMES.get(name, name),
            "controller_id": event.get("controller_id"), "worker": detail.get("holder"),
            "task_id": event.get("task_id"), "kind": kind, "rel": _subject(kind, detail.get("subject")),
            "shard": detail.get("shard"),
        }
        record.update({key: detail[key] for key in ("verdicts", "environment", "reason") if key in detail})
        rejection = detail.get("rejection")
        if isinstance(rejection, Mapping):
            record.update({key: rejection[key] for key in ("findings", "attempt_count", "error") if key in rejection})
        shard = detail.get("shard")
        root = roots.get(shard) if kind == "author" and type(shard) is int else None
        if root is not None:
            record["campaign_root"] = root
        at = event.get("at")
        timed.append((float(at) if type(at) in (int, float) else 0.0, record))
    ended = [row for row in status["controllers"] if row.get("state") == "ended"]
    ended.sort(key=lambda row: row.get("ended_at") or 0.0, reverse=True)
    for row in ended[:MAX_SHOWN_CONTROLLERS]:
        timed.append((float(row.get("ended_at") or 0.0), {
            "at": _stamp(row.get("ended_at")), "event": "controller-ended",
            "outcome": row.get("stop_reason") or "ended", "controller_id": row.get("controller_id"),
            "shard": row.get("shard"), "workers": row.get("workers"),
        }))
    timed.sort(key=lambda item: item[0], reverse=True)
    return tuple(record for _at, record in timed)


def _entry(row: Mapping[str, Any]) -> tuple[dict[str, Any], str | None]:
    """One controller row as the monitor shows it, and its health warning or None.

    A row is stale once its heartbeat lapses or its process is gone, and only a live row whose process is proven
    present counts as a current AI controller.
    """

    identifier = str(row.get("controller_id"))
    problem: str | None = None
    current = False
    if row.get("state") == "ended":
        status = "ended"
    elif not row.get("live"):
        status = "stale"
        problem = f"controller {identifier} is stale: its last heartbeat was {_stamp(row.get('heartbeat_at'))}"
    else:
        present, check = _controller_process_health(row)
        if not present:
            status = "stale"
        elif row.get("state") == "draining":
            status = "draining"
        else:
            status = "stopping" if row.get("stop_requested") else "running"
        current = present and check is None
        if check is not None:
            problem = f"controller {identifier}: {check}"
    settings, supervisor = row.get("settings"), row.get("supervisor")
    return {
        "controller_id": identifier, "shard": row.get("shard"), "harness": row.get("harness"), "pid": row.get("pid"),
        "status": status, "workers": row.get("workers"), "stop_requested": bool(row.get("stop_requested")),
        "started_at": _stamp(row.get("started_at")),
        "last_activity": _stamp(row.get("ended_at") if status == "ended" else row.get("heartbeat_at")),
        "ended_at": _stamp(row.get("ended_at")), "stop_reason": row.get("stop_reason"),
        "effective_settings": dict(settings) if isinstance(settings, Mapping) else {},
        "ai_controller": dict(supervisor) if isinstance(supervisor, Mapping) else {},
        "ai_controller_current": current,
    }, problem


def _claim(task: Mapping[str, Any]) -> dict[str, Any]:
    """One held task as an active claim: its worker, subject, recorded phase, spans and attempt."""

    progress = task.get("progress")
    progress = progress if isinstance(progress, Mapping) else {}
    phase = progress.get("phase")
    return {
        "worker_id": task.get("holder"), "rel": _subject(task.get("kind"), task.get("subject")),
        "kind": task.get("kind"), "task_id": task.get("task_id"), "shard": task.get("shard"),
        "phase": phase if isinstance(phase, str) and phase else "claimed",
        "spans_processed": _count(progress, "spans_processed"), "spans_total": _count(progress, "spans_total"),
        "attempt_count": progress.get("attempt_count"),
        "claimed_at": _stamp(task.get("claimed_at")), "lease_expires": _stamp(task.get("lease_expires")),
    }


def controller_view(status: Mapping[str, Any], *, campaign: str) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Merge a campaign's controller rows and held tasks into the one view the monitor shows, with health warnings.

    The status is running, draining or stopping by that precedence among live controllers, stale when only lapsed
    or exited ones remain unended, ended when every one ended, and absent when the campaign has none. Claims, spans
    and the phase come only from live controllers, so a stale row's tasks, which the next claim returns to ready,
    never show as work. ``runner_calls`` counts the campaign's recorded runner calls, and ``campaign`` is the shown
    root an explain command names.
    """

    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    claims: list[dict[str, Any]] = []
    for row in status["controllers"]:
        entry, problem = _entry(row)
        entries.append(entry)
        if problem is not None:
            warnings.append(problem)
        if entry["status"] in WORKING_STATUSES:
            claims.extend(_claim(task) for task in row.get("held") or ())
    claims.sort(key=lambda claim: (claim["claimed_at"] or "", claim["task_id"] or 0))
    working = [entry for entry in entries if entry["status"] in WORKING_STATUSES]
    statuses = {entry["status"] for entry in entries}
    shown = next((name for name in (*WORKING_STATUSES, "stale", "ended") if name in statuses), None)
    others = [entry for entry in entries if entry["status"] not in WORKING_STATUSES]
    kept = {id(entry) for entry in others[:max(MAX_SHOWN_CONTROLLERS - len(working), 0)]}
    listed = [entry for entry in entries if entry["status"] in WORKING_STATUSES or id(entry) in kept]
    usage = status.get("usage")
    runner = usage.get("runner") if isinstance(usage, Mapping) else None
    calls = runner.get("calls") if isinstance(runner, Mapping) else None
    view: dict[str, Any] = {} if shown is None else {"status": shown}
    view.update({
        "phase": ", ".join(sorted({claim["phase"] for claim in claims})) or None,
        "spans_processed": sum(claim["spans_processed"] for claim in claims),
        "spans_total": sum(claim["spans_total"] for claim in claims),
        "current_rel": next((claim["rel"] for claim in claims if claim["kind"] == "author"), None),
        "last_activity": max((entry["last_activity"] for entry in working if entry["last_activity"]), default=None),
        "active_claims": claims[:MAX_AGGREGATE_CLAIMS],
        "active_claims_omitted": max(0, len(claims) - MAX_AGGREGATE_CLAIMS),
        "controller_ids": sorted(entry["controller_id"] for entry in working),
        "workers": sum(entry["workers"] for entry in working if type(entry["workers"]) is int),
        "active_workers": len(claims),
        "runner_calls": calls if type(calls) is int else None,
        "campaign": campaign,
        "controllers": listed,
    })
    if len(entries) > len(listed):
        view["controllers_omitted"] = len(entries) - len(listed)
    return view, _bounded_health_warnings(warnings)


__all__ = (
    "MAX_HEALTH_WARNINGS",
    "activity",
    "completions",
    "controller_view",
    "results",
    "task_counts",
)
