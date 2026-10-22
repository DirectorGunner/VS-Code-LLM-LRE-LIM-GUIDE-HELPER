"""Acquisition and cleanup boundaries for provider-owned operating-system resources."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Generic, TypeVar, cast
from kaizen_components.paths import shown_error

if __package__:
    from . import provider_ownership as ownership
else:
    import provider_ownership as ownership  # type: ignore[no-redef]


T = TypeVar("T")
POSIX_SIGKILL = getattr(signal, "SIGKILL", 9)


def _remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


class ProviderAcquisitionRefusal(RuntimeError): pass


@dataclass(slots=True)
class _Outcome(Generic[T]):
    label: str
    proof: Callable[[T], bool]
    recover: Callable[[T], object]
    value: T | None = None
    error: BaseException | None = None
    worker: threading.Thread | None = None
    completed: bool = False
    joined: bool = False
    owned: bool = False


def _wait_once(completed: threading.Event) -> None:
    completed.wait()


def _note(error: BaseException, label: str, detail: BaseException) -> None:
    error.add_note(f"{label}: {type(detail).__name__}: {detail}")


def _capture(problems: list[str], current: BaseException | None,
             label: str, error: BaseException) -> BaseException | None:
    problems.append(ownership.describe_cleanup(label, error))
    return ownership.remember_interruption(current, error)


def _promote_interruption(
    primary: BaseException, label: str, detail: BaseException
) -> BaseException:
    if not isinstance(detail, Exception) and isinstance(primary, Exception):
        _note(detail, "provider ownership refusal", primary)
        return detail
    _note(primary, label, detail)
    return primary


def _secure_outcome(outcome: _Outcome[T]) -> BaseException | None:
    value = cast(T, outcome.value)
    refusal = ProviderAcquisitionRefusal(f"provider {outcome.label} ownership store was not proven")
    try:
        if outcome.proof(value):
            outcome.owned = True
            return None
    except BaseException as exc:
        primary = exc if not isinstance(exc, Exception) else refusal
        if primary is refusal:
            _note(refusal, "ownership proof failed", exc)
    else:
        primary = refusal
    try:
        outcome.recover(value)
    except BaseException as exc:
        return _promote_interruption(primary, "ownership recovery failed", exc)
    try:
        outcome.owned = bool(outcome.proof(value))
    except BaseException as exc:
        return _promote_interruption(primary, "ownership recovery proof failed", exc)
    if not outcome.owned:
        primary.add_note("ownership remained unproven after recovery")
    return primary


def acquire_owned(label: str, owner: ownership.OwnerRecord,
                  operation: Callable[[], T], ownership_proven: Callable[[T], bool],
                  recover_unproven: Callable[[T], object]) -> T:
    outcome = _Outcome(label, ownership_proven, recover_unproven)
    completed = threading.Event()
    owner.acquisitions.append(outcome)

    def work() -> None:
        try:
            value = operation()
            outcome.value = value
            outcome.error = _secure_outcome(outcome)
        except BaseException as exc:
            outcome.error = exc
        finally:
            outcome.completed = True
            completed.set()

    try:
        worker = threading.Thread(
            target=work, name=f"provider-{label}-acquisition", daemon=False)
    except BaseException as exc:
        owner.acquisitions.remove(outcome)
        refusal = ProviderAcquisitionRefusal(
            f"provider {label} acquisition worker could not be created"
        )
        if not isinstance(exc, Exception):
            _note(exc, "provider acquisition refusal", refusal)
            raise
        raise refusal from exc
    outcome.worker = worker
    caller_error: BaseException | None = None
    worker_started = False
    try:
        worker.start()
        worker_started = True
    except BaseException as exc:
        worker_started = worker.ident is not None
        if not worker_started:
            refusal = ProviderAcquisitionRefusal(
                f"provider {label} acquisition worker start was not proven"
            )
            if isinstance(exc, Exception):
                raise refusal from exc
            _note(exc, "provider acquisition refusal", refusal)
            raise
        caller_error = exc
    while worker_started:
        try:
            _wait_once(completed)
            if outcome.completed:
                break
        except BaseException as exc:
            caller_error = caller_error or exc
    while worker_started:
        try:
            worker.join()
            outcome.joined = True
            break
        except BaseException as exc:
            caller_error = caller_error or exc
    if not outcome.completed:
        refusal = ProviderAcquisitionRefusal(
            f"provider {label} acquisition completion was not proven"
        )
        if caller_error is not None:
            _note(caller_error, "provider acquisition refusal", refusal)
            raise caller_error
        raise refusal
    if outcome.owned or outcome.value is None:
        owner.acquisitions.remove(outcome)
    if outcome.error is not None:
        if caller_error is not None:
            _note(caller_error, "provider acquisition worker failed", outcome.error)
            raise caller_error
        raise outcome.error
    if caller_error is not None:
        raise caller_error
    return cast(T, outcome.value)


def _settle_acquisitions(
    owner: ownership.OwnerRecord, deadline: float
) -> tuple[list[str], BaseException | None]:
    problems: list[str] = []
    interruption: BaseException | None = None
    for outcome in tuple(owner.acquisitions):
        worker = outcome.worker
        if worker is None or worker.ident is None:
            problems.append(f"provider {outcome.label} worker start is unresolved")
            continue
        if not outcome.joined:
            try:
                worker.join(_remaining(deadline))
                outcome.joined = not worker.is_alive()
            except BaseException as exc:
                interruption = _capture(
                    problems, interruption,
                    f"provider {outcome.label} worker join failed", exc)
        if not outcome.completed or not outcome.joined:
            problems.append(f"provider {outcome.label} worker remains active")
            continue
        if outcome.value is not None and not outcome.owned:
            error = _secure_outcome(outcome)
            if error is not None:
                interruption = _capture(
                    problems, interruption,
                    f"provider {outcome.label} ownership recovery failed", error)
        if outcome.owned or outcome.value is None:
            owner.acquisitions.remove(outcome)
    return problems, interruption


def admit_provider(registry: Any, settle: Callable[[], None], error_type: type[Exception]) -> None:
    prior = tuple(
        owner for owner in registry.all()
        if not owner.admission_safe_active and (
            owner.owns_resources or owner.state not in ("terminal", "released"))
    )
    if not prior:
        return
    settle()
    raise error_type("new provider spawn refused because prior ownership required settlement")


def settle_owner(
    owner: Any, timeout: float, *, is_windows: bool, active: Callable[[Any], int],
    wait_job: Callable[[Any, float], bool], close_job: Callable[[Any], None],
    close_retained_handle: Callable[[Any], None], deadline: float | None = None,
) -> tuple[list[str], BaseException | None]:
    problems: list[str] = []
    interruption: BaseException | None = None
    termination_problem, tree_absent, posix_identity_problem = None, False, None
    deadline = time.monotonic() + timeout if deadline is None else deadline
    acquisition_problems, acquisition_interruption = _settle_acquisitions(
        owner, deadline
    )
    problems.extend(acquisition_problems)
    interruption = acquisition_interruption
    if owner.acquisitions:
        return problems, interruption
    if owner.job is not None and is_windows and owner.job_state != "owned":
        problems.append("retained provider job close outcome is unresolved")
    elif owner.job is not None and is_windows:
        try:
            if active(owner.job) != 0 and not ownership.kernel32.TerminateJobObject(
                owner.job, 1
            ):
                termination_problem = str(
                    ownership.win_error("cannot terminate retained provider job")
                )
        except BaseException as exc:
            termination_problem = ownership.describe_cleanup(
                "cannot terminate retained provider job", exc
            )
            interruption = ownership.remember_interruption(interruption, exc)
        try:
            tree_absent = wait_job(owner.job, _remaining(deadline))
        except BaseException as exc:
            interruption = _capture(
                problems, interruption, "retained provider job proof failed", exc)
        if tree_absent:
            try:
                close_job(owner)
            except BaseException as exc:
                interruption = _capture(
                    problems, interruption, "retained provider job close failed", exc)
        else:
            problems.append(termination_problem or "retained provider job did not become empty")
    elif owner.group is not None and not is_windows:
        if owner.group_state == "owned":
            try:
                posix_identity_problem = ownership.posix_group_identity_problem(owner)
            except BaseException as exc:
                posix_identity_problem = ownership.describe_cleanup(
                    "retained provider group identity proof failed", exc
                )
                interruption = ownership.remember_interruption(interruption, exc)
            if posix_identity_problem is not None:
                problems.append(posix_identity_problem)
            else:
                try:
                    getattr(os, "killpg")(owner.group, POSIX_SIGKILL)
                except ProcessLookupError:
                    owner.group_state = "termination-sent"
                except BaseException as exc:
                    owner.group_state = "uncertain"
                    termination_problem = ownership.describe_cleanup(
                        "cannot terminate retained provider group", exc
                    )
                    interruption = ownership.remember_interruption(interruption, exc)
                else:
                    owner.group_state = "termination-sent"
        elif owner.group_state != "termination-sent":
            problems.append("retained provider group termination outcome is unresolved")
        if owner.group_state == "termination-sent":
            try:
                tree_absent = ownership._wait_group_absent(owner, _remaining(deadline))
            except BaseException as exc:
                interruption = _capture(
                    problems, interruption, "retained provider group proof failed", exc)
        if tree_absent:
            owner.group = None
            owner.group_state = "absent"
        elif owner.group_state == "termination-sent":
            problems.append(termination_problem or "retained provider group remained alive")
    process = owner.process
    if process is not None:
        root_problem: str | None = None
        try:
            alive = process.poll() is None
        except BaseException as exc:
            alive = True
            interruption = _capture(
                problems, interruption,
                "retained provider root inspection failed", exc)
        if alive and not is_windows and posix_identity_problem is None:
            try:
                posix_identity_problem = ownership.posix_group_identity_problem(owner)
            except BaseException as exc:
                posix_identity_problem = ownership.describe_cleanup(
                    "retained provider root identity proof failed", exc
                )
                interruption = ownership.remember_interruption(interruption, exc)
        if alive and posix_identity_problem is not None:
            if posix_identity_problem not in problems:
                problems.append(posix_identity_problem)
        elif alive:
            try:
                process.kill()
            except BaseException as exc:
                root_problem = ownership.describe_cleanup(
                    "retained provider root termination failed", exc
                )
                interruption = ownership.remember_interruption(interruption, exc)
            try:
                process.wait(timeout=_remaining(deadline))
            except BaseException as exc:
                interruption = ownership.remember_interruption(interruption, exc)
                try:
                    alive = process.poll() is None
                except BaseException as proof:
                    interruption = _capture(
                        problems, interruption,
                        "retained provider root proof failed", proof)
                if alive:
                    if root_problem is not None:
                        problems.append(root_problem)
                    problems.append(ownership.describe_cleanup(
                        "retained provider root was not reaped", exc
                    ))
            else:
                alive = False
        if not alive:
            owner.process = None
    for handle_owner in tuple(owner.handles):
        if handle_owner["state"] != "owned":
            problems.append("retained provider handle close outcome is unresolved")
            continue
        handle_owner["state"] = "closing"
        try:
            close_retained_handle(handle_owner["value"])
        except RuntimeError as exc:
            handle_owner["state"] = "owned"
            problems.append(shown_error(exc))
        except BaseException as exc:
            handle_owner["state"] = "uncertain"
            interruption = _capture(
                problems, interruption,
                "retained provider handle close failed", exc)
        else:
            owner.handles.remove(handle_owner)
    stream_problems, stream_interruption = ownership.close_owner_streams(owner)
    problems.extend(stream_problems)
    interruption = interruption or stream_interruption
    return problems, interruption


def finalize_owner(
    registry: Any, owner: Any, timeout: float,
    settle: Callable[[Any, float, float], tuple[list[str], BaseException | None]],
) -> None:
    deadline = time.monotonic() + timeout
    findings, acquired = [], False
    try:
        acquired = registry.admission_lock.acquire(timeout=_remaining(deadline))
    except BaseException as exc:
        findings.append(ownership.describe_cleanup("finalizer admission lock failed", exc))
    if not acquired and not findings:
        findings.append("provider finalizer admission lock timed out")
    if acquired:
        owner.state = "retained"
        try:
            try:
                problems, interruption = settle(owner, _remaining(deadline), deadline)
                findings.extend(problems)
                if interruption is not None:
                    findings.append(ownership.describe_cleanup(
                        "provider finalizer interrupted", interruption))
            except BaseException as exc:
                findings.append(ownership.describe_cleanup("finalizer cleanup failed", exc))
        finally:
            registry.admission_lock.release()
    owner.finalizer_findings.extend(findings)
    owner.state = "retained" if owner.owns_resources else "terminal"
    stored = False
    try:
        stored = registry.lock.acquire(timeout=_remaining(deadline))
    except BaseException as exc:
        owner.finalizer_findings.append(ownership.describe_cleanup(
            "finalizer registry lock failed", exc))
    if not stored:
        if not owner.finalizer_findings or "registry lock" not in owner.finalizer_findings[-1]:
            owner.finalizer_findings.append("provider finalizer registry lock timed out")
        return
    try:
        if owner.owns_resources or owner.finalizer_findings:
            registry._records[owner.token] = owner
            if registry._records.get(owner.token) is not owner:
                owner.finalizer_findings.append("finalizer finding retention was not acknowledged")
        else:
            registry._records.pop(owner.token, None)
            owner.state = "released"
    finally:
        registry.lock.release()


def _close_child_streams(child: Any) -> tuple[list[str], BaseException | None]:
    owner = getattr(child, "_owner", None)
    if not isinstance(owner, ownership.OwnerRecord):
        return [], None
    return ownership.close_owner_streams(owner)


def cleanup_setup_child(
    registry: Any, child: Any, timeout: float
) -> tuple[list[str], BaseException | None]:
    termination: list[str] = []
    problems: list[str] = []
    interruption: BaseException | None = None
    absence_proven = False
    try:
        child.terminate_tree()
    except BaseException as exc:
        interruption = _capture(
            termination, interruption, "provider tree termination failed", exc)
    try:
        child.process.kill()
    except BaseException as exc:
        interruption = _capture(
            termination, interruption, "provider root termination failed", exc)
    try:
        child.prove_absent(timeout)
    except BaseException as exc:
        problems.extend(termination)
        interruption = _capture(
            problems, interruption, "provider absence proof failed", exc)
    else:
        absence_proven = True
    stream_problems, stream_interruption = _close_child_streams(child)
    problems.extend(stream_problems)
    interruption = interruption or stream_interruption
    interruption = ownership.capture_child_retention(
        registry, child, problems, interruption
    )
    if not absence_proven and not problems:
        problems.extend(termination)
    return problems, interruption


def cleanup_failed_child(
    registry: Any, child: Any, timeout: float, stdout: bytes, stderr: bytes
) -> tuple[bytes, bytes, list[str], bool, BaseException | None]:
    problems: list[str] = []
    termination: list[str] = []
    interruption: BaseException | None = None
    drain_completed = False
    absence_proven = False
    try:
        try:
            child.terminate_tree()
        except BaseException as exc:
            interruption = _capture(
                termination, interruption, "provider tree termination failed", exc)
        try:
            stdout, stderr = child.communicate(timeout)
            drain_completed = True
        except subprocess.TimeoutExpired as exc:
            stdout, stderr = ownership.available_streams(exc, stdout, stderr)
        except BaseException as exc:
            stdout, stderr = ownership.available_streams(exc, stdout, stderr)
            interruption = _capture(
                problems, interruption, "provider stream shutdown failed", exc)
    finally:
        try:
            child.prove_absent(timeout)
            absence_proven = True
        except BaseException as exc:
            problems.extend(termination)
            interruption = _capture(
                problems, interruption, "provider absence proof failed", exc)
    try:
        final_stdout, final_stderr = child.communicate(timeout)
        if not drain_completed:
            stdout, stderr = final_stdout, final_stderr
    except subprocess.TimeoutExpired as exc:
        if not drain_completed:
            stdout, stderr = ownership.available_streams(exc, stdout, stderr)
        problems.append("provider streams remained open after tree shutdown")
    except BaseException as exc:
        if not drain_completed:
            stdout, stderr = ownership.available_streams(exc, stdout, stderr)
        interruption = _capture(
            problems, interruption, "provider streams could not be drained", exc)
    stream_problems, stream_interruption = _close_child_streams(child)
    problems.extend(stream_problems)
    interruption = interruption or stream_interruption
    interruption = ownership.capture_child_retention(
        registry, child, problems, interruption
    )
    return stdout, stderr, problems, absence_proven, interruption


def shutdown_completed_child(
    registry: Any, child: Any, timeout: float
) -> list[str]:
    problems: list[str] = []
    termination: list[str] = []
    interruption: BaseException | None = None
    try:
        child.terminate_tree()
    except BaseException as exc:
        interruption = _capture(
            termination, interruption, "provider tree termination failed", exc)
    try:
        child.prove_absent(timeout)
    except BaseException as exc:
        problems.extend(termination)
        interruption = _capture(
            problems, interruption, "provider absence proof failed", exc)
    stream_problems, stream_interruption = _close_child_streams(child)
    problems.extend(stream_problems)
    interruption = interruption or stream_interruption
    interruption = ownership.capture_child_retention(
        registry, child, problems, interruption
    )
    ownership.raise_deferred(None, interruption, problems)
    return problems
