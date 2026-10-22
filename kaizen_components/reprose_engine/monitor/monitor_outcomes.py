"""Project a campaign's bounded file results and controller ends for the Reprose monitor."""

from __future__ import annotations

from typing import Any, Mapping

from .monitor_outcome_records import DisplayRow
from .monitor_outcome_records import MAX_PRESENTED_ROWS
from .monitor_outcome_records import _bounded_json
from .monitor_outcome_records import _flags
from .monitor_outcome_records import _needs_attention
from .monitor_outcome_records import _record_key
from .monitor_outcome_records import _text


# The stop reasons of a run that finished or reached its file limit, and of a stop someone or the budget asked for.
SUCCESS_ENDS = frozenset({"complete", "file-limit"})
WARNING_ENDS = frozenset({
    "controller-paused", "controller-stopped", "interrupted", "lane-budget", "set-aside", "stop-requested", "stopped",
})


def outcome_rows(snapshot: Any) -> tuple[tuple[DisplayRow, ...], int, int]:
    """Return read errors and data-health warnings, then the recent results newest first, with attention counts.

    An author file's result that needs attention carries the command that explains its content in its detail.
    """

    synthetic: list[dict[str, Any]] = [
        {"event": "read-error", "outcome": "read-error", "error": str(error)}
        for error in getattr(snapshot, "errors", ())
    ]
    synthetic.extend(
        {"event": "data-health-warning", "outcome": "data-warning", "error": str(warning)}
        for warning in getattr(snapshot, "warnings", ())
    )
    tagged: list[tuple[dict[str, Any], str, int]] = [
        (record, "synthetic", index) for index, record in enumerate(synthetic)
    ]
    tagged.extend(
        (dict(record), "result", index)
        for index, record in enumerate(getattr(snapshot, "recent_results", ()))
        if isinstance(record, Mapping)
    )
    rows: list[DisplayRow] = []
    attention_count = 0
    occurrences: dict[tuple[str, str], int] = {}
    for record, source, source_index in tagged:
        outcome = _text(record.get("outcome"), "unknown")
        attention = _needs_attention(outcome, record)
        attention_count += int(attention)
        if len(rows) < MAX_PRESENTED_ROWS:
            digest = _record_key(record)
            occurrence_key = (source, digest)
            ordinal = occurrences.get(occurrence_key, 0)
            occurrences[occurrence_key] = ordinal + 1
            identity = (
                f"synthetic:{digest}:{source_index}"
                if source == "synthetic"
                else f"{source}:{digest}:{ordinal}"
            )
            shown = record
            root, rel = record.get("campaign_root"), record.get("rel")
            if attention and record.get("kind") == "author" and isinstance(root, str) and isinstance(rel, str):
                shown = {**record, "explain_content_command": (
                    f'kaizen.py manage engines reprose --explain_content "{root}" '
                    f'--rel "{rel}" --output_json'
                )}
            rows.append(DisplayRow(
                key=identity,
                cells=(
                    _text(record.get("at")),
                    _text(record.get("worker") or record.get("controller_id")),
                    _text(rel),
                    outcome,
                    _text(record.get("attempt_count")),
                    _flags(record),
                ),
                detail=_bounded_json(shown),
                attention=attention,
            ))
    return tuple(rows), len(tagged), attention_count


def last_controller(state: Mapping[str, Any]) -> tuple[str, str]:
    """Return the newest ended controller's stop reason and ID, or empty text when no listed controller ended."""

    controllers = state.get("controllers")
    ended = [
        item for item in (controllers if isinstance(controllers, list) else ())
        if isinstance(item, Mapping) and item.get("status") == "ended" and isinstance(item.get("ended_at"), str)
    ]
    if not ended:
        return "", ""
    newest = max(ended, key=lambda item: item["ended_at"])
    return _text(newest.get("stop_reason"), "ended"), _text(newest.get("controller_id"), "")


def controller_status_kind(reason: str) -> str:
    """Classify the stop reasons a controller row ends with, independently of controller statuses."""

    folded = reason.casefold()
    if folded in SUCCESS_ENDS:
        return "success"
    if folded in WARNING_ENDS:
        return "warning"
    return "danger" if folded else "muted"


__all__ = (
    "last_controller",
    "outcome_rows",
    "controller_status_kind",
)
