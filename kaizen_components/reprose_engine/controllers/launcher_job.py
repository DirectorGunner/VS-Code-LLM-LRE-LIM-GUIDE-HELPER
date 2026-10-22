"""Named Windows jobs retain detached controller containment across launcher exit."""

from __future__ import annotations

from kaizen_components.message_display import Message, capture as owned_capture, exception as display_exception, text as owned_text

import os
import re
import subprocess
import sys
import time
from typing import Any, Literal, TypedDict


_LAUNCH = r"[0-9]{8}T[0-9]{6}-[0-9a-f]{32}"
_TOKEN = r"[0-9a-f]{32}"
_PREFIX = "Global\\kaizen-reprose-"
_NAME = re.compile(re.escape(_PREFIX) + rf"{_LAUNCH}-([1-9][0-9]?)-{_TOKEN}")
_IS_WINDOWS = os.name == "nt"
_JOB_QUERY = 0x0004
_BASIC_ACCOUNTING = 1
_ALREADY_EXISTS = 183
_FILE_NOT_FOUND = 2
JOB_CONTRACT = "windows-owned-job-list/v1"


class JobInspection(TypedDict):
    state: Literal["empty", "active", "unavailable"]
    reason: str
    name: str
    active_processes: int | None
    winerror: int | None


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _Accounting(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_longlong),
            ("TotalKernelTime", ctypes.c_longlong),
            ("ThisPeriodTotalUserTime", ctypes.c_longlong),
            ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    class _Limits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _Limits), ("IoInfo", _IoCounters),
                    *((name, ctypes.c_size_t) for name in (
                        "ProcessMemoryLimit", "JobMemoryLimit", "PeakProcessMemoryUsed",
                        "PeakJobMemoryUsed"))]

    class _Startup(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
            *((name, wintypes.DWORD) for name in (
                "dwX", "dwY", "dwXSize", "dwYSize", "dwXCountChars", "dwYCountChars",
                "dwFillAttribute", "dwFlags")),
            ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
            ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class _StartupExtended(ctypes.Structure):
        _fields_ = [("StartupInfo", _Startup), ("lpAttributeList", wintypes.LPVOID)]

    class _ProcessInformation(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                    ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]

    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.OpenJobObjectW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.OpenJobObjectW.restype = wintypes.HANDLE
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryInformationJobObject.restype = wintypes.BOOL
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.InitializeProcThreadAttributeList.argtypes = [
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    _kernel32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
    _kernel32.UpdateProcThreadAttribute.argtypes = [
        wintypes.LPVOID, wintypes.DWORD, ctypes.c_size_t, wintypes.LPVOID,
        ctypes.c_size_t, wintypes.LPVOID, wintypes.LPVOID]
    _kernel32.UpdateProcThreadAttribute.restype = wintypes.BOOL
    _kernel32.DeleteProcThreadAttributeList.argtypes = [wintypes.LPVOID]
    _kernel32.DeleteProcThreadAttributeList.restype = None
    _kernel32.CreateProcessW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID,
        wintypes.BOOL, wintypes.DWORD, wintypes.LPVOID, wintypes.LPCWSTR,
        wintypes.LPVOID, ctypes.POINTER(_ProcessInformation)]
    _kernel32.CreateProcessW.restype = wintypes.BOOL
else:
    _kernel32 = None


def make_name(launch_id: object, index: object, token: object) -> str:
    """Bind the global object name to one journal row and its random launch token."""
    if (not isinstance(launch_id, str) or re.fullmatch(_LAUNCH, launch_id) is None
            or type(index) is not int or not 1 <= index <= 64
            or not isinstance(token, str) or re.fullmatch(_TOKEN, token) is None):
        raise display_exception(ValueError, 'launcher.job.identity')
    return f"{_PREFIX}{launch_id}-{index}-{token}"


def valid_name(name: Any) -> bool:
    parsed = _NAME.fullmatch(name) if isinstance(name, str) else None
    return parsed is not None and 1 <= int(parsed[1]) <= 64


def _error(action: str | Message) -> OSError:
    return display_exception(OSError, 'launcher.job.native', action=owned_capture(action), error=owned_capture(ctypes.WinError(ctypes.get_last_error())))


class NamedJob:
    """Keep a non-inheritable job handle until assignment and publication complete."""

    def __init__(self, name: str, handle: Any) -> None:
        self.name = name
        self._handle = handle
        self._assigned = False

    @classmethod
    def create(cls, name: str) -> NamedJob:
        if not valid_name(name):
            raise display_exception(ValueError, 'launcher.job.name')
        if not _IS_WINDOWS:
            raise display_exception(OSError, 'launcher.job.windows')
        ctypes.set_last_error(0)
        handle = _kernel32.CreateJobObjectW(None, name)
        if not handle:
            raise _error(owned_text('launcher.job.create'))
        if ctypes.get_last_error() == _ALREADY_EXISTS:
            if not _kernel32.CloseHandle(handle):
                raise _error(owned_text('launcher.job.close_collision'))
            raise display_exception(OSError, 'launcher.job.exists')
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE; no breakaway.
        if not _kernel32.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            problem = _error(owned_text('launcher.job.ownership'))
            _kernel32.CloseHandle(handle)
            raise problem
        return cls(name, handle)

    def assign(self, process: Any) -> None:
        """Assign the retained Popen handle; the caller must not resume it yet."""
        if self._handle is None or self._assigned:
            raise RuntimeError("detached controller job is closed or already assigned")
        handle = getattr(process, "_handle", None)
        if handle is None or not int(handle):
            raise RuntimeError("detached controller process handle is unavailable")
        if not _kernel32.AssignProcessToJobObject(self._handle, handle):
            raise _error("cannot assign detached controller job")
        self._assigned = True

    def close(self) -> None:
        """Release this handle; the inherited root handle keeps a normal detach alive."""
        if self._handle is not None:
            if not _kernel32.CloseHandle(self._handle):
                raise _error(owned_text('launcher.job.close'))
            self._handle = None


def _result(name: str, state: Literal["empty", "active", "unavailable"], reason: str, count: int | None = None,
            winerror: int | None = None) -> JobInspection:
    return {"state": state, "reason": reason, "name": name,
            "active_processes": count, "winerror": winerror}


def inspect_name(name: str) -> JobInspection:
    """Query an exact named job without creating, assigning, or stopping processes."""
    if not valid_name(name):
        return _result(name, "unavailable", "invalid_job_name")
    if not _IS_WINDOWS:
        return _result(name, "unavailable", "windows_job_unavailable")
    handle = _kernel32.OpenJobObjectW(_JOB_QUERY, False, name)
    if not handle:
        error = ctypes.get_last_error()
        if error == _FILE_NOT_FOUND:
            return _result(name, "empty", "job_absent_after_last_owner", 0, error)
        return _result(name, "unavailable", "job_open_failed", winerror=error)
    try:
        value = _Accounting()
        returned = wintypes.DWORD()
        if not _kernel32.QueryInformationJobObject(
                handle, _BASIC_ACCOUNTING, ctypes.byref(value), ctypes.sizeof(value),
                ctypes.byref(returned)):
            result = _result(name, "unavailable", "job_query_failed",
                             winerror=ctypes.get_last_error())
        elif returned.value != ctypes.sizeof(value):
            result = _result(name, "unavailable", "job_accounting_size_mismatch")
        else:
            count = int(value.ActiveProcesses)
            result = _result(name, "active" if count else "empty",
                             "job_active" if count else "job_empty", count)
    finally:
        closed = _kernel32.CloseHandle(handle)
    if not closed:
        return _result(name, "unavailable", "job_query_close_failed",
                       winerror=ctypes.get_last_error())
    return result


def terminate_and_wait(name: str, timeout: float = 5.0) -> JobInspection:
    """Settle a caller-proven abandoned job, addressing its exact name, never a PID."""
    observed = inspect_name(name)
    if observed["state"] != "active":
        return observed
    handle = _kernel32.OpenJobObjectW(_JOB_QUERY | 0x0008, False, name)
    if not handle:
        error = ctypes.get_last_error()
        if error == _FILE_NOT_FOUND:
            return _result(name, "empty", "job_absent_after_last_owner", 0, error)
        return _result(name, "unavailable", "job_termination_open_failed", winerror=error)
    try:
        if not _kernel32.TerminateJobObject(handle, 1):
            result = _result(name, "unavailable", "job_termination_failed",
                             winerror=ctypes.get_last_error())
        else:
            deadline = time.monotonic() + max(0.0, timeout)
            while True:
                result = inspect_name(name)
                if result["state"] != "active" or time.monotonic() >= deadline:
                    break
                time.sleep(0.02)
    finally:
        closed = _kernel32.CloseHandle(handle)
    if not closed:
        return _result(name, "unavailable", "job_termination_close_failed",
                       winerror=ctypes.get_last_error())
    return result


def observe_owner(identity: dict) -> dict:
    """Observe exit through a query/synchronize handle, including retained dead PIDs."""
    from ... import process_identity
    from .launcher_process import _identity_valid

    pid = identity.get("pid") if isinstance(identity, dict) else None
    if not _IS_WINDOWS or not _identity_valid(identity, pid, windows=True):
        return {"state": "unavailable", "reason": "invalid_owner_identity"}
    pid = identity["pid"]
    handle = _kernel32.OpenProcess(0x00100000 | 0x00001000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        return {"state": "unavailable", "reason": "exited" if error == 87 else "owner_open_failed",
                "win32_error": error}
    try:
        state = _kernel32.WaitForSingleObject(handle, 0)
        if state == 0:
            result = {"state": "unavailable", "reason": "exited", "pid": pid,
                      "observation": "process_handle_signaled"}
        elif state == 258:
            result = process_identity.identity_from_handle(handle, pid)
            if result.get("state") != "ok" and _kernel32.WaitForSingleObject(handle, 0) == 0:
                result = {"state": "unavailable", "reason": "exited", "pid": pid,
                          "observation": "process_handle_signaled"}
        else:
            result = {"state": "unavailable", "reason": "owner_wait_failed",
                      "win32_error": ctypes.get_last_error()}
    finally:
        closed = _kernel32.CloseHandle(handle)
    if not closed:
        return {"state": "unavailable", "reason": "owner_close_failed",
                "win32_error": ctypes.get_last_error()}
    return result


def _environment_block(environment: Any) -> Any:
    if environment is None:
        return None
    entries = []
    for key, value in sorted(environment.items(), key=lambda pair: pair[0].upper()):
        if (not isinstance(key, str) or not isinstance(value, str) or not key
                or "\0" in key or "\0" in value or "=" in key[1:]):
            raise display_exception(ValueError, 'launcher.environment.invalid')
        entries.append(f"{key}={value}")
    return ctypes.create_unicode_buffer("\0".join(entries) + "\0\0")


def _native_create(job: NamedJob, process: Any, executable: Any, command: str,
                   environment: Any, cwd: Any, startup: Any, flags: int,
                   inherited: list[int]) -> None:
    import _winapi

    size = ctypes.c_size_t()
    count = 2
    _kernel32.InitializeProcThreadAttributeList(None, count, 0, ctypes.byref(size))
    if not size.value:
        raise _error(owned_text('launcher.attributes.size'))
    attributes = ctypes.create_string_buffer(size.value)
    if not _kernel32.InitializeProcThreadAttributeList(attributes, count, 0, ctypes.byref(size)):
        raise _error(owned_text('launcher.attributes.initialize'))
    native = _StartupExtended()
    native.StartupInfo.cb = ctypes.sizeof(native)
    native.StartupInfo.dwFlags = startup.dwFlags
    native.StartupInfo.wShowWindow = startup.wShowWindow
    for name in ("hStdInput", "hStdOutput", "hStdError"):
        value = getattr(startup, name)
        setattr(native.StartupInfo, name, None if value is None else int(value))
    native.lpAttributeList = ctypes.cast(attributes, wintypes.LPVOID)
    job_handle = job._handle
    assert job_handle is not None  # execute_child refuses a job without a handle
    jobs = (wintypes.HANDLE * 1)(job_handle)
    information = _ProcessInformation()
    child_job_handle = None
    try:
        current = _winapi.GetCurrentProcess()
        child_job_handle = _winapi.DuplicateHandle(
            current, job_handle, current, 0, True, _winapi.DUPLICATE_SAME_ACCESS)
        inherited = [*inherited, child_job_handle]
        handles = (wintypes.HANDLE * len(inherited))(*inherited)
        for key, value in ((0x0002000D, jobs), (0x00020002, handles)):
            if not _kernel32.UpdateProcThreadAttribute(
                    attributes, 0, key, value, ctypes.sizeof(value), None, None):
                raise _error(owned_text('launcher.attributes.bind'))
        command_buffer = ctypes.create_unicode_buffer(command)
        environment_buffer = _environment_block(environment)
        if not _kernel32.CreateProcessW(
                executable, command_buffer, None, None, bool(inherited),
                flags | 0x00080000 | 0x00000400, environment_buffer, cwd,
                ctypes.byref(native), ctypes.byref(information)):
            raise _error(owned_text('launcher.process.create_contained'))
    finally:
        # CreateProcess writes the information structure before returning. Keep
        # its handles owned even if Python raises just after the native call.
        if information.hProcess:
            process._handle = getattr(subprocess, "Handle")(information.hProcess)
            process.pid = information.dwProcessId
            process._child_created = True
            job._assigned = True
        try:
            if information.hThread and not _kernel32.CloseHandle(information.hThread):
                raise _error(owned_text('launcher.thread.close'))
        finally:
            try:
                if child_job_handle and not _kernel32.CloseHandle(child_job_handle):
                    raise _error(owned_text('launcher.job.close_inherited'))
            finally:
                _kernel32.DeleteProcThreadAttributeList(attributes)


def execute_child(
    job: NamedJob, process: Any, args: Any, executable: Any, preexec_fn: Any,
    close_fds: bool, pass_fds: Any, cwd: Any, env: Any, startupinfo: Any,
    creationflags: int, shell: bool, p2cread: Any, p2cwrite: Any, c2pread: Any,
    c2pwrite: Any, errread: Any, errwrite: Any, *_unused: Any,
) -> None:
    """Popen hook with job membership established atomically by CreateProcessW."""
    import _winapi

    if (not _IS_WINDOWS or job._handle is None or job._assigned
            or preexec_fn is not None or pass_fds or shell or not close_fds
            or not creationflags & 0x00000004 or creationflags & 0x01000000):
        raise display_exception(ValueError, 'launcher.spawn.shape')
    command = args if isinstance(args, str) else subprocess.list2cmdline(
        [args] if isinstance(args, (bytes, os.PathLike)) else args)
    startup = subprocess.STARTUPINFO() if startupinfo is None else startupinfo.copy()
    if startup.lpAttributeList and set(startup.lpAttributeList) - {"handle_list"}:
        raise display_exception(ValueError, 'launcher.startup.attributes')
    inherited = list((startup.lpAttributeList or {}).get("handle_list", []))
    if -1 not in (p2cread, c2pwrite, errwrite):
        startup.dwFlags |= _winapi.STARTF_USESTDHANDLES
        startup.hStdInput, startup.hStdOutput, startup.hStdError = p2cread, c2pwrite, errwrite
        inherited.extend(map(int, (p2cread, c2pwrite, errwrite)))
    inherited = process._filter_handle_list(inherited)
    executable = None if executable is None else os.fsdecode(executable)
    cwd = None if cwd is None else os.fsdecode(cwd)
    sys.audit("subprocess.Popen", executable, command, cwd, env)
    try:
        _native_create(job, process, executable, command, env, cwd, startup, creationflags, inherited)
    finally:
        process._close_pipe_fds(p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite)
