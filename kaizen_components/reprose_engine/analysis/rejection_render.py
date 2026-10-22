"""Render bounded, control-safe rejection replay diagnostics."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from kaizen_components.json_text import json_text
from .rejection_text import text as replay_text

ITEM_LIMIT = 20
TEXT_LIMIT = 480


def _safe(value: Any, *, limit: int = TEXT_LIMIT) -> str:
    text = str(value)
    cleaned = "".join(
        character if character.isprintable() else " " for character in text
    )
    cleaned = " ".join(cleaned.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3] + "..."


def _rows(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return []
    return [row for row in value if isinstance(row, Mapping)]


def _append_bounded(
    lines: list[str],
    label: str,
    rows: Sequence[Mapping[str, Any]],
    render: Callable[[Mapping[str, Any]], str],
) -> None:
    for row in rows[:ITEM_LIMIT]:
        lines.append("  " + _safe(render(row)))
    omitted = len(rows) - ITEM_LIMIT
    if omitted > 0:
        lines.append(f"  ... {omitted} additional {label} omitted")


def _append_counts(lines: list[str], label: str, value: Any) -> None:
    if not isinstance(value, Mapping) or not value:
        return
    entries = list(value.items())
    rendered = ", ".join(
        f"{_safe(key)} {_safe(count)}" for key, count in entries[:ITEM_LIMIT]
    )
    omitted = len(entries) - ITEM_LIMIT
    suffix = f", ... {omitted} additional codes omitted" if omitted > 0 else ""
    lines.append(f"  {label}: {rendered}{suffix}")


def _tool_pair(row: Mapping[str, Any]) -> str:
    return json_text(row.get("recorded_tool_hashes", {}), sort_keys=True)


def _task(row: Mapping[str, Any]) -> str:
    """The finished task an accepted-replay row read, as the text that follows its evidence source."""

    return f" task {row['task_id']}" if row.get("task_id") is not None else ""


def _accepted_error(row: Mapping[str, Any]) -> str:
    codes = row.get("prelint", ())
    prelint = f"; prelint {', '.join(str(code) for code in codes)}" if codes else ""
    return (
        f"ACCEPTED ERROR {row.get('rel', '')} [{row.get('evidence', '')}]"
        f"{_task(row)}: {row.get('error', '')}{prelint}"
    )


def render_text(
    rejected: Mapping[str, Any],
    accepted: Mapping[str, Any] | None,
    authority: Mapping[str, Any] | None = None,
) -> str:
    """Return bounded human diagnostics without terminal-active input text."""

    lines: list[str] = []
    if authority is not None:
        configured = json_text(authority.get("configured_tool_hashes", {}), sort_keys=True)
        running = json_text(authority.get("running_tool_hashes", {}), sort_keys=True)
        lines.append(
            "tool hashes: configured "
            + _safe(configured)
            + ", running "
            + _safe(running)
            + f", drift {str(bool(authority.get('tool_hash_drift'))).lower()}"
        )
    lines.append(replay_text("coverage_summary", **{
        key: _safe(rejected.get(key, 0)) for key in (
            "records", "eligible", "replayed", "unreplayable", "errors", "would_accept",
            "comparison_unavailable", "unauthenticated_evidence",
        )
    }))
    lines.append(replay_text("evaluation_summary", **{
        key: _safe(rejected.get(key, 0)) for key in (
            "current_passed", "current_blocked", "recovered", "unreplayable", "errors",
        )
    }))
    lines.append(replay_text("baseline_summary", comparison_unavailable=_safe(
        rejected.get("comparison_unavailable", 0))))
    for label in (
        "still_by_code", "detail_changed_by_code", "cleared_by_code", "new_by_code",
        "unclassified_current_by_code", "unclassified_downstream_by_code",
    ):
        _append_counts(lines, label.replace("_by_code", ""), rejected.get(label))

    record_issues = _rows(rejected.get("record_issues"))
    _append_bounded(
        lines,
        "record issues",
        record_issues,
        lambda row: f"RECORD ISSUE {row.get('record_path', '')}: {row.get('error', '')}",
    )
    rejected_rows = _rows(rejected.get("rows"))
    _append_bounded(
        lines, replay_text("recovered_group"),
        [row for row in rejected_rows if row.get("replay_status") == "recovered"],
        lambda row: replay_text("recovered_row", rel=row.get("rel", ""),
                                status=row.get("current_verification_status", "error")),
    )
    replay_errors = [row for row in rejected_rows if row.get("error")
                     and row.get("replay_status") != "unreplayable"]
    _append_bounded(
        lines,
        "replay errors",
        replay_errors,
        lambda row: (
            f"REPLAY ERROR {row.get('rel', '')} [{row.get('record_path', '')}]: "
            f"{row.get('error', '')}"
        ),
    )
    unreplayable = [row for row in rejected_rows if row.get("replay_status") == "unreplayable"]
    if unreplayable:
        lines.append(replay_text("unreplayable_heading"))
    _append_bounded(
        lines,
        replay_text("unreplayable_group"),
        unreplayable,
        lambda row: replay_text("unreplayable_row", rel=row.get("rel", ""),
                                record_path=row.get("record_path", ""),
                                reason=row.get("unreplayable_reason", ""), error=row.get("error", "")),
    )
    unauthenticated = [
        row for row in rejected_rows if row.get("authenticated_evidence") is False
    ]
    _append_bounded(
        lines,
        "unauthenticated records",
        unauthenticated,
        lambda row: (
            f"UNAUTHENTICATED {row.get('rel', '')}: "
            f"evidence {row.get('evidence_status', '')}, "
            f"tool status {row.get('tool_evidence_status', '')}, "
            f"recorded tools {_tool_pair(row)}"
        ),
    )

    if accepted is not None:
        regressions = _rows(accepted.get("regressed"))
        errors = _rows(accepted.get("errors"))
        skips = _rows(accepted.get("skipped"))
        fallbacks = _rows(accepted.get("attempt_fallbacks"))
        reconstructions = _rows(accepted.get("reconstructions"))
        mismatches = [
            row for row in reconstructions if row.get("candidate_digest_match") is False
        ]
        lines.append(
            f"accepted completions: candidates {_safe(accepted.get('candidates', 0))}, "
            f"eligible {_safe(accepted.get('eligible', 0))}, "
            f"not completed {_safe(accepted.get('not_completed', 0))}, "
            f"checked {_safe(accepted.get('checked', 0))}, "
            f"skipped {_safe(accepted.get('skipped_count', 0))}, "
            f"clean {_safe(accepted.get('clean', 0))}, regressed {len(regressions)}, "
            f"errors {len(errors)}, reconstruction digest mismatches {len(mismatches)}"
        )
        evidence = accepted.get("evidence_by_source", {})
        _append_counts(lines, "evidence", evidence)
        _append_bounded(
            lines,
            "regressions",
            regressions,
            lambda row: (
                f"REGRESSED {row.get('rel', '')}: "
                + ", ".join(
                    str(code)
                    for code in (*row.get("prelint", ()), *row.get("blocking", ()))
                )
            ),
        )
        _append_bounded(
            lines,
            "accepted errors",
            errors,
            _accepted_error,
        )
        _append_bounded(
            lines,
            "accepted skips",
            skips,
            lambda row: (
                f"SKIPPED {row.get('rel', '')} [{row.get('evidence', '')}] "
                f"{row.get('reason', '')}: {row.get('error', '')}"
            ),
        )
        _append_bounded(
            lines,
            "attempt fallbacks",
            fallbacks,
            lambda row: (
                f"ATTEMPT FALLBACK {row.get('rel', '')} "
                f"[{row.get('evidence', '')}]{_task(row)}: "
                f"{row.get('error', '')}"
            ),
        )
        _append_bounded(
            lines,
            "reconstruction digest mismatches",
            mismatches,
            lambda row: (
                f"RECONSTRUCTION DIGEST MISMATCH {row.get('rel', '')}: "
                f"record {row.get('record_candidate_sha256', '')}, "
                f"replayed {row.get('replayed_candidate_sha256', '')}"
            ),
        )
    return "\n".join(lines) + "\n"


__all__ = ("ITEM_LIMIT", "TEXT_LIMIT", "render_text")
