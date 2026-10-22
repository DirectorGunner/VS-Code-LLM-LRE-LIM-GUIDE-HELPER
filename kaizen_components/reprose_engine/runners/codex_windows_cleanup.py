"""Remove an identity-bound Windows subtree and prove parent-relative absence."""

from __future__ import annotations

import ctypes
import stat
import time
from ctypes import wintypes

from codex_file_handles import close_owned, open_child, same_object


class WindowsRuntimeCleanupError(RuntimeError):
    """Report unproved removal, retaining the runtime's cleanup owner."""

    cleanup_unproven = True
    retryable = False


class _FileDispositionInfo(ctypes.Structure):
    _fields_ = (("delete_file", wintypes.BOOL),)


def _mark_deleted(handle: int) -> None:
    set_info = ctypes.WinDLL("kernel32", use_last_error=True).SetFileInformationByHandle
    set_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    set_info.restype = wintypes.BOOL
    disposition = _FileDispositionInfo(True)
    if not set_info(handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)):
        raise WindowsRuntimeCleanupError(f"cannot mark owned entry deleted: {ctypes.WinError(ctypes.get_last_error())}")


def _prove_absent(parent: int, name: str) -> None:
    from kaizen_components.reprose_engine.monitor import windows_directory_io as native

    for attempt in range(10):
        try:
            native.stat_relative(parent, name)
        except FileNotFoundError:
            return
        except OSError:
            if attempt == 9:
                raise
        if attempt != 9:
            time.sleep(0.05)
    raise WindowsRuntimeCleanupError("owned entry absence remains unproved")


def delete_owned_child(parent: int, name: str, expected: object, *, depth: int = 0) -> None:
    """Delete the opened object only; hold every traversed ancestor until completion."""

    from kaizen_components.reprose_engine.monitor import windows_directory_io as native
    from kaizen_components.reprose_engine.monitor import windows_directory_open as native_open

    if depth > 64:
        raise WindowsRuntimeCleanupError("owned cleanup depth exceeds its bound")
    handle = open_child(parent, name, access=0x10081, share=3)
    primary = None
    try:
        found = native._stat_handle(handle)
        if not same_object(found, expected):
            raise WindowsRuntimeCleanupError("cleanup entry no longer names its owned object")
        if stat.S_ISDIR(found.st_mode):
            names, truncated = native_open.scan_names(handle, 100000)
            if truncated:
                raise WindowsRuntimeCleanupError("owned cleanup entry count exceeds its bound")
            for child in names:
                child_stat = native.stat_relative(handle, child)
                delete_owned_child(handle, child, child_stat, depth=depth + 1)
            remaining, _ = native_open.scan_names(handle, 1)
            if remaining:
                raise WindowsRuntimeCleanupError("owned directory is not empty")
        _mark_deleted(handle)
    except BaseException as error:
        primary = error
        raise
    finally:
        close_owned(lambda: native_open.close_handle(handle), primary)
    _prove_absent(parent, name)


__all__ = ("WindowsRuntimeCleanupError", "delete_owned_child")
