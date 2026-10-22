"""Provider process ownership: the process and invocation errors, the owner registry, the Windows job objects every provider child runs under, and the owned resource, assignment and settlement helpers."""

from __future__ import annotations

import os
import time
from typing import Any, Callable
from kaizen_components.paths import shown_error

if __package__:
    from .provider_windows_spawn import settle_native_process
    from .provider_resources import (
        ProviderAcquisitionRefusal, acquire_owned, finalize_owner, settle_owner,
    )
    from .provider_ownership import (
        CREATE_NEW_PROCESS_GROUP, CREATE_SUSPENDED, ExtendedLimit, JOB_EXTENDED_LIMIT,
        KILL_ON_JOB_CLOSE, PROCESS_SET_QUOTA, PROCESS_TERMINATE, OwnerRecord,
        OwnerRegistry, active_processes, adopt_handle, adopt_job, adopt_raw_handle,
        cleanup_unbuilt_owner, close_handle, close_owner_handle, close_owner_job, ctypes, describe_cleanup,
        kernel32, raise_deferred, remember_interruption, recover_process_owner, wait_job_empty, win_error,
    )
else:
    from provider_windows_spawn import settle_native_process  # type: ignore[no-redef]
    from provider_resources import (  # type: ignore[no-redef]
        ProviderAcquisitionRefusal, acquire_owned, finalize_owner, settle_owner,
    )
    from provider_ownership import (  # type: ignore[no-redef]
        CREATE_NEW_PROCESS_GROUP, CREATE_SUSPENDED, ExtendedLimit, JOB_EXTENDED_LIMIT,
        KILL_ON_JOB_CLOSE, PROCESS_SET_QUOTA, PROCESS_TERMINATE, OwnerRecord,
        OwnerRegistry, active_processes, adopt_handle, adopt_job, adopt_raw_handle,
        cleanup_unbuilt_owner, close_handle, close_owner_handle, close_owner_job, ctypes, describe_cleanup,
        kernel32, raise_deferred, remember_interruption, recover_process_owner, wait_job_empty, win_error,
    )


class ProviderProcessError(RuntimeError): pass


class ProviderInvocationError(RuntimeError):
    def __init__(self, reason: str, stdout: bytes, stderr: bytes, *, failure_kind: str,
                 return_code: int | None, display_reason: str | None = None) -> None:
        super().__init__(reason if display_reason is None else display_reason)
        self.reason = reason
        self.display_reason = reason if display_reason is None else display_reason
        self.stdout = stdout
        self.stderr = stderr
        self.failure_kind = failure_kind
        self.return_code = return_code


_IS_WINDOWS, _OWNER_SETTLE_TIMEOUT = os.name == "nt", 5.0
_OWNER_REGISTRY = OwnerRegistry()

if _IS_WINDOWS:
    from kaizen_components.orchestration.children import _resume_main_thread
    _kernel32 = kernel32
    _JOB_EXTENDED_LIMIT = JOB_EXTENDED_LIMIT
    _KILL_ON_JOB_CLOSE = KILL_ON_JOB_CLOSE
    _CREATE_SUSPENDED = CREATE_SUSPENDED
    _CREATE_NEW_PROCESS_GROUP = CREATE_NEW_PROCESS_GROUP
    _PROCESS_SET_QUOTA = PROCESS_SET_QUOTA
    _PROCESS_TERMINATE = PROCESS_TERMINATE


def _win_error(action: str) -> ProviderProcessError:
    return ProviderProcessError(str(win_error(action)))


def _close_handle(handle: Any, label: str, attempts: int = 3) -> None:
    try:
        close_handle(handle, label, attempts)
    except RuntimeError as exc:
        raise ProviderProcessError(shown_error(exc)) from exc


def _close_job(job: Any, attempts: int = 3) -> None:
    _close_handle(job, "provider job", attempts)


def _close_owned_job(owner: OwnerRecord) -> None:
    try:
        close_owner_job(owner, _close_job)
    except RuntimeError as exc:
        raise ProviderProcessError(shown_error(exc)) from exc


def _acquire_owned_resource(label: str, operation: Callable[[], Any],
                            owner: OwnerRecord,
                            proof: Callable[[Any], bool],
                            recover: Callable[[Any], object]) -> Any:
    try:
        return acquire_owned(label, owner, operation, proof, recover)
    except ProviderAcquisitionRefusal as exc:
        raise ProviderProcessError(shown_error(exc)) from exc


def _new_job() -> OwnerRecord:
    owner = _OWNER_REGISTRY.register()

    def create_owned_job() -> Any:
        owner.job = _kernel32.CreateJobObjectW(None, None)
        value = owner.job
        if not value:
            owner.job = None
            raise _win_error("cannot create provider job")
        adopt_job(owner, value)
        return value

    try:
        job = _acquire_owned_resource(
            "job", create_owned_job, owner, lambda value: owner.job == value,
            lambda value: setattr(owner, "job", value),
        )
        limits = ExtendedLimit()
        limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        if not _kernel32.SetInformationJobObject(
            job, _JOB_EXTENDED_LIMIT, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise _win_error("cannot configure provider job")
    except BaseException as primary:
        problems, interruption = cleanup_unbuilt_owner(
            _OWNER_REGISTRY, owner, 5.0, _close_owned_job, _settle_owner
        )
        raise_deferred(primary, interruption, problems)
        raise
    return owner


def _assign(owner: OwnerRecord, pid: int) -> None:
    job = owner.job

    def open_owned_handle() -> dict[str, Any]:
        row = {"value": None, "state": "acquiring"}
        owner.handles.append(row)
        try:
            row["value"] = _kernel32.OpenProcess(
                _PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid
            )
        except BaseException:
            owner.handles.remove(row)
            raise
        value = row["value"]
        if not value:
            owner.handles.remove(row)
            raise _win_error("cannot open suspended provider")
        row["state"] = "owned"
        return adopt_handle(owner, value, row)

    try:
        handle_owner = _acquire_owned_resource(
            "process-handle", open_owned_handle, owner,
            lambda row: any(owned is row for owned in owner.handles),
            lambda row: adopt_raw_handle(owner, row["value"], row),
        )
    except BaseException as primary:
        findings: list[str] = []
        interruption: BaseException | None = None
        owned_handles = () if owner.acquisitions else tuple(owner.handles)
        for owned_handle in owned_handles:
            try:
                close_owner_handle(owner, owned_handle, lambda value: _close_handle(
                    value, "provider process handle"
                ))
            except BaseException as cleanup:
                findings.append(describe_cleanup("provider process handle cleanup failed", cleanup))
                interruption = remember_interruption(interruption, cleanup)
        if owner.owns_resources:
            try:
                _OWNER_REGISTRY.retain(owner)
            except BaseException as cleanup:
                findings.append(describe_cleanup(
                    "provider ownership retention failed", cleanup
                ))
                interruption = remember_interruption(interruption, cleanup)
        raise_deferred(primary, interruption, findings)
        raise
    primary: BaseException | None = None
    try:
        if not _kernel32.AssignProcessToJobObject(job, handle_owner["value"]):
            raise _win_error("cannot assign suspended provider to its job")
    except BaseException as exc:
        primary = exc
    try:
        close_owner_handle(
            owner, handle_owner,
            lambda value: _close_handle(value, "provider process handle"),
        )
    except BaseException as cleanup:
        handle_owner["state"] = (
            "owned" if isinstance(cleanup, ProviderProcessError) else "uncertain"
        )
        retention: BaseException | None = None
        try:
            _OWNER_REGISTRY.retain(owner)
        except BaseException as exc:
            retention = exc
        if primary is not None:
            primary.add_note(f"provider process handle ownership retained: {shown_error(cleanup)}")
            findings = [] if retention is None else [describe_cleanup(
                "provider ownership retention failed", retention
            )]
            cleanup_interruption = remember_interruption(None, cleanup)
            if retention is not None:
                cleanup_interruption = remember_interruption(
                    cleanup_interruption, retention
                )
            raise_deferred(
                primary, cleanup_interruption, findings
            )
            raise primary
        if retention is not None:
            findings = [describe_cleanup("provider ownership retention failed", retention)]
            raise_deferred(cleanup, remember_interruption(None, retention), findings)
        raise
    if primary is not None:
        raise primary


def _active(job: Any) -> int:
    try:
        return active_processes(job)
    except RuntimeError as exc:
        raise ProviderProcessError(shown_error(exc)) from exc


def _wait_job_empty(job: Any, timeout: float) -> bool:
    try:
        return wait_job_empty(job, timeout)
    except RuntimeError as exc:
        raise ProviderProcessError(shown_error(exc)) from exc


def _settle_owner(owner: OwnerRecord, timeout: float,
                  deadline: float | None = None) -> tuple[list[str], BaseException | None]:
    absolute_deadline = time.monotonic() + timeout if deadline is None else deadline
    detached = owner.process if owner.native_process is not None else None
    if detached is not None:
        recover_process_owner(owner, detached, is_windows=True)
        owner.process = None
    problems, interruption = settle_owner(
        owner, timeout, is_windows=_IS_WINDOWS, active=_active,
        wait_job=_wait_job_empty, close_job=_close_owned_job,
        close_retained_handle=lambda handle: _close_handle(
            handle, "retained provider process handle"
        ),
        deadline=deadline,
    )
    if detached is not None:
        owner.process = detached
    native_problems, native_interruption = settle_native_process(
        owner, absolute_deadline)
    problems.extend(native_problems)
    interruption = interruption or native_interruption
    if not owner.owns_resources and deadline is None:
        _OWNER_REGISTRY.release(owner)
    return problems, interruption


def _finalize_provider_owner(owner: OwnerRecord) -> None:
    finalize_owner(_OWNER_REGISTRY, owner, _OWNER_SETTLE_TIMEOUT, _settle_owner)


def _settle_retained_owners(timeout: float = _OWNER_SETTLE_TIMEOUT) -> None:
    _OWNER_REGISTRY.settle_for_admission(
        timeout, _settle_owner, ProviderProcessError
    )
