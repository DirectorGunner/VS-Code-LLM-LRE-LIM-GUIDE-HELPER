"""Run a campaign shard's workers continuously over the campaign database: a worker that finishes one file claims
the next at once."""

from __future__ import annotations

import threading
import time
from collections import deque
from hashlib import sha256
from pathlib import Path
from typing import Any
from typing import Callable
from typing import Mapping
from typing import Sequence
from uuid import uuid4

from kaizen_components.paths import shown_error
from .. import campaign_layout
from ..campaign import configuration, current_engine
from ..campaign import span_selection
from ..campaign import submission
from ..database import campaigns, tasks
from ..database import units
from ..database.connection import DatabaseError
from ..monitor import supervision_policy
from . import runner_cleanup
from . import unit_passes
from .claim_allocation import _canonical_bytes
from .runner_protocol import RunnerProtocolClient
from .scheduler_settings import (
    BACKOFF_LIMIT,
    BACKOFF_SECONDS,
    ClaimedTask,
    ENVIRONMENT_STREAK,
    IDLE_POLL_SECONDS,
    MAX_RECENT_RESULTS,
    RESTART_PAUSE_SECONDS,
    SchedulerError,
    SchedulerSettings,
)
from .scheduler_run import SchedulerRunPart
from .scheduler_teardown import SchedulerTeardown
from .task_execution import TaskExecution

# What a claim attempt can come back with besides a claimed task: nothing claimable right now, or a claim whose
# packet could not be built and whose task was set aside.
NOTHING = "nothing"
CLAIM_FAILED = "claim-failed"
# Outcomes that say something about the file, and so prove the runner and the host work.
VERDICTS = {"completed", "flagged", "rejected"}
# Outcomes that say nothing about the file: the runner, the provider, the host or the database failed.
ENVIRONMENTAL = {"environment", "lost", "runner-failed"}


def _step_kinds() -> tuple[str, ...]:
    """The conformance step kinds, imported only by a scheduler whose workers run steps."""

    from ..conformance.pipeline import STEP_KINDS
    return STEP_KINDS


class ReproseScheduler(SchedulerTeardown, TaskExecution, SchedulerRunPart):
    """Drive ``workers`` runner lanes over one campaign shard's tasks until no work is left, a stop lands, or the
    controller backs off too often.

    Each worker owns one runner process. It claims one task in one database transaction, works it, finishes it in
    another, and claims the next, so no worker waits on another worker's slow file and no controller waits on
    another controller. A dead runner is restarted by its own worker, and only its task returns to ready. Six
    environment failures in a row across the workers, with no verdict between them, stop claiming for five minutes
    while in-flight files finish, and three such back-offs in a row end the run.

    With a factory of model callers (``caller_factory``), every worker gets its own caller and also claims the
    campaign's conformance steps, which run in this process through ``conformance.pipeline``, so the run's work is
    left while a step is ready or claimed anywhere in the campaign: a step claimed elsewhere queues the steps that
    follow it when it finishes. A worker whose caller could not prove its provider stopped claims author tasks only.

    A run ends with a named ``stop_reason``: ``complete`` (every task of the shard is done or skipped),
    ``set-aside`` (nothing is left to claim, and files set aside after their second offer wait for the owner),
    ``limit`` (``max_files`` claims were made), ``stopped`` (``should_stop`` answered true or ``drain`` was called,
    and every in-flight file finished), or ``blocked`` (three back-offs in a row).
    """

    def __init__(
        self,
        root: Path,
        runner_command: Sequence[str],
        *,
        controller_id: str,
        settings: SchedulerSettings | None = None,
        on_event: Callable[[Mapping[str, Any]], None] | None = None,
        on_result: Callable[[Mapping[str, Any]], None] | None = None,
        client_factory: Callable[..., RunnerProtocolClient] = RunnerProtocolClient,
        runner_model: str | None = None,
        runner_effort: str | None = None,
        database: Path | None = None,
        caller_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.root = root.resolve(strict=True)
        self.campaign = current_engine.load(self.root, database=database)
        self.campaign_id = campaign_layout.campaign_id(self.root)
        self.shard = campaign_layout.shard_of(self.root)
        self.controller_id = controller_id
        tasks.holder_for(controller_id, 0)
        self.database = database
        campaign_row = campaigns.get(self.campaign_id, path=self.database)
        if caller_factory is not None and campaign_row is not None and campaign_row["stage"] != "authoring":
            from ..conformance.current_state import adjust
            adjust(self.campaign_id, path=self.database)
        self.runner_command = tuple(runner_command)
        self.runner_model = runner_model
        self.runner_effort = runner_effort
        self.settings = settings or SchedulerSettings()
        self.on_event = on_event
        self.on_result = on_result
        self.client_factory = client_factory
        self.caller_factory = caller_factory
        self._callers: dict[str, Any] = {}
        self._stop = threading.Event()
        self._drain = threading.Event()
        self._lock = threading.RLock()
        self._claim_lock = threading.Lock()
        self._active: dict[str, ClaimedTask] = {}
        self._clients: dict[str, RunnerProtocolClient] = {}
        self._threads: list[threading.Thread] = []
        self._recent: deque[dict[str, Any]] = deque(maxlen=MAX_RECENT_RESULTS)
        self._stranded: list[ClaimedTask] = []
        self._started = False
        self._limit: int | None = None
        self._should_stop: Callable[[], bool] | None = None
        self._claims_made = 0
        self._claimed_total = 0
        self._completed_total = 0
        self._environment_streak = 0
        self._backoffs = 0
        self._backoff_until = 0.0
        self._restarts = 0
        self._worker_failures: list[dict[str, Any]] = []
        self._result_sink_failures: list[dict[str, Any]] = []
        self.stop_reason = "complete"

        policy = span_selection._verification_policy(self.campaign)
        max_attempts = policy.get("max_attempts") if isinstance(policy, Mapping) else None
        if type(max_attempts) is not int or not 1 <= max_attempts <= 100:
            raise SchedulerError("authenticated policy max_attempts is invalid")
        self.max_attempts = max_attempts

    def _reauthenticate_campaign(self) -> configuration.Campaign:
        current_engine.assert_current()
        try:
            current = configuration.load_campaign(self.campaign.config_path)
        except configuration.PipelineError as error:
            raise current_engine.EngineChanged("Campaign authority cannot be reauthenticated; restart") from error
        if current != self.campaign:
            raise current_engine.EngineChanged("Campaign authority changed during scheduler execution")
        return current

    def _emit(self, event_type: str, **fields: Any) -> None:
        event = {"type": event_type, **fields}
        callback = self.on_event
        if callback is not None:
            callback(event)

    def active_claims(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._active[key].row() for key in sorted(self._active)]

    def call_activity(self) -> dict[str, Any]:
        """Aggregate every worker's call evidence before any monitor row bound."""
        with self._lock:
            clients = tuple(self._clients.values())
        observations = [client.call_activity() for client in clients]
        calls = [item["active_calls"] for item in observations]
        return {
            "active_calls": None if any(value is None for value in calls) else sum(calls),
            "active_workers": sum(item["active_workers"] for item in observations),
        }

    def recent_results(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self._recent]

    def _append_result(self, row: dict[str, Any]) -> None:
        """Keep the bounded recent window and the unbounded run totals in step."""

        with self._lock:
            self._recent.append(row)
            self._claimed_total += 1
            if row.get("outcome") == "completed":
                self._completed_total += 1

    def _notify_result(self, value: Mapping[str, Any]) -> None:
        """Deliver every terminal row to the controller's result sink, which never makes a worker wait."""

        callback = self.on_result
        if callback is not None:
            event = {"type": "scheduler/result", **dict(value)}
            try:
                callback(dict(event))
            except BaseException as exc:  # noqa: BLE001 - surfaced after workers settle
                with self._lock:
                    self._result_sink_failures.append({"event": event, "error": exc})
                    self._drain.set()

    def _account(self, outcome: str) -> tuple[str, dict[str, Any]] | None:
        """Count one outcome toward the environment streak, under the scheduler lock, and return the back-off or
        block event it causes, which the caller emits once the lock is released: an event callback may read this
        scheduler, and a callback run under the lock could deadlock with a caller holding its own lock.

        A verdict on a file proves the runner and the host work, so it clears the streak and the back-off count. An
        environmental outcome adds to the streak, and at the streak bound claiming stops for the back-off time, or
        the run ends as blocked at the back-off limit.
        """

        if outcome in VERDICTS:
            self._environment_streak = 0
            self._backoffs = 0
            return None
        if outcome not in ENVIRONMENTAL:
            return None
        self._environment_streak += 1
        if self._environment_streak < ENVIRONMENT_STREAK:
            return None
        self._environment_streak = 0
        self._backoffs += 1
        if self._backoffs >= BACKOFF_LIMIT:
            if self.stop_reason == "complete":
                self.stop_reason = "blocked"
            self._drain.set()
            return "scheduler/blocked", {"backoffs": self._backoffs}
        self._backoff_until = time.monotonic() + BACKOFF_SECONDS
        return "scheduler/backoff", {"backoffs": self._backoffs, "seconds": BACKOFF_SECONDS}

    def _emit_caused(self, caused: tuple[str, dict[str, Any]] | None) -> None:
        """Emit the back-off or block event an outcome caused, outside the scheduler lock."""

        if caused is not None:
            self._emit(caused[0], **caused[1])

    def _record_result(self, task: ClaimedTask, outcome: str, **fields: Any) -> None:
        value = {"rel": task.rel, "worker_id": task.worker_id, "outcome": outcome, "task": task.record.task_id,
                 **fields}
        with self._lock:
            if task.result_recorded:
                return
            self._append_result(value)
            task.result_recorded = True
            self._active.pop(task.rel, None)
            caused = self._account(outcome)
        self._notify_result(value)
        self._emit("scheduler/result", **value)
        self._emit_caused(caused)

    def _record_claim_failure(self, record: tasks.Task, worker_id: str, error: str) -> None:
        """Publish a packet-build refusal as a per-file result; its task is already set aside."""

        row = {"rel": record.subject, "worker_id": worker_id, "outcome": "claim-failed", "task": record.task_id,
               "error": error}
        with self._lock:
            self._append_result(row)
            caused = self._account("claim-failed")
        self._notify_result(row)
        self._emit("scheduler/result", **row)
        self._emit_caused(caused)

    def _environment_failure(self, kind: str, error: str) -> None:
        """Count a failure outside any claimed task, such as a runner that would not start."""

        with self._lock:
            caused = self._account("environment")
        self._emit("scheduler/environment-failure", failure=kind, error=error)
        self._emit_caused(caused)

    def _client_event(self, worker_id: str, event: Mapping[str, Any]) -> None:
        task_id = event.get("task_id")
        progress = event.get("spans_processed")
        claimed: ClaimedTask | None = None
        with self._lock:
            for task in self._active.values():
                if task.worker_id == worker_id and task.task_id == task_id:
                    task.state = str(event.get("type"))
                    # Hold the count on the claim, not on this row alone: the
                    # controller rebuilds its snapshot from active_claims(), which
                    # re-renders every row and would discard a row-local number.
                    changed = type(progress) is int and progress != task.spans_processed
                    if type(progress) is int:
                        task.spans_processed = progress
                    row = task.row()
                    claimed = task if changed else None
                    break
            else:
                row = None
        if claimed is not None:
            try:
                tasks.progress(claimed.record.task_id, claimed.holder, {
                    "phase": claimed.state, "spans_processed": claimed.spans_processed,
                    "spans_total": len(claimed.packet["spans"]), "attempt_count": claimed.attempt_count,
                }, path=self.database)
            except DatabaseError as exc:
                self._emit("scheduler/progress-unrecorded", rel=claimed.rel, error=shown_error(exc))
        self._emit("scheduler/runner-event", worker_id=worker_id, event=dict(event), claim=row)

    def _start_client(self, worker_id: str) -> RunnerProtocolClient:
        """Start one worker's runner and wait for its handshake; a failed start leaves nothing running."""

        client = self.client_factory(
            self.runner_command,
            cwd=self.root,
            on_event=lambda event, worker_id=worker_id: self._client_event(worker_id, event),
        )
        with self._lock:
            self._clients[worker_id] = client
        try:
            client.wait_ready(10.0)
        except BaseException:
            self._retire_client(worker_id, client)
            raise
        return client

    def _retire_client(self, worker_id: str, client: RunnerProtocolClient) -> None:
        """Close one worker's runner and forget it once its cleanup is proven, so the worker starts a new one."""

        report = runner_cleanup.close_clients(((worker_id, client),))
        with self._lock:
            if worker_id not in report.unresolved and self._clients.get(worker_id) is client:
                self._clients.pop(worker_id, None)
        if report.problems:
            self._emit("scheduler/runner-cleanup", worker_id=worker_id, problems=list(report.problems))
        if report.interrupt is not None:
            raise report.interrupt

    def _make_clients(self) -> list[tuple[str, RunnerProtocolClient]]:
        """Start every worker's runner before the first claim, so a runner that cannot start fails the run at once."""

        clients: list[tuple[str, RunnerProtocolClient]] = []
        workers = self.settings.workers
        assert workers is not None  # SchedulerSettings resolves its worker count when it is made
        try:
            for index in range(workers):
                worker_id = f"worker-{index + 1}"
                clients.append((worker_id, self._start_client(worker_id)))
            return clients
        except BaseException as primary:
            try:
                problems = self._teardown(clients, (), deadline=time.monotonic())
            except BaseException as cleanup:  # noqa: BLE001 - preserve handshake failure
                primary.add_note(
                    f"scheduler startup cleanup failed: {type(cleanup).__name__}: {shown_error(cleanup)}"
                )
            else:
                if problems:
                    primary.add_note("scheduler startup cleanup: " + "; ".join(problems))
            raise

    def _runner_for(self, worker_id: str) -> RunnerProtocolClient | None:
        """The worker's live runner, restarting it when it died. A restart that fails counts as an environment
        failure and pauses this worker briefly, and None comes back so the worker asks again."""

        with self._lock:
            client = self._clients.get(worker_id)
        if client is not None and client.failure is None:
            return client
        if client is not None:
            self._retire_client(worker_id, client)
        try:
            started = self._start_client(worker_id)
        except Exception as exc:  # noqa: BLE001 - one failed start is an environment failure, not a run failure
            self._environment_failure("runner-start", shown_error(exc))
            self._idle(RESTART_PAUSE_SECONDS)
            return None
        with self._lock:
            self._restarts += 1
        self._emit("scheduler/runner-restarted", worker_id=worker_id)
        return started

    def _halted(self) -> bool:
        if self._stop.is_set() or self._drain.is_set():
            return True
        should_stop = self._should_stop
        if should_stop is not None and should_stop():
            self.drain()
            return True
        return False

    def _idle(self, seconds: float) -> None:
        """Wait up to ``seconds``, returning early when a stop or a drain lands."""

        deadline = time.monotonic() + max(0.0, seconds)
        while not self._stop.is_set() and not self._drain.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            self._drain.wait(min(remaining, 0.5))

    def _backoff_remaining(self) -> float:
        with self._lock:
            return max(0.0, self._backoff_until - time.monotonic())

    def _packet_for(self, rel: str) -> dict[str, Any]:
        packet = submission.prepare_packet(self.campaign, rel)
        packet["action"] = "author"
        packet["findings"] = []
        # The supervisor's guidance in force, which the runner renders after its instructions.
        packet["guidance"] = supervision_policy.active_guidance(
            self.campaign_id, self.campaign.content_catalog, self.database)
        return packet

    def _claims_steps(self, worker_id: str) -> bool:
        """Whether this worker claims conformance steps: it has a model caller, and that caller's last call proved
        its provider stopped, since a caller whose provider may still run refuses every later call."""

        with self._lock:
            caller = self._callers.get(worker_id)
        return caller is not None and getattr(caller, "cleanup_proven", False) is True

    def _claim_next(self, worker_id: str, holder: str) -> ClaimedTask | str | None:
        """Claim the next task of this shard for one worker.

        None means the run is over for this worker: a stop, a drain or the claim limit. ``NOTHING`` means nothing is
        claimable right now, and ``CLAIM_FAILED`` means the claimed file's packet could not be built, so its task was
        set aside at once. A worker that claims conformance steps claims them beside its shard's author tasks.
        """

        kinds = ("author", *_step_kinds()) if self._claims_steps(worker_id) else ("author",)
        with self._claim_lock:
            if self._halted():
                return None
            try:
                self._reauthenticate_campaign()
            except current_engine.EngineChanged as exc:
                with self._lock:
                    self.stop_reason = "blocked"
                    self._drain.set()
                self._emit("scheduler/engine-changed", error=shown_error(exc))
                return None
            if self._limit is not None and self._claims_made >= self._limit:
                with self._lock:
                    if self.stop_reason == "complete":
                        self.stop_reason = "limit"
                self._drain.set()
                return None
            try:
                record = tasks.claim(self.campaign_id, holder, lease_seconds=float(self.settings.lease_seconds or 0),
                                     shard=self.shard, kinds=kinds, path=self.database)
            except DatabaseError as exc:
                self._environment_failure("claim", shown_error(exc))
                return NOTHING
            if record is None:
                return NOTHING
            self._claims_made += 1
        try:
            self._reauthenticate_campaign()
        except current_engine.EngineChanged as exc:
            self._release_changed_claim(record, holder, exc)
            return None
        if record.kind == "author":
            try:
                packet = self._packet_for(record.subject)
                if unit_passes.pass_of(record) == unit_passes.PASS_TWO:
                    # Pass two: the repair of the file's flagged units, from the rows pass one kept.
                    try:
                        rows = units.listing(record.task_id, path=self.database)
                    except DatabaseError as exc:
                        self._release_unreadable(record, holder, exc)
                        return NOTHING
                    packet = unit_passes.pass_two_packet(packet, rows, stage=unit_passes.pass_one_stage(record))
            except current_engine.EngineChanged as exc:
                self._release_changed_claim(record, holder, exc)
                return None
            except configuration.PipelineError as exc:
                try:
                    self._reauthenticate_campaign()
                except current_engine.EngineChanged as changed:
                    self._release_changed_claim(record, holder, changed)
                    return None
                error = shown_error(exc)
                try:
                    tasks.set_aside(record.task_id, holder, {"outcome": "claim-failed", "error": error[:1000]},
                                    path=self.database)
                except DatabaseError as problem:
                    self._emit("scheduler/set-aside-unrecorded", rel=record.subject, error=shown_error(problem))
                self._record_claim_failure(record, worker_id, error)
                return CLAIM_FAILED
            rel, digest = record.subject, sha256(_canonical_bytes(packet)).hexdigest()
        else:
            # A conformance step runs in this process, so its claim carries no runner packet. A round's decompose,
            # repair and review batches share their subjects, so the kind keeps their claims apart.
            packet, rel, digest = {"spans": []}, f"{record.kind}:{record.subject}", ""
        task = ClaimedTask(
            rel=rel,
            record=record,
            holder=holder,
            worker_id=worker_id,
            packet=packet,
            packet_sha256=digest,
            generation=uuid4().hex,
            claimed_at=time.monotonic(),
        )
        with self._lock:
            self._active[task.rel] = task
        self._emit("scheduler/claimed", claim=task.row())
        return task

    def _release_changed_claim(self, record: tasks.Task, holder: str, error: Exception) -> None:
        """Drain an authority change without treating it as a content verdict or sending a provider request."""

        with self._lock:
            self.stop_reason = "blocked"
            self._drain.set()
        self._emit("scheduler/engine-changed", error=shown_error(error))
        try:
            tasks.release(record.task_id, holder, environment=False, reason=shown_error(error), path=self.database)
        except DatabaseError as failure:
            self._emit("scheduler/release-unrecorded", rel=record.subject, error=shown_error(failure))

    def _release_unreadable(self, record: tasks.Task, holder: str, error: DatabaseError) -> None:
        """Return a claim whose unit rows the database could not give, as an environment failure, not a verdict."""

        self._environment_failure("units", shown_error(error))
        try:
            tasks.release(record.task_id, holder, environment=True, reason="units-unreadable", path=self.database)
        except DatabaseError as problem:
            self._emit("scheduler/release-unrecorded", rel=record.subject, error=shown_error(problem))

    def _scope_finished(self, steps: bool) -> bool:
        """Whether nothing a worker claims is ready or claimed by any controller, so waiting cannot bring more work:
        its shard's author tasks and, with ``steps``, the campaign's conformance steps, since a step claimed elsewhere
        queues the steps that follow it when it finishes.

        When set-aside files or steps remain, the run ends as ``set-aside`` rather than ``complete``.
        """

        try:
            by_shard = tasks.counts(self.campaign_id, path=self.database)["by_shard"]
        except DatabaseError as exc:
            self._environment_failure("counts", shown_error(exc))
            return False
        counted = [by_shard.get(self.shard, {}).get("author", {})]
        if steps:
            kinds = _step_kinds()
            counted += [states for shard in by_shard.values() for kind, states in shard.items() if kind in kinds]
        if any(states.get("ready", 0) or states.get("claimed", 0) for states in counted):
            return False
        if any(states.get("set_aside", 0) for states in counted):
            with self._lock:
                if self.stop_reason == "complete":
                    self.stop_reason = "set-aside"
        return True

    def _worker_loop(self, index: int, worker_id: str) -> None:
        holder = tasks.holder_for(self.controller_id, index)
        while not self._halted():
            self._retry_stranded()
            waiting = self._backoff_remaining()
            if waiting > 0:
                self._idle(waiting)
                continue
            client = self._runner_for(worker_id)
            if client is None:
                continue
            claimed = self._claim_next(worker_id, holder)
            if claimed is None:
                return
            if claimed == CLAIM_FAILED:
                continue
            if claimed == NOTHING:
                if self._scope_finished(self._claims_steps(worker_id)):
                    return
                self._idle(IDLE_POLL_SECONDS)
                continue
            assert isinstance(claimed, ClaimedTask)
            self._run_task(client, claimed)

    def _worker_entry(self, index: int, worker_id: str) -> None:
        """Capture an uncaught lane failure so the owner thread can fail the run."""

        try:
            self._worker_loop(index, worker_id)
        except BaseException as exc:  # noqa: BLE001 - worker exceptions do not cross join()
            with self._lock:
                active = [
                    task.row()
                    for task in self._active.values()
                    if task.worker_id == worker_id
                ]
                failure = {"worker_id": worker_id, "error": exc, "active": active}
                failure.update(claimed=self._claimed_total, completed=self._completed_total)
                self._worker_failures.append(failure)
            try:
                self.stop()
            except BaseException as stop_error:  # noqa: BLE001 - retain the lane failure
                if isinstance(stop_error, Exception) or not isinstance(exc, Exception):
                    exc.add_note(f"scheduler worker cancellation failed: {type(stop_error).__name__}: "
                                 f"{shown_error(stop_error)}")
                else:
                    stop_error.add_note(f"earlier scheduler worker failure: {type(exc).__name__}: {shown_error(exc)}")
                    with self._lock: failure["error"] = stop_error

    def _raise_terminal_failures(self) -> None:
        """Raise worker or result-sink failures with bounded accounting evidence."""

        with self._lock:
            workers = sorted(self._worker_failures, key=lambda row: row["worker_id"])
            results = sorted(
                self._result_sink_failures,
                key=lambda row: (
                    str(row["event"].get("rel") or ""),
                    str(row["event"].get("worker_id") or ""),
                ),
            )
        if not workers and not results:
            return
        details: list[str] = []
        failures: list[BaseException] = []
        for row in workers:
            error = row["error"]
            failures.append(error)
            claims = ", ".join(
                f"{claim.get('rel')}:{claim.get('state')}" for claim in row["active"]
            ) or "none"
            details.append(
                f"worker {row['worker_id']} failed: {type(error).__name__}: {error}; "
                f"claimed={row['claimed']}; completed={row['completed']}; active={claims}"
            )
        for row in results:
            event = row["event"]
            error = row["error"]
            failures.append(error)
            details.append(
                "result sink failed for "
                f"{event.get('rel')} ({event.get('outcome')}): "
                f"{type(error).__name__}: {error}"
            )
        detail = "; ".join(details)
        interrupt = next((error for error in failures if not isinstance(error, Exception)), None)
        if interrupt is not None:
            interrupt.add_note("scheduler terminal failures: " + detail)
            raise interrupt.with_traceback(interrupt.__traceback__)
        raise SchedulerError("scheduler terminal failures: " + detail) from failures[0]
