"""Convert Reprose snapshots into a bounded, toolkit-neutral monitor presentation."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any
from typing import Mapping
from kaizen_components.paths import shown_path
from kaizen_components.json_text import json_text
from ..settings import EngineSettings
from .monitor_outcome_records import DisplayRow
from .monitor_outcome_records import _text
from .monitor_outcomes import last_controller
from .monitor_outcomes import outcome_rows
from .monitor_outcomes import controller_status_kind
from .monitor_spans import span_progress
from .monitor_text import bounded_display_text
from .monitor_projection_rows import (
    AIControllerView,
    ControlAvailability,
    MAX_AI_BADGE_CONTROLLERS,
    MAX_AI_DETAIL_CONTROLLERS,
    MONITOR_TEXT,
    Presentation,
    _age_text,
    _ai_status,
    _completion_rows,
    _diagnostics,
    _event_lines,
    control_availability,
    controller_activity,
    display_state,
    status_kind,
)


def ai_controller_view(
    observed: Mapping[str, Any], engine: EngineSettings, *, current: bool = True,
) -> AIControllerView:
    """Show bounded per-controller AI readiness separately from scheduler occupancy."""

    identifiers = observed.get("controller_ids")
    identifiers = (
        list(dict.fromkeys(item for item in identifiers if isinstance(item, str)))
        if isinstance(identifiers, list) else []
    )
    listed = observed.get("controllers")
    rows = listed if isinstance(listed, list) else []
    by_id = {row.get("controller_id"): row for row in rows
             if isinstance(row, Mapping) and isinstance(row.get("controller_id"), str)}
    entries, details, statuses = [], [], []
    for identifier in identifiers[:MAX_AI_DETAIL_CONTROLLERS]:
        row = by_id.get(identifier, {})
        ai = row.get("ai_controller")
        ai = ai if isinstance(ai, Mapping) else {}
        effective = row.get("effective_settings")
        effective = effective if isinstance(effective, Mapping) else {}
        provider = ai.get("provider") or effective.get("provider")
        model = ai.get("model") or effective.get("controller_model")
        effort = ai.get("effort") or effective.get("controller_effort")
        status, reason = _ai_status(row, ai) if current else ("unavailable", MONITOR_TEXT["ai_unverified"])
        if (not isinstance(provider, str) or provider not in {"codex", "claude"}
                or not isinstance(model, str) or not model.strip()):
            status, reason = "unavailable", MONITOR_TEXT["ai_missing"]
        entry = MONITOR_TEXT["ai_entry"].format(
            provider=_text(provider), model=_text(model), effort=_text(effort), controller_id=_text(identifier),
            status=MONITOR_TEXT["ai_" + ("unavailable_state" if status == "unavailable" else status)],
        )
        entries.append(entry)
        statuses.append(status)
        details.append(entry + ("\n" + reason if reason else ""))
        if effective.get("content_catalog_sha256"):
            details[-1] += "\n" + MONITOR_TEXT["content_catalog"].format(
                profile=_text(effective.get("content_profile")), digest=_text(effective["content_catalog_sha256"]),
            )
            command = _text(effective.get("content_explain_command"), "")
            if command:
                rel = row.get("current_rel")
                if isinstance(rel, str):
                    command = command.replace("<manifest-relative-path>", '"' + rel + '"')
                details[-1] += "\n" + command
    if not entries:
        configured = [MONITOR_TEXT["ai_configured_entry"].format(
            provider=name, model=_text(selected.controller_model), effort=_text(selected.controller_effort),
        ) for name in ("codex", "claude") if (selected := engine.provider(name)).enabled]
        configured_text = MONITOR_TEXT["ai_configured"].format(controllers="; ".join(configured))
        text = MONITOR_TEXT["ai_unavailable"] + (". " + configured_text if configured else "")
        return AIControllerView(bounded_display_text(text, 2048), MONITOR_TEXT["ai_none"], "warning")
    shown = entries[:MAX_AI_BADGE_CONTROLLERS]
    if len(identifiers) > len(shown):
        shown.append(MONITOR_TEXT["ai_more"].format(count=len(identifiers) - len(shown)))
    if len(identifiers) > len(details):
        details.append(MONITOR_TEXT["ai_more"].format(count=len(identifiers) - len(details)))
    kind = "warning" if "unavailable" in statuses else "accent" if any(
        status in {"working", "starting"} for status in statuses
    ) else "success"
    detail = "\n\n".join(details)
    if len(detail) > 16384:
        detail = bounded_display_text(detail, 16384)
    return AIControllerView(
        bounded_display_text(MONITOR_TEXT["ai_heading"].format(controllers="; ".join(shown)), 2048),
        detail, kind,
    )


def build_presentation(
    snapshot: Any,
    action_state: Mapping[str, Any],
    *,
    root_text: str,
    now: datetime | None = None,
) -> Presentation:
    """Build the complete bounded display for one successful reader/controller sample."""

    observed = display_state(snapshot, action_state)
    errors = tuple(map(str, getattr(snapshot, "errors", ())))
    warnings = tuple(map(str, getattr(snapshot, "warnings", ())))
    read_ok = not errors
    data_status = "read-error" if errors else "warning" if warnings else "ok"
    status = str(observed.get("status") or "monitor-only")
    activity = controller_activity(
        observed, fallback_file=None if observed.get("controller_ids") else snapshot.current_file,
    )
    claims, active_claim_count = activity.claims, activity.claim_count
    last_activity = observed.get("last_activity") or snapshot.last_activity
    current_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    outcomes, outcome_count, attention_count = outcome_rows(snapshot)
    count_items = [
        f"{key} {value}" for key, value in sorted(snapshot.counts.items())
    ]
    counts = ", ".join(count_items[:12]) or "-"
    if len(count_items) > 12:
        counts += f" (+{len(count_items) - 12} more in Diagnostics)"
    controller_status, controller_id = last_controller(observed) if read_ok else ("", "")
    shard = "all" if getattr(snapshot, "shard", None) is None else str(snapshot.shard)
    # The database's name leads, with the ID beside it, as the campaign picker shows a campaign.
    identity = snapshot.campaign_id or "Uninitialized campaign"
    name = getattr(snapshot, "campaign_name", "")
    folder = shown_path(Path(root_text))
    return Presentation(
        status=status,
        status_kind=status_kind(status),
        data_status=data_status,
        data_kind="danger" if errors else "warning" if warnings else "muted",
        last_controller_status=controller_status,
        last_controller_id=controller_id,
        last_controller_kind=controller_status_kind(controller_status),
        subtitle=f"{name} ({identity}) | {folder}" if name else f"{identity} | {folder}",
        progress_text=f"Recorded completions {snapshot.completed} of {snapshot.total}",
        progress_maximum=max(snapshot.total, 1),
        progress_value=min(snapshot.completed, max(snapshot.total, 1)),
        metrics=(
            f"{snapshot.completed} / {snapshot.total}",
            str(snapshot.remaining),
            *activity.metrics,
            f"{_text(getattr(snapshot, 'stage', None))} / {shard}",
        ),
        current_file=activity.current_file,
        phase_text=f"Phase: {_text(observed.get('phase') or snapshot.phase)}",
        spans=span_progress(observed),
        activity_text=f"Last activity: {_text(last_activity)}",
        counts_text=f"Task counts: {counts}",
        freshness_text=_age_text(last_activity, current_now),
        active_claim_count=active_claim_count,
        claims_truncated=max(0, active_claim_count - len(claims)),
        outcome_count=outcome_count,
        outcomes_truncated=max(0, outcome_count - len(outcomes)),
        claims=claims,
        completions=_completion_rows(snapshot),
        outcomes=outcomes,
        event_lines=_event_lines(snapshot, observed),
        diagnostics=_diagnostics(
            snapshot,
            observed,
            active_claim_count=active_claim_count,
            presented_claim_count=len(claims),
            outcome_count=outcome_count,
            presented_outcome_count=len(outcomes),
        ),
        attention_count=attention_count,
        read_ok=read_ok,
    )


def settings_text(
    engine: EngineSettings, observed: Mapping[str, Any], monitor: Mapping[str, Any]
) -> str:
    """Distinguish configured defaults from the settings controllers recorded on their rows."""

    listed = observed.get("controllers")
    controllers = listed if isinstance(listed, list) else [observed]
    effective = [
        {"controller_id": state.get("controller_id"), "shard": state.get("shard"),
         "settings": dict(state["effective_settings"])}
        for state in controllers
        if isinstance(state, Mapping) and isinstance(state.get("effective_settings"), Mapping)
        and state["effective_settings"]
    ]
    return "\n\n".join((
        MONITOR_TEXT["monitor"] + "\n" + json_text(dict(monitor), indent=2),
        MONITOR_TEXT["effective"] + "\n" + (
            json_text(effective, indent=2) if effective else MONITOR_TEXT["unobserved"]
        ),
        MONITOR_TEXT["configured"] + "\n" + json_text(asdict(engine), indent=2),
    ))


__all__ = (
    "ControlAvailability",
    "DisplayRow",
    "Presentation",
    "MONITOR_TEXT",
    "build_presentation",
    "control_availability",
    "display_state",
    "status_kind",
    "settings_text",
)
