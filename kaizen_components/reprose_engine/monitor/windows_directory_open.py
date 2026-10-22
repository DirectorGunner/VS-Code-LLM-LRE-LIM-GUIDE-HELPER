"""Open, scan and close Windows directory entries through already-open directory handles: child directories, created child directories, child files, the bounded name scan and the handle close."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.message_display import exception as display_exception, text as owned_text

import ctypes
import msvcrt
import os
import stat
from ctypes import wintypes
from typing import BinaryIO

from .windows_directory_io import (
    WindowsDirectoryError,
    WindowsFileStat,
    _DirectoryInfoHeader,
    _ERROR_NO_MORE_FILES,
    _FILE_DIRECTORY_FILE,
    _FILE_ID_BOTH_DIRECTORY_INFO,
    _FILE_ID_BOTH_DIRECTORY_RESTART_INFO,
    _FILE_LIST_DIRECTORY,
    _FILE_NON_DIRECTORY_FILE,
    _FILE_OPEN_IF,
    _FILE_READ_ATTRIBUTES,
    _GENERIC_READ,
    _SCAN_BUFFER_BYTES,
    _api,
    _close_native,
    _directory_stat,
    _error,
    _relative_handle,
    _stat_handle,
)


def open_relative_directory(parent: int, name: str) -> tuple[int, WindowsFileStat]:
    """Open and identify one immediate child directory without following reparses."""

    access = _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES
    handle = _relative_handle(parent, name, access, _FILE_DIRECTORY_FILE)
    try:
        found = _directory_stat(handle)
        return handle, found
    except BaseException as exc:
        try:
            _close_native(handle)
        except BaseException as cleanup:
            exc.add_note(f"guarded directory cleanup failed: {shown_error(cleanup)}")
        raise


def open_or_create_relative_directory(
    parent: int,
    name: str,
) -> tuple[int, WindowsFileStat]:
    """Open or create one immediate directory through its held parent."""

    access = _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES
    handle = _relative_handle(
        parent,
        name,
        access,
        _FILE_DIRECTORY_FILE,
        disposition=_FILE_OPEN_IF,
    )
    try:
        found = _directory_stat(handle)
        return handle, found
    except BaseException as exc:
        try:
            _close_native(handle)
        except BaseException as cleanup:
            exc.add_note(f"guarded directory cleanup failed: {shown_error(cleanup)}")
        raise


def open_relative_binary(parent: int, name: str) -> tuple[BinaryIO, WindowsFileStat]:
    """Open one immediate regular-file candidate without following reparses."""

    handle = _relative_handle(parent, name, _GENERIC_READ, _FILE_NON_DIRECTORY_FILE)
    descriptor: int | None = None
    try:
        found = _stat_handle(handle)
        if not stat.S_ISREG(found.st_mode):
            raise display_exception(WindowsDirectoryError, 'guard.windows.regular')
        descriptor = msvcrt.open_osfhandle(
            handle, os.O_RDONLY | getattr(os, "O_BINARY", 0)
        )
        handle = 0
        binary = os.fdopen(descriptor, "rb")
        descriptor = None
        return binary, found
    except BaseException as exc:
        try:
            if descriptor is not None:
                os.close(descriptor)
            elif handle:
                _close_native(handle)
        except BaseException as cleanup:
            exc.add_note(f"guarded file cleanup failed: {shown_error(cleanup)}")
        raise


def scan_names(handle: int, limit: int) -> tuple[tuple[str, ...], bool]:
    """Enumerate a held directory, stopping after one entry beyond the caller bound."""

    _create, _status_error, _information_api, query, _close = _api()
    buffer = ctypes.create_string_buffer(_SCAN_BUFFER_BYTES)
    result: list[str] = []
    restart = True
    while True:
        info_class = (
            _FILE_ID_BOTH_DIRECTORY_RESTART_INFO
            if restart
            else _FILE_ID_BOTH_DIRECTORY_INFO
        )
        restart = False
        if not query(
            wintypes.HANDLE(handle),
            info_class,
            buffer,
            _SCAN_BUFFER_BYTES,
        ):
            error = ctypes.get_last_error()
            if error == _ERROR_NO_MORE_FILES:
                return tuple(result), False
            raise _error(error, owned_text('guard.native.enumerate'))
        offset = 0
        while True:
            header_size = ctypes.sizeof(_DirectoryInfoHeader)
            if offset < 0 or offset + header_size > _SCAN_BUFFER_BYTES:
                raise display_exception(WindowsDirectoryError, 'guard.windows.metadata')
            header = _DirectoryInfoHeader.from_buffer(buffer, offset)
            name_bytes = int(header.file_name_length)
            name_offset = offset + header_size
            name_end = name_offset + name_bytes
            if (
                not name_bytes
                or name_bytes % ctypes.sizeof(wintypes.WCHAR)
                or name_end > _SCAN_BUFFER_BYTES
            ):
                raise display_exception(WindowsDirectoryError, 'guard.windows.metadata')
            next_offset = int(header.next_entry_offset)
            if next_offset and (
                next_offset % 8
                or next_offset < name_end - offset
                or offset + next_offset + header_size > _SCAN_BUFFER_BYTES
            ):
                raise display_exception(WindowsDirectoryError, 'guard.windows.metadata')
            name = ctypes.wstring_at(
                ctypes.addressof(buffer) + name_offset,
                name_bytes // ctypes.sizeof(wintypes.WCHAR),
            )
            if name not in {".", ".."}:
                if len(result) >= limit:
                    return tuple(result), True
                result.append(name)
            if not next_offset:
                break
            offset += next_offset


def close_handle(handle: int) -> None:
    """Close one native handle and report cleanup failure."""

    _close_native(handle)


__all__ = (
    "close_handle",
    "open_relative_binary",
    "open_relative_directory",
    "open_or_create_relative_directory",
    "scan_names",
)
