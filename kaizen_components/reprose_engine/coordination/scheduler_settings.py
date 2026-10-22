"""Bounded scheduler settings and the claimed-task record a worker carries."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from typing import Any

from ..database.tasks import Task
from ..settings import load_settings, resolve_task_timeout, resolve_workers


MAX_RECENT_RESULTS = 200


# Environment outcomes across one controller's workers, with no verdict between them, that back the controller off.
# One failing file never stops a lone worker; six in a row with nothing verified in between says the runner, the
# provider or the host, not the files, is what is failing.
ENVIRONMENT_STREAK = 6
# How long a backed-off controller claims nothing while its in-flight files finish.
BACKOFF_SECONDS = 300.0
# Back-offs in a row, with no verdict between them, that end the run as blocked.
BACKOFF_LIMIT = 3
# How often a worker with nothing claimable asks again, since a claimed file elsewhere may come back.
IDLE_POLL_SECONDS = 10.0
# How long a worker waits after its runner failed to start before it asks again.
RESTART_PAUSE_SECONDS = 5.0


class SchedulerError(RuntimeError):
    """A scheduler transition could not be completed safely."""


class LeaseLost(SchedulerError):
    """The worker no longer holds its task, so its result is discarded and nothing is written."""


@dataclass(frozen=True, slots=True)
class SchedulerSettings:
    workers: int | None = None
    task_timeout: float | None = None
    lease_seconds: float | None = None

    def __post_init__(self) -> None:
        current = load_settings()
        workers = resolve_workers(None, self.workers, engine=current)
        timeout = resolve_task_timeout(self.task_timeout, engine=current)
        object.__setattr__(self, "workers", workers)
        object.__setattr__(self, "task_timeout", timeout)
        # A claimed task's lease runs the controller staleness bound from its controller's last heartbeat, so a
        # task returns to ready when, and only when, its controller stops counting as live.
        if self.lease_seconds is None:
            object.__setattr__(self, "lease_seconds", float(current.stale_seconds))


@dataclass(slots=True)
class ClaimedTask:
    """One worker's claimed task: its database row, its holder and the packet its runner works from."""

    rel: str
    record: Task
    holder: str
    worker_id: str
    packet: dict[str, Any]
    packet_sha256: str
    # The binding identity of this claim for the runner protocol, new for every claim.
    generation: str
    state: str = "claimed"
    attempt_count: int = 0
    spans_processed: int = 0
    execution_id: str | None = None
    task_id: str | None = None
    result_recorded: bool = False
    # Timing starts at the claim, not at the submission, because the wait for a worker is part
    # of what the lane cost and excluding it would flatter every measurement taken from it.
    claimed_at: float = 0.0
    # Counters the runner reports, summed across repair rounds so the lane's own total is what
    # survives rather than the last attempt's.
    usage: dict[str, int] = field(default_factory=dict)
    # The codes the runner's local checks refused within the claim, summed across its exchanges.
    inner_codes: dict[str, int] = field(default_factory=dict)
    # What the claim's pass decided about the file's units after a refused answer: flagged (pass one ends with the
    # units stored), repair (pass two answers its flagged units again) or set-aside (pass two is over), else None.
    unit_outcome: str | None = None
    # The unit counts the claim's result reports: accepted, flagged and set aside.
    unit_summary: dict[str, Any] = field(default_factory=dict)

    def row(self) -> dict[str, Any]:
        return {
            "worker_id": self.worker_id,
            "rel": self.rel,
            "task": self.record.task_id,
            "generation": self.generation,
            "execution_id": self.execution_id,
            "task_id": self.task_id,
            "phase": self.state,
            "spans_processed": self.spans_processed,
            "spans_total": len(self.packet["spans"]),
            "attempt_count": self.attempt_count,
            "state": self.state,
        }
