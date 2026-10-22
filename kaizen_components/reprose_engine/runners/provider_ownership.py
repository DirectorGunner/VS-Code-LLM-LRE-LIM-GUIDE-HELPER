"""In-process ownership records for provider subprocess resources."""

from __future__ import annotations

import threading
import os
import time
import weakref
from dataclasses import dataclass, field
from typing import Any


IS_WINDOWS = os.name == "nt"

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    JOB_EXTENDED_LIMIT = 9
    JOB_BASIC_ACCOUNTING = 1
    KILL_ON_JOB_CLOSE = 0x00002000
    CREATE_SUSPENDED = 0x00000004
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    PROCESS_SET_QUOTA = 0x0100
    PROCESS_TERMINATE = 0x0001

    class BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
            ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimit), ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class BasicAccounting(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", wintypes.LARGE_INTEGER),
            ("TotalKernelTime", wintypes.LARGE_INTEGER),
            ("ThisPeriodTotalUserTime", wintypes.LARGE_INTEGER),
            ("ThisPeriodTotalKernelTime", wintypes.LARGE_INTEGER),
            ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
else:
    ctypes = None
    kernel32 = None
    JOB_EXTENDED_LIMIT = KILL_ON_JOB_CLOSE = 0
    CREATE_SUSPENDED = CREATE_NEW_PROCESS_GROUP = 0
    PROCESS_SET_QUOTA = PROCESS_TERMINATE = 0
    ExtendedLimit = None


def win_error(action: str) -> RuntimeError:
    return RuntimeError(f"{action}: {ctypes.WinError(ctypes.get_last_error())}")


def close_handle(handle: Any, label: str, attempts: int = 3) -> None:
    last_error = ""
    for attempt in range(attempts):
        if kernel32.CloseHandle(handle):
            return
        last_error = str(ctypes.WinError(ctypes.get_last_error()))
        if attempt + 1 < attempts:
            time.sleep(0.01)
    raise RuntimeError(f"cannot close {label} after {attempts} attempts: {last_error}")


def active_processes(job: Any) -> int:
    value = BasicAccounting()
    returned = wintypes.DWORD()
    if not kernel32.QueryInformationJobObject(
        job, JOB_BASIC_ACCOUNTING, ctypes.byref(value), ctypes.sizeof(value),
        ctypes.byref(returned),
    ):
        raise win_error("cannot inspect provider job")
    return int(value.ActiveProcesses)


def wait_job_empty(job: Any, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if active_processes(job) == 0:
            return True
        time.sleep(0.02)
    return active_processes(job) == 0


def _read_posix_stat(pid: int) -> tuple[int, tuple[int, int]]:
    with open(f"/proc/{pid}/stat", encoding="ascii") as stream:
        fields = stream.read().rsplit(")", 1)[1].split()
    return int(fields[2]), (pid, int(fields[19]))


def _posix_group_present(group: int) -> bool:
    """Inspect membership without signalling a possibly recycled group id."""

    try:
        with os.scandir("/proc") as entries:
            pids = tuple(int(entry.name) for entry in entries if entry.name.isdecimal())
    except OSError as exc:
        raise RuntimeError("provider process group membership is unavailable") from exc
    for pid in pids:
        try:
            current_group, _identity = _read_posix_stat(pid)
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (IndexError, OSError, TypeError, ValueError) as exc:
            raise RuntimeError("provider process group membership is unavailable") from exc
        if current_group == group:
            return True
    return False


def _wait_group_absent(owner: "OwnerRecord", timeout: float) -> bool:
    if owner.group_state != "termination-sent":
        raise RuntimeError(
            "provider process group absence is unprovable before termination"
        )
    deadline = time.monotonic() + timeout
    assert owner.group is not None
    while True:
        if not _posix_group_present(owner.group):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _posix_birth_identity(pid: int) -> tuple[int, int] | None:
    """Return Linux's non-recycled process start tick, or no usable evidence."""

    try:
        return _read_posix_stat(pid)[1]
    except (IndexError, OSError, TypeError, ValueError):
        return None


def posix_group_identity_problem(owner: "OwnerRecord") -> str | None:
    process = owner.process
    if process is None or owner.birth_identity is None:
        return "retained provider group birth identity is unavailable; termination refused"
    try:
        if process.poll() is not None:
            return "retained provider group leader exited; termination refused"
        current = _posix_birth_identity(int(process.pid))
        if current is None:
            return "retained provider group birth identity is unavailable; termination refused"
        current_group = getattr(os, "getpgid")(int(process.pid))
    except Exception as exc:
        return describe_cleanup("retained provider group identity proof failed", exc)
    if current != owner.birth_identity or current_group != owner.group:
        return "retained provider group birth identity changed; termination refused"
    return None


@dataclass(slots=True)
class OwnerRecord:
    process: Any | None = None
    native_process: Any | None = None
    job: Any | None = None
    job_state: str = "owned"
    group: int | None = None
    group_state: str = "owned"
    birth_identity: tuple[int, int] | None = None
    handles: list[dict[str, Any]] = field(default_factory=list)
    streams: list[dict[str, Any]] = field(default_factory=list)
    acquisitions: list[Any] = field(default_factory=list)
    finalizer_findings: list[str] = field(default_factory=list)
    state: str = "pending"
    token: object = field(default_factory=object)
    registry: Any = field(default=None, repr=False)

    @property
    def owns_resources(self) -> bool:
        return any((self.process is not None, self.native_process is not None,
                    self.job is not None, self.group is not None, self.handles,
                    self.streams, self.acquisitions))

    @property
    def admission_safe_active(self) -> bool:
        certain = self.job_state in ("owned", "closed") and self.group_state in (
            "owned", "termination-sent", "absent")
        return (
            self.state == "active" and self.native_process is None
            and not self.acquisitions and certain
            and all(row.get("state") == "owned"
                    for row in (*self.handles, *self.streams))
        )

    def retain_unproven_cleanup(self) -> None:
        self.state = "retained"
        if self.registry is None: raise RuntimeError("provider owner registry is unavailable")
        self.registry.retain(self)


class OwnerRegistry:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.admission_lock = threading.RLock()
        self._records: dict[object, OwnerRecord] = {}

    def register(
        self, *, process: Any | None = None, job: Any | None = None,
        group: int | None = None,
    ) -> OwnerRecord:
        record = OwnerRecord(job=job, group=group, registry=self)
        if process is not None:
            recover_process_owner(record, process, is_windows=group is None)
        with self.admission_lock:
            with self.lock:
                self._records[record.token] = record
        return record

    def attach(self, child: Any, record: OwnerRecord, finalizer: Any) -> weakref.finalize:
        """Make a lost return value an unresolved admission-blocking owner."""

        with self.lock:
            record.state = "active"
        return weakref.finalize(child, finalizer, record)

    def retain(self, record: OwnerRecord) -> None:
        with self.admission_lock:
            with self.lock:
                if not record.owns_resources:
                    return
                self._records[record.token] = record
                record.state = "retained"
                if self._records.get(record.token) is not record:
                    raise RuntimeError("provider ownership retention was not acknowledged")

    def release(self, record: OwnerRecord) -> None:
        with self.lock:
            if record.owns_resources:
                raise RuntimeError("cannot release provider owner with live resources")
            self._records.pop(record.token, None)
            record.state = "released"

    def retained(self) -> tuple[OwnerRecord, ...]:
        with self.lock: return tuple(row for row in self._records.values()
                                     if row.state == "retained")

    def all(self) -> tuple[OwnerRecord, ...]:
        with self.lock: return tuple(self._records.values())

    def settle_for_admission(self, timeout: float, settle: Any,
                             error_type: type[Exception]) -> None:
        findings: list[str] = []; interruption: BaseException | None = None
        for owner in self.all():
            if owner.admission_safe_active: continue
            if owner.state == "active":
                findings.append("active provider ownership is uncertain")
                continue
            if not owner.owns_resources and owner.state in ("terminal", "released"): continue
            problems, owner_interruption = settle(owner, timeout)
            if owner.owns_resources:
                findings.extend(owner.finalizer_findings)
                findings.extend(
                    problems or ["retained provider ownership remains unresolved"]
                )
            interruption = interruption or owner_interruption
        raise_deferred(None, interruption, findings)
        if findings:
            raise error_type("new provider spawn refused while prior ownership remains: "
                             + "; ".join(findings))

    def clear_for_test(self) -> None:
        with self.lock: self._records.clear()


def adopt_handle(
    owner: OwnerRecord, value: Any, handle_owner: dict[str, Any] | None = None
) -> dict[str, Any]:
    if handle_owner is None:
        handle_owner = next(
            (row for row in owner.handles if row["value"] == value),
            {"value": value, "state": "owned"},
        )
    if not any(row is handle_owner for row in owner.handles):
        owner.handles.append(handle_owner)
    return handle_owner


def adopt_job(owner: OwnerRecord, value: Any) -> None:
    owner.job = value


def adopt_process(owner: OwnerRecord, process: Any, *, is_windows: bool) -> None:
    recover_process_owner(owner, process, is_windows=is_windows)


def recover_process_owner(owner: OwnerRecord, process: Any, *, is_windows: bool) -> None:
    """Idempotently retain a Popen, its group identity, and its owned pipes."""

    owner.process = process
    if not is_windows:
        if owner.group is None:
            owner.group = int(process.pid)
            owner.group_state = "owned"
        if owner.birth_identity is None:
            owner.birth_identity = _posix_birth_identity(int(process.pid))
    namespace = getattr(process, "__dict__", {})
    for name in ("stdin", "stdout", "stderr"):
        stream = namespace.get(name)
        if stream is not None and not any(row["value"] is stream for row in owner.streams):
            owner.streams.append({"name": name, "value": stream, "state": "owned"})


def process_ownership_proven(
    owner: OwnerRecord, process: Any, *, is_windows: bool
) -> bool:
    if owner.process is not process:
        return False
    if not is_windows:
        if owner.group != int(process.pid) or owner.birth_identity is None:
            return False
    namespace = getattr(process, "__dict__", {})
    return all(
        stream is None or any(row["value"] is stream for row in owner.streams)
        for stream in (namespace.get(name) for name in ("stdin", "stdout", "stderr"))
    )


def adopt_raw_handle(
    owner: OwnerRecord, value: Any, handle_owner: dict[str, Any] | None
) -> dict[str, Any]:
    handle_owner = handle_owner or {"value": value, "state": "owned"}
    if not any(row is handle_owner for row in owner.handles):
        owner.handles.append(handle_owner)
    return handle_owner


def close_owner_handle(
    owner: OwnerRecord, handle_owner: dict[str, Any], closer: Any
) -> None:
    handle_owner["state"] = "closing"
    try:
        closer(handle_owner["value"])
    except RuntimeError:
        handle_owner["state"] = "owned"
        raise
    except BaseException:
        handle_owner["state"] = "uncertain"
        raise
    owner.handles.remove(handle_owner)


def close_owner_job(owner: OwnerRecord, closer: Any) -> None:
    if owner.job is None:
        return
    if owner.job_state != "owned":
        raise RuntimeError("provider job close outcome is unresolved")
    owner.job_state = "closing"
    try:
        closer(owner.job)
    except RuntimeError:
        owner.job_state = "owned"
        raise
    except BaseException:
        owner.job_state = "uncertain"
        raise
    owner.job = None
    owner.job_state = "closed"


def close_owner_streams(
    owner: OwnerRecord,
) -> tuple[list[str], BaseException | None]:
    """Close every provider-owned pipe and discard only proven-closed records."""

    problems: list[str] = []
    interruption: BaseException | None = None
    for stream_owner in tuple(owner.streams):
        stream = stream_owner["value"]
        failure: BaseException | None = None
        was_uncertain = stream_owner["state"] != "owned"
        if was_uncertain:
            failure = RuntimeError("prior close outcome is unresolved")
        else:
            try:
                if getattr(stream, "closed") is not True:
                    stream_owner["state"] = "closing"
                    stream.close()
            except BaseException as exc:
                failure = exc
                interruption = remember_interruption(interruption, exc)
        try:
            closed = getattr(stream, "closed") is True
        except BaseException as exc:
            closed = False
            failure = failure or exc
            interruption = remember_interruption(interruption, exc)
        if closed:
            owner.streams.remove(stream_owner)
            if failure is not None and not was_uncertain:
                problems.append(describe_cleanup(
                    f"provider {stream_owner['name']} close failed", failure
                ))
            continue
        stream_owner["state"] = (
            "uncertain" if was_uncertain or (
                failure is not None and not isinstance(failure, Exception)
            ) else "owned"
        )
        if failure is not None:
            problems.append(describe_cleanup(
                f"provider {stream_owner['name']} close failed", failure
            ))
        elif not closed:
            problems.append(f"provider {stream_owner['name']} remained open")
    return problems, interruption


def describe_cleanup(label: str, error: BaseException) -> str:
    detail = str(error)
    return f"{label}: {type(error).__name__}" + (f": {detail}" if detail else "")


def remember_interruption(
    current: BaseException | None, error: BaseException
) -> BaseException | None:
    if current is None and not isinstance(error, Exception):
        return error
    return current


def raise_deferred(
    primary: BaseException | None,
    cleanup_interruption: BaseException | None,
    findings: list[str],
) -> None:
    """Re-raise the first non-Exception identity after aggregate cleanup evidence."""

    chosen = primary if primary is not None and not isinstance(primary, Exception) else None
    if chosen is None:
        chosen = cleanup_interruption
    if chosen is None:
        return
    notes = list(findings)
    if primary is not None and chosen is not primary:
        notes.insert(0, describe_cleanup("original operation failed", primary))
    if notes:
        chosen.add_note("; ".join(notes))
    raise chosen


def retain_child_if_owned(registry: OwnerRegistry, child: Any) -> BaseException | None:
    """Transfer remaining child resources without letting retention abort cleanup."""

    owner = child._owner
    try:
        owner.process = None if child.root_reaped else child.process
        if child.tree_absent:
            owner.job = None
            owner.group = None
            owner.group_state = "absent"
        if owner.owns_resources:
            registry.retain(owner)
            child.job = None
            child.group = None
        else:
            child._release_owner()
    except BaseException as primary:
        try:
            registry.retain(owner)
        except BaseException as cleanup:
            primary.add_note(describe_cleanup("provider fallback retention failed", cleanup))
        return primary
    return None


def capture_child_retention(
    registry: OwnerRegistry, child: Any, problems: list[str],
    interruption: BaseException | None,
) -> BaseException | None:
    error = retain_child_if_owned(registry, child)
    if error is not None:
        problems.append(describe_cleanup("provider ownership retention failed", error))
        interruption = remember_interruption(interruption, error)
    return interruption


def cleanup_unbuilt_owner(
    registry: OwnerRegistry, owner: OwnerRecord, timeout: float,
    close_job: Any, settle: Any,
) -> tuple[list[str], BaseException | None]:
    retention_problem: str | None = None
    retention_interruption: BaseException | None = None
    try:
        registry.retain(owner)
    except BaseException as exc:
        retention_problem = describe_cleanup("provider ownership retention failed", exc)
        retention_interruption = remember_interruption(None, exc)
    if owner.process is None and owner.job is not None and not owner.acquisitions:
        try:
            close_job(owner)
        except BaseException as exc:
            problems = [describe_cleanup("provider job cleanup failed", exc)]
            if retention_problem is not None:
                problems.insert(0, retention_problem)
            return problems, retention_interruption or remember_interruption(None, exc)
        registry.release(owner)
        return ([] if retention_problem is None else [retention_problem]), retention_interruption
    problems, interruption = settle(owner, timeout)
    if retention_problem is not None:
        problems.insert(0, retention_problem)
    return problems, retention_interruption or interruption


def available_streams(
    error: BaseException, stdout: bytes, stderr: bytes
) -> tuple[bytes, bytes]:
    captured_stdout = getattr(error, "stdout", None)
    captured_stderr = getattr(error, "stderr", None)
    if isinstance(captured_stdout, bytes):
        stdout = captured_stdout
    if isinstance(captured_stderr, bytes):
        stderr = captured_stderr
    return stdout, stderr


def describe_error(error: BaseException) -> str:
    detail = f"{type(error).__name__}: {error}"
    notes = getattr(error, "__notes__", ())
    return detail if not notes else detail + "; " + "; ".join(notes)


def store_handoff(slot: list[Any], child: Any) -> None:
    slot.append(child)


__all__ = [
    "OwnerRecord",
    "OwnerRegistry",
    "adopt_handle",
    "adopt_job",
    "adopt_process",
    "adopt_raw_handle",
    "available_streams",
    "capture_child_retention",
    "cleanup_unbuilt_owner",
    "close_owner_handle",
    "close_owner_job",
    "close_owner_streams",
    "describe_cleanup",
    "describe_error",
    "raise_deferred",
    "retain_child_if_owned",
    "remember_interruption",
    "process_ownership_proven",
    "posix_group_identity_problem",
    "recover_process_owner",
    "store_handoff",
]
