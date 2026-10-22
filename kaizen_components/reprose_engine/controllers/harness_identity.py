"""Detect which supported harness is driving this process, and mint its controller identity.

A model can claim to be anything, so identity never comes from a flag. The harness that
spawned this process leaves two kinds of evidence no prompt can rewrite: the marker
variables it plants in every child environment, and its own executable in the parent
process chain. Markers are the fast path; the chain is the authority whenever it names a
harness, because a child of a codex-spawned shell inherits whatever claude markers the
outer harness exported, while the nearest harness ancestor is a fact the OS maintains.
"""

from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, text as owned_text
from kaizen_components.message_display import attach as display_attach

import ctypes
import os
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

HARNESS_MARKERS: dict[str, tuple[str, ...]] = {
    "claude": ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_ENTRYPOINT"),
    "codex": ("CODEX_SESSION_ID", "CODEX_THREAD_ID", "CODEX_CI"),
}

# Executable stems that identify a harness in the ancestor chain, compared casefolded and
# without extension, so claude.exe, claude, and Claude.exe all match.
HARNESS_EXECUTABLES: dict[str, str] = {"claude": "claude", "codex": "codex"}

MAX_ANCESTOR_HOPS = 20

_TH32CS_SNAPPROCESS = 0x00000002
_ERROR_NO_MORE_FILES = 18
_TOOLHELP_API: Any = None


class HarnessUnknown(RuntimeError):
    """No supported harness could be detected; carries every probe that was tried."""

    def __init__(self, probes: dict[str, Any]) -> None:
        super().__init__("no supported harness detected")
        self.probes = probes


@dataclass(frozen=True, slots=True)
class HarnessIdentity:
    harness: str
    owner: str
    evidence: str


def _stem(name: str) -> str:
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if "." in base:
        base = base.rsplit(".", 1)[0]
    return base.casefold()


def marker_candidates(environ: Mapping[str, str]) -> dict[str, tuple[str, ...]]:
    """Return each harness whose marker variables are present, with the markers found."""

    found: dict[str, tuple[str, ...]] = {}
    for harness, names in HARNESS_MARKERS.items():
        present = tuple(name for name in names if environ.get(name))
        if present:
            found[harness] = present
    return found


def nearest_harness(ancestors: Iterable[str]) -> tuple[str, str] | None:
    """Return the first harness the ancestor chain names, nearest ancestor first."""

    for name in ancestors:
        stem = _stem(name)
        for harness, executable in HARNESS_EXECUTABLES.items():
            if stem == executable:
                return harness, name
    return None


def decide(environ: Mapping[str, str], ancestors: Iterable[str]) -> tuple[str, str]:
    """Return (harness, evidence) or raise HarnessUnknown naming every probe tried."""

    walked = list(ancestors)[:MAX_ANCESTOR_HOPS]
    lineage = nearest_harness(walked)
    if lineage is not None:
        harness, name = lineage
        return harness, f"ancestor process {name}"
    markers = marker_candidates(environ)
    if len(markers) == 1:
        harness, present = next(iter(markers.items()))
        return harness, "environment markers " + ", ".join(present)
    raise HarnessUnknown(
        {
            "marker_families_found": {key: list(value) for key, value in markers.items()},
            "ancestors_walked": walked,
            "supported": sorted(HARNESS_MARKERS),
        }
    )


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("cntUsage", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", ctypes.c_ulong),
        ("cntThreads", ctypes.c_ulong),
        ("th32ParentProcessID", ctypes.c_ulong),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_ulong),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def _toolhelp_api() -> Any:
    global _TOOLHELP_API
    if _TOOLHELP_API is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        kernel32.Process32FirstW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_ProcessEntry),
        ]
        kernel32.Process32FirstW.restype = ctypes.c_int
        kernel32.Process32NextW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_ProcessEntry),
        ]
        kernel32.Process32NextW.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        _TOOLHELP_API = kernel32
    return _TOOLHELP_API


def _toolhelp_failure(call: str, error: int | None = None) -> OSError:
    if error is None:
        error = int(ctypes.get_last_error())
    message = owned_text('recovery.native.toolhelp', call=owned_capture(call), error=owned_capture(error))
    failure = OSError(error, message.canonical)
    rendered = owned_text('recovery.native.errno', errno=owned_capture(failure.errno), message=owned_capture(message))
    if rendered.canonical == str(failure):
        display_attach(failure, rendered)
    return failure


def _close_snapshot(kernel32: Any, handle: int) -> BaseException | None:
    try:
        ctypes.set_last_error(0)
        if not kernel32.CloseHandle(handle):
            return _toolhelp_failure("CloseHandle")
    except BaseException as exc:  # cleanup must not replace an enumeration failure
        return exc
    return None


def _process_table() -> dict[int, tuple[int, str]]:
    kernel32 = _toolhelp_api()
    ctypes.set_last_error(0)
    handle = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise _toolhelp_failure("CreateToolhelp32Snapshot")
    table: dict[int, tuple[int, str]] = {}
    primary: BaseException | None = None
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(_ProcessEntry)
        ctypes.set_last_error(0)
        if not kernel32.Process32FirstW(handle, ctypes.byref(entry)):
            raise _toolhelp_failure("Process32FirstW")
        while True:
            table[int(entry.th32ProcessID)] = (
                int(entry.th32ParentProcessID),
                entry.szExeFile,
            )
            ctypes.set_last_error(0)
            if kernel32.Process32NextW(handle, ctypes.byref(entry)):
                continue
            next_error = int(ctypes.get_last_error())
            if next_error == _ERROR_NO_MORE_FILES:
                break
            raise _toolhelp_failure("Process32NextW", next_error)
    except BaseException as exc:
        primary = exc
    close_failure = _close_snapshot(kernel32, handle)
    if primary is not None:
        if close_failure is not None:
            primary.add_note(f"snapshot cleanup failed: {close_failure}")
        raise primary
    if close_failure is not None:
        raise close_failure
    return table


def ancestor_executables() -> list[str]:
    """Return executable names from this process's parent chain, nearest ancestor first.

    Windows only; anywhere else the chain reads empty and the markers decide alone. A
    snapshot failure also reads empty rather than raising, for the same reason.
    """

    if os.name != "nt":
        return []
    try:
        table = _process_table()
    except OSError:
        return []
    names: list[str] = []
    pid = os.getpid()
    seen: set[int] = set()
    for _ in range(MAX_ANCESTOR_HOPS):
        if pid not in table or pid in seen:
            break
        seen.add(pid)
        parent, name = table[pid]
        names.append(name)
        pid = parent
    return names[1:]


def detect(environ: Mapping[str, str] | None = None) -> HarnessIdentity:
    """Detect the invoking harness and mint this process's unique controller owner name."""

    env = os.environ if environ is None else environ
    harness, evidence = decide(env, ancestor_executables())
    return HarnessIdentity(harness=harness, owner=f"{harness}-{os.getpid()}", evidence=evidence)


__all__ = (
    "HARNESS_EXECUTABLES",
    "HARNESS_MARKERS",
    "HarnessIdentity",
    "HarnessUnknown",
    "MAX_ANCESTOR_HOPS",
    "ancestor_executables",
    "decide",
    "detect",
    "marker_candidates",
    "nearest_harness",
)
