"""Bind a binary read to the exact file identity checked before it was opened."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.message_display import Message, attach as display_attach, capture as owned_capture, exception as display_exception, text as owned_text

import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, TypeAlias

if TYPE_CHECKING:
    from .windows_directory_io import WindowsFileStat

    # Stat evidence for one file: Python's own, or the native fields a held Windows handle reads.
    FileStat: TypeAlias = os.stat_result | WindowsFileStat


if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    from . import windows_directory_io

    _FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    _FILE_SHARE_READ = 0x1
    _FILE_SHARE_WRITE = 0x2
    _GENERIC_READ = 0x80000000
    _OPEN_EXISTING = 3


FileSnapshot = tuple[int, int, int, int]


class ContainedReadError(OSError):
    """A checked file changed identity before or during its bounded read."""


def absolute_guard_paths(paths: tuple[Path, ...]) -> tuple[Path, ...]:
    """Return the absolute top-down chain needed to hold every ancestor."""

    root = paths[0]
    anchor = Path(root.anchor)
    if not root.is_absolute() or not root.anchor:
        raise display_exception(ContainedReadError, 'guard.root.absolute')
    try:
        relative = root.relative_to(anchor)
    except ValueError as exc:
        raise display_exception(ContainedReadError, 'guard.root.anchor') from exc
    current = anchor
    held = [anchor]
    for part in relative.parts:
        if part in {".", ".."}:
            raise display_exception(ContainedReadError, 'guard.root.component')
        current /= part
        held.append(current)
    held.extend(paths[1:])
    return tuple(dict.fromkeys(held))


def file_snapshot(file_stat: FileStat) -> FileSnapshot:
    """Return identity and mutable metadata used to bind one read."""

    return (
        file_stat.st_dev,
        file_stat.st_ino,
        file_stat.st_mtime_ns,
        file_stat.st_size,
    )


def _handle_snapshot(file_stat: FileStat) -> tuple[int, int, int, int, int]:
    """Return stable handle metadata, including the platform change time."""

    return (*file_snapshot(file_stat), file_stat.st_ctime_ns)


def same_identity(left: FileStat, right: FileStat) -> bool:
    """Return whether two stat records name the same file, compared as os.path.samestat compares them."""

    return left.st_ino == right.st_ino and left.st_dev == right.st_dev


def same_file_snapshot(left: FileStat, right: FileStat) -> bool:
    """Return whether two observations describe the same unchanged file."""

    if os.name == "nt":
        if isinstance(left, windows_directory_io.WindowsFileStat):
            return windows_directory_io.matches_file_snapshot(left, right)
        if isinstance(right, windows_directory_io.WindowsFileStat):
            return windows_directory_io.matches_file_snapshot(right, left)
    return same_identity(left, right) and _handle_snapshot(left) == _handle_snapshot(right)


def _open_windows_binary(path: Path, label: str | Message) -> BinaryIO:
    """Open one Windows entry itself, never a reparse target, without delete sharing."""

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create.restype = wintypes.HANDLE
    close = kernel32.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    native = create(
        str(path),
        _GENERIC_READ,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE,
        None,
        _OPEN_EXISTING,
        _FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if native == wintypes.HANDLE(-1).value:
        error = ctypes.WinError(ctypes.get_last_error())
        raise display_exception(
                  ContainedReadError,
                  'guard.read.safe_open',
                  label=owned_capture(label),
                  error=owned_capture(error),
              ) from error
    descriptor: int | None = None
    try:
        descriptor = msvcrt.open_osfhandle(
            int(native), os.O_RDONLY | getattr(os, "O_BINARY", 0)
        )
        native = None
        handle = os.fdopen(descriptor, "rb")
        descriptor = None
        return handle
    except BaseException as exc:
        try:
            if descriptor is not None:
                os.close(descriptor)
            elif native is not None and not close(native):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException as cleanup:
            exc.add_note(f"{owned_capture(label).canonical} native handle cleanup failed: {shown_error(cleanup)}")
        raise


@contextmanager
def bound_binary_handle(
    handle: BinaryIO,
    expected: FileStat,
    *,
    label: str | Message,
) -> Iterator[BinaryIO]:
    """Yield and close a handle only when it matches the checked directory entry."""

    try:
        opened = (
            windows_directory_io.binary_handle_stat(handle)
            if os.name == "nt"
            else os.fstat(handle.fileno())
        )
    except BaseException as exc:
        cleanup_problem: str | None = None
        try:
            handle.close()
        except BaseException as cleanup:
            cleanup_problem = f"{owned_capture(label).canonical} handle cannot be closed: {shown_error(cleanup)}"
        if not isinstance(exc, OSError):
            if cleanup_problem is not None:
                exc.add_note(cleanup_problem)
            raise
        problem = display_exception(
                      ContainedReadError,
                      'guard.read.inspect',
                      label=owned_capture(label),
                      error=owned_capture(exc),
                  )
        if cleanup_problem is not None:
            problem.add_note(cleanup_problem)
        raise problem from exc
    if not same_file_snapshot(expected, opened):
        problem = display_exception(ContainedReadError, 'guard.read.changed_before', label=owned_capture(label))
        try:
            handle.close()
        except BaseException as cleanup:
            problem.add_note(f"{owned_capture(label).canonical} handle cannot be closed: {shown_error(cleanup)}")
        raise problem
    if not stat.S_ISREG(opened.st_mode):
        problem = display_exception(ContainedReadError, 'guard.read.regular', label=owned_capture(label))
        try:
            handle.close()
        except BaseException as cleanup:
            problem.add_note(f"{owned_capture(label).canonical} handle cannot be closed: {shown_error(cleanup)}")
        raise problem
    try:
        yield handle
    finally:
        active_error = sys.exception()
        problems: list[Message] = []
        recheck_error: BaseException | None = None
        try:
            after = (
                windows_directory_io.binary_handle_stat(handle)
                if os.name == "nt"
                else os.fstat(handle.fileno())
            )
            changed = (
                not same_file_snapshot(opened, after)
                if os.name == "nt"
                else not os.path.samestat(opened, after)
                or _handle_snapshot(opened) != _handle_snapshot(after)
            )
            if changed:
                problems.append(owned_text('guard.read.changed_during', label=owned_capture(label)))
        except BaseException as exc:
            recheck_error = exc
            problems.append(owned_text('guard.read.recheck', label=owned_capture(label), error=owned_capture(exc)))
        try:
            handle.close()
        except BaseException as exc:
            problems.append(owned_text('guard.read.close', label=owned_capture(label), error=owned_capture(exc)))
        if active_error is not None:
            for problem in problems:
                active_error.add_note(problem.canonical)
        elif recheck_error is not None and not isinstance(recheck_error, OSError):
            for problem in problems[1:]:
                recheck_error.add_note(problem.canonical)
            raise recheck_error
        elif problems:
            message = problems[0]
            for problem in problems[1:]:
                message = owned_text('guard.read.additional',
                                     first=owned_capture(message), following=owned_capture(problem))
            raise display_attach(ContainedReadError(message.canonical), message)


@contextmanager
def bound_binary_reader(
    path: Path,
    expected: FileStat,
    *,
    label: str | Message,
) -> Iterator[BinaryIO]:
    """Open a path and bind its read to the exact checked file identity."""

    if os.name == "posix":
        required = ("O_CLOEXEC", "O_NOFOLLOW", "O_NONBLOCK")
        if any(not hasattr(os, name) for name in required):
            raise display_exception(ContainedReadError, 'guard.read.nofollow', label=owned_capture(label))
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
        descriptor = os.open(path, flags)
        try:
            handle = os.fdopen(descriptor, "rb")
        except BaseException as exc:
            try:
                os.close(descriptor)
            except BaseException as cleanup:
                exc.add_note(f"binary descriptor cleanup failed: {shown_error(cleanup)}")
            raise
    elif os.name == "nt":
        handle = _open_windows_binary(path, label)
    else:
        raise display_exception(ContainedReadError, 'guard.read.platform', label=owned_capture(label))
    with bound_binary_handle(handle, expected, label=label) as bound:
        yield bound


__all__ = (
    "ContainedReadError",
    "FileSnapshot",
    "absolute_guard_paths",
    "bound_binary_handle",
    "bound_binary_reader",
    "file_snapshot",
    "same_file_snapshot",
)
