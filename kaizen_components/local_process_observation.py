"""Read-only process identities on Windows and Linux; never start or signal a process."""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from . import process_identity


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    born: int
    executable: str


def canonical(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(path))


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_uint32), ("usage", ctypes.c_uint32),
        ("pid", ctypes.c_uint32), ("heap", ctypes.c_void_p),
        ("module", ctypes.c_uint32), ("threads", ctypes.c_uint32),
        ("parent", ctypes.c_uint32), ("priority", ctypes.c_int32),
        ("flags", ctypes.c_uint32), ("name", ctypes.c_wchar * 260),
    ]


def _windows_candidates(executable: Path) -> list[int]:
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    api.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    for name in ("Process32FirstW", "Process32NextW"):
        method = getattr(api, name)
        method.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ProcessEntry)]
        method.restype = ctypes.c_int
    api.CloseHandle.argtypes = [ctypes.c_void_p]
    api.CloseHandle.restype = ctypes.c_int
    handle = api.CreateToolhelp32Snapshot(2, 0)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError("process enumeration unavailable")
    found: list[int] = []
    try:
        entry = _ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        available = api.Process32FirstW(handle, ctypes.byref(entry))
        while available:
            if entry.name.casefold() == executable.name.casefold():
                found.append(int(entry.pid))
            available = api.Process32NextW(handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:
            raise OSError("process enumeration incomplete")
    finally:
        if not api.CloseHandle(handle):
            raise OSError("process enumeration handle close failed")
    return found


def _linux_candidates(executable: Path) -> tuple[list[int], bool]:
    found: list[int] = []
    unreadable = False
    expected = canonical(executable)
    for root in Path("/proc").iterdir():
        if not root.name.isdecimal():
            continue
        try:
            image = os.readlink(root / "exe")
        except FileNotFoundError:
            # Exited processes and kernel threads have no executable link.
            continue
        except OSError:
            unreadable = True
            continue
        # comm is mutable and byte-truncated; neither it nor argv can establish absence.
        # Keep incomplete negative evidence without discarding exact positive observations.
        if canonical(image) == expected:
            found.append(int(root.name))
    return found, unreadable


def capture(pid: int) -> ProcessIdentity | None:
    """Capture an exact process instance; exited returns None, unreadable raises OSError."""

    if os.name == "nt":
        value = process_identity.capture_identity(pid, query_only=True)
        if value["state"] == "ok":
            return ProcessIdentity(pid, value["creation_time_100ns"], canonical(value["image_path"]))
        if value.get("reason") == process_identity.REASON_EXITED:
            return None
        raise OSError(f"process identity unavailable: {value.get('reason', 'unknown')}")
    if sys.platform != "linux":
        raise OSError("process observation supports Windows and Linux")
    root = Path("/proc") / str(pid)
    try:
        before = (root / "stat").read_text()
        image = os.readlink(root / "exe")
        # Reading argv verifies access to this instance without persisting model paths or flags.
        (root / "cmdline").read_bytes()
        after = (root / "stat").read_text()
    except FileNotFoundError:
        return None
    born = int(before.rsplit(")", 1)[1].split()[19])
    if born != int(after.rsplit(")", 1)[1].split()[19]):
        raise OSError("process identity changed during observation")
    return ProcessIdentity(pid, born, canonical(image))


def selected_processes(executable: Path) -> tuple[ProcessIdentity, ...]:
    """Return exact positives; incomplete inspection without a surviving match cannot prove stopped."""

    unreadable = False
    if os.name == "nt":
        candidates = _windows_candidates(executable)
    elif sys.platform == "linux":
        candidates, unreadable = _linux_candidates(executable)
    else:
        raise OSError("process observation supports Windows and Linux")
    expected = canonical(executable)
    matches = []
    for pid in candidates:
        try:
            identity = capture(pid)
        except OSError:
            if os.name == "nt":
                raise
            unreadable = True
            continue
        if identity is not None and identity.executable == expected:
            matches.append(identity)
    if not matches and unreadable:
        raise OSError("process absence is unknown because executable inspection was incomplete")
    return tuple(matches)
