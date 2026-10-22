"""Coalesce campaign observations on one owned worker so the Qt thread stays responsive."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any
from typing import Callable
from typing import Mapping

from PySide6.QtCore import QObject
from PySide6.QtCore import Qt
from PySide6.QtCore import Signal


@dataclass(frozen=True, slots=True)
class ObservationResult:
    """One observation tagged with its invalidation epoch and request order."""

    generation: int
    reader: Any
    controller: Any
    action_state: Mapping[str, Any]
    snapshot: Any = None
    error: Exception | None = None
    failed_stage: str | None = None
    sequence: int = 0
    runner_error: Exception | None = None
    runner_validation_attempted: bool = False

    @property
    def epoch(self) -> int:
        """Return the campaign-validity generation retained for compatibility."""

        return self.generation


@dataclass(frozen=True, slots=True)
class _Request:
    epoch: int
    sequence: int
    reader: Any
    controller: Any
    validate_runner: bool = False


class _ObservationSignals(QObject):
    completed = Signal(object)


class MonitorObserver:
    """Own at most one reader thread and replace queued refreshes with the newest request."""

    def __init__(self, callback: Callable[[ObservationResult], None], parent: QObject) -> None:
        self._signals = _ObservationSignals(parent)
        self._signals.completed.connect(callback, Qt.ConnectionType.QueuedConnection)
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._thread: threading.Thread | None = None
        self._pending: _Request | None = None
        self._active = False
        self._epoch = 0
        self._sequence = 0
        self._stopping = False

    @property
    def generation(self) -> int:
        """Return the invalidation epoch used by existing GUI stale-result checks."""

        with self._lock:
            return self._epoch

    @property
    def epoch(self) -> int:
        """Return the current campaign-validity epoch."""

        return self.generation

    @property
    def sequence(self) -> int:
        """Return the newest request sequence allocated by this observer."""

        with self._lock:
            return self._sequence

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._active or self._pending is not None

    def request(
        self,
        reader: Any,
        controller: Any,
        *,
        validate_runner: bool = False,
    ) -> int | None:
        with self._lock:
            if self._stopping:
                return None
            self._sequence += 1
            pending = self._pending
            retained_validation = (
                pending is not None
                and pending.reader is reader
                and pending.controller is controller
                and pending.validate_runner
            )
            request = _Request(
                self._epoch,
                self._sequence,
                reader,
                controller,
                validate_runner or retained_validation,
            )
            self._pending = request
            if self._thread is None or not self._thread.is_alive():
                worker = threading.Thread(
                    target=self._run,
                    name="reprose-monitor-observer",
                    daemon=False,
                )
                self._thread = worker
                try:
                    worker.start()
                except BaseException:
                    if self._thread is worker:
                        self._thread = None
                    if self._pending is request:
                        self._pending = None
                    if self._sequence == request.sequence:
                        self._sequence -= 1
                    self._condition.notify_all()
                    raise
            self._condition.notify()
            return request.sequence

    def invalidate(self) -> None:
        with self._lock:
            self._epoch += 1
            self._pending = None

    def stop(self, timeout: float = 5.0) -> bool:
        with self._lock:
            self._stopping = True
            self._epoch += 1
            self._pending = None
            thread = self._thread
            self._condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        return thread is None or not thread.is_alive()

    def resume(self) -> bool:
        """Resume request admission, queueing behind an owned worker that is still finishing."""

        with self._lock:
            self._stopping = False
            self._condition.notify_all()
            return True

    def _run(self) -> None:
        while True:
            with self._condition:
                while self._pending is None and not self._stopping:
                    self._condition.wait()
                if self._stopping:
                    self._active = False
                    return
                request = self._pending
                self._pending = None
                self._active = True
            assert request is not None
            result = self._observe(request)
            self._signals.completed.emit(result)
            with self._lock:
                self._active = False

    def _request_is_current(self, request: _Request) -> bool:
        with self._lock:
            return not self._stopping and request.epoch == self._epoch

    @staticmethod
    def _discarded(request: _Request, runner_error: Exception | None) -> ObservationResult:
        return ObservationResult(
            request.epoch,
            request.reader,
            request.controller,
            {},
            sequence=request.sequence,
            runner_error=runner_error,
            runner_validation_attempted=request.validate_runner,
        )

    def _observe(self, request: _Request) -> ObservationResult:
        runner_error = None
        if request.validate_runner:
            try:
                request.controller.validate_runner(timeout=3.0)
            except Exception as exc:
                runner_error = exc
        if not self._request_is_current(request):
            return self._discarded(request, runner_error)
        try:
            snapshot = request.reader.read()
        except Exception as exc:
            if not self._request_is_current(request):
                return self._discarded(request, runner_error)
            try:
                action_state = request.controller.snapshot()
                if not isinstance(action_state, Mapping):
                    raise TypeError("controller snapshot is not an object")
            except Exception as controller_exc:
                return ObservationResult(
                    request.epoch,
                    request.reader,
                    request.controller,
                    {},
                    error=controller_exc,
                    failed_stage="controller",
                    sequence=request.sequence,
                    runner_error=runner_error,
                    runner_validation_attempted=request.validate_runner,
                )
            return ObservationResult(
                request.epoch,
                request.reader,
                request.controller,
                dict(action_state),
                error=exc,
                failed_stage="reader",
                sequence=request.sequence,
                runner_error=runner_error,
                runner_validation_attempted=request.validate_runner,
            )
        if not self._request_is_current(request):
            return self._discarded(request, runner_error)
        try:
            action_state = request.controller.snapshot()
            if not isinstance(action_state, Mapping):
                raise TypeError("controller snapshot is not an object")
        except Exception as exc:
            return ObservationResult(
                request.epoch,
                request.reader,
                request.controller,
                {},
                error=exc,
                failed_stage="controller",
                sequence=request.sequence,
                runner_error=runner_error,
                runner_validation_attempted=request.validate_runner,
            )
        return ObservationResult(
            request.epoch,
            request.reader,
            request.controller,
            dict(action_state),
            snapshot=snapshot,
            sequence=request.sequence,
            runner_error=runner_error,
            runner_validation_attempted=request.validate_runner,
        )


__all__ = ("MonitorObserver", "ObservationResult")
