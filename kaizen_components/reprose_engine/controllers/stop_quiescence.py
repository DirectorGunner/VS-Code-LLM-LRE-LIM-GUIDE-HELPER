"""Identity-pin and quiesce a Windows process tree before emergency termination."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from . import launcher_diagnostics as _diagnostics
from kaizen_components.message_display import capture as owned_capture, text as owned_text

from dataclasses import dataclass
from typing import Any, Callable

from ... import process_identity
from . import cleanup_failures


ProcessTable = dict[int, tuple[int, str]]
Identity = dict[str, Any]
STABLE_SCANS = 2
MAX_SCANS = 8
STABLE_SCAN_SLEEP = 0.01


class QuiescenceError(RuntimeError):
    """The target tree could not be pinned and suspended without uncertainty."""


def _normal_identity(value: Any, pid: int) -> Identity | None:
    if not isinstance(value, dict) or value.get("state") != "ok":
        return None
    created = value.get("creation_time_100ns")
    image = value.get("image_path")
    raw_pid = value.get("pid")
    if (
        not isinstance(raw_pid, int)
        or isinstance(raw_pid, bool)
        or raw_pid != pid
        or not isinstance(created, int)
        or isinstance(created, bool)
        or created < 1
        or not isinstance(image, str)
        or not image
    ):
        return None
    return {
        "state": "ok",
        "pid": raw_pid,
        "creation_time_100ns": created,
        "image_path": image,
    }


def descendant_pids(table: ProcessTable, pid: int) -> list[int]:
    """Return every table descendant of ``pid`` in parent-before-child order."""

    children: dict[int, list[int]] = {}
    for child, (parent, _) in table.items():
        children.setdefault(parent, []).append(child)
    found: list[int] = []
    frontier = [pid]
    seen = {pid}
    while frontier:
        current = frontier.pop()
        for child in children.get(current, ()):
            if child in seen:
                continue
            seen.add(child)
            found.append(child)
            frontier.append(child)
    return found


@dataclass(slots=True)
class _HeldTarget:
    identity: Identity
    token: int
    suspended: bool = True
    outcome: str | None = None
    handle_state: str = "owned"


def _close_held_handle(held: _HeldTarget, *, _display=None) -> dict[str, Any]:
    """Close an owned raw handle without making an interrupted close retryable."""

    if held.handle_state != "owned":
        return {"state": "failed", "reason": _diagnostics.append(_display, owned_text('rollback.handle.unresolved'))}
    held.handle_state = "closing"
    try:
        result = process_identity.close_handle(held.token)
        held.handle_state = "closed" if result.get("state") == "ok" else "owned"
    except Exception:
        held.handle_state = "owned"
        raise
    except BaseException:
        held.handle_state = "uncertain"
        raise
    return result


class QuiescedTree:
    """A stable target plan whose live members remain suspended on held identities."""

    def __init__(
        self,
        targets: list[Identity],
        held: dict[int, _HeldTarget],
        *,
        terminate: Callable[[int], bool] | None,
        resume: Callable[[int], bool] | None,
        capture: Callable[[int], Identity],
    ) -> None:
        self.targets = targets
        self._held = held
        self._terminate = terminate
        self._resume = resume
        self._capture = capture
        self._closed = False

    @property
    def has_live_targets(self) -> bool:
        return bool(self._held)

    def abort(self, *, _display=None) -> list[str]:
        """Resume every suspended target and close every held identity."""

        return self._release(resume_all=True, _display=_display)

    def terminate_all(self, *, _display=None) -> list[tuple[Identity, dict[str, str]]]:
        """Terminate descendants deepest-first, then the root, without releasing handles."""

        root_pid = self.targets[0]["pid"]
        descendants = [
            target for target in self.targets[1:] if target["pid"] in self._held
        ]
        root = [self.targets[0]] if root_pid in self._held else []
        results: list[tuple[Identity, dict[str, str]]] = []
        for target in [*reversed(descendants), *root]:
            held = self._held[target["pid"]]
            if self._terminate is None:
                if held.handle_state != "owned":
                    ok = False
                    detail_capture = owned_capture(owned_text('rollback.handle.held_unresolved'))
                    detail = detail_capture.canonical
                else:
                    raw = process_identity.terminate_handle(held.token)
                    ok = raw.get("state") == "ok"
                    detail_capture = owned_capture(raw.get("reason") or owned_text('rollback.termination.failed'), conversion='s')
                    detail = detail_capture.canonical
            else:
                try:
                    ok = bool(self._terminate(target["pid"]))
                    detail_capture = owned_capture(owned_text('rollback.termination.failed'))
                    detail = detail_capture.canonical
                except Exception as exc:  # noqa: BLE001 - injected failure is evidence
                    ok = False
                    detail_capture = owned_capture(exc, conversion='s')
                    detail = detail_capture.canonical
            held.outcome = "terminated" if ok else "failed"
            results.append(
                (
                    dict(target),
                    {"outcome": held.outcome, "detail": _diagnostics.append(_display, owned_capture("") if ok else detail_capture)},
                )
            )
        return results

    def release(self, *, resume_survivors: bool, _display=None) -> list[str]:
        """Close all handles, resuming targets not known terminated when requested."""

        return self._release(resume_all=resume_survivors, _display=_display)

    def _release(self, *, resume_all: bool, _display=None) -> list[str]:
        if self._closed:
            return []
        problems: list[str] = []
        interrupt: BaseException | None = None
        for pid, held in reversed(list(self._held.items())):
            if self._terminate is None and held.handle_state == "closed":
                self._held.pop(pid, None)
                continue
            if self._terminate is None and held.handle_state != "owned":
                problems.append(
                    _diagnostics.append(_display, owned_text('rollback.handle.pid_unresolved', pid=owned_capture(held.identity['pid'])))
                )
                continue
            released = True
            survivor: bool | None = None
            survivor_detail = ""
            survivor_capture = owned_capture("")
            if held.suspended:
                try:
                    raw = self._capture(held.identity["pid"])
                    if raw.get("state") != "ok":
                        if raw.get("reason") == process_identity.REASON_EXITED:
                            survivor = False
                        else:
                            survivor_capture = owned_capture(raw.get("reason") or owned_text('rollback.identity.unavailable'), conversion='s')
                            survivor_detail = survivor_capture.canonical
                    else:
                        current = _normal_identity(raw, held.identity["pid"])
                        if current is None:
                            survivor_capture = owned_capture(owned_text('rollback.identity.malformed'))
                            survivor_detail = survivor_capture.canonical
                        else:
                            survivor = process_identity.same_identity(
                                current, held.identity
                            )
                except BaseException as exc:  # noqa: BLE001 - inspect every held target
                    survivor_capture = owned_capture(owned_text('rollback.error.detail', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
                    survivor_detail = survivor_capture.canonical
                    if interrupt is None and not isinstance(exc, Exception):
                        interrupt = exc
            should_resume = held.suspended and resume_all and survivor is True
            if should_resume:
                try:
                    if self._resume is None:
                        result = process_identity.resume_handle(held.token)
                        ok = result.get("state") == "ok"
                        detail_capture = owned_capture(result.get("reason") or owned_text('rollback.resume.failed'), conversion='s')
                        detail = detail_capture.canonical
                    else:
                        ok = bool(self._resume(held.identity["pid"]))
                        detail_capture = owned_capture(owned_text('rollback.resume.failed'))
                        detail = detail_capture.canonical
                except BaseException as exc:  # noqa: BLE001 - close other held targets
                    ok = False
                    detail_capture = owned_capture(owned_text('rollback.error.detail', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
                    detail = detail_capture.canonical
                    if interrupt is None and not isinstance(exc, Exception):
                        interrupt = exc
                if not ok:
                    problems.append(_diagnostics.append(_display, owned_text('rollback.pid.detail', pid=owned_capture(held.identity['pid']), detail=detail_capture)))
                    released = False
                else:
                    held.suspended = False
            elif held.suspended and survivor is None:
                problems.append(
                    _diagnostics.append(_display, owned_text('rollback.survivor.identity', pid=owned_capture(held.identity['pid']),
                        detail=survivor_capture if survivor_detail else owned_capture(owned_text('rollback.survivor.absence'))))
                )
                released = False
            elif held.suspended and survivor is True:
                problems.append(_diagnostics.append(_display, owned_text('rollback.survivor.refused', pid=owned_capture(held.identity['pid']))))
                released = False
            if released and self._terminate is None:
                try:
                    close_display = []
                    closed = _close_held_handle(held, _display=close_display)
                except BaseException as exc:  # noqa: BLE001 - close other held handles
                    problems.append(
                        _diagnostics.append(_display, owned_text('rollback.handle.close_exception', pid=owned_capture(held.identity['pid']), error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
                    )
                    released = False
                    if interrupt is None and not isinstance(exc, Exception):
                        interrupt = exc
                else:
                    if closed.get("state") != "ok":
                        problems.append(
                            _diagnostics.append(_display, owned_text('rollback.handle.close_reason', pid=owned_capture(held.identity['pid']),
                                reason=_diagnostics.at(closed.get('reason') or owned_text('rollback.handle.close_failed'), close_display)))
                        )
                        released = False
            if released:
                self._held.pop(pid, None)
        self._closed = not self._held
        if interrupt is not None:
            if problems:
                interrupt.add_note("quiesced-tree release findings: " + "; ".join(problems))
            raise interrupt.with_traceback(interrupt.__traceback__)
        return problems


def _capture(capture: Callable[[int], Identity], pid: int) -> Identity:
    try:
        value = capture(pid)
    except Exception as exc:  # noqa: BLE001
        raise QuiescenceError(f"process {pid} identity unavailable: {shown_error(exc)}") from exc
    if not isinstance(value, dict):
        raise QuiescenceError(f"process {pid} identity is malformed")
    return value


def _pin_default(
    pid: int, expected: Identity | None, held: dict[int, _HeldTarget]
) -> _HeldTarget | None:
    opened = process_identity.open_process(pid, suspend=True)
    if opened.get("state") != "ok":
        if opened.get("reason") == process_identity.REASON_EXITED:
            return None
        raise _diagnostics.construct(QuiescenceError, 
            owned_text('rollback.pin.handle', pid=owned_capture(pid), reason=owned_capture(opened.get('reason') or process_identity.REASON_CAPTURE_FAILED))
        )
    handle = int(opened["handle"])
    try:
        raw = process_identity.identity_from_handle(handle, pid)
        if raw.get("state") != "ok":
            if raw.get("reason") == process_identity.REASON_EXITED:
                closing = _HeldTarget(expected or {"pid": pid}, handle, False)
                held[pid] = closing
                closed = _close_held_handle(closing)
                if closed.get("state") != "ok":
                    raise _diagnostics.construct(QuiescenceError, 
                        owned_text('rollback.pin.exited', pid=owned_capture(pid))
                    )
                held.pop(pid, None)
                return None
            raise _diagnostics.construct(QuiescenceError, 
                owned_text('rollback.pin.identity', pid=owned_capture(pid), reason=owned_capture(raw.get('reason') or process_identity.REASON_CAPTURE_FAILED))
            )
        current = _normal_identity(raw, pid)
        if current is None:
            raise _diagnostics.construct(QuiescenceError, owned_text('rollback.pin.malformed', pid=owned_capture(pid)))
        if expected is not None and not process_identity.same_identity(current, expected):
            closing = _HeldTarget(current, handle, False)
            held[pid] = closing
            closed = _close_held_handle(closing)
            if closed.get("state") != "ok":
                raise _diagnostics.construct(QuiescenceError, 
                    owned_text('rollback.pin.changed', pid=owned_capture(pid))
                )
            held.pop(pid, None)
            return None
        pinned = _HeldTarget(current, handle, True)
        held[pid] = pinned
        suspended = process_identity.suspend_handle(handle)
        if suspended.get("state") != "ok":
            raise _diagnostics.construct(QuiescenceError, 
                owned_text('rollback.pin.quiescence', pid=owned_capture(pid), reason=owned_capture(suspended.get('reason') or process_identity.REASON_QUIESCE_FAILED))
            )
        return pinned
    except BaseException as primary:
        if held.get(pid) is not None and held[pid].token == handle:
            raise
        problems: list[str] = []
        problem_display = []
        cleanup_interrupt: BaseException | None = None
        closing = _HeldTarget(expected or {"pid": pid}, handle, False)
        held[pid] = closing
        close_display = []
        try:
            closed = _close_held_handle(closing, _display=close_display)
        except BaseException as exc:  # noqa: BLE001 - preserve the triggering exception
            problems.append(_diagnostics.append(problem_display, owned_text('rollback.pin.close_exception', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc))))
            if not isinstance(exc, Exception):
                cleanup_interrupt = exc
        else:
            if closed.get("state") != "ok":
                problems.append(
                    _diagnostics.append(problem_display, owned_text('rollback.pin.close_reason', reason=_diagnostics.at(closed.get('reason') or owned_text('rollback.handle.close_failed'), close_display)))
                )
            else:
                held.pop(pid, None)
        if cleanup_interrupt is not None and isinstance(primary, Exception):
            cleanup_interrupt.add_note(
                f"partial pin failed first: {type(primary).__name__}: {shown_error(primary)}"
            )
            raise cleanup_interrupt.with_traceback(cleanup_interrupt.__traceback__)
        if problems:
            detail_capture = owned_capture(owned_text('rollback.pin.cleanup', pid=owned_capture(pid), details=_diagnostics.joined_values(problems, problem_display)))
            detail = detail_capture.canonical
            if not isinstance(primary, Exception):
                primary.add_note(detail)
                raise
            raise _diagnostics.construct(QuiescenceError, owned_text('rollback.pin.primary_cleanup', primary=owned_capture(primary), detail=detail_capture)) from primary
        raise


def _pin_injected(
    pid: int,
    expected: Identity | None,
    capture: Callable[[int], Identity],
    quiesce: Callable[[int], bool],
    resume: Callable[[int], bool],
    held: dict[int, _HeldTarget],
) -> _HeldTarget | None:
    raw = _capture(capture, pid)
    if raw.get("state") != "ok":
        if raw.get("reason") == process_identity.REASON_EXITED:
            return None
        raise QuiescenceError(
            f"process {pid} identity unavailable: {raw.get('reason') or 'capture failed'}"
        )
    current = _normal_identity(raw, pid)
    if current is None:
        raise QuiescenceError(f"process {pid} identity is malformed")
    if expected is not None and not process_identity.same_identity(current, expected):
        return None
    pinned = _HeldTarget(current, pid, True)
    held[pid] = pinned
    try:
        suspended = bool(quiesce(pid))
    except BaseException:
        raise
    if not suspended:
        raise QuiescenceError(f"process {pid} quiescence failed")
    after = _capture(capture, pid)
    verified = _normal_identity(after, pid)
    if verified is None or not process_identity.same_identity(current, verified):
        raise QuiescenceError(f"process {pid} identity changed during quiescence")
    return pinned


def quiesce_tree(
    root_identity: Identity,
    stored_targets: list[Identity],
    *,
    read_table: Callable[[], ProcessTable],
    capture: Callable[[int], Identity],
    terminate: Callable[[int], bool] | None,
    quiesce: Callable[[int], bool] | None,
    resume: Callable[[int], bool] | None,
    pause: Callable[[float], None],
    on_acquired: Callable[[QuiescedTree], None] | None = None,
) -> QuiescedTree:
    """Return a stable, suspended tree or resume and close every partial acquisition."""

    injected = terminate is not None
    if injected and (quiesce is None or resume is None):
        raise QuiescenceError(
            "injected termination requires quiesce and resume callbacks"
        )
    targets = [dict(root_identity)]
    for target in stored_targets:
        if target["pid"] != root_identity["pid"]:
            targets.append(dict(target))
    held: dict[int, _HeldTarget] = {}
    tree = QuiescedTree(
        targets, held, terminate=terminate, resume=resume, capture=capture
    )

    def pin(pid: int, expected: Identity | None) -> _HeldTarget | None:
        if injected:
            assert quiesce is not None and resume is not None
            return _pin_injected(pid, expected, capture, quiesce, resume, held)
        return _pin_default(pid, expected, held)

    try:
        if on_acquired is not None:
            on_acquired(tree)
        for target in list(targets):
            pin(target["pid"], target)

        stable = 0
        for _ in range(MAX_SCANS):
            table = read_table()
            discovered: list[int] = []
            for anchor in tuple(held):
                for pid in descendant_pids(table, anchor):
                    if pid not in discovered:
                        discovered.append(pid)
            added = False
            unresolved = False
            by_pid = {target["pid"]: target for target in targets}
            for pid in discovered:
                if pid in held:
                    continue
                expected = by_pid.get(pid)
                pinned = pin(pid, expected)
                if pinned is None and expected is not None:
                    pinned = pin(pid, None)
                if pinned is None:
                    unresolved = True
                    continue
                if expected is None:
                    targets.append(dict(pinned.identity))
                else:
                    index = next(
                        index for index, target in enumerate(targets)
                        if target["pid"] == pid
                    )
                    targets[index] = dict(pinned.identity)
                added = True
            if added or unresolved:
                stable = 0
            else:
                stable += 1
                if stable >= STABLE_SCANS:
                    return tree
            pause(STABLE_SCAN_SLEEP)
        raise _diagnostics.construct(QuiescenceError, owned_text('rollback.tree.unstable'))
    except BaseException as exc:
        cleanup_display = []
        try:
            cleanup = tree.abort(_display=cleanup_display) if type(tree) is QuiescedTree else tree.abort()
        except BaseException as cleanup_error:  # noqa: BLE001 - keep the trigger primary
            cleanup_failures.reraise_with_cleanup(
                exc,
                cleanup_error,
                primary_label="quiescence failed first",
                cleanup_label="quiescence cleanup failed",
            )
        if not isinstance(exc, Exception):
            if cleanup:
                exc.add_note("quiescence resume failures: " + "; ".join(cleanup))
            raise
        if isinstance(exc, QuiescenceError):
            problem_capture = owned_capture(exc, conversion='s')
            problem = problem_capture.canonical
        else:
            problem_capture = owned_capture(owned_text('rollback.tree.table', error=owned_capture(exc)))
            problem = problem_capture.canonical
        if cleanup:
            problem_capture = owned_capture(owned_text('rollback.tree.resume', problem=problem_capture, cleanup=_diagnostics.joined_values(cleanup, cleanup_display)))
            problem = problem_capture.canonical
        raise _diagnostics.captured_failure(QuiescenceError, problem_capture) from exc


__all__ = [
    "QuiescenceError",
    "QuiescedTree",
    "descendant_pids",
    "quiesce_tree",
]
