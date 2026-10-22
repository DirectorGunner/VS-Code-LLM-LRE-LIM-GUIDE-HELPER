"""Run GUI discovery and command actions on dedicated owned worker threads."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import Any
from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtCore import Qt
from PySide6.QtCore import Signal


@dataclass(frozen=True, slots=True)
class ActionResult:
    """One action result tagged with its invalidation epoch and request order."""

    generation: int
    sequence: int
    kind: str
    value: Any = None
    error: BaseException | None = None

    @property
    def epoch(self) -> int:
        """Return the campaign-validity generation retained for GUI compatibility."""

        return self.generation


@dataclass(frozen=True, slots=True)
class _ActionRequest:
    epoch: int
    sequence: int
    kind: str
    action: Callable[[], Any]


class _ActionSignals(QObject):
    completed = Signal(object)


class _CommandSignals(QObject):
    completed = Signal(object)


class MonitorActionWorker:
    """Own one persistent worker and replace queued actions with the newest request."""

    def __init__(self, callback: Callable[[ActionResult], None], parent: QObject) -> None:
        self._signals = _ActionSignals(parent)
        self._signals.completed.connect(callback, Qt.ConnectionType.QueuedConnection)
        self._condition = threading.Condition()
        self._thread: threading.Thread | None = None
        self._pending: _ActionRequest | None = None
        self._epoch = 0
        self._sequence = 0
        self._stopping = False
        self._executing = False
        self._retiring = False

    @property
    def generation(self) -> int:
        """Return the invalidation epoch used by GUI stale-result checks."""

        with self._condition:
            return self._epoch

    @property
    def epoch(self) -> int:
        """Return the current campaign-validity epoch."""

        return self.generation

    @property
    def sequence(self) -> int:
        """Return the newest request sequence allocated by this worker."""

        with self._condition:
            return self._sequence

    @property
    def busy(self) -> bool:
        """Return whether an action is executing or waiting to execute."""

        with self._condition:
            return self._executing or self._pending is not None

    def request(self, kind: str, action: Callable[[], Any]) -> int | None:
        """Queue the newest action, or return ``None`` while admission is stopped."""

        if type(kind) is not str or not kind:
            raise ValueError("action kind must be a nonempty string")
        if not callable(action):
            raise TypeError("action must be callable")
        while True:
            retiring: threading.Thread | None = None
            with self._condition:
                if self._stopping:
                    return None
                thread = self._thread
                if thread is not None and thread.is_alive() and self._retiring:
                    retiring = thread
                else:
                    self._sequence += 1
                    request = _ActionRequest(
                        self._epoch, self._sequence, kind, action
                    )
                    self._pending = request
                    if thread is None or not thread.is_alive():
                        self._start_worker(request)
                    self._condition.notify()
                    return request.sequence
            if retiring is not None:
                retiring.join()

    def _start_worker(self, request: _ActionRequest) -> None:
        """Start the sole worker while the condition lock proves no worker is alive."""

        worker = threading.Thread(
            target=self._run,
            name="reprose-monitor-action-worker",
            daemon=False,
        )
        self._thread = worker
        self._retiring = False
        try:
            worker.start()
        except BaseException:
            if self._thread is worker:
                self._thread = None
            if self._pending is request:
                self._pending = None
            raise

    def invalidate(self) -> None:
        """Make every prior result stale and discard the pending action."""

        with self._condition:
            self._epoch += 1
            self._pending = None

    def stop(self, timeout: float = 5.0) -> bool:
        """Stop admission and wait boundedly for the owned worker to exit."""

        with self._condition:
            self._stopping = True
            self._epoch += 1
            self._pending = None
            thread = self._thread
            self._condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        stopped = thread is None or not thread.is_alive()
        if stopped:
            with self._condition:
                if self._thread is thread:
                    self._thread = None
                    self._retiring = False
                    self._executing = False
        return stopped

    def resume(self) -> bool:
        """Resume admission while a current action finishes or after its worker exits."""

        with self._condition:
            thread = self._thread
            if thread is not None and not thread.is_alive():
                self._thread = None
                self._retiring = False
                self._executing = False
            self._stopping = False
            self._condition.notify_all()
            return True

    @staticmethod
    def _perform(request: _ActionRequest) -> ActionResult:
        try:
            value = request.action()
        except BaseException as exc:  # noqa: BLE001 - a worker must always deliver a terminal
            return ActionResult(
                request.epoch,
                request.sequence,
                request.kind,
                error=exc,
            )
        return ActionResult(
            request.epoch,
            request.sequence,
            request.kind,
            value=value,
        )

    def _run(self) -> None:
        try:
            while True:
                with self._condition:
                    while self._pending is None and not self._stopping:
                        self._condition.wait()
                    if self._stopping:
                        self._retiring = True
                        return
                    request = self._pending
                    assert request is not None  # the wait ends on a pending request or a stop
                    self._pending = None
                    self._executing = True
                try:
                    result = self._perform(request)
                    self._signals.completed.emit(result)
                finally:
                    with self._condition:
                        self._executing = False
                        self._condition.notify_all()
        finally:
            with self._condition:
                self._executing = False
                self._retiring = True
                self._condition.notify_all()


class MonitorCommandWorker:
    """Execute every admitted safety command in FIFO order without coalescing."""

    def __init__(self, callback: Callable[[ActionResult], None], parent: QObject) -> None:
        self._signals = _CommandSignals(parent)
        self._callback = callback
        self._signals.completed.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        self._condition = threading.Condition()
        self._thread: threading.Thread | None = None
        self._queue: deque[_ActionRequest] = deque()
        self._completed: deque[ActionResult] = deque()
        self._generation = 0
        self._sequence = 0
        self._stopping = False
        self._executing = False

    @property
    def generation(self) -> int:
        """Return the command generation used to reject foreign result objects."""

        with self._condition:
            return self._generation

    @property
    def sequence(self) -> int:
        """Return the newest admitted command sequence."""

        with self._condition:
            return self._sequence

    @property
    def busy(self) -> bool:
        """Return whether an admitted command is queued or executing."""

        with self._condition:
            return self._executing or bool(self._queue)

    def request(self, kind: str, action: Callable[[], Any]) -> int | None:
        """Append one command, or refuse it while worker admission is stopped."""

        if type(kind) is not str or not kind:
            raise ValueError("command kind must be a nonempty string")
        if not callable(action):
            raise TypeError("command action must be callable")
        with self._condition:
            if self._stopping:
                return None
            self._sequence += 1
            request = _ActionRequest(
                self._generation,
                self._sequence,
                kind,
                action,
            )
            self._queue.append(request)
            thread = self._thread
            if thread is None or not thread.is_alive():
                worker = threading.Thread(
                    target=self._run,
                    name="reprose-monitor-command-worker",
                    daemon=False,
                )
                self._thread = worker
                try:
                    worker.start()
                except BaseException:
                    self._thread = None
                    self._queue.pop()
                    raise
            self._condition.notify_all()
            return request.sequence

    def stop(self, timeout: float = 5.0) -> bool:
        """Stop admission and wait boundedly for every admitted command to finish."""

        with self._condition:
            self._stopping = True
            thread = self._thread
            self._condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        return thread is None or not thread.is_alive()

    def resume(self) -> bool:
        """Resume command admission without discarding admitted work."""

        with self._condition:
            thread = self._thread
            if thread is not None and not thread.is_alive():
                self._thread = None
                self._executing = False
            self._stopping = False
            self._condition.notify_all()
            return True

    def _deliver(self, result: ActionResult) -> None:
        """Deliver a queued Qt result only while its mailbox ownership is current."""

        with self._condition:
            for index, retained in enumerate(self._completed):
                if retained is result:
                    del self._completed[index]
                    break
            else:
                return
        self._callback(result)

    def drain_completed(self) -> tuple[ActionResult, ...]:
        """Transfer every completed result whose queued Qt callback has not run."""

        with self._condition:
            completed = tuple(self._completed)
            self._completed.clear()
        return completed

    def _run(self) -> None:
        try:
            while True:
                with self._condition:
                    while not self._queue and not self._stopping:
                        self._condition.wait()
                    if not self._queue:
                        return
                    request = self._queue.popleft()
                    self._executing = True
                try:
                    result = MonitorActionWorker._perform(request)
                    with self._condition:
                        self._completed.append(result)
                    self._signals.completed.emit(result)
                finally:
                    with self._condition:
                        self._executing = False
                        self._condition.notify_all()
        finally:
            with self._condition:
                if self._thread is threading.current_thread():
                    self._thread = None
                self._executing = False
                self._condition.notify_all()


__all__ = ("ActionResult", "MonitorActionWorker", "MonitorCommandWorker")
