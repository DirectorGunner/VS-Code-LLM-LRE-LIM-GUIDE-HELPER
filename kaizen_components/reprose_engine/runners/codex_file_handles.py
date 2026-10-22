"""Own Windows call files and deletion handles without path-based replacement gaps."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from typing import Callable

from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine.monitor.controller_guard_support import GuardCleanupError


CONTROL_FLOW = (KeyboardInterrupt, SystemExit)


def close_owned(closer: Callable[[], None], primary: BaseException | None = None) -> None:
    """Close once; never retry an ambiguous identifier or hide an interruption."""

    try:
        closer()
    except BaseException as close:
        problem = GuardCleanupError(f"Codex resource close was not proved: {shown_error(close)}")
        selected = primary if isinstance(primary, CONTROL_FLOW) else close
        if isinstance(selected, CONTROL_FLOW):
            setattr(selected, "cleanup_unproven", True)
            selected.add_note(str(problem))
            if primary is not None and primary is not selected:
                selected.add_note(f"operation also failed: {primary}")
            raise selected
        raise problem from (primary if primary is not None else close)


def open_child(
    parent: int,
    name: str,
    *,
    access: int,
    share: int,
    disposition: int = 1,
    options: int = 0,
) -> int:
    """Open or exclusively create a no-follow direct child of a held directory."""

    from kaizen_components.reprose_engine.monitor import windows_directory_io as native

    if not name or name in {".", ".."} or any(char in name for char in "\\/:"):
        raise native.WindowsDirectoryError("Codex child name is invalid")
    create, status_error, *_ = native._api()
    buffer = ctypes.create_unicode_buffer(name)
    length = len(name.encode("utf-16-le"))
    text = native._UnicodeString(length, length + 2, ctypes.cast(buffer, wintypes.LPWSTR))
    attributes = native._ObjectAttributes(
        ctypes.sizeof(native._ObjectAttributes), parent, ctypes.pointer(text), 0x40, None, None
    )
    status_block = native._IoStatusBlock()
    opened = wintypes.HANDLE()
    status = create(
        ctypes.byref(opened), access | 0x100000, ctypes.byref(attributes),
        ctypes.byref(status_block), None, 0, share, disposition,
        options | 0x200000 | 0x20, None, 0,
    )
    if status < 0:
        raise native._error(int(status_error(status)), f"cannot open Codex child {name}")
    value = opened.value
    assert value is not None  # a successful NtCreateFile writes the handle it opened
    return int(value)


def same_object(found: object, expected: object) -> bool:
    """Compare birth identity and type without comparing mutable file content."""

    return all(
        getattr(found, field) == getattr(expected, field)
        for field in ("st_dev", "st_ino", "st_birthtime_ns", "st_mode")
    ) and bool(getattr(found, "st_ino"))


def create_call_file(parent: int, name: str, raw: bytes, *, writable: bool = False):
    """Hold inputs without write/delete sharing; reserve a writable answer identity."""

    import msvcrt
    from kaizen_components.reprose_engine.monitor import windows_directory_io as native
    from kaizen_components.reprose_engine.monitor import windows_directory_open as native_open

    handle = open_child(
        parent, name, access=0x80000000 if writable else 0xC0000000,
        share=3 if writable else 1, disposition=2, options=0x40,
    )
    descriptor = None
    stream = None
    try:
        expected = native._stat_handle(handle)
        descriptor = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDONLY if writable else os.O_RDWR))
        handle = None
        stream = os.fdopen(descriptor, "rb" if writable else "r+b", buffering=0)
        descriptor = None
        if raw:
            view = memoryview(raw)
            while view:
                written = stream.write(view)
                if not written:
                    raise OSError("Codex call file write made no progress")
                view = view[written:]
            os.fsync(stream.fileno())
        found = native.binary_handle_stat(stream)
        if not same_object(found, expected) or not same_object(found, native.stat_relative(parent, name)):
            raise RuntimeError("Codex call file identity changed while creating")
        stream.seek(0)
        return stream, found
    except BaseException as primary:
        if stream is not None:
            close_owned(stream.close, primary)
        elif descriptor is not None:
            close_owned(lambda: os.close(descriptor), primary)
        elif handle is not None:
            close_owned(lambda: native_open.close_handle(handle), primary)
        raise


__all__ = ("close_owned", "create_call_file", "open_child", "same_object")
