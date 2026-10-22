"""Show the span progress of the work in flight, kept apart from controller occupancy."""

from dataclasses import dataclass
from typing import Any, Mapping

from kaizen_components.language_text import word
from .controller_bounds import ACTIVE_CONTROLLER_STATUSES


SPAN_TEXT = {
    "unavailable": "Span progress unavailable - no recorded span total",
    "invalid": "Span progress unavailable - invalid recorded counts",
    "current": "Current work: {done} / {total} spans processed",
    "pending": "page acceptance pending",
    "label": word('runtime.reprose_engine.monitor.answer.work_span_progress'),
    "bar_label": "Processed spans",
    "bar_format": "%v / %m spans processed",
    "description": (
        word('runtime.reprose_engine.monitor.answer.runner_published_span_progress')
    ),
}


@dataclass(frozen=True, slots=True)
class SpanProgress:
    text: str = SPAN_TEXT["unavailable"]
    maximum: int = 1
    value: int = 0
    known: bool = False
    detail: str = SPAN_TEXT["description"]


def span_progress(observed: Mapping[str, Any]) -> SpanProgress:
    """The spans the claimed tasks of live work have processed, or unavailable when no claim records a total.

    A task's recorded progress leaves its row when the task finishes or returns to ready, so only work in flight
    has span progress, and a page is never shown as accepted here.
    """

    if observed.get("status") not in ACTIVE_CONTROLLER_STATUSES:
        return SpanProgress()
    done, total = observed.get("spans_processed"), observed.get("spans_total")
    if total is None or (type(total) is int and total == 0):
        return SpanProgress()
    if (type(done) is not int or type(total) is not int
            or not 0 <= done <= total or not 0 < total <= 2_147_483_647):
        return SpanProgress(text=SPAN_TEXT["invalid"])
    text = SPAN_TEXT["current"].format(done=done, total=total) + " - " + SPAN_TEXT["pending"]
    context = " | ".join(
        str(observed[key]) for key in ("current_rel", "controller_id", "last_activity") if observed.get(key)
    )
    return SpanProgress(text, total, done, True, f"{context}\n{SPAN_TEXT['description']}")
