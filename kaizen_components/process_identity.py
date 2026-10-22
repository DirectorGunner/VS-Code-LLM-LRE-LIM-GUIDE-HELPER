"""Windows process identity: the (pid, creation time, image path) triple.

A pid is not an identity. Windows reuses pids, so a plan that names a pid and an
apply that terminates it can land on a different process entirely. Pinning the
identity needs the process creation time (a FILETIME, 100 ns units since 1601
UTC, kept as a 64-bit integer and never floated) together with the full image
path. Terminating through the SAME handle the identity was read from closes the
window between the check and the kill; a fresh OpenProcess for the kill reopens it.

Every capture failure returns a typed result. Nothing here raises into a caller:
an emergency path that crashes because a process exited mid-enumeration is worse
than one that reports the target as unavailable and moves on.
"""

from __future__ import annotations

import ctypes
import os
from typing import Any

from .paths import shown_error

# Access rights. QUERY_LIMITED_INFORMATION is the Vista+ right that reads creation
# time and image path without demanding the full VM_READ that QUERY_INFORMATION does.
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
PROCESS_SUSPEND_RESUME = 0x0800
_ACCESS = PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE
_QUIESCENCE_ACCESS = _ACCESS | PROCESS_SUSPEND_RESUME

ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87

# Reasons the typed failure results of this module name.
REASON_ACCESS_DENIED = "access_denied"
REASON_CLOSE_FAILED = "close_failed"
REASON_EXITED = "exited"
REASON_NOT_WINDOWS = "not_windows"
REASON_CAPTURE_FAILED = "capture_failed"
REASON_QUIESCE_FAILED = "quiesce_failed"
REASON_RESUME_FAILED = "resume_failed"

_MAX_PATH_CHARS = 32768  # \\?\-prefixed paths reach this; one allocation covers every case.

_API: Any = None
_NT_API: Any = None


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32),
                ("dwHighDateTime", ctypes.c_uint32)]


def windows() -> bool:
    """True when this platform has the Win32 process-identity surface at all."""

    return os.name == "nt"


def _api() -> Any:
    """Return kernel32 with per-call error capture, configured once.

    ``use_last_error`` is required rather than optional: the apply half reports a
    Win32 error code per target, and without it the thread-local error is clobbered
    by ctypes' own bookkeeping before it can be read.
    """

    global _API
    if _API is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(_FILETIME)] * 4
        kernel32.GetProcessTimes.restype = ctypes.c_int
        kernel32.QueryFullProcessImageNameW.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.TerminateProcess.restype = ctypes.c_int
        _API = kernel32
    return _API


def _nt_api() -> Any:
    """Return the native suspend/resume surface, configured once."""

    global _NT_API
    if _NT_API is None:
        ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
        ntdll.NtSuspendProcess.argtypes = [ctypes.c_void_p]
        ntdll.NtSuspendProcess.restype = ctypes.c_long
        ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
        ntdll.NtResumeProcess.restype = ctypes.c_long
        _NT_API = ntdll
    return _NT_API


def _unavailable(reason: str, win32_error: int = 0) -> dict[str, Any]:
    return {"state": "unavailable", "reason": reason, "win32_error": win32_error}


def _reason_for(win32_error: int) -> str:
    if win32_error == ERROR_ACCESS_DENIED:
        return REASON_ACCESS_DENIED
    if win32_error == ERROR_INVALID_PARAMETER:
        # OpenProcess reports a pid that no longer exists as an invalid parameter.
        return REASON_EXITED
    return REASON_CAPTURE_FAILED


def open_process(
    pid: int, *, suspend: bool = False, query_only: bool = False
) -> dict[str, Any]:
    """Open one process handle with query, and only the mutation rights requested.

    Mutation-capable callers take query and terminate rights at once: the apply half
    must terminate through the same handle it verified. Suspend rights are added only
    for immediate-stop quiescence. Read-only observers explicitly request
    ``query_only`` and acquire no termination authority.
    """

    if not windows():
        return _unavailable(REASON_NOT_WINDOWS)
    try:
        access = (
            _QUIESCENCE_ACCESS
            if suspend
            else PROCESS_QUERY_LIMITED_INFORMATION
            if query_only
            else _ACCESS
        )
        handle = _api().OpenProcess(access, 0, int(pid))
    except Exception:  # noqa: BLE001 (a broken ctypes call is still just "unavailable")
        return _unavailable(REASON_CAPTURE_FAILED)
    if not handle:
        error = ctypes.get_last_error()
        return _unavailable(_reason_for(error), error)
    return {"state": "ok", "handle": int(handle)}


def identity_from_handle(handle: int, pid: int) -> dict[str, Any]:
    """Read the identity triple from an already-open handle."""

    if not windows():
        return _unavailable(REASON_NOT_WINDOWS)
    api = _api()
    created, exited, kernel, user = (_FILETIME() for _ in range(4))
    try:
        ok = api.GetProcessTimes(ctypes.c_void_p(handle), ctypes.byref(created),
                                 ctypes.byref(exited), ctypes.byref(kernel),
                                 ctypes.byref(user))
    except Exception:  # noqa: BLE001
        return _unavailable(REASON_CAPTURE_FAILED)
    if not ok:
        error = ctypes.get_last_error()
        return _unavailable(_reason_for(error), error)
    creation_time_100ns = (created.dwHighDateTime << 32) | created.dwLowDateTime

    size = ctypes.c_uint32(_MAX_PATH_CHARS)
    buffer = ctypes.create_unicode_buffer(_MAX_PATH_CHARS)
    try:
        ok = api.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, buffer,
                                            ctypes.byref(size))
    except Exception:  # noqa: BLE001
        return _unavailable(REASON_CAPTURE_FAILED)
    if not ok:
        error = ctypes.get_last_error()
        return _unavailable(_reason_for(error), error)
    return {"state": "ok", "pid": int(pid),
            "creation_time_100ns": int(creation_time_100ns),
            "image_path": buffer.value}


def close_handle(handle: int) -> dict[str, Any]:
    """Close one handle and return typed evidence that the handle was released."""

    if not handle:
        return {"state": "ok"}
    if not windows():
        return {"state": "failed", "reason": REASON_NOT_WINDOWS, "win32_error": 0}
    try:
        ok = _api().CloseHandle(ctypes.c_void_p(handle))
    except Exception:  # noqa: BLE001
        return {"state": "failed", "reason": REASON_CLOSE_FAILED, "win32_error": 0}
    if not ok:
        return {
            "state": "failed",
            "reason": REASON_CLOSE_FAILED,
            "win32_error": ctypes.get_last_error(),
        }
    return {"state": "ok"}


def terminate_handle(handle: int, exit_code: int = 1) -> dict[str, Any]:
    """Terminate through an already-verified handle.

    Returns ``{"state": "ok"}`` or a typed failure carrying the Win32 error code.
    No elevation retry: an access-denied target is reported, never escalated.
    """

    if not windows():
        return {"state": "failed", "reason": REASON_NOT_WINDOWS, "win32_error": 0}
    try:
        ok = _api().TerminateProcess(ctypes.c_void_p(handle), int(exit_code))
    except Exception:  # noqa: BLE001
        return {"state": "failed", "reason": REASON_CAPTURE_FAILED, "win32_error": 0}
    if not ok:
        error = ctypes.get_last_error()
        return {"state": "failed", "reason": _reason_for(error), "win32_error": error}
    return {"state": "ok"}


def _quiescence_call(handle: int, method: str, failure_reason: str) -> dict[str, Any]:
    if not windows():
        return {"state": "failed", "reason": REASON_NOT_WINDOWS, "ntstatus": 0}
    try:
        status = int(getattr(_nt_api(), method)(ctypes.c_void_p(handle)))
    except Exception:  # noqa: BLE001
        return {"state": "failed", "reason": failure_reason, "ntstatus": 0}
    if status != 0:
        return {
            "state": "failed",
            "reason": failure_reason,
            "ntstatus": status & 0xFFFFFFFF,
        }
    return {"state": "ok"}


def suspend_handle(handle: int) -> dict[str, Any]:
    """Suspend every thread in the identity-pinned process represented by ``handle``."""

    return _quiescence_call(handle, "NtSuspendProcess", REASON_QUIESCE_FAILED)


def resume_handle(handle: int) -> dict[str, Any]:
    """Resume a process previously suspended through the same held handle."""

    return _quiescence_call(handle, "NtResumeProcess", REASON_RESUME_FAILED)


def capture_identity(pid: int, *, query_only: bool = False) -> dict[str, Any]:
    """Open, read the triple, and close, optionally with query-only access.

    Plan time does not hold handles: a plan is a document, and a plan that pinned a
    handle open would keep a dead process's slot reserved until the owner acted.
    """

    opened = open_process(pid, query_only=query_only)
    if opened["state"] != "ok":
        return opened
    handle = opened["handle"]
    try:
        captured = identity_from_handle(handle, pid)
    except BaseException as primary:
        try:
            closed = close_handle(handle)
        except BaseException as cleanup:  # noqa: BLE001 - preserve the read failure
            primary.add_note(
                "process identity handle close failed: "
                f"{type(cleanup).__name__}: {shown_error(cleanup)}"
            )
        else:
            if closed.get("state") != "ok":
                primary.add_note(
                    "process identity handle close failed: "
                    f"{closed.get('reason') or REASON_CLOSE_FAILED}"
                )
        raise
    try:
        closed = close_handle(handle)
    except Exception as exc:  # noqa: BLE001 - convert ordinary close faults to evidence
        closed = {
            "state": "failed",
            "reason": REASON_CLOSE_FAILED,
            "win32_error": 0,
            "detail": f"{type(exc).__name__}: {shown_error(exc)}",
        }
    if closed.get("state") == "ok":
        return captured
    failure = {
        "state": "unavailable",
        "reason": str(closed.get("reason") or REASON_CLOSE_FAILED),
        "win32_error": int(closed.get("win32_error") or 0),
    }
    if captured.get("state") == "ok":
        return failure
    result = dict(captured)
    result["cleanup_failure"] = failure
    return result


def same_identity(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """True when two captured triples name the same process instance.

    Creation time is compared exactly (integers, never floats). Image paths are
    compared after the Windows casefold, because the same executable is reachable
    through differently cased and differently separated paths.
    """

    if left.get("state") != "ok" or right.get("state") != "ok":
        return False
    if int(left.get("pid", -1)) != int(right.get("pid", -2)):
        return False
    if int(left.get("creation_time_100ns", -1)) != int(right.get("creation_time_100ns", -2)):
        return False
    return casefold_path(left.get("image_path")) == casefold_path(right.get("image_path"))


def casefold_path(path: Any) -> str:
    """Return one Windows-casefolded path for comparison, never for display."""

    if not isinstance(path, str) or not path:
        return ""
    return os.path.normcase(path)


__all__ = [
    "ERROR_ACCESS_DENIED",
    "ERROR_INVALID_PARAMETER",
    "PROCESS_QUERY_LIMITED_INFORMATION",
    "PROCESS_SUSPEND_RESUME",
    "PROCESS_TERMINATE",
    "REASON_ACCESS_DENIED",
    "REASON_CLOSE_FAILED",
    "REASON_CAPTURE_FAILED",
    "REASON_EXITED",
    "REASON_NOT_WINDOWS",
    "REASON_QUIESCE_FAILED",
    "REASON_RESUME_FAILED",
    "capture_identity",
    "casefold_path",
    "close_handle",
    "identity_from_handle",
    "open_process",
    "resume_handle",
    "same_identity",
    "suspend_handle",
    "terminate_handle",
    "windows",
]
