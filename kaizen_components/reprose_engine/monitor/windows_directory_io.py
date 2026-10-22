"""Read Windows directory entries through already-open directory handles."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.message_display import Message, attach as display_attach, capture as owned_capture, exception as display_exception, text as owned_text

import ctypes
import msvcrt
import os
import stat
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, BinaryIO, Callable, TypeAlias


_DELETE = 0x00010000
_FILE_DIRECTORY_FILE = 0x00000001
_FILE_LIST_DIRECTORY = 0x00000001
_FILE_NON_DIRECTORY_FILE = 0x00000040
_FILE_OPEN = 0x00000001
_FILE_OPEN_IF = 0x00000003
_FILE_OPEN_REPARSE_POINT = 0x00200000
_FILE_READ_ATTRIBUTES = 0x00000080
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
_GENERIC_READ = 0x80000000
_OBJ_CASE_INSENSITIVE = 0x00000040
_SYNCHRONIZE = 0x00100000
_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
_FILE_ID_BOTH_DIRECTORY_INFO = 10
_FILE_ID_BOTH_DIRECTORY_RESTART_INFO = 11
_FILE_BASIC_INFO = 0
_FILE_ID_INFO = 18
_ERROR_NO_MORE_FILES = 18
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_OPEN_EXISTING = 3
_WINDOWS_EPOCH_TICKS = 116_444_736_000_000_000
_MISSING_CREATION_NS = -_WINDOWS_EPOCH_TICKS * 100
_SCAN_BUFFER_BYTES = 64 * 1024


class WindowsDirectoryError(OSError):
    """A native handle-relative Windows directory operation failed closed."""


class _FileTime(ctypes.Structure):
    _fields_ = (("low", wintypes.DWORD), ("high", wintypes.DWORD))


class _HandleInformation(ctypes.Structure):
    _fields_ = (
        ("attributes", wintypes.DWORD),
        ("creation", _FileTime),
        ("access", _FileTime),
        ("write", _FileTime),
        ("volume", wintypes.DWORD),
        ("size_high", wintypes.DWORD),
        ("size_low", wintypes.DWORD),
        ("links", wintypes.DWORD),
        ("index_high", wintypes.DWORD),
        ("index_low", wintypes.DWORD),
    )


class _FileBasicInformation(ctypes.Structure):
    _fields_ = (
        ("creation_time", ctypes.c_longlong),
        ("last_access_time", ctypes.c_longlong),
        ("last_write_time", ctypes.c_longlong),
        ("change_time", ctypes.c_longlong),
        ("file_attributes", wintypes.DWORD),
    )


class _FileId128(ctypes.Structure):
    _fields_ = (("identifier", wintypes.BYTE * 16),)


class _FileIdInformation(ctypes.Structure):
    _fields_ = (("volume_serial_number", ctypes.c_ulonglong), ("file_id", _FileId128))


class _UnicodeString(ctypes.Structure):
    _fields_ = (
        ("length", wintypes.USHORT), ("maximum_length", wintypes.USHORT), ("buffer", wintypes.LPWSTR)
    )


class _ObjectAttributes(ctypes.Structure):
    _fields_ = (
        ("length", wintypes.ULONG),
        ("root_directory", wintypes.HANDLE),
        ("object_name", ctypes.POINTER(_UnicodeString)),
        ("attributes", wintypes.ULONG),
        ("security_descriptor", wintypes.LPVOID),
        ("security_quality_of_service", wintypes.LPVOID),
    )


class _IoStatusBlock(ctypes.Structure):
    _fields_ = (("status", wintypes.LPVOID), ("information", ctypes.c_size_t))


class _DirectoryInfoHeader(ctypes.Structure):
    _fields_ = (
        ("next_entry_offset", wintypes.DWORD),
        ("file_index", wintypes.DWORD),
        ("creation_time", ctypes.c_longlong),
        ("last_access_time", ctypes.c_longlong),
        ("last_write_time", ctypes.c_longlong),
        ("change_time", ctypes.c_longlong),
        ("end_of_file", ctypes.c_longlong),
        ("allocation_size", ctypes.c_longlong),
        ("file_attributes", wintypes.DWORD),
        ("file_name_length", wintypes.DWORD),
        ("ea_size", wintypes.DWORD),
        ("short_name_length", wintypes.BYTE),
        ("short_name", wintypes.WCHAR * 12),
        ("file_id", ctypes.c_longlong),
    )


@dataclass(frozen=True, slots=True, order=True)
class WindowsFileStat:
    """The stat fields consumed by containment checks, read from one handle."""

    st_mode: int
    st_dev: int
    st_ino: int
    st_mtime_ns: int
    st_ctime_ns: int
    st_birthtime_ns: int
    st_size: int
    st_file_attributes: int


# One foreign function of the Win32 or NT API, loaded through ctypes with its argument and result types set.
NativeCall: TypeAlias = Callable[..., Any]


def _api() -> tuple[NativeCall, NativeCall, NativeCall, NativeCall, NativeCall]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    create = ntdll.NtCreateFile
    create.argtypes = (
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.DWORD,
        ctypes.POINTER(_ObjectAttributes),
        ctypes.POINTER(_IoStatusBlock),
        ctypes.POINTER(ctypes.c_longlong),
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.LPVOID,
        wintypes.ULONG,
    )
    create.restype = wintypes.LONG
    status_error = ntdll.RtlNtStatusToDosError
    status_error.argtypes = (wintypes.LONG,)
    status_error.restype = wintypes.ULONG
    information = kernel32.GetFileInformationByHandle
    information.argtypes = (wintypes.HANDLE, ctypes.POINTER(_HandleInformation))
    information.restype = wintypes.BOOL
    directory_information = kernel32.GetFileInformationByHandleEx
    directory_information.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    )
    directory_information.restype = wintypes.BOOL
    close = kernel32.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    return create, status_error, information, directory_information, close


def _error(code: int, operation: str | Message) -> OSError:
    """Return native failures with the standard missing/denied subclasses."""

    message = owned_text('guard.native.operation', operation=owned_capture(operation),
                         error=owned_capture(ctypes.WinError(code)))
    if code in {2, 3}:
        error = FileNotFoundError(code, message.canonical)
    elif code == 5:
        error = PermissionError(code, message.canonical)
    else:
        error = WindowsDirectoryError(code, message.canonical)
    display = owned_text('guard.native.errno', code=owned_capture(code), message=owned_capture(message))
    return display_attach(error, display) if str(error) == display.canonical else error


def _absolute_create_api() -> NativeCall:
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
    return create


def open_absolute_directory(path: os.PathLike[str]) -> tuple[int, WindowsFileStat]:
    """Hold an absolute real directory with read-only access and no delete sharing."""

    create = _absolute_create_api()
    access = _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES
    if access & _DELETE:
        raise display_exception(WindowsDirectoryError, 'guard.windows.delete_access')
    handle = create(
        os.fspath(path),
        access,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE,
        None,
        _OPEN_EXISTING,
        _FILE_FLAG_BACKUP_SEMANTICS | _FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if handle == wintypes.HANDLE(-1).value:
        raise _error(ctypes.get_last_error(), owned_text('guard.native.hold'))
    native = int(handle)
    try:
        found = _directory_stat(native)
        return native, found
    except BaseException as exc:
        try:
            _close_native(native)
        except BaseException as cleanup:
            exc.add_note(f"guarded directory cleanup failed: {shown_error(cleanup)}")
        raise


def _close_native(handle: int, close: NativeCall | None = None) -> None:
    from .controller_guard_support import GuardCleanupError

    try:
        closer = _api()[4] if close is None else close
        if not closer(wintypes.HANDLE(handle)):
            raise _error(ctypes.get_last_error(), owned_text('guard.native.close'))
    except Exception as exc:
        raise display_exception(GuardCleanupError, 'guard.windows.cleanup', error=owned_capture(exc)) from exc


def _relative_handle(
    parent: int,
    name: str,
    access: int,
    options: int,
    *,
    disposition: int = _FILE_OPEN,
) -> int:
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        raise display_exception(WindowsDirectoryError, 'guard.directory.entry_name')
    create, status_error, _information, _directory_information, _close = _api()
    buffer = ctypes.create_unicode_buffer(name)
    name_bytes = len(name.encode("utf-16-le"))
    unicode_name = _UnicodeString(
        name_bytes,
        name_bytes + 2,
        ctypes.cast(buffer, wintypes.LPWSTR),
    )
    attributes = _ObjectAttributes(
        ctypes.sizeof(_ObjectAttributes),
        wintypes.HANDLE(parent),
        ctypes.pointer(unicode_name),
        _OBJ_CASE_INSENSITIVE,
        None,
        None,
    )
    io_status = _IoStatusBlock()
    opened = wintypes.HANDLE()
    desired = access | _SYNCHRONIZE
    if desired & _DELETE:
        raise display_exception(WindowsDirectoryError, 'guard.windows.delete_access')
    status = create(
        ctypes.byref(opened),
        desired,
        ctypes.byref(attributes),
        ctypes.byref(io_status),
        None,
        0,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE,
        disposition,
        options | _FILE_OPEN_REPARSE_POINT | _FILE_SYNCHRONOUS_IO_NONALERT,
        None,
        0,
    )
    if status < 0:
        raise _error(int(status_error(status)), owned_text('guard.native.open_entry', name=owned_capture(name)))
    value = opened.value
    assert value is not None  # a successful NtCreateFile writes the handle it opened
    return int(value)


def _information(handle: int) -> _HandleInformation:
    _create, _status_error, information, _directory_information, _close = _api()
    value = _HandleInformation()
    if not information(wintypes.HANDLE(handle), ctypes.byref(value)):
        raise _error(ctypes.get_last_error(), owned_text('guard.native.identify'))
    return value


def _basic_information(handle: int) -> _FileBasicInformation:
    _create, _status_error, _information_api, information, _close = _api()
    value = _FileBasicInformation()
    if not information(
        wintypes.HANDLE(handle),
        _FILE_BASIC_INFO,
        ctypes.byref(value),
        ctypes.sizeof(value),
    ):
        raise _error(ctypes.get_last_error(), owned_text('guard.native.change_time'))
    return value


def _file_id_information(handle: int) -> _FileIdInformation:
    """Return the full volume identity; the legacy handle structure truncates it."""

    _create, _status_error, _information_api, information, _close = _api()
    value = _FileIdInformation()
    if not information(
        wintypes.HANDLE(handle),
        _FILE_ID_INFO,
        ctypes.byref(value),
        ctypes.sizeof(value),
    ):
        raise _error(ctypes.get_last_error(), owned_text('guard.native.device'))
    return value


def _filetime_ns(value: _FileTime) -> int:
    ticks = int(value.high) << 32 | int(value.low)
    return (ticks - _WINDOWS_EPOCH_TICKS) * 100


def _stat_from_information(
    value: _HandleInformation,
    basic: _FileBasicInformation,
    identity: _FileIdInformation,
) -> WindowsFileStat:
    attributes = int(value.attributes)
    if attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
        mode = stat.S_IFLNK
    elif attributes & _FILE_ATTRIBUTE_DIRECTORY:
        mode = stat.S_IFDIR
    else:
        mode = stat.S_IFREG
    return WindowsFileStat(
        st_mode=mode,
        st_dev=int(identity.volume_serial_number),
        st_ino=int(value.index_high) << 32 | int(value.index_low),
        st_mtime_ns=_filetime_ns(value.write),
        st_ctime_ns=(int(basic.change_time) - _WINDOWS_EPOCH_TICKS) * 100,
        st_birthtime_ns=_filetime_ns(value.creation),
        st_size=int(value.size_high) << 32 | int(value.size_low),
        st_file_attributes=attributes,
    )


def _stat_handle(handle: int) -> WindowsFileStat:
    return _stat_from_information(
        _information(handle),
        _basic_information(handle),
        _file_id_information(handle),
    )


def _directory_stat(handle: int) -> WindowsFileStat:
    found = _stat_handle(handle)
    if not stat.S_ISDIR(found.st_mode):
        raise display_exception(WindowsDirectoryError, 'guard.windows.directory_type')
    if found.st_ino == 0:
        raise display_exception(WindowsDirectoryError, 'guard.windows.file_identity')
    if found.st_birthtime_ns == _MISSING_CREATION_NS:
        raise display_exception(WindowsDirectoryError, 'guard.windows.creation_identity')
    return found


def matches_path_stat(found: WindowsFileStat, expected: os.stat_result | WindowsFileStat) -> bool:
    """Compare a native held object with Python path evidence on the same anchor."""

    attributes = int(getattr(expected, "st_file_attributes", 0))
    expected_birth = int(
        getattr(expected, "st_birthtime_ns", getattr(expected, "st_ctime_ns", -1))
    )
    return (
        found.st_ino != 0
        and found.st_birthtime_ns != _MISSING_CREATION_NS
        and found.st_dev == int(expected.st_dev)
        and found.st_ino == int(expected.st_ino)
        and found.st_birthtime_ns == expected_birth
        and stat.S_ISDIR(found.st_mode)
        and stat.S_ISDIR(expected.st_mode)
        and not attributes & _FILE_ATTRIBUTE_REPARSE_POINT
        and not stat.S_ISLNK(expected.st_mode)
    )


def matches_file_snapshot(found: WindowsFileStat, expected: object) -> bool:
    """Match a native file snapshot to native or Python stat evidence."""

    attributes = int(getattr(expected, "st_file_attributes", 0))
    expected_birth = getattr(
        expected,
        "st_birthtime_ns",
        getattr(expected, "st_ctime_ns", None),
    )
    matched = (
        found.st_ino != 0
        and found.st_birthtime_ns != _MISSING_CREATION_NS
        and found.st_dev == int(getattr(expected, "st_dev", -1))
        and found.st_ino == int(getattr(expected, "st_ino", 0))
        and found.st_size == int(getattr(expected, "st_size", -1))
        and found.st_mtime_ns == int(getattr(expected, "st_mtime_ns", -1))
        and (
            expected_birth is None
            or found.st_birthtime_ns == int(expected_birth)
        )
        and stat.S_ISREG(getattr(expected, "st_mode", 0))
        and not attributes & _FILE_ATTRIBUTE_REPARSE_POINT
        and not stat.S_ISLNK(getattr(expected, "st_mode", 0))
    )
    if not matched or not isinstance(expected, WindowsFileStat):
        return matched
    return (
        found.st_dev == expected.st_dev
        and found.st_ctime_ns == expected.st_ctime_ns
        and found.st_birthtime_ns == expected.st_birthtime_ns
    )


def binary_handle_stat(handle: BinaryIO) -> WindowsFileStat:
    """Return native identity and ChangeTime for an already-open binary handle."""

    native = int(msvcrt.get_osfhandle(handle.fileno()))
    if native == -1:
        raise display_exception(WindowsDirectoryError, 'guard.windows.binary_handle')
    return _stat_handle(native)


def stat_relative(parent: int, name: str) -> WindowsFileStat:
    """Inspect an immediate child through its held parent without following reparses."""

    handle = _relative_handle(parent, name, _FILE_READ_ATTRIBUTES, 0)
    primary: BaseException | None = None
    try:
        return _stat_handle(handle)
    except BaseException as exc:
        primary = exc
        raise
    finally:
        try:
            _close_native(handle)
        except BaseException as cleanup:
            if primary is not None:
                primary.add_note(f"guarded entry cleanup failed: {shown_error(cleanup)}")
            else:
                raise


__all__ = (
    "WindowsDirectoryError",
    "WindowsFileStat",
    "binary_handle_stat",
    "matches_path_stat",
    "matches_file_snapshot",
    "open_absolute_directory",
    "stat_relative",
)
