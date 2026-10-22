"""The rows of the monitor presentation: the monitor text, the view dataclasses, display state and status kinds,
control availability, claim, completion and event rows, diagnostics, controller activity and the AI status."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Mapping
from typing import Sequence
from .monitor_outcome_records import DisplayRow
from .monitor_outcome_records import MAX_PRESENTED_ROWS
from .monitor_outcome_records import _bounded_json
from .monitor_outcome_records import _instant
from .monitor_outcome_records import _text
from .monitor_spans import SpanProgress


MONITOR_TEXT = {
    "content_catalog": "Content templates: {profile} / {digest}",
    "runner_calls": "Runner calls",
    "schedulers_workers": "Schedulers / workers",
    "schedulers_workers_description": (
        "Live schedulers / workers holding a task (allocated worker capacity); "
        "ended schedulers remain in history. AI controller status is shown separately."
    ),
    "settings_tab": "Settings",
    "settings_name": "Configured and effective Reprose settings",
    "configured": (
        "Configuration defaults captured at monitor startup (configuration.toml). "
        "New controllers resolve the current file."
    ),
    "effective": (
        "Observed controller settings, as each controller's row records them. Runner settings select provider "
        "calls; controller_model and controller_effort select the AI supervision calls. "
        "Current AI readiness is shown separately from configured defaults."
    ),
    "unobserved": "No observed controller has recorded its effective runner settings.",
    "monitor": "This monitor window",
    "unavailable_activity": "Unavailable",
    "last_known_progress": "Last known: {progress}",
    "current_work": "Current work: {work}",
    "current_phase": "Phase: {phase}",
    "current_activity": "Last activity: {activity}",
    "scheduler_status": "Scheduler: {status}",
    "scheduler_label": "Scheduler status",
    "scheduler_unavailable": "Scheduler: unavailable",
    "scheduler_snapshot_failed": "Scheduler snapshot failed; last shown: {status}",
    "scheduler_local": "Scheduler: {status} (local)",
    "scheduler_local_detail": "Campaign-wide state is unreadable; this is the local scheduler state.",
    "last_scheduler": "Last scheduler{controller}: {status}",
    "last_scheduler_label": "Last scheduler stop reason",
    "ai_label": "AI controller readiness",
    "ai_heading": "AI controllers: {controllers}",
    "ai_entry": "{provider} {model} ({effort}) [{controller_id}]: {status}",
    "ai_unavailable": "AI controllers: unavailable",
    "ai_configured": "Configured: {controllers}",
    "ai_configured_entry": "{provider} {model} ({effort})",
    "ai_none": "No current AI controller has been observed for this campaign.",
    "ai_unverified": "Current process identity or heartbeat is unavailable.",
    "ai_missing": "AI controller state was not recorded in the current observation.",
    "ai_unapplied": "Configured AI controller settings have not been applied.",
    "ai_inactive": "AI controller is not ready: {status}.",
    "ai_more": "+{count} more; see status details",
    "ai_working": "working",
    "ai_standby": "standby",
    "ai_starting": "starting",
    "ai_unavailable_state": "unavailable",
}


MAX_AI_BADGE_CONTROLLERS = 4
MAX_AI_DETAIL_CONTROLLERS = 32


@dataclass(frozen=True, slots=True)
class ControlAvailability:
    run: bool
    pause: bool
    resume: bool
    stop: bool
    switch_campaign: bool


@dataclass(frozen=True, slots=True)
class ControllerActivity:
    metrics: tuple[str, str, str]
    current_file: str
    claims: tuple[DisplayRow, ...]
    claim_count: int


@dataclass(frozen=True, slots=True)
class AIControllerView:
    text: str
    detail: str
    kind: str


@dataclass(frozen=True, slots=True)
class Presentation:
    status: str
    status_kind: str
    data_status: str
    data_kind: str
    last_controller_status: str
    last_controller_id: str
    last_controller_kind: str
    subtitle: str
    progress_text: str
    progress_maximum: int
    progress_value: int
    metrics: tuple[str, ...]
    current_file: str
    phase_text: str
    activity_text: str
    counts_text: str
    freshness_text: str
    active_claim_count: int
    claims_truncated: int
    outcome_count: int
    outcomes_truncated: int
    claims: tuple[DisplayRow, ...]
    completions: tuple[DisplayRow, ...]
    outcomes: tuple[DisplayRow, ...]
    event_lines: tuple[str, ...]
    diagnostics: str
    attention_count: int
    read_ok: bool
    spans: SpanProgress = SpanProgress()


def _age_text(value: Any, now: datetime) -> str:
    parsed = _instant(value)
    if parsed is None:
        return "activity time unavailable"
    seconds = max(0, int((now - parsed.astimezone(timezone.utc)).total_seconds()))
    if seconds < 5:
        return "last activity just now"
    if seconds < 60:
        return f"last activity {seconds}s ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"last activity {minutes}m ago"
    hours, minutes = divmod(minutes, 60)
    return f"last activity {hours}h {minutes}m ago"


def display_state(snapshot: Any, action_state: Mapping[str, Any]) -> dict[str, Any]:
    """Prefer the campaign-wide merged state; local state only authorizes controls."""

    merged = getattr(snapshot, "controller", None)
    return dict(merged) if isinstance(merged, Mapping) and merged else dict(action_state)


def status_kind(status: str) -> str:
    """Colour a controller status: the campaign view's and a local controller's alike."""

    folded = status.casefold()
    if folded in {"completed", "idle"}:
        return "success"
    if folded in {"running", "file-limit"}:
        return "accent"
    if folded in {"blocked", "read-error", "recovery-required", "stale"}:
        return "danger"
    if folded in {"draining", "set-aside", "stopped", "stopping", "unvalidated"}:
        return "warning"
    return "muted"


def control_availability(
    action_state: Mapping[str, Any], *, controllable: bool, read_ok: bool
) -> ControlAvailability:
    status = str(action_state.get("status") or "")
    claims = action_state.get("active_claims")
    active = (
        status in {"running", "draining", "stopping", "waiting"}
        or action_state.get("task_status") == "active"
        or bool(claims if isinstance(claims, list) else [])
    )
    allowed = controllable and read_ok
    safe_control = controllable
    launches = action_state.get("launch_allowed") is True
    validated = action_state.get("runner_validated") is True
    return ControlAvailability(
        run=allowed and validated and launches and not active,
        pause=safe_control and launches and status not in {"draining", "stopping"},
        resume=allowed and not launches and not active,
        stop=safe_control and active,
        switch_campaign=(not controllable) or (bool(action_state) and not active),
    )


def _claim_rows(state: Mapping[str, Any]) -> tuple[DisplayRow, ...]:
    claims = state.get("active_claims")
    rows: list[DisplayRow] = []
    for claim in claims if isinstance(claims, list) else ():
        if not isinstance(claim, Mapping):
            continue
        worker = _text(claim.get("worker_id"))
        rel = _text(claim.get("rel"))
        rows.append(
            DisplayRow(
                key="\0".join(
                    _text(claim.get(key), "")
                    for key in ("worker_id", "rel", "generation", "execution_id", "task_id")
                ),
                cells=(
                    worker,
                    rel,
                    _text(claim.get("phase") or claim.get("state")),
                    f"{claim.get('spans_processed', 0)}/{claim.get('spans_total', 0)}",
                    _text(claim.get("attempt_count"), "0"),
                ),
                detail=_bounded_json(claim),
            )
        )
    return tuple(rows[:MAX_PRESENTED_ROWS])


def _completion_rows(snapshot: Any) -> tuple[DisplayRow, ...]:
    """The recently finished files: when each finished, in local time, its path and the worker that finished it."""

    rows: list[DisplayRow] = []
    for item in getattr(snapshot, "recent_completions", ()):
        stamp = datetime.fromtimestamp(item.finished_at).strftime("%H:%M:%S")
        rows.append(
            DisplayRow(
                key=f"{item.rel}\0{item.worker}\0{item.finished_at!r}",
                cells=(stamp, item.rel, item.worker),
            )
        )
    return tuple(rows[:MAX_PRESENTED_ROWS])


def _event_lines(snapshot: Any, state: Mapping[str, Any]) -> tuple[str, ...]:
    events = state.get("recent_events")
    source: Sequence[Any] = events if isinstance(events, list) else snapshot.recent_events
    lines = []
    for event in source[-MAX_PRESENTED_ROWS:]:
        if not isinstance(event, Mapping):
            continue
        campaign = f" [{event['campaign']}]" if event.get("campaign") else ""
        lines.append(
            f"{_text(event.get('time'), '')}{campaign}  "
            f"{_text(event.get('type'), '')}: {_text(event.get('message'), '')}".strip()
        )
    return tuple(lines)


def _diagnostics(
    snapshot: Any,
    state: Mapping[str, Any],
    *,
    active_claim_count: int,
    presented_claim_count: int,
    outcome_count: int,
    presented_outcome_count: int,
) -> str:
    counts = getattr(snapshot, "counts", {})
    sections = [
        "Completion accounting\n"
        "Finished author tasks in the campaign database; final campaign "
        "validation is a separate operation.",
        "Task counts\n" + (_bounded_json(counts) if counts else "-"),
    ]
    controller = {
        key: value
        for key, value in state.items()
        if key not in {"active_claims", "recent_events", "last_result"}
    }
    sections.append("Controller\n" + _bounded_json(controller))
    if active_claim_count > presented_claim_count:
        sections.append(
            "Active-claim display\n"
            f"Showing {presented_claim_count} of {active_claim_count} active claims."
        )
    if outcome_count > presented_outcome_count:
        sections.append(
            "Outcome display\n"
            f"Showing {presented_outcome_count} of {outcome_count} recent outcomes."
        )
    sections.append("Calls by role\n" + _bounded_json(getattr(snapshot, "usage", None) or {}))
    warnings = tuple(getattr(snapshot, "warnings", ()))
    if warnings:
        sections.append("Data health\n" + "\n".join(map(str, warnings)))
    return "\n\n".join(sections)


def controller_activity(
    observed: Mapping[str, Any], *, fallback_file: str | None = None
) -> ControllerActivity:
    """Present current controller evidence independently of campaign completion reads."""

    claims = _claim_rows(observed)
    claim_source = observed.get("active_claims")
    active_claim_count = sum(
        isinstance(claim, Mapping)
        for claim in (claim_source if isinstance(claim_source, list) else ())
    )
    omitted_claims = observed.get("active_claims_omitted")
    if type(omitted_claims) is int and omitted_claims > 0:
        active_claim_count += omitted_claims
    active_rels = {
        claim_rel
        for claim in (
            claim_source if isinstance(claim_source, list) else ()
        )
        if isinstance(claim, Mapping)
        and type(claim_rel := claim.get("rel")) is str
        and claim_rel
    }
    if type(omitted_claims) is int and omitted_claims > 0:
        observed_count = len(active_rels)
        current_work = (
            f"at least {observed_count} files active; more claims omitted; see Work tab"
            if observed_count > 1
            else "active files include omitted claims; see Work tab"
        )
    elif len(active_rels) > 1:
        current_work = f"{len(active_rels)} files active; see Work tab"
    elif active_rels:
        current_work = next(iter(active_rels))
    else:
        current_work = _text(observed.get("current_rel") or fallback_file)
    calls = observed.get("runner_calls")
    calls_text = str(calls) if type(calls) is int and calls >= 0 else "Unavailable"
    identifiers = observed.get("controller_ids")
    controller_count = (
        len(identifiers) if isinstance(identifiers, list) else int(bool(observed.get("controller_id")))
    )
    workers = observed.get("workers")
    active_workers = observed.get("active_workers")
    active_text = (str(active_workers) if type(active_workers) is int and active_workers >= 0
                   else "Unavailable")
    scheduler_worker = f"{controller_count} / {active_text} ({_text(workers)} allocated)"
    return ControllerActivity(
        (str(active_claim_count), calls_text, scheduler_worker), current_work, claims, active_claim_count
    )


def _ai_status(row: Mapping[str, Any], ai: Mapping[str, Any]) -> tuple[str, str]:
    """Require reader-verified presence before displaying model readiness.

    A supervisor that has made no decision yet, and is working or not yet started, is admitting its controller, so it
    shows as starting.
    """

    if row.get("ai_controller_current") is not True:
        return "unavailable", MONITOR_TEXT["ai_unverified"]
    if not ai:
        return "unavailable", MONITOR_TEXT["ai_missing"]
    status = ai.get("status")
    status = status if isinstance(status, str) else "unknown"
    if ai.get("closed") is True:
        return "unavailable", MONITOR_TEXT["ai_inactive"].format(status="closed")
    decisions = ai.get("decision_count")
    if type(decisions) is int and decisions == 0 and status in {"working", "uninitialized"}:
        return "starting", _text(ai.get("reason"), "")
    if ai.get("settings_applied") is not True:
        return "unavailable", MONITOR_TEXT["ai_unapplied"]
    if status == "working":
        return "working", _text(ai.get("reason"), "")
    if status == "standby" and ai.get("last_action") == "continue":
        return "standby", _text(ai.get("reason"), "")
    reason = _text(ai.get("reason"), "")
    return "unavailable", MONITOR_TEXT["ai_inactive"].format(status=_text(status)) + (" " + reason if reason else "")
