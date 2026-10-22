"""Report what a campaign's controllers did, from the rows they wrote to the campaign database as work landed.

Controllers and the claims each made and finished, how controllers ended, per-file results, finding codes, files
that keep failing, runner errors, cost per accepted file, AI controller calls and their cost, task states, and
whatever is live right now, read from the campaign's controller, event, call and task rows. The report covers the
whole campaign the root belongs to, every shard of it, and reading it writes nothing.

    python -m kaizen_components.reprose_engine.analysis.controller_report --campaign-root <dir>
        [--since <iso-utc>] [--json]
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
from collections import Counter
from collections import defaultdict
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any
from typing import Mapping
from typing import Sequence

from kaizen_components.paths import shown_error, shown_path
from .. import campaign_layout
from .. import campaign_root
from .. import settings
from ..database import controllers as controller_rows
from ..database import records
from ..database.connection import DatabaseError
from ..database.status import campaign_status
from ..monitor.progress_summaries import RESULT_OUTCOMES
from ..serialization import canonical_bytes

SCHEMA_VERSION = 1
REPEAT_LIMIT = 25
# The most events one report reads, newest first; a report that reaches it says so.
MAX_REPORT_EVENTS = 1_000_000
# Outcomes that carry a verdict on the file itself, as opposed to a release or a lapsed lease.
VERDICT_OUTCOMES = ("completed", "rejected", "set-aside")
# A verifier or prelint finding names its span, then its code, then the detail. A transport failure has no such
# shape, and reading one as though it did invents codes that never existed.
_CODE_SHAPE = re.compile(r"^[^:]+:([A-Z][A-Z0-9_]{2,63}):")


class ReportError(ValueError):
    """The campaign database holds no campaign for the root."""


def _finding_code(finding: str) -> str | None:
    """Return the code a finding carries, or None when the line is not a finding at all."""

    match = _CODE_SHAPE.match(finding)
    return match.group(1) if match else None


def _epoch(stamp: str | None) -> float | None:
    """The UTC seconds an ISO-8601 time names, or None without one. A time without a zone is UTC."""

    if stamp is None:
        return None
    moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def _stamp(seconds: Any) -> str | None:
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool):
        return None
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _number(row: Mapping[str, Any], key: str) -> float | None:
    value = row.get(key)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _detail(row: Mapping[str, Any]) -> Mapping[str, Any]:
    detail = row.get("detail")
    return detail if isinstance(detail, Mapping) else {}


def _subject(detail: Mapping[str, Any]) -> str:
    """A result's file for an author task, else its kind and subject."""

    kind, subject = detail.get("kind"), str(detail.get("subject"))
    return subject if kind == "author" else f"{kind}: {subject}"


def read_rows(
    campaign_id: str, *, since: float | None = None, database: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    """Return the campaign's result and controller-end events oldest first, its calls, and whether the event read
    reached its bound. With ``since`` only the events and calls from then on are kept."""

    events = records.recent_events(campaign_id, kinds=(*RESULT_OUTCOMES, "controller-ended"),
                                   limit=MAX_REPORT_EVENTS, path=database)
    limit_reached = len(events) >= MAX_REPORT_EVENTS
    calls = records.calls(campaign_id, path=database)
    if since is not None:
        events = [event for event in events if event["at"] >= since]
        calls = [call for call in calls if call["started_at"] >= since]
    return events[::-1], calls, limit_reached


def summarise_controllers(
    rows: Sequence[Mapping[str, Any]], events: Sequence[Mapping[str, Any]], *, since: float | None = None,
) -> list[dict[str, Any]]:
    """One entry per controller row, oldest start first: its shard, workers and end, and the claims its workers made
    and finished. Every claim ends in one result event, so the events count both. With ``since`` a controller that
    ended earlier is left out."""

    claimed: Counter[str] = Counter()
    completed: Counter[str] = Counter()
    for event in events:
        controller_id = event.get("controller_id")
        if event.get("kind") in RESULT_OUTCOMES and isinstance(controller_id, str):
            claimed[controller_id] += 1
            completed[controller_id] += int(event.get("kind") == "task-done")
    kept = [row for row in rows if since is None or row.get("ended_at") is None or row["ended_at"] >= since]
    return [
        {
            "controller_id": row["controller_id"], "harness": row.get("harness"), "shard": row.get("shard"),
            "workers": row.get("workers"), "started": _stamp(row.get("started_at")),
            "ended": _stamp(row.get("ended_at")), "stop_reason": row.get("stop_reason"),
            "claimed": claimed[row["controller_id"]], "completed": completed[row["controller_id"]],
        }
        for row in sorted(kept, key=lambda row: (row.get("started_at") or 0.0, str(row["controller_id"])))
    ]


def summarise_ends(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """How many controllers ended, by stop reason."""

    reasons = Counter(str(_detail(event).get("stop_reason")) for event in events
                      if event.get("kind") == "controller-ended")
    return {"count": sum(reasons.values()), "by_stop_reason": dict(sorted(reasons.items()))}


def summarise_results(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Per-file results: outcomes, the share the verifier accepted, finding codes, files that keep failing, and the
    tasks each worker finished. A release or a lapsed lease says nothing about the file, so only rejections and
    set-asides count as failures."""

    outcomes: Counter[str] = Counter()
    kinds: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    subject_codes: dict[str, Counter[str]] = defaultdict(Counter)
    per_worker: Counter[str] = Counter()
    for event in events:
        outcome = RESULT_OUTCOMES.get(str(event.get("kind")))
        if outcome is None:
            continue
        detail = _detail(event)
        outcomes[outcome] += 1
        kinds[str(detail.get("kind"))] += 1
        subject = _subject(detail)
        per_worker[str(detail.get("holder"))] += 1 if outcome == "completed" else 0
        rejection = detail.get("rejection")
        findings = rejection.get("findings") if isinstance(rejection, Mapping) else None
        for finding in findings if isinstance(findings, list) else ():
            code = _finding_code(str(finding))
            if code:
                codes[code] += 1
                subject_codes[subject][code] += 1
        if outcome in ("rejected", "set-aside"):
            failures[subject] += 1
    repeats = [
        {"rel": subject, "failures": count, "codes": dict(subject_codes[subject].most_common(5))}
        for subject, count in failures.most_common(REPEAT_LIMIT)
        if count >= 2
    ]
    judged = sum(outcomes[outcome] for outcome in VERDICT_OUTCOMES)
    return {
        "results": sum(outcomes.values()),
        "by_outcome": dict(sorted(outcomes.items())),
        "by_kind": dict(sorted(kinds.items())),
        "acceptance": round(outcomes["completed"] / judged, 4) if judged else None,
        "finding_codes": dict(codes.most_common()),
        "repeat_failures": repeats,
        "completed_by_worker": dict(sorted(per_worker.items())),
    }


def _tokens(calls: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    tokens: Counter[str] = Counter()
    for call in calls:
        for key in records.TOKENS:
            tokens[key] += int(_number(call, key) or 0)
    return dict(tokens)


def _errors(calls: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    errors = Counter(" ".join(str(_detail(call).get("error") or "").split())[:160] for call in calls
                     if _detail(call).get("error"))
    return dict(errors.most_common(10))


def summarise_usage(calls: Sequence[Mapping[str, Any]], *, accepted: int) -> dict[str, Any]:
    """Summarise the runner calls: outcomes, repair rounds, time, tokens, cost and errors."""

    seconds = [value for value in (_number(call, "seconds") for call in calls) if value is not None]
    cost = sum(_number(call, "cost") or 0.0 for call in calls)
    return {
        "calls": len(calls),
        "by_outcome": dict(sorted(Counter(str(call.get("outcome")) for call in calls).items())),
        "repair_rounds": dict(sorted(Counter(str(_detail(call).get("repair_rounds")) for call in calls).items())),
        "seconds": {
            "mean": round(statistics.mean(seconds), 1) if seconds else None,
            "median": round(statistics.median(seconds), 1) if seconds else None,
            "max": round(max(seconds), 1) if seconds else None,
        },
        "tokens": _tokens(calls),
        "cost_usd_at_api_pricing": round(cost, 4),
        "cost_per_accepted_file": round(cost / accepted, 4) if accepted else None,
        "errors": _errors(calls),
    }


def summarise_controller_usage(calls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarise the AI controller's own calls, the call rows with role supervisor."""

    seconds = [value for value in (_number(call, "seconds") for call in calls) if value is not None]
    return {
        "calls": len(calls),
        "by_stage": dict(sorted(Counter(str(_detail(call).get("stage")) for call in calls).items())),
        "by_action": dict(sorted(Counter(str(_detail(call).get("action")) for call in calls).items())),
        "seconds": {
            "total": round(sum(seconds), 1),
            "mean": round(statistics.mean(seconds), 1) if seconds else None,
            "max": round(max(seconds), 1) if seconds else None,
        },
        "tokens": _tokens(calls),
        "cost_usd_at_api_pricing": round(sum(_number(call, "cost") or 0.0 for call in calls), 4),
        "errors": _errors(calls),
    }


def live_state(status: Mapping[str, Any], *, database: Path | None = None) -> dict[str, Any]:
    """The campaign's controllers that have not ended, and the worker budget every live controller of the database
    shares."""

    controllers = [
        {
            "controller_id": row["controller_id"], "live": row["live"], "state": row["state"], "shard": row["shard"],
            "workers": row["workers"], "stop_requested": row["stop_requested"],
            "last_activity": _stamp(row["heartbeat_at"]), "active_claims": len(row["held"]),
        }
        for row in status["controllers"]
        if row["state"] != "ended"
    ]
    held = sum(row["workers"] for row in controller_rows.live(path=database))
    return {"controllers": controllers,
            "worker_budget": {"budget": settings.load_settings().max_total_workers, "held": held}}


def report(root: Path, *, since: str | None = None, database: Path | None = None) -> dict[str, Any]:
    """Report the campaign whose work folder, or one of whose shard folders, is ``root``."""

    campaign_id = campaign_layout.campaign_id(root)
    status = campaign_status(campaign_id, path=database)
    if status is None:
        raise ReportError(f"campaign {campaign_id} is not registered in the campaign database")
    events, calls, limit_reached = read_rows(campaign_id, since=_epoch(since), database=database)
    accepted = sum(1 for event in events
                   if event.get("kind") == "task-done" and _detail(event).get("kind") == "author")
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-controller-report",
        "campaign_id": campaign_id,
        "campaign_root": shown_path(root),
        "since": since,
        "events_limit_reached": limit_reached,
        "controllers": summarise_controllers(status["controllers"], events, since=_epoch(since)),
        "ends": summarise_ends(events),
        "results": summarise_results(events),
        "usage": summarise_usage([call for call in calls if call.get("role") == "runner"], accepted=accepted),
        "controller_usage": summarise_controller_usage([call for call in calls if call.get("role") == "supervisor"]),
        "tasks": status["tasks"],
        "live": live_state(status, database=database),
    }


def render_text(value: Mapping[str, Any]) -> str:
    lines = [f"campaign {value['campaign_id']} at {value['campaign_root']}"
             + (f" since {value['since']}" if value.get("since") else "")]
    if value.get("events_limit_reached"):
        lines.append(f"  only the newest {MAX_REPORT_EVENTS} events were read")
    for controller in value["controllers"]:
        lines.append(
            f"  controller {controller['controller_id']}: shard {controller['shard']}, "
            f"workers {controller['workers']}, claimed {controller['claimed']}, completed {controller['completed']}, "
            f"ended {controller.get('ended') or '-'} ({controller.get('stop_reason') or 'running'})"
        )
    ends = value["ends"]
    lines.append(f"controller ends {ends['count']}: {ends['by_stop_reason']}")
    results = value["results"]
    lines.append(f"results {results['results']}: {results['by_outcome']}, acceptance {results['acceptance']}")
    if results["finding_codes"]:
        lines.append("  finding codes: " + ", ".join(f"{k} {v}" for k, v in results["finding_codes"].items()))
    for row in results["repeat_failures"][:10]:
        lines.append(f"  repeat failure x{row['failures']} {row['rel']} {row['codes']}")
    usage = value["usage"]
    lines.append(
        f"runner calls {usage['calls']}: {usage['by_outcome']}, repair rounds {usage['repair_rounds']}, "
        f"seconds {usage['seconds']}, cost ${usage['cost_usd_at_api_pricing']} "
        f"(per accepted {usage['cost_per_accepted_file']})"
    )
    for text, count in usage["errors"].items():
        lines.append(f"  error x{count}: {text}")
    controller = value["controller_usage"]
    lines.append(
        f"AI controller calls {controller['calls']}: stages {controller['by_stage']}, "
        f"actions {controller['by_action']}, seconds {controller['seconds']}, "
        f"cost ${controller['cost_usd_at_api_pricing']}; total cost "
        f"${round(usage['cost_usd_at_api_pricing'] + controller['cost_usd_at_api_pricing'], 4)}"
    )
    for text, count in controller["errors"].items():
        lines.append(f"  AI controller error x{count}: {text}")
    lines.append(f"tasks {value['tasks']['by_state']}")
    live = value["live"]
    for controller in live["controllers"]:
        lines.append(
            f"  controller {controller['controller_id']}: {'live' if controller['live'] else 'stale'} "
            f"{controller['state']}{', stop requested' if controller['stop_requested'] else ''}, "
            f"active {controller['active_claims']} at {controller['last_activity']}"
        )
    budget = live["worker_budget"]
    lines.append(f"worker budget: {budget['held']} of {budget['budget']} held")
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reprose-controller-report", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--campaign-root", type=Path, default=None)
    parser.add_argument("--since", default=None, help="ISO-8601 UTC lower bound on event and call times")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        _epoch(args.since)
    except ValueError:
        sys.stderr.write(f"reprose-controller-report: --since {args.since!r} is not an ISO-8601 time\n")
        return 2
    try:
        root = Path(args.campaign_root).resolve() if args.campaign_root else campaign_root.campaign_root()
        value = report(root, since=args.since)
    except (
        campaign_root.CampaignRootError, campaign_layout.CampaignLayoutError, DatabaseError, ReportError,
    ) as exc:
        sys.stderr.write(f"reprose-controller-report: {shown_error(exc)}\n")
        return 3
    if args.json:
        sys.stdout.write(canonical_bytes(value, ascii_only=False, indent=2, newline=True).decode("utf-8"))
    else:
        sys.stdout.write(render_text(value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
