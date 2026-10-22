"""Normalize scheduler endings into bounded, truthful controller results, statuses and stop reasons.

A scheduler run ends with one of five stop reasons. Each names the controller's status after the run and the stop
reason a controller's row ends with: the join loop ends its row with it, and so does a direct controller's run.
"""

from __future__ import annotations

from typing import Any
from typing import Mapping

from kaizen_components.paths import shown_error
from .controller_files import _now

# How a scheduler run's stop reason names a controller's end.
RUN_ENDS = {
    "complete": "complete",
    "set-aside": "set-aside",
    "limit": "file-limit",
    "stopped": "stopped",
    "blocked": "blocked",
}
# Ends after which a worker may still hold a task, so returning it to ready counts as an environment failure.
UNCLEAN_ENDS = ("run-failed", "interrupted")


def recorded_result(value: Mapping[str, Any]) -> dict[str, Any]:
    """Stamp a terminal result once so later heartbeats cannot retime its evidence."""

    result = dict(value)
    result["recorded_at"] = _now()
    return result


def scheduler_failure_result(scheduler: Any, error: BaseException) -> dict[str, Any]:
    """Retain bounded terminal rows when a scheduler fails after recording results."""

    result: dict[str, Any] = {
        "outcome": "error",
        "error": str(error),
        "error_type": type(error).__name__,
    }
    try:
        recent_results = getattr(scheduler, "recent_results", None)
        rows = recent_results() if callable(recent_results) else None
    except Exception as evidence_error:
        result["result_evidence_error"] = shown_error(evidence_error)
    else:
        if isinstance(rows, list) and all(isinstance(row, Mapping) for row in rows):
            result["results"] = [dict(row) for row in rows]
    return recorded_result(result)


def scheduler_terminal_state(result: Mapping[str, Any]) -> tuple[str, str]:
    """Map one scheduler result to a truthful controller status and phase.

    The status names how the run ended, ``completed`` when the shard has no work left. A result without a known
    stop reason, or whose claims and completions cannot be true, needs recovery.
    """

    declared_reason = result.get("stop_reason")
    reason = declared_reason if isinstance(declared_reason, str) else ""
    claimed = result.get("claimed")
    completed = result.get("completed")
    if (
        reason not in RUN_ENDS
        or type(claimed) is not int
        or type(completed) is not int
        or not 0 <= completed <= claimed
    ):
        return "recovery-required", "scheduler/invalid-result"
    return ("completed" if reason == "complete" else RUN_ENDS[reason]), f"scheduler/{reason}"


def run_end(result: Mapping[str, Any]) -> str:
    """The stop reason a run's result ends its controller with: its named end, or ``run-failed``."""

    return RUN_ENDS.get(str(result.get("stop_reason")), "run-failed")


__all__ = (
    "RUN_ENDS",
    "UNCLEAN_ENDS",
    "recorded_result",
    "run_end",
    "scheduler_failure_result",
    "scheduler_terminal_state",
)
