"""Rollback of partially started detached controllers: the started controller record and its rollback error, exact root stops and reaps on Windows and POSIX, and the rollback of every started row."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Sequence

from kaizen_components.message_display import capture as owned_capture, exception as display_exception, text as owned_text

from ... import process_identity
from . import launcher_diagnostics as _diagnostics
from . import stop_control

POSIX_SIGKILL = getattr(signal, "SIGKILL", 9)


class LauncherRollbackError(RuntimeError):
    """A partial detached-controller launch could not be proven rolled back."""


@dataclass(slots=True)
class _StartedController:
    process: subprocess.Popen | None
    identity: dict[str, Any] | None
    activated: bool
    log_path: str = ""
    job: Any = None

    @property
    def pid(self) -> int:
        if self.process is None:
            raise display_exception(LauncherRollbackError, 'launcher.process.missing')
        return self.process.pid


def _stop_exact_root(
    started: _StartedController,
    *, _display=None,
) -> tuple[str, BaseException | None]:
    """Terminate through Popen's retained handle and return why absence was not proven."""

    problems: list[str] = []
    problem_display = []
    interrupt: BaseException | None = None
    if started.process is None:
        return _diagnostics.append(_display, owned_text('rollback.root.handle')), None
    try:
        if started.process.poll() is None:
            started.process.terminate()
    except BaseException as exc:  # noqa: BLE001 - wait may still prove the process absent
        problems.append(_diagnostics.append(problem_display, owned_text('rollback.root.terminate', error=owned_capture(exc))))
        if not isinstance(exc, Exception):
            interrupt = exc
    try:
        started.process.wait(timeout=5.0)
    except BaseException as exc:  # noqa: BLE001 - poll below is the absence proof
        problems.append(_diagnostics.append(problem_display, owned_text('rollback.root.wait', error=owned_capture(exc))))
        if interrupt is None and not isinstance(exc, Exception):
            interrupt = exc
    if started.process.poll() is None:
        problem = _diagnostics.joined_values(problems, problem_display)
        return _diagnostics.append(_display, problem if problem.canonical else owned_capture(owned_text('rollback.root.live'))), interrupt
    return "", interrupt


def _rollback_windows(started: Sequence[_StartedController]) -> None:
    failures: list[str] = []
    failure_display = []
    interrupt: BaseException | None = None
    uncontained = []
    for row in started:
        if row.job is None:
            uncontained.append(row)
            continue
        from . import launcher_job

        result = launcher_job.terminate_and_wait(row.job.name)
        if result.get("state") != "empty":
            failures.append(_diagnostics.append(failure_display, owned_text('rollback.job.unproven', result=owned_capture(result))))
        else:
            root_display = []
            problem, cleanup_interrupt = _stop_exact_root(row, _display=root_display)
            interrupt = interrupt or cleanup_interrupt
            if problem:
                failures.append(_diagnostics.append(failure_display, _diagnostics.at(problem, root_display)))
    started = uncontained
    active = [row for row in started if row.activated]
    suspended = [row for row in started if not row.activated]
    for row in reversed(suspended):
        root_display = []
        problem, cleanup_interrupt = _stop_exact_root(row, _display=root_display)
        interrupt = interrupt or cleanup_interrupt
        if problem:
            failures.append(
                _diagnostics.append(failure_display, owned_text('rollback.root.suspended', pid=owned_capture(row.pid), problem=_diagnostics.at(problem, root_display)))
            )
    if not active:
        if interrupt is not None:
            if failures:
                interrupt.add_note("launcher rollback findings: " + "; ".join(failures))
            raise interrupt.with_traceback(interrupt.__traceback__)
        if failures:
            raise _diagnostics.captured_failure(LauncherRollbackError, _diagnostics.joined_values(failures, failure_display))
        return
    for row in reversed(active):
        expected = stop_control._normal_identity(row.identity, pid=row.pid)
        if expected is None:
            root_display = []
            problem, cleanup_interrupt = _stop_exact_root(row, _display=root_display)
            interrupt = interrupt or cleanup_interrupt
            failures.append(
                _diagnostics.append(failure_display, owned_text('rollback.root.unpinned', pid=owned_capture(row.pid),
                    problem=owned_capture(owned_text('rollback.optional', detail=_diagnostics.at(problem, root_display))) if problem else owned_capture('')))
            )
            continue
        try:
            tree = stop_control.stop_quiescence.quiesce_tree(
                expected,
                [],
                read_table=lambda: stop_control._validated_table(
                    stop_control._read_table
                ),
                capture=process_identity.capture_identity,
                terminate=None,
                quiesce=None,
                resume=None,
                pause=time.sleep,
            )
        except BaseException as exc:  # noqa: BLE001 - attempt every owned controller
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
            root_display = []
            root_problem, cleanup_interrupt = _stop_exact_root(row, _display=root_display)
            interrupt = interrupt or cleanup_interrupt
            failures.append(
                _diagnostics.append(failure_display, owned_text('rollback.quiescence.failed', pid=owned_capture(row.pid), error=owned_capture(exc),
                    root_problem=owned_capture(owned_text('rollback.root.failed_suffix', problem=_diagnostics.at(root_problem, root_display))) if root_problem else owned_capture('')))
            )
            continue
        target_failures: list[str] = []
        target_display = []
        absent = False
        detail_capture = owned_capture(owned_text('rollback.absence.unproven'))
        detail = detail_capture.canonical
        try:
            termination_display = []
            outcomes = (tree.terminate_all(_display=termination_display)
                        if type(tree) is stop_control.stop_quiescence.QuiescedTree else tree.terminate_all())
            for outcome_index, (target, outcome) in enumerate(outcomes):
                if outcome["outcome"] == "failed":
                    target_failures.append(_diagnostics.append(target_display, owned_text('rollback.pid.detail', pid=owned_capture(target['pid']), detail=_diagnostics.at(outcome['detail'], termination_display, outcome_index))))
            proof_display = []
            absent, detail = stop_control._prove_absence(
                stop_control._read_table,
                process_identity.capture_identity,
                tree.targets,
                row.pid,
                time.sleep, _display=proof_display,
            )
            detail_capture = _diagnostics.at(detail, proof_display)
        except BaseException as exc:  # noqa: BLE001 - release must still run
            detail_capture = owned_capture(owned_text('rollback.proof.failed', error=owned_capture(exc)))
            detail = detail_capture.canonical
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
        cleanup_display = []
        try:
            if type(tree) is stop_control.stop_quiescence.QuiescedTree:
                cleanup = tree.release(resume_survivors=bool(target_failures or not absent), _display=cleanup_display)
            else:
                cleanup = tree.release(resume_survivors=bool(target_failures or not absent))
        except BaseException as exc:  # noqa: BLE001 - aggregate every rollback failure
            cleanup = [_diagnostics.append(cleanup_display, owned_text('rollback.release.failed', error=owned_capture(exc)))]
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
        if target_failures or not absent or cleanup:
            reasons = [*target_failures]
            reasons_display = [*target_display]
            if not absent:
                reasons.append(detail)
                reasons_display.append(detail_capture)
            reasons.extend(cleanup)
            reasons_display.extend(cleanup_display if len(cleanup_display) == len(cleanup) else [None] * len(cleanup))
            reason = _diagnostics.joined_values(reasons, reasons_display)
            failures.append(_diagnostics.append(failure_display, owned_text('rollback.controller.unproven', pid=owned_capture(row.pid), reason=reason)))
    if interrupt is not None:
        if failures:
            interrupt.add_note("launcher rollback findings: " + "; ".join(failures))
        raise interrupt.with_traceback(interrupt.__traceback__)
    if failures:
        raise _diagnostics.captured_failure(LauncherRollbackError, _diagnostics.joined_values(failures, failure_display))


def _process_group_absence(pid: int, *, _display=None) -> tuple[bool, str]:
    try:
        getattr(os, "killpg")(pid, 0)
    except ProcessLookupError:
        return True, ""
    except Exception as exc:  # noqa: BLE001 - inability to inspect is not absence
        return False, _diagnostics.append(_display, owned_text('rollback.group.absence', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
    return False, _diagnostics.append(_display, owned_text('rollback.group.live'))


def _reap_root(
    row: _StartedController, timeout: float, *, _display=None
) -> tuple[bool, list[str], BaseException | None]:
    if row.process is None:
        return False, [_diagnostics.append(_display, owned_text('rollback.reap.handle'))], None
    problems: list[str] = []
    interrupt: BaseException | None = None
    for _ in range(2):
        try:
            row.process.wait(timeout=timeout)
            return True, problems, interrupt
        except subprocess.TimeoutExpired:
            return False, problems, interrupt
        except BaseException as exc:  # noqa: BLE001 - interrupted waits are retried
            problems.append(
                _diagnostics.append(_display, owned_text('rollback.reap.wait', pid=owned_capture(row.pid), error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
            )
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
    return False, problems, interrupt


def _rollback_posix(started: Sequence[_StartedController]) -> None:
    failures: list[str] = []
    failure_display = []
    interrupt: BaseException | None = None
    for row in reversed(started):
        reaped = False
        try:
            getattr(os, "killpg")(row.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except BaseException as exc:  # noqa: BLE001 - attempt every process group
            failures.append(_diagnostics.append(failure_display, owned_text('rollback.group.signal', pid=owned_capture(row.pid), error=owned_capture(exc))))
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
        reap_display = []
        reaped, reap_problems, reap_interrupt = _reap_root(row, 5.0, _display=reap_display)
        failures.extend(reap_problems)
        failure_display.extend(reap_display)
        interrupt = interrupt or reap_interrupt
        try:
            group_display = []
            absent, detail = _process_group_absence(row.pid, _display=group_display)
            detail_capture = _diagnostics.at(detail, group_display)
        except BaseException as exc:  # noqa: BLE001 - force cleanup still follows
            detail_capture = owned_capture(owned_text('rollback.group.probe', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
            absent, detail = False, detail_capture.canonical
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
        if not absent:
            try:
                getattr(os, "killpg")(row.pid, POSIX_SIGKILL)
            except ProcessLookupError:
                pass
            except BaseException as exc:  # noqa: BLE001 - reap and proof must still run
                failures.append(
                    _diagnostics.append(failure_display, owned_text('rollback.group.forced', pid=owned_capture(row.pid), error=owned_capture(exc)))
                )
                if interrupt is None and not isinstance(exc, Exception):
                    interrupt = exc
        if not reaped or not absent:
            reap_display = []
            reaped, reap_problems, reap_interrupt = _reap_root(row, 5.0, _display=reap_display)
            failures.extend(reap_problems)
            failure_display.extend(reap_display)
            interrupt = interrupt or reap_interrupt
        try:
            group_display = []
            absent, detail = _process_group_absence(row.pid, _display=group_display)
            detail_capture = _diagnostics.at(detail, group_display)
        except BaseException as exc:  # noqa: BLE001 - retain exact interruption
            detail_capture = owned_capture(owned_text('rollback.group.probe', error_name=owned_capture(type(exc).__name__), error=owned_capture(exc)))
            absent, detail = False, detail_capture.canonical
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
        if not absent:
            failures.append(_diagnostics.append(failure_display, owned_text('rollback.group.unproven', pid=owned_capture(row.pid), detail=detail_capture)))
        if not reaped:
            failures.append(_diagnostics.append(failure_display, owned_text('rollback.reap.unproven', pid=owned_capture(row.pid))))
    if interrupt is not None:
        if failures:
            interrupt.add_note("launcher rollback findings: " + "; ".join(failures))
        raise interrupt.with_traceback(interrupt.__traceback__)
    if failures:
        raise _diagnostics.captured_failure(LauncherRollbackError, _diagnostics.joined_values(failures, failure_display))


def _rollback_started(started: Sequence[_StartedController]) -> None:
    if os.name == "nt":
        _rollback_windows(started)
    else:
        _rollback_posix(started)
