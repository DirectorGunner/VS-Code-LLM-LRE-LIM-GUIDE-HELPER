"""Drive one controller's workers over a campaign shard through the campaign database.

A controller runs one continuous scheduler run at a time: its workers claim, work and finish tasks until the shard
has no work left, a drain or stop lands, ``max_files`` claims were made or the controller backs off too often. A
single-file run is a one-worker run with ``max_files=1``. The controller keeps its state in memory for its caller and
its monitor. Its effective settings and its supervisor's standing go to its controller row, and its back-offs,
environment failures, runner restarts and cleanup findings, run errors and supervisor reviews go to the campaign's
events; the transactions that finish tasks record the file results.

A controller its caller joined, as the cooperative join loop does, never joins or ends its row and runs no ticker,
since its caller renews the row. A direct controller, as the monitor and the scheduler command make, joins its own
row under the worker budget for each run, renews the row and its workers' leases with one ticker during the run,
drains the run when a stop is requested, and ends the row with the run's stop reason when the run ends.
"""

from __future__ import annotations

import math
import os
import threading
from argparse import Namespace
from collections import deque
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from uuid import uuid4

from kaizen_components.message_display import capture as owned_capture, exception as display_exception
from kaizen_components.paths import shown_error, shown_path
from ... import process_identity
from ...workspace_allocation import WorkContainmentError
from .. import campaign_layout
from ..campaign import configuration
from ..database import controllers, records
from ..database.connection import BUSY_TIMEOUT_SECONDS, DatabaseError
from ..settings import load_settings, resolve_runner, resolve_task_timeout, resolve_workers
from .controller_bounds import CONTROLLER_ID_PATTERN, DEFAULT_EVENT_LIMIT, PYTHON, ControllerError
from .controller_files import _normalise_runner_command, _now
from .controller_results import UNCLEAN_ENDS
from .campaign_controller_actions import ReproseControllerActionsPart
from .campaign_controller_events import ReproseControllerEventsPart
from .controller_runs import RunExecution
from .runner_launch import complete_builtin_command
from . import controller_supervision as supervision

# Controller happenings the campaign database keeps as events, by the kind each is kept under. File results are
# recorded by the transactions that finish their tasks, and runner progress stays in the controller's memory.
RECORDED_EVENTS = {
    "scheduler/backoff": "controller-backoff",
    "scheduler/blocked": "controller-blocked",
    "scheduler/environment-failure": "environment-failure",
    "scheduler/runner-restarted": "runner-restarted",
    "scheduler/runner-cleanup": "runner-cleanup",
    "scheduler/error": "controller-error",
    "supervisor/decision": "supervisor-decision",
    "supervisor/failed": "supervisor-failed",
    "supervisor/policy": "supervisor-policy",
    "supervisor/retired": "supervisor-retired",
    "supervisor/quiet": "supervisor-quiet",
}
# The longest text an event keeps in one of its fields, and the most items it keeps of a list.
MAX_EVENT_TEXT = 1024
MAX_EVENT_ITEMS = 20
# A heartbeat in flight can wait out the database's busy timeout before the ticker sees that its run ended.
TICKER_JOIN_TIMEOUT = BUSY_TIMEOUT_SECONDS + 5.0


def provider_for_command(command: Sequence[str] | None) -> str | None:
    """Recognize built-in runner entry points by exact path or trusted interpreter module."""

    if not command:
        return None
    runners = Path(__file__).resolve().parents[1] / "runners"
    by_path = {(runners / f"{name}_runner.py").resolve(): name for name in ("codex", "claude")}
    executable = Path(command[0]).resolve()
    if executable in by_path:
        return by_path[executable]
    if executable != PYTHON:
        return None
    index = 1
    while index < len(command) and command[index] in {"-B", "-u", "-I", "-E", "-s", "-S", "-O", "-OO"}:
        index += 1
    if index >= len(command):
        return None
    if command[index] == "-m" and index + 1 < len(command):
        return {
            f"kaizen_components.reprose_engine.runners.{name}_runner": name
            for name in ("codex", "claude")
        }.get(command[index + 1])
    if command[index].startswith("-"):
        return None
    return by_path.get(Path(command[index]).resolve())


def _resolved_command(command: list[str], provider: str) -> tuple[list[str], Namespace]:
    options = {
        "runner-model": str, "runner-effort": str, "call-timeout": float, "max-repairs": int, "failure-limit": int,
    }
    values: dict[str, Any] = {name.replace("-", "_"): None for name in options}
    result: list[str] = []
    index = 0
    while index < len(command):
        token = command[index]
        name = token.split("=", 1)[0].removeprefix("--") if token.startswith("--") else ""
        if name in options:
            if "=" in token:
                value = token.split("=", 1)[1]
            else:
                index += 1
                if index == len(command):
                    raise ControllerError(f"runner --{name} needs a value")
                value = command[index]
            values[name.replace("-", "_")] = options[name](value)
        else:
            result.append(token)
        index += 1
    resolved = resolve_runner(provider, Namespace(**values))
    # Appended exact values make the effective settings match the child's arguments.
    for name in options:
        result.extend(("--" + name, str(getattr(resolved, name.replace("-", "_")))))
    return result, resolved


def _event_detail(message: str, detail: Mapping[str, Any] | None) -> dict[str, Any]:
    """An event's facts as bounded JSON values: the message, then each field as a number, a flag or bounded text."""

    kept: dict[str, Any] = {"message": message[:MAX_EVENT_TEXT]}
    for key, value in (detail or {}).items():
        if value is None or type(value) in (bool, int) or type(value) is float and math.isfinite(value):
            kept[str(key)] = value
        elif isinstance(value, (list, tuple)):
            kept[str(key)] = [str(item)[:MAX_EVENT_TEXT] for item in value[:MAX_EVENT_ITEMS]]
        else:
            kept[str(key)] = str(value)[:MAX_EVENT_TEXT]
    return kept


class ReproseController(RunExecution, ReproseControllerActionsPart, ReproseControllerEventsPart,
                        supervision.ControllerSupervision):
    """Drive one controller's workers over a campaign shard through a neutral external authoring runner."""

    def __init__(
        self,
        root: Path,
        *,
        runner_command: Sequence[str] | None = None,
        task_timeout: float | None = None,
        event_limit: int = DEFAULT_EVENT_LIMIT,
        workers: int | None = None,
        controller_id: str | None = None,
        joined: bool = False,
        on_result: Callable[[Mapping[str, Any]], None] | None = None,
        campaign_facts: Mapping[str, Any] | None = None,
        database: Path | None = None,
        controller_provider: str | None = None,
        controller_model: str | None = None,
        controller_effort: str | None = None,
    ) -> None:
        """Make a controller for the campaign whose work folder is ``root``.

        Without a runner command, here or in ``REPROSE_RUNNER``, the controller only shows its state and writes
        nothing. ``joined`` says the caller already joined ``controller_id``'s row and renews it. A direct
        controller without an ID gets ``direct-<hex>-<pid>``, so one process can run controllers for two campaigns.
        ``database`` names the campaign database, which by default sits beside the campaigns anchor.
        ``controller_provider`` is the supervisor's provider, by default the built-in runner's, and
        ``controller_model`` and ``controller_effort`` replace that provider's controller settings, so a
        Claude Code supervisor can drive Codex runners.
        """

        try:
            allocated = campaign_layout.require_work_folder(root)
        except WorkContainmentError as exc:
            raise display_exception(ControllerError, 'campaign.helper.root.refused', error=owned_capture(exc)) from exc
        self.root = Path(allocated).resolve(strict=True)
        current = load_settings()
        command = _normalise_runner_command(runner_command)
        if joined and (command is None or controller_id is None):
            raise ControllerError("a joined controller needs its runner command and the ID its caller joined")
        if controller_id is None and command is not None:
            controller_id = f"direct-{uuid4().hex[:8]}-{os.getpid()}"
        if controller_id is not None and CONTROLLER_ID_PATTERN.fullmatch(controller_id) is None:
            raise ControllerError(
                "controller_id must be 1-32 characters of lowercase letters, digits, hyphen, underscore"
            )
        self.controller_id = controller_id
        self.joined = joined
        self.database = database
        self.campaign_id = None if command is None else campaign_layout.campaign_id(self.root)
        self.provider = provider_for_command(command)
        if controller_provider is not None and self.provider is None:
            raise ControllerError("a supervisor provider needs a built-in runner command")
        if controller_provider is not None:
            current.require_provider(controller_provider)
        for name, value in (("controller_model", controller_model), ("controller_effort", controller_effort)):
            if value is not None and (type(value) is not str or not value.strip()):
                raise ControllerError(f"{name} must be non-empty text")
        self.controller_provider = self.provider if controller_provider is None else controller_provider
        self._controller_overrides = (controller_model, controller_effort)
        self.runner_command = command
        self.workers = resolve_workers(self.provider, workers, engine=current)
        self.task_timeout = resolve_task_timeout(task_timeout, engine=current)
        self.event_limit = event_limit
        self.on_result = on_result if on_result is not None else (lambda _result: None)
        self._heartbeat_seconds = current.heartbeat_seconds
        self._stale_seconds = float(current.stale_seconds)
        self._lock = threading.RLock()
        self._done = threading.Event()
        self._events: deque[dict[str, Any]] = deque(maxlen=event_limit)
        self._worker: threading.Thread | None = None
        self._worker_error: BaseException | None = None
        self._scheduler: Any | None = None
        self._run_should_stop: Callable[[], bool] | None = None
        self._run_max_files: int | None = None
        self._runner_resolved: Namespace | None = None
        self._content_catalog: Any | None = None
        self._closed = False
        # A direct controller's own row: open while a run holds it, with the start time that names it, the stop
        # the ticker saw during the run, and the end a run could not record because its cleanup was unproven.
        self._row_open = False
        self._row_started_at: float | None = None
        self._row_stop: str | None = None
        self._row_pending_end: str | None = None
        # Row writes of the settings and supervisor standing, numbered so a slower writer never replaces a newer one.
        self._row_lock = threading.Lock()
        self._row_version = 0
        self._row_stored = 0
        self._ticker: threading.Thread | None = None
        self._ticker_stop = threading.Event()
        self._init_supervision(current)
        self._ai_campaign_facts = {**dict(campaign_facts or {}), "captured_at": _now(), "scope": "admission"}
        self._state: dict[str, Any] = {
            "controller_id": controller_id,
            "campaign": shown_path(self.root),
            "status": "monitor-only" if command is None else "unvalidated",
            "phase": "monitor",
            "launch_allowed": True,
            "runner_validated": False,
            "current_rel": None,
            "spans_processed": 0,
            "spans_total": 0,
            "last_activity": _now(),
            "recent_events": [],
            "last_result": None,
            "workers": self.workers,
            "effective_settings": self._effective_settings(current),
            "ai_controller": dict(self._ai_state),
            "active_calls": 0,
            "active_workers": 0,
            "active_claims": [],
            "active_claims_omitted": 0,
        }

    def _effective_settings(self, current: Any) -> dict[str, Any]:
        """The settings this controller works with, as its row and its monitor show them."""

        selected = current.provider(self.provider) if self.provider is not None else None
        content, runner = self._content_catalog, self._runner_resolved
        return {
            "content_profile": None if content is None else content.profile,
            "content_catalog_sha256": None if content is None else content.digest,
            "content_explain_command": (
                f'kaizen.py manage engines reprose --explain_content "{shown_path(self.root)}" '
                "--rel <manifest-relative-path> --output_json"
            ),
            "provider": self.provider,
            "controller_provider": self.controller_provider,
            "runner_model": None if runner is None else runner.runner_model,
            "runner_effort": None if runner is None else runner.runner_effort,
            "controller_model": self._ai_state["model"],
            "controller_effort": self._ai_state["effort"],
            "controller_settings_applied": self._ai_state["settings_applied"],
            "workers": self.workers,
            "task_timeout_seconds": self.task_timeout,
            "max_files": self._run_max_files,
            "max_workers_per_controller": None if selected is None else selected.max_workers_per_controller,
            "max_total_workers": current.max_total_workers,
            "call_timeout_seconds": None if runner is None else runner.call_timeout,
            "max_repairs": None if runner is None else runner.max_repairs,
            "provider_failure_limit": None if runner is None else runner.failure_limit,
        }

    def _admit_runner(self) -> None:
        """Ready the runner and the supervisor before work, from the current configuration.

        The runner command and the effective settings are resolved again each time, and the supervisor admits the
        controller once. Admission writes nothing but the settings of a row the caller joined; a direct controller
        joins its own row only when a run starts.
        """

        if self.runner_command is None:
            raise ControllerError("no runner is configured; monitor-only mode is active")
        with self._lock:
            if self._closed:
                raise ControllerError("controller is closed")
        current = load_settings()
        resolve_workers(self.provider, self.workers, engine=current)
        from ..campaign import current_engine
        campaign = current_engine.load(self.root, database=self.database)
        command, resolved = list(self.runner_command), None
        if self.provider is not None:
            assert self.controller_id is not None  # a controller given a runner command names itself when it is made
            command = complete_builtin_command(command, root=self.root, controller_id=self.controller_id)
            command, resolved = _resolved_command(command, self.provider)
        with self._lock:
            self.runner_command = command
            self._runner_resolved = resolved
            self._content_catalog = campaign.content_catalog
            effective = self._effective_settings(current)
        self._update(effective_settings=effective)
        self._ensure_controller_ready()
        with self._lock:
            if self._closed or not self._state.get("launch_allowed"):
                raise ControllerError("controller stopped during runner admission")

    def _stop_before_claim(self, supplied: Callable[[], bool] | None) -> bool:
        """Asked by every worker before it claims: whether the supervisor stopped this controller, the ticker saw a
        stop request or a row that is no longer live, or the caller's own stop answers true."""

        if self._ai_claims_blocked():
            return True
        with self._lock:
            if self._row_stop is not None:
                return True
        return bool(supplied is not None and supplied())

    def _has_row(self) -> bool:
        """Whether this controller has a row to write: its caller's, or its own while a run holds one."""

        return self.joined or self._row_open

    def _open_row(self) -> None:
        """Join a direct controller's own row for one run under the worker budget, and start its ticker.

        A joined controller's row is its caller's, so nothing happens for it. The join records the current settings
        and supervisor standing, and refuses, naming the holders, when the run's workers would pass the budget;
        nothing has started then. A row an earlier run left open because its cleanup was unproven is ended first.
        """

        if self.joined:
            return
        assert self.controller_id is not None and self.campaign_id is not None  # a runner command names both
        with self._lock:
            pending = self._row_pending_end if self._row_open else None
        if pending is not None:
            problem = self._finish_row(pending, proven=True)
            if problem is not None:
                raise ControllerError(problem)
        current = load_settings()
        identity = process_identity.capture_identity(os.getpid())
        if not isinstance(identity, Mapping) or identity.get("state") != "ok":
            raise ControllerError("direct controller process birth identity is unavailable")
        with self._lock:
            joined = dict(self._state["effective_settings"]), dict(self._state["ai_controller"])
        try:
            row = controllers.join(
                self.controller_id, self.campaign_id, harness=self.provider or "custom", pid=os.getpid(),
                workers=self.workers, shard=campaign_layout.shard_of(self.root), process_identity=identity,
                settings=joined[0], supervisor=joined[1], max_total_workers=current.max_total_workers,
                stale_seconds=current.stale_seconds, path=self.database,
            )
        except DatabaseError as exc:
            raise ControllerError(shown_error(exc)) from exc
        with self._lock:
            self._row_open, self._row_started_at = True, row["started_at"]
            self._row_stop, self._row_pending_end = None, None
            self._row_version += 1
            version = self._row_version
            current_standing = dict(self._state["effective_settings"]), dict(self._state["ai_controller"])
        # A change that landed while the join ran is in memory only, since the row was not open yet.
        if current_standing != joined:
            self._store_row(version, *current_standing)
        else:
            with self._row_lock:
                self._row_stored = max(self._row_stored, version)
        self._ticker_stop.clear()
        ticker = threading.Thread(target=self._tick, name="reprose-controller-heartbeat", daemon=True)
        self._ticker = ticker
        ticker.start()

    def _tick(self) -> None:
        """Renew this direct controller's row and its workers' leases every heartbeat until its run ends.

        A stop request, a row that is no longer live or a failed heartbeat stops claiming once: the run drains, and
        every file still in flight finishes under leases this ticker keeps renewing.
        """

        assert self.controller_id is not None  # only a direct controller with a runner command ticks
        while not self._ticker_stop.wait(self._heartbeat_seconds):
            try:
                beat = controllers.heartbeat(self.controller_id, lease_seconds=self._stale_seconds,
                                             path=self.database)
            except DatabaseError as exc:
                self._halt_row("heartbeat-failed",
                               f"controller heartbeat failed: {type(exc).__name__}: {shown_error(exc)}")
            else:
                if beat["state"] not in ("running", "draining"):
                    self._halt_row("heartbeat-failed", f"the controller row is {beat['state']}")
                elif beat["stop_requested"]:
                    self._halt_row("stop-requested", "a stop was requested for this controller")
            self.heartbeat()

    def _halt_row(self, reason: str, message: str) -> None:
        """Stop this direct controller's claiming for the rest of its run, once, and drain the run."""

        with self._lock:
            if self._row_stop is not None:
                return
            self._row_stop = reason
            self._state["launch_allowed"] = False
            scheduler = self._scheduler
        self._event(message, event_type="controller/stop")
        if scheduler is not None:
            try:
                scheduler.drain()
            except Exception:  # noqa: BLE001 - every worker asks _stop_before_claim before its next claim
                pass

    def _stop_ticker(self) -> str | None:
        """Stop this direct controller's ticker, and return a problem when it outlived its join."""

        self._ticker_stop.set()
        ticker = self._ticker
        if ticker is None or ticker is threading.current_thread():
            return None
        ticker.join(timeout=TICKER_JOIN_TIMEOUT)
        if ticker.is_alive():
            return "controller heartbeat remained alive"
        with self._lock:
            if self._ticker is ticker:
                self._ticker = None
        return None

    def _finish_row(self, reason: str, *, proven: bool) -> str | None:
        """Stop this direct controller's ticker when its run ends, and end its row with ``reason`` once the run's
        runners are proven stopped, returning whatever its workers still held to ready.

        An unproven cleanup leaves the row to go stale, so the budget keeps counting runner processes that may still
        be working, and closing the controller ends the row once the cleanup is proven. Return a problem when the
        row could not be ended.
        """

        if self.joined:
            return None
        with self._lock:
            if self._row_open:
                self._row_pending_end = reason
        problem = self._stop_ticker()
        if problem is not None or not proven:
            return problem
        with self._lock:
            if not self._row_open:
                return None
            started_at = self._row_started_at
        assert self.controller_id is not None  # an open row belongs to a named direct controller
        try:
            controllers.end(self.controller_id, reason, environment=reason in UNCLEAN_ENDS,
                            started_at=started_at, path=self.database)
        except DatabaseError as exc:
            return f"controller end was not recorded: {type(exc).__name__}: {shown_error(exc)}"
        with self._lock:
            self._row_open, self._row_pending_end = False, None
        return None

    def _update(self, **changes: Any) -> None:
        """Change this controller's state; changed settings or supervisor standing also go to its row."""

        with self._lock:
            self._state.update(changes)
            self._state["last_activity"] = _now()
            if not self._has_row() or not {"effective_settings", "ai_controller"} & changes.keys():
                return
            self._row_version += 1
            version = self._row_version
            settings, supervisor = dict(self._state["effective_settings"]), dict(self._state["ai_controller"])
        self._store_row(version, settings, supervisor)

    def _store_row(self, version: int, settings: dict[str, Any], supervisor: dict[str, Any]) -> None:
        """Write the settings and supervisor standing to the row unless a newer write already landed. A write the
        database refuses stays in memory, and the next change writes again."""

        assert self.controller_id is not None  # only a controller with a row writes one
        problem: str | None = None
        with self._row_lock:
            if version <= self._row_stored:
                return
            try:
                controllers.update(self.controller_id, settings=settings, supervisor=supervisor, path=self.database)
            except DatabaseError as exc:
                problem = f"controller row was not updated: {type(exc).__name__}: {shown_error(exc)}"
            else:
                self._row_stored = version
        if problem is not None:
            self._event(problem, event_type="controller/row-unrecorded")

    def _event(
        self, message: str, *, event_type: str = "controller/status", detail: Mapping[str, Any] | None = None,
    ) -> None:
        """Keep one happening among this controller's recent events, and among the campaign's events when the
        database keeps its kind. An event the database refuses stays in memory and stops no work."""

        with self._lock:
            self._events.append({"time": _now(), "type": event_type, "message": message})
            self._state["recent_events"] = list(self._events)
            self._state["last_activity"] = _now()
        kind = RECORDED_EVENTS.get(event_type)
        if kind is None or self.campaign_id is None:
            return
        try:
            records.event(self.campaign_id, kind, _event_detail(message, detail), controller_id=self.controller_id,
                          path=self.database)
        except DatabaseError:
            return

    def close(self) -> None:
        """Stop any run and prove that its runners, its workers and its supervisor stopped, then end a direct
        controller's row.

        Closing is final: no run starts afterward. A cleanup that cannot be proven raises with every finding and
        keeps the row, whose heartbeat then goes stale, so the budget never forgets runner processes that may still
        be working; closing again retries the proof.
        """

        problems: list[str] = []
        interrupt: BaseException | None = None

        def record(label: str, error: BaseException) -> None:
            nonlocal interrupt
            if not isinstance(error, Exception) and interrupt is None:
                interrupt = error
                return
            detail = f": {shown_error(error)}" if str(error) else ""
            problems.append(f"{label}: {type(error).__name__}{detail}")

        with self._lock:
            self._closed = True
            self._state["launch_allowed"] = False
        self._stop_controller_ai()
        scheduler = self._scheduler
        if scheduler is not None:
            try:
                scheduler.stop()
            except BaseException as exc:  # noqa: BLE001 - the remaining cleanup must still run
                record("scheduler stop failed", exc)
        try:
            self._close_controller_ai()
        except BaseException as exc:  # noqa: BLE001 - the remaining cleanup must still run
            record("AI controller cleanup failed", exc)
        if scheduler is not None:
            try:
                scheduler.abort(grace=5.0)
            except BaseException as exc:  # noqa: BLE001 - worker proof must still run
                record("scheduler abort failed", exc)
        worker = self._worker
        worker_proven = worker is None
        if worker is not None:
            try:
                if worker is not threading.current_thread() and worker.is_alive():
                    worker.join(timeout=6.0)
                worker_proven = not worker.is_alive()
                if not worker_proven:
                    problems.append(f"controller worker remained alive: {worker.name}")
            except BaseException as exc:  # noqa: BLE001 - emit a complete close result
                record("controller worker exit proof failed", exc)
        scheduler_proven = scheduler is None
        if scheduler is not None:
            try:
                scheduler_proven = worker_proven and getattr(scheduler, "cleanup_proven") is True
            except BaseException as exc:  # noqa: BLE001 - retain scheduler ownership
                scheduler_proven = False
                record("scheduler cleanup proof failed", exc)
            if not scheduler_proven:
                problems.append("scheduler cleanup remains unproven")
        with self._lock:
            if scheduler_proven and self._scheduler is scheduler:
                self._scheduler = None
            if worker_proven and self._worker is worker:
                self._worker = None
            pending = self._row_pending_end
        proven = interrupt is None and not problems
        row_problem = self._finish_row(pending or "closed", proven=proven)
        if row_problem is not None:
            problems.append(row_problem)
        if interrupt is not None:
            if problems:
                interrupt.add_note("controller close findings: " + "; ".join(problems))
            raise interrupt
        if problems:
            raise ControllerError("; ".join(dict.fromkeys(problems)))
        self._publish_closed()


__all__ = ("RECORDED_EVENTS", "ReproseController", "provider_for_command")
