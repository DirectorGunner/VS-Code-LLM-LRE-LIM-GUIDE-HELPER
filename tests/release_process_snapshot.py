"""Read-only process and persistent PATH snapshots for release validation."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ProcessIdentity:
    """One process generation observed at a PID."""

    pid: int
    parent_pid: int
    name: str
    start_token: int | None


@dataclass(frozen=True, slots=True)
class ProcessSnapshot(Mapping[int, ProcessIdentity]):
    """Process observations plus enumeration and per-PID omission evidence."""

    processes: Mapping[int, ProcessIdentity]
    complete: bool = True
    errors: tuple[str, ...] = ()
    omissions: Mapping[int, str] | None = None

    def __getitem__(self, pid: int) -> ProcessIdentity:
        return self.processes[pid]

    def __iter__(self) -> Iterator[int]:
        return iter(self.processes)

    def __len__(self) -> int:
        return len(self.processes)

    def omission_for(self, pid: int) -> str | None:
        return None if self.omissions is None else self.omissions.get(pid)


def same_process_generation(left: ProcessIdentity, right: ProcessIdentity) -> bool:
    """Return whether two observations identify the same process generation."""
    return (
        left.pid == right.pid
        and left.start_token is not None
        and right.start_token is not None
        and left.start_token == right.start_token
    )


def _read_proc_identity(pid: int) -> ProcessIdentity:
    stat_line = (Path("/proc") / str(pid) / "stat").read_text(encoding="utf-8")
    close = stat_line.rfind(")")
    if close < 0:
        raise ValueError(f"process {pid} stat has no closing command delimiter")
    name = stat_line[stat_line.find("(") + 1:close]
    fields = stat_line[close + 2:].split()
    return ProcessIdentity(
        pid=pid,
        parent_pid=int(fields[1]),
        name=name,
        start_token=int(fields[19]),
    )


def _windows_start_token(handle: int) -> int | None:
    import ctypes
    from ctypes import wintypes

    class FileTime(ctypes.Structure):
        _fields_ = (
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        )

    get_process_times = ctypes.WinDLL("kernel32", use_last_error=True).GetProcessTimes
    get_process_times.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
    )
    get_process_times.restype = wintypes.BOOL
    created = FileTime()
    exited = FileTime()
    kernel = FileTime()
    user = FileTime()
    if not get_process_times(
        handle,
        ctypes.byref(created),
        ctypes.byref(exited),
        ctypes.byref(kernel),
        ctypes.byref(user),
    ):
        return None
    return (int(created.dwHighDateTime) << 32) | int(created.dwLowDateTime)


def capture_launched_process(
    *,
    pid: int,
    parent_pid: int,
    name: str,
    process_handle: int | None,
) -> ProcessIdentity:
    """Capture a just-launched generation before its retained process handle is reaped."""
    if os.name == "nt":
        if process_handle is None:
            raise OSError("launched Windows process has no retained handle")
        token = _windows_start_token(process_handle)
        if token is None:
            raise OSError("GetProcessTimes denied the launched process start token")
        return ProcessIdentity(pid, parent_pid, name, token)
    if (Path("/proc") / str(pid)).is_dir():
        return _read_proc_identity(pid)
    raise OSError("launched process identity capture is unsupported on this host")


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def persistent_path_snapshot() -> dict[str, str | None]:
    """Capture process and persistent PATH authorities without mutating them."""
    state: dict[str, str | None] = {"process": os.environ.get("PATH")}
    if os.name == "nt":
        import winreg

        locations = (
            ("user", winreg.HKEY_CURRENT_USER, r"Environment"),
            (
                "machine",
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
        )
        for label, hive, key_name in locations:
            try:
                with winreg.OpenKey(hive, key_name, 0, winreg.KEY_READ) as key:
                    value, _kind = winreg.QueryValueEx(key, "Path")
                state[label] = str(value)
            except FileNotFoundError:
                state[label] = None
        return state
    for name in (".profile", ".bash_profile", ".bashrc", ".zprofile", ".zshrc"):
        path = Path.home() / name
        state[f"home/{name}"] = _hash_bytes(path.read_bytes()) if path.is_file() else None
    for raw in ("/etc/environment", "/etc/profile"):
        path = Path(raw)
        state[raw] = _hash_bytes(path.read_bytes()) if path.is_file() else None
    return state


def process_snapshot() -> ProcessSnapshot:
    """Return PID-indexed process generations without creating process state."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class ProcessEntry(ctypes.Structure):
            _fields_ = (
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            )

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_snapshot = kernel32.CreateToolhelp32Snapshot
        create_snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        create_snapshot.restype = wintypes.HANDLE
        first = kernel32.Process32FirstW
        first.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
        first.restype = wintypes.BOOL
        following = kernel32.Process32NextW
        following.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
        following.restype = wintypes.BOOL
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = (wintypes.HANDLE,)
        close_handle.restype = wintypes.BOOL
        open_process = kernel32.OpenProcess
        open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        open_process.restype = wintypes.HANDLE

        def start_token(pid: int) -> int | None:
            handle = open_process(0x1000, False, pid)
            if not handle:
                return None
            try:
                return _windows_start_token(handle)
            finally:
                close_handle(handle)

        snapshot = create_snapshot(0x00000002, 0)
        invalid = ctypes.c_void_p(-1).value
        if snapshot == invalid:
            error = ctypes.get_last_error()
            return ProcessSnapshot(
                {},
                complete=False,
                errors=(f"CreateToolhelp32Snapshot failed with Windows error {error}",),
            )
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(ProcessEntry)
        output: dict[int, ProcessIdentity] = {}
        omissions: dict[int, str] = {}
        errors: list[str] = []
        try:
            ctypes.set_last_error(0)
            more = first(snapshot, ctypes.byref(entry))
            while more:
                pid = int(entry.th32ProcessID)
                token = start_token(pid)
                if token is None:
                    omissions[pid] = "process start token unavailable"
                output[pid] = ProcessIdentity(
                    pid=pid,
                    parent_pid=int(entry.th32ParentProcessID),
                    name=str(entry.szExeFile),
                    start_token=token,
                )
                ctypes.set_last_error(0)
                more = following(snapshot, ctypes.byref(entry))
            enumeration_error = ctypes.get_last_error()
            if enumeration_error not in (0, 18):
                errors.append(
                    f"Process32NextW failed with Windows error {enumeration_error}"
                )
            if not output:
                errors.append("Windows process enumeration returned no processes")
        finally:
            close_handle(snapshot)
        return ProcessSnapshot(
            output,
            complete=not errors,
            errors=tuple(errors),
            omissions=omissions,
        )
    proc = Path("/proc")
    if proc.is_dir():
        output: dict[int, ProcessIdentity] = {}
        omissions: dict[int, str] = {}
        try:
            entries = tuple(proc.iterdir())
        except OSError as error:
            return ProcessSnapshot(
                {},
                complete=False,
                errors=(f"cannot enumerate /proc: {error}",),
            )
        for entry in entries:
            if not entry.name.isdigit():
                continue
            try:
                pid = int(entry.name)
                output[pid] = _read_proc_identity(pid)
            except (OSError, UnicodeError, ValueError, IndexError) as error:
                omissions[int(entry.name)] = f"process metadata unavailable: {error}"
        return ProcessSnapshot(output, omissions=omissions)
    return ProcessSnapshot(
        {},
        complete=False,
        errors=("process enumeration is unsupported on this host",),
    )


__all__ = [
    "ProcessIdentity",
    "ProcessSnapshot",
    "capture_launched_process",
    "persistent_path_snapshot",
    "process_snapshot",
    "same_process_generation",
]
