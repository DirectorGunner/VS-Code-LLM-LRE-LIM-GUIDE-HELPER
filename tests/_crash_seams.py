"""Crash-boundary seams for later recovery drills (plan task 0.4).

Three named, deterministic boundaries a later task injects a failure at, without editing any
production module:

* ``kill_between_statements`` — the process dies between two SQL statements. The statement at the
  boundary never reaches the database and no ``COMMIT`` follows. The marker is ``SimulatedCrash``,
  a ``BaseException``, so ``db_retry.with_retry``'s ``except Exception`` (``db_retry.py:58``) does
  not convert it into a retry or issue a ``ROLLBACK`` — the faithful shape of a killed process,
  where the surviving evidence is whatever SQLite's own connection teardown leaves behind.
* ``transport_loss`` — a loopback request is lost. The marker is ``ConnectionError``, an ordinary
  exception, because a transport fault is one the caller is *supposed* to handle
  (``vector_store.request`` catches ``(ConnectionError, OSError)``).
* ``swap_interruption`` — the shard cutover is interrupted at a named rename boundary of
  ``vector_funnel._swap``, leaving the exact intermediate state a recovery test must then assert
  against. Cited by symbol and by shape rather than by line: see ``SWAP_PHASES`` below.

Boundaries are counted, not timed, so a drill reproduces byte for byte. Each seam yields or carries
a ``CrashBoundary`` recording arrivals and whether the boundary was actually reached — a drill that
never reached its boundary proves nothing, and the count is how that is caught.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator, NoReturn
from unittest import mock


class SimulatedCrash(BaseException):
    """A simulated hard stop at a named boundary; ``except Exception:`` cannot absorb it."""

    def __init__(self, boundary: str, ordinal: int) -> None:
        super().__init__(f"simulated crash at boundary {boundary!r} (arrival {ordinal})")
        self.boundary = boundary
        self.ordinal = ordinal


@dataclass
class CrashBoundary:
    """One named boundary: trips on the ``after``-th arrival, once, and records what it saw."""

    name: str
    after: int = 1
    arrivals: int = 0
    tripped: bool = False
    seen: list[str] = field(default_factory=list)

    def arrive(self, detail: str = "") -> bool:
        self.arrivals += 1
        self.seen.append(detail)
        if self.tripped or self.arrivals != self.after:
            return False
        self.tripped = True
        return True

    def crash(self) -> NoReturn:
        raise SimulatedCrash(self.name, self.arrivals)


class KillingConnection:
    """A database connection that dies at a statement boundary instead of running that statement.

    Everything except ``execute``/``executemany`` forwards untouched, so the proxy stands in for a
    real connection anywhere one is accepted — including inside ``db_retry.with_retry``.
    """

    def __init__(self, conn: Any, boundary: CrashBoundary, match: str | None) -> None:
        self._conn = conn
        self.crash_boundary = boundary
        self._match = match.upper() if match else None
        self.statements: list[str] = []

    def _checkpoint(self, sql: str) -> None:
        normalized = " ".join(str(sql).split()).upper()
        if self._match is not None and self._match not in normalized:
            return
        if self.crash_boundary.arrive(normalized):
            self.crash_boundary.crash()

    def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
        self._checkpoint(sql)
        self.statements.append(str(sql))
        return self._conn.execute(sql, *args, **kwargs)

    def executemany(self, sql: str, *args: Any, **kwargs: Any) -> Any:
        self._checkpoint(sql)
        self.statements.append(str(sql))
        return self._conn.executemany(sql, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


def kill_between_statements(
    conn: Any,
    *,
    boundary: str,
    after: int = 1,
    match: str | None = None,
) -> KillingConnection:
    """Wrap ``conn`` so the ``after``-th statement at the named boundary crashes before it runs.

    ``match`` restricts counting to statements containing that fragment, so a boundary can be named
    for the work it guards ('the second INSERT') rather than for the transaction's bookkeeping.
    """
    return KillingConnection(conn, CrashBoundary(boundary, after), match)


@contextmanager
def transport_loss(
    *,
    boundary: str,
    after: int = 1,
    phase: str = "before_send",
) -> Iterator[CrashBoundary]:
    """Lose the ``after``-th loopback request at the named boundary.

    ``before_send`` loses the request; ``after_send`` delivers it and loses the reply, which is the
    case where the peer has already acted and the caller cannot know it.
    """
    if phase not in {"before_send", "after_send"}:
        raise ValueError(f"unknown transport-loss phase: {phase!r}")

    from kaizen_components.orchestration import loopback

    mark = CrashBoundary(boundary, after)
    delegate = loopback.send_request

    def lossy(*args: Any, **kwargs: Any) -> Any:
        if not mark.arrive(phase):
            return delegate(*args, **kwargs)
        if phase == "after_send":
            delegate(*args, **kwargs)
        raise ConnectionError(f"simulated transport loss at boundary {boundary!r} ({phase})")

    with mock.patch.object(loopback, "send_request", lossy):
        yield mark


# Boundaries of the funnel's rename cutover in ``vector_funnel._swap``. Keyed to the SHAPE of that
# cutover, not to a line span: the span citation has now drifted four times (``:331-337`` ->
# ``:385-399`` -> ``:452-507``; see 2.3 ledger:58 and 2.4 ledger:101), and ``_swap`` moved again by
# ~100 lines during Stage 6, so a line number is the one thing here guaranteed to be wrong.
#
# The shape is what the ordinals below actually depend on, and it is stable: the success path is
# exactly two ``os.rename`` calls inside the shard directory — retire the live shard, then install
# the candidate — and a third rename runs only inside the rollback around the install, which never
# reaches ordinal 2. (That rollback catches ``BaseException``, not ``OSError``; this comment said
# ``OSError`` until task S1, which is prose drift rather than an ordinal change.) The swap-intent
# journal ``_replace_shard`` records before the first rename is a file write, not a rename, and is
# outside the count by construction. ``swap_interruption`` also scopes by path, so renames elsewhere
# in the module cannot perturb it.
SWAP_PHASES = {
    "before_retire": (1, "before"),   # nothing moved yet
    "before_install": (2, "before"),  # live shard renamed away; the replacement is still staged
    "after_install": (2, "after"),    # replacement is live; the retired copy is not yet unlinked
}


@contextmanager
def swap_interruption(
    *,
    boundary: str,
    scope: str | os.PathLike[str],
    phase: str = "before_install",
) -> Iterator[CrashBoundary]:
    """Interrupt a rename-based cutover at a named boundary, counting only renames inside ``scope``.

    Scoping matters: ``os.rename`` is patched for the whole process during the window, and an
    unrelated rename must neither trip the boundary nor be blocked by it.
    """
    if phase not in SWAP_PHASES:
        raise ValueError(f"unknown swap phase: {phase!r}")
    ordinal, when = SWAP_PHASES[phase]
    mark = CrashBoundary(boundary, ordinal)
    scope_key = os.path.normcase(os.path.abspath(os.fspath(scope)))
    delegate = os.rename

    def inside(path: Any) -> bool:
        key = os.path.normcase(os.path.abspath(os.fspath(path)))
        return key == scope_key or key.startswith(scope_key.rstrip("\\/") + os.sep)

    def interrupting(src: Any, dst: Any, **kwargs: Any) -> Any:
        if not (inside(src) and inside(dst)):
            return delegate(src, dst, **kwargs)
        trip = mark.arrive(f"{src} -> {dst}")
        if trip and when == "before":
            mark.crash()
        result = delegate(src, dst, **kwargs)
        if trip and when == "after":
            mark.crash()
        return result

    with mock.patch("os.rename", interrupting):
        yield mark
