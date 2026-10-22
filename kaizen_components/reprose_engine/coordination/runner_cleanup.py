"""Owned runner-process and scheduler teardown helpers."""

from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from ..runners.provider_process import ProviderChild, spawn_provider
from ..runners.provider_ownership import OwnerRecord, close_owner_streams


@dataclass(frozen=True, slots=True)
class ProcessCleanup:
    """Evidence produced while closing one owned runner transport."""

    tree_absent: bool
    threads_stopped: bool
    problems: tuple[str, ...]
    streams_closed: bool = True
    interrupt: BaseException | None = None
    normal_close_error: str | None = None

    @property
    def proven(self) -> bool:
        return self.tree_absent and self.threads_stopped and self.streams_closed


@dataclass(frozen=True, slots=True)
class ClientCleanup:
    """Aggregate cleanup evidence for a set of scheduler clients."""

    unresolved: frozenset[str]
    problems: tuple[str, ...]
    interrupt: BaseException | None = None


@dataclass(frozen=True, slots=True)
class ThreadCleanup:
    """Exit evidence for scheduler-owned worker threads."""

    live: tuple[threading.Thread, ...]
    problems: tuple[str, ...]
    interrupt: BaseException | None = None


def spawn_runner(
    command: Sequence[str],
    cwd: Path,
    *,
    handoff: Callable[[ProviderChild], None] | None = None,
) -> ProviderChild:
    """Start one runner in the provider process-tree containment primitive."""

    return spawn_provider(
        command,
        cwd=str(cwd),
        env=None,
        stdin=subprocess.PIPE,  # type: ignore[arg-type]
        _handoff=handoff,
    )


def _remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _finding(label: str, error: BaseException) -> str:
    detail = str(error)
    suffix = f": {detail}" if detail else ""
    return f"{label}: {type(error).__name__}{suffix}"


def _remember_interrupt(
    current: BaseException | None, error: BaseException
) -> BaseException | None:
    if current is None and not isinstance(error, Exception):
        return error
    return current


def _close_stream(
    name: str, stream: Any, problems: list[str], interrupt: BaseException | None
) -> tuple[bool, BaseException | None]:
    """Attempt a stream close and independently prove its closed state."""

    if stream is None:
        return True, interrupt
    try:
        stream.close()
    except BaseException as exc:  # noqa: BLE001 - proof and later phases still run
        problems.append(_finding(f"runner {name} close failed", exc))
        interrupt = _remember_interrupt(interrupt, exc)
    try:
        closed = getattr(stream, "closed") is True
    except BaseException as exc:  # noqa: BLE001 - every stream must still be inspected
        problems.append(_finding(f"runner {name} close proof failed", exc))
        interrupt = _remember_interrupt(interrupt, exc)
        return False, interrupt
    if not closed:
        problems.append(f"runner {name} remained open")
    return closed, interrupt


def _finalize_child_owner(
    child: ProviderChild,
    deadline: float,
    problems: list[str],
    interrupt: BaseException | None,
) -> tuple[bool, BaseException | None]:
    """Retire proven-closed pipes, then prove and release their owner."""

    owner = getattr(child, "_owner", None)
    if not isinstance(owner, OwnerRecord):
        return True, interrupt
    try:
        owner_problems, owner_interrupt = close_owner_streams(owner)
    except BaseException as exc:  # noqa: BLE001 - retry must retain ownership
        problems.append(_finding("runner ownership stream proof failed", exc))
        return False, _remember_interrupt(interrupt, exc)
    problems.extend(owner_problems)
    if owner_interrupt is not None:
        interrupt = _remember_interrupt(interrupt, owner_interrupt)
    try:
        child.prove_absent(_remaining(deadline))
    except BaseException as exc:  # noqa: BLE001 - inspect post-effect state
        problems.append(_finding("runner ownership release proof failed", exc))
        interrupt = _remember_interrupt(interrupt, exc)
    try:
        released = owner.state == "released" and not owner.owns_resources
    except BaseException as exc:  # noqa: BLE001 - release must be proven
        problems.append(_finding("runner ownership state proof failed", exc))
        return False, _remember_interrupt(interrupt, exc)
    if not released:
        problems.append("runner provider ownership remained active")
    return released, interrupt


def close_runner(
    child: ProviderChild,
    threads: Sequence[threading.Thread | None],
    *,
    timeout: float,
    tree_already_absent: bool = False,
    graceful: bool = False,
) -> ProcessCleanup:
    """Attempt every close phase and return exact tree/thread proof state."""

    deadline = time.monotonic() + max(0.0, timeout)
    process = child.process
    problems: list[str] = []
    interrupt: BaseException | None = None
    owner = getattr(child, "_owner", None)
    tree_absent = tree_already_absent
    streams_closed = True
    normal_close_error = None
    closed, interrupt = _close_stream("stdin", process.stdin, problems, interrupt)
    streams_closed = streams_closed and closed
    if graceful and not tree_absent:
        if not closed or interrupt is not None:
            normal_close_error = "runner normal close could not deliver stdin EOF"
        else:
            try:
                # Reserve force/proof time inside the same deadline, including short closes.
                code = process.wait(timeout=_remaining(deadline) / 2)
            except subprocess.TimeoutExpired:
                normal_close_error = "runner did not exit during bounded EOF close"
            except BaseException as exc:  # noqa: BLE001 - force/proof must still run
                normal_close_error = _finding("runner EOF wait failed", exc)
                interrupt = _remember_interrupt(interrupt, exc)
            else:
                if code != 0:
                    normal_close_error = f"runner exited with code {code} during EOF close"
                try:
                    child.prove_absent(0.0)
                except BaseException as exc:  # noqa: BLE001 - descendants still require force
                    normal_close_error = normal_close_error or _finding(
                        "runner EOF tree absence proof failed", exc
                    )
                    interrupt = _remember_interrupt(interrupt, exc)
                else:
                    tree_absent = True
        if normal_close_error is not None:
            problems.append(normal_close_error)
    if not tree_absent:
        try:
            child.terminate_tree()
        except BaseException as exc:  # noqa: BLE001 - absence proof must still run
            problems.append(_finding("runner tree termination failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
        try:
            process.wait(timeout=min(1.0, _remaining(deadline)))
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except BaseException as exc:  # noqa: BLE001 - proof must still run
                problems.append(_finding("runner root fallback termination failed", exc))
                interrupt = _remember_interrupt(interrupt, exc)
            try:
                process.wait(timeout=min(1.0, _remaining(deadline)))
            except BaseException as exc:  # noqa: BLE001 - proof must still run
                problems.append(_finding("runner root reap failed", exc))
                interrupt = _remember_interrupt(interrupt, exc)
        except BaseException as exc:  # noqa: BLE001 - proof must still run
            problems.append(_finding("runner root reap failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
        try:
            child.prove_absent(_remaining(deadline))
        except BaseException as exc:  # noqa: BLE001 - stream/thread cleanup must still run
            problems.append(_finding("runner tree absence proof failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
        else:
            tree_absent = True
    for name, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
        closed, interrupt = _close_stream(name, stream, problems, interrupt)
        streams_closed = streams_closed and closed
    live_threads: list[str] = []
    for thread in threads:
        if thread is None:
            continue
        try:
            if thread is threading.current_thread():
                if thread.is_alive():
                    live_threads.append(thread.name)
                continue
            if thread.is_alive():
                thread.join(timeout=_remaining(deadline))
            if thread.is_alive():
                live_threads.append(thread.name)
        except BaseException as exc:  # noqa: BLE001 - inspect every reader
            live_threads.append(thread.name)
            problems.append(_finding(f"runner thread {thread.name} proof failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
    if live_threads:
        problems.append("runner threads remained alive: " + ", ".join(live_threads))
    if tree_absent and streams_closed and not live_threads:
        released, interrupt = _finalize_child_owner(
            child, deadline, problems, interrupt
        )
        streams_closed = streams_closed and released
    proven = tree_absent and not live_threads and streams_closed
    if isinstance(owner, OwnerRecord) and not proven:
        try:
            owner.retain_unproven_cleanup()
        except BaseException as exc:  # noqa: BLE001 - retain fail-closed state
            problems.append(_finding("runner ownership retention failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
    return ProcessCleanup(
        tree_absent,
        not live_threads,
        tuple(problems),
        streams_closed,
        interrupt,
        normal_close_error,
    )


def close_clients(clients: Sequence[tuple[str, Any]]) -> ClientCleanup:
    """Close every scheduler client and retain names whose cleanup is unproven."""

    problems: list[str] = []
    unresolved: set[str] = set()
    interrupt: BaseException | None = None
    for name, client in clients:
        failure: BaseException | None = None
        try:
            client.close()
        except BaseException as exc:  # noqa: BLE001 - every client must be attempted
            failure = exc
            problems.append(_finding(f"{name} close failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
        try:
            proof = getattr(client, "cleanup_proven", None)
        except BaseException as exc:  # noqa: BLE001 - later clients must still be inspected
            proof = False
            problems.append(_finding(f"{name} cleanup proof failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
        if proof is not True:
            unresolved.add(name)
            problems.append(f"{name} cleanup remains unproven")
        elif failure is not None and not isinstance(failure, Exception):
            interrupt = _remember_interrupt(interrupt, failure)
    return ClientCleanup(frozenset(unresolved), tuple(problems), interrupt)


def join_threads(
    threads: Sequence[threading.Thread], *, deadline: float
) -> ThreadCleanup:
    """Join every non-current thread and return all live/uninspectable workers."""

    live: list[threading.Thread] = []
    problems: list[str] = []
    interrupt: BaseException | None = None
    for thread in threads:
        try:
            if thread is threading.current_thread():
                if thread.is_alive():
                    live.append(thread)
                continue
            if thread.is_alive():
                thread.join(timeout=_remaining(deadline))
            if thread.is_alive():
                live.append(thread)
        except BaseException as exc:  # noqa: BLE001 - inspect every worker
            live.append(thread)
            problems.append(_finding(f"worker thread {thread.name} proof failed", exc))
            interrupt = _remember_interrupt(interrupt, exc)
    if live:
        problems.append("worker threads remained alive: " + ", ".join(row.name for row in live))
    return ThreadCleanup(tuple(live), tuple(problems), interrupt)


__all__ = [
    "ClientCleanup",
    "ProcessCleanup",
    "ThreadCleanup",
    "close_clients",
    "close_runner",
    "join_threads",
    "spawn_runner",
]
