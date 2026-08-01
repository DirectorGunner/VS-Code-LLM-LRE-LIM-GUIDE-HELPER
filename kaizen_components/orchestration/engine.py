"""On-demand engine lifecycle: keepalive refcount, linger, and the parent-watch exit rule (plan D21 / P1R).

The extension runs its governance engine as a silent owned supervisor child started with
``daemon run --parent-watch``. This module holds the process-agnostic state and pure decision logic
that milestone P1R adds on top of the existing supervisor: a per-window keepalive registry (the single
persistent-connection exception to the one-request-per-connection loopback transport), a bounded linger
timer, and the exit-rule evaluation the parent-watch heartbeat and stdin-EOF watch both consume.

Nothing here spawns a process, opens a socket, or touches the DB. The Supervisor owns the loopback
server, the shutdown/quiesce/proof machinery, and the driven/child registries; it injects small callables
so the exit rule can read live state without this module importing the supervisor. Keeping the state and
rule here keeps ``supervisor.py`` from growing and keeps the contract testable in isolation.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

# Bounded self-quiesce linger (CONTRACT): once the keepalive refcount reaches zero with no active driven
# session and no owned child, the engine waits this long before tearing down. A keepalive registration
# during the window cancels the pending teardown. A stdin-EOF event may quiesce immediately when already
# idle, bypassing the full wait.
LINGER_SECONDS = 15.0

# status "owner" provenance values (CONTRACT).
OWNER_EXTENSION_SILENT = "extension-silent"
OWNER_VISIBLE_TERMINAL = "visible-terminal"


class KeepaliveRegistry:
    """Track connected windows by ``window_id`` and own same-id replacement of parked connections.

    Contract: ``engine/keepalive`` registers one window; a new keepalive with an already-registered
    ``window_id`` replaces the old registration and closes the older parked socket. The refcount is the
    number of distinct live windows, which the parent-watch exit rule consults. Every method is safe to
    call from the loopback connection threads that register/deregister and from the heartbeat thread that
    reads the count.

    Inputs: ``window_id`` (bounded nonempty string, validated by the caller) and a ``closer`` callable that
    shuts down that connection's transport to unblock its parked read. Outputs: registration returns the
    displaced closer (or ``None``); the caller invokes it outside the lock. State: an in-memory
    ``window_id -> closer`` map guarded by one lock. Failure: a raising ``closer`` is the caller's concern;
    the registry never blocks on I/O while holding the lock.
    """

    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        """Bind an optional zero-arg ``on_change`` hook fired after each register/deregister mutation."""
        self._lock = threading.RLock()
        self._windows: dict[str, Callable[[], None]] = {}
        self._on_change = on_change

    def register(self, window_id: str, closer: Callable[[], None]) -> Callable[[], None] | None:
        """Register or replace ``window_id`` and return any displaced closer to be run outside the lock."""
        with self._lock:
            displaced = self._windows.get(window_id)
            self._windows[window_id] = closer
        if self._on_change is not None:
            self._on_change()
        return displaced if displaced is not None and displaced is not closer else None

    def deregister(self, window_id: str, closer: Callable[[], None]) -> None:
        """Remove ``window_id`` only when ``closer`` still owns it, so a replaced connection cannot unregister its successor."""
        changed = False
        with self._lock:
            if self._windows.get(window_id) is closer:
                del self._windows[window_id]
                changed = True
        if changed and self._on_change is not None:
            self._on_change()

    def count(self) -> int:
        """Return the number of live registered windows (the keepalive refcount)."""
        with self._lock:
            return len(self._windows)

    def clear(self) -> list[Callable[[], None]]:
        """Drop every registration and return the closers so a shutdown can unblock all parked reads."""
        with self._lock:
            closers = list(self._windows.values())
            self._windows.clear()
        if closers and self._on_change is not None:
            self._on_change()
        return closers


class EngineExitPolicy:
    """Evaluate the parent-watch self-quiesce rule with a bounded linger (CONTRACT).

    Exit condition (parent-watch mode only): the keepalive refcount is zero AND no active driven session
    AND no owned child. When first satisfied, a linger of ``LINGER_SECONDS`` must elapse before teardown; a
    keepalive registration (refcount rising above zero) during the window cancels it. Teardown is also
    blocked while a control request is in flight; a keepalive drop during a parked long-poll therefore
    defers teardown until the poll settles because the linger has not yet elapsed and/or a request is still
    in flight.

    Inputs are injected zero-arg predicates read at evaluation time: ``refcount`` (int),
    ``has_active_driven`` (bool), ``has_owned_child`` (bool), ``control_in_flight`` (bool), plus a
    monotonic ``clock``. Output: :meth:`should_exit` returns True exactly once the rule and its linger are
    both satisfied. State: only the monotonic timestamp at which the idle condition first held. No I/O.
    """

    def __init__(
        self,
        *,
        refcount: Callable[[], int],
        has_active_driven: Callable[[], bool],
        has_owned_child: Callable[[], bool],
        control_in_flight: Callable[[], bool],
        clock: Callable[[], float],
        linger_seconds: float = LINGER_SECONDS,
    ) -> None:
        """Bind the live-state predicates, the monotonic clock, and the linger budget."""
        self._refcount = refcount
        self._has_active_driven = has_active_driven
        self._has_owned_child = has_owned_child
        self._control_in_flight = control_in_flight
        self._clock = clock
        self._linger_seconds = linger_seconds
        self._idle_since: float | None = None

    def _idle(self) -> bool:
        """True when the refcount is zero with no active driven session and no owned child."""
        return (
            self._refcount() == 0
            and not self._has_active_driven()
            and not self._has_owned_child()
        )

    def should_exit(self, *, ignore_linger: bool = False) -> bool:
        """Return True when the engine must self-quiesce; track/cancel the linger as the idle state changes.

        ``ignore_linger`` collapses the wait for the stdin-EOF path, which may quiesce immediately when
        already idle. Teardown never proceeds while a control request is in flight, so a drop during a
        parked long-poll defers until the poll settles.
        """
        if not self._idle():
            self._idle_since = None
            return False
        if self._control_in_flight():
            return False
        if ignore_linger:
            return True
        now = self._clock()
        if self._idle_since is None:
            self._idle_since = now
            return False
        return now - self._idle_since >= self._linger_seconds


def validate_window_id(value: Any) -> str | None:
    """Return a bounded nonempty ``window_id`` string, or ``None`` when the value violates the CONTRACT.

    Contract: ``window_id`` is a nonempty string of at most 128 characters with no NUL. A ``None`` return
    signals the caller to answer the canonical fields-required denial without registering anything.
    """
    if not isinstance(value, str) or not value or len(value) > 128 or "\x00" in value:
        return None
    return value


__all__ = [
    "LINGER_SECONDS",
    "OWNER_EXTENSION_SILENT",
    "OWNER_VISIBLE_TERMINAL",
    "KeepaliveRegistry",
    "EngineExitPolicy",
    "validate_window_id",
]
