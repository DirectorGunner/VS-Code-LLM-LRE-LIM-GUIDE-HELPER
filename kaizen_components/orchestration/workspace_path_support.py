"""Handle-anchored authority for bounded workspace file operations.

The authority deliberately binds the lexical workspace path instead of resolving it.  POSIX
operations are relative to ``dir_fd`` handles opened with ``O_NOFOLLOW``.  Windows keeps a
non-delete-shared handle for every directory from the volume root through the workspace and for
every operation-local parent, rejecting reparse points and verifying each handle's final path.

This is not a general adversarial compare-and-swap filesystem.  Windows proposal-file promotion
proves the target while excluding writers, disposes that exact handle, and then uses no-clobber
promotion; a failure after disposition retains the caller-journaled staged file and requires
recovery.  POSIX proposal promotion is intentionally narrower: no-clobber creation is supported,
but existing-file promotion is refused before target mutation because portable stdlib APIs cannot
enforce the same proof boundary.  ``atomic_replace`` is a separate crash-atomic primitive solely
for Kaizen-owned private single-writer registry state.

This module is intentionally independent of the writer registry and proposal executor.  Those
callers may compose it without creating a second ownership or recovery protocol.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import secrets
import stat
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Iterator


MAX_AUTHORITY_BYTES = 64 * 1024 * 1024
MAX_RELATIVE_PARTS = 128
MAX_RELATIVE_BYTES = 4096
_SHA256 = re.compile(r"[0-9a-f]{64}")
_REPARSE_POINT = 0x400


class WorkspacePathError(RuntimeError):
    """A workspace path or file identity could not be proven safely."""

    code = "DENIED_WORKSPACE_PATH_AUTHORITY"


class _WindowsHandleError(WorkspacePathError):
    def __init__(self, message: str, winerror: int) -> None:
        super().__init__(f"{message} ({winerror})")
        self.winerror = winerror


class _WorkspaceRecoveryRequired(WorkspacePathError):
    def __init__(self, message: str, staged_parts: tuple[str, ...]) -> None:
        super().__init__(message)
        self.staged_relative = Path(*staged_parts).as_posix()


@dataclass(frozen=True)
class FileIdentity:
    """Stable identity returned by this authority and accepted by ``atomic_replace``."""

    device: int
    inode: int
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class StableRead:
    """Purpose (proven read result) and field meaning; the `size == len(data) == identity.size` invariant re-checked in `_expected_target` (L889)."""
    data: bytes
    identity: FileIdentity
    sha256: str
    size: int


class WorkspaceProcessLock:
    """One nonblocking OS byte-range/flock held until explicit close."""

    def __init__(self, handle: IO[bytes]) -> None:
        self._handle: IO[bytes] | None = handle
        self._closed = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            _release_file_lock(handle)
        finally:
            handle.close()


def _try_file_lock(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _release_file_lock(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _identity(info: os.stat_result) -> FileIdentity:
    return FileIdentity(
        device=int(info.st_dev),
        inode=int(info.st_ino),
        size=int(info.st_size),
        mtime_ns=int(info.st_mtime_ns),
    )


def _regular(info: os.stat_result) -> bool:
    return stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode) and not (
        int(getattr(info, "st_file_attributes", 0)) & _REPARSE_POINT
    )


def _directory(info: os.stat_result) -> bool:
    return stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode) and not (
        int(getattr(info, "st_file_attributes", 0)) & _REPARSE_POINT
    )


def _bound(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= MAX_AUTHORITY_BYTES):
        raise WorkspacePathError("operation byte bound is invalid")
    return value


def _relative_parts(value: str | os.PathLike[str]) -> tuple[str, ...]:
    """Security contract: rejects abs/anchor/empty/`.`/`..`/NUL, enforces byte+part caps, and Windows reserved-device/trailing-dot-space filtering; returns lexical parts only."""
    raw = os.fspath(value)
    if not isinstance(raw, str) or not raw or "\x00" in raw or len(raw.encode("utf-8")) > MAX_RELATIVE_BYTES:
        raise WorkspacePathError("workspace-relative path is invalid")
    candidate = Path(raw)
    if candidate.is_absolute() or candidate.anchor:
        raise WorkspacePathError("workspace path must be relative")
    parts = candidate.parts
    if not parts or len(parts) > MAX_RELATIVE_PARTS or any(part in {"", ".", ".."} for part in parts):
        raise WorkspacePathError("workspace-relative path is invalid")
    if os.name == "nt":
        for part in parts:
            if ":" in part or part.endswith((" ", ".")) or len(part) > 255:
                raise WorkspacePathError("Windows workspace path component is invalid")
            stem = part.split(".", 1)[0].casefold()
            if stem in {"con", "nul", "prn", "aux", "conin$", "conout$", "clock$"} \
                    or re.fullmatch(r"(?:com|lpt)(?:[0-9]|[¹²³])", stem) is not None:
                raise WorkspacePathError("Windows reserved device path component is invalid")
    return tuple(parts)


def _read_fd(descriptor: int, maximum: int) -> bytes:
    """Reads a descriptor bounded by `maximum` via a +1 over-read probe that raises one byte past the bound."""
    chunks: list[bytes] = []
    retained = 0
    while True:
        chunk = os.read(descriptor, min(1 << 20, maximum + 1 - retained))
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        retained += len(chunk)
        if retained > maximum:
            raise WorkspacePathError("workspace file exceeds its operation bound")


class _WindowsApi:
    """One-line: ctypes/kernel32 shim for handle-anchored open/verify/read/write/rename/dispose."""
    FILE_READ_ATTRIBUTES = 0x00000080
    FILE_LIST_DIRECTORY = 0x00000001
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    DELETE = 0x00010000
    SHARE_READ = 0x00000001
    SHARE_WRITE = 0x00000002
    SHARE_DELETE = 0x00000004
    CREATE_NEW = 1
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080
    FILE_ATTRIBUTE_DIRECTORY = 0x00000010
    FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    FILE_BEGIN = 0
    FILE_RENAME_INFO = 3
    FILE_RENAME_INFO_EX = 22
    FILE_DISPOSITION_INFO = 4
    FILE_RENAME_FLAG_REPLACE_IF_EXISTS = 0x00000001
    FILE_RENAME_FLAG_POSIX_SEMANTICS = 0x00000002
    ERROR_FILE_NOT_FOUND = 2
    ERROR_PATH_NOT_FOUND = 3
    ERROR_ALREADY_EXISTS = 183

    def __init__(self) -> None:
        from ctypes import wintypes

        self.wintypes = wintypes
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.CreateFileW = self.kernel32.CreateFileW
        self.CreateFileW.argtypes = (
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        )
        self.CreateFileW.restype = wintypes.HANDLE
        self.CloseHandle = self.kernel32.CloseHandle
        self.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.CloseHandle.restype = wintypes.BOOL
        self.GetFinalPathNameByHandleW = self.kernel32.GetFinalPathNameByHandleW
        self.GetFinalPathNameByHandleW.argtypes = (
            wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
        )
        self.GetFinalPathNameByHandleW.restype = wintypes.DWORD
        self.GetFileInformationByHandle = self.kernel32.GetFileInformationByHandle
        self.GetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
        self.GetFileInformationByHandle.restype = wintypes.BOOL
        self.ReadFile = self.kernel32.ReadFile
        self.ReadFile.argtypes = (
            wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
        )
        self.ReadFile.restype = wintypes.BOOL
        self.WriteFile = self.kernel32.WriteFile
        self.WriteFile.argtypes = (
            wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
        )
        self.WriteFile.restype = wintypes.BOOL
        self.SetFilePointerEx = self.kernel32.SetFilePointerEx
        self.SetFilePointerEx.argtypes = (
            wintypes.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD,
        )
        self.SetFilePointerEx.restype = wintypes.BOOL
        self.FlushFileBuffers = self.kernel32.FlushFileBuffers
        self.FlushFileBuffers.argtypes = (wintypes.HANDLE,)
        self.FlushFileBuffers.restype = wintypes.BOOL
        self.SetFileInformationByHandle = self.kernel32.SetFileInformationByHandle
        self.SetFileInformationByHandle.argtypes = (
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        )
        self.SetFileInformationByHandle.restype = wintypes.BOOL
        self.CreateDirectoryW = self.kernel32.CreateDirectoryW
        self.CreateDirectoryW.argtypes = (wintypes.LPCWSTR, wintypes.LPVOID)
        self.CreateDirectoryW.restype = wintypes.BOOL
        self.invalid = ctypes.c_void_p(-1).value

        class FileInformation(ctypes.Structure):
            _fields_ = [
                ("attributes", wintypes.DWORD),
                ("creation_low", wintypes.DWORD), ("creation_high", wintypes.DWORD),
                ("access_low", wintypes.DWORD), ("access_high", wintypes.DWORD),
                ("write_low", wintypes.DWORD), ("write_high", wintypes.DWORD),
                ("volume", wintypes.DWORD),
                ("size_high", wintypes.DWORD), ("size_low", wintypes.DWORD),
                ("links", wintypes.DWORD),
                ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD),
            ]

        self.FileInformation = FileInformation

    @staticmethod
    def normalized_path(raw: str) -> str:
        if raw.startswith("\\\\?\\UNC\\"):
            raw = "\\\\" + raw[8:]
        elif raw.startswith("\\\\?\\"):
            raw = raw[4:]
        return os.path.normcase(os.path.abspath(raw))

    def _failure(self, message: str) -> _WindowsHandleError:
        return _WindowsHandleError(message, ctypes.get_last_error())

    def close(self, handle: int) -> None:
        if handle is not None and int(handle) != self.invalid:
            self.CloseHandle(handle)

    def open(self, path: Path, access: int, share: int, creation: int, flags: int) -> int:
        handle = self.CreateFileW(str(path), access, share, None, creation, flags, None)
        if int(handle) == self.invalid:
            raise self._failure("workspace handle open failed")
        return handle

    def create_directory(self, path: Path) -> None:
        if self.CreateDirectoryW(str(path), None):
            return
        error = ctypes.get_last_error()
        if error != self.ERROR_ALREADY_EXISTS:
            raise _WindowsHandleError("workspace directory creation failed", error)

    def information(self, handle: int) -> ctypes.Structure:
        value = self.FileInformation()
        if not self.GetFileInformationByHandle(handle, ctypes.byref(value)):
            raise self._failure("workspace handle identity failed")
        return value

    def final_path(self, handle: int) -> str:
        required = self.GetFinalPathNameByHandleW(handle, None, 0, 0)
        if not required:
            raise self._failure("workspace handle path failed")
        buffer = ctypes.create_unicode_buffer(required + 1)
        if not self.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0):
            raise self._failure("workspace handle path failed")
        return self.normalized_path(buffer.value)

    def verify_directory(self, handle: int, expected: Path) -> None:
        info = self.information(handle)
        if not info.attributes & self.FILE_ATTRIBUTE_DIRECTORY or info.attributes & _REPARSE_POINT:
            raise WorkspacePathError("workspace directory is redirected or invalid")
        if self.final_path(handle) != self.normalized_path(str(expected)):
            raise WorkspacePathError("workspace directory handle escaped its lexical path")

    def verify_file(self, handle: int, expected: Path) -> FileIdentity:
        info = self.information(handle)
        if info.attributes & (self.FILE_ATTRIBUTE_DIRECTORY | _REPARSE_POINT):
            raise WorkspacePathError("workspace file is redirected or invalid")
        if self.final_path(handle) != self.normalized_path(str(expected)):
            raise WorkspacePathError("workspace file handle escaped its lexical path")
        return FileIdentity(
            device=int(info.volume),
            inode=(int(info.index_high) << 32) | int(info.index_low),
            size=(int(info.size_high) << 32) | int(info.size_low),
            mtime_ns=((int(info.write_high) << 32) | int(info.write_low)) * 100,
        )

    def read(self, handle: int, maximum: int) -> bytes:
        if not self.SetFilePointerEx(handle, 0, None, self.FILE_BEGIN):
            raise self._failure("workspace file seek failed")
        chunks: list[bytes] = []
        retained = 0
        while True:
            capacity = min(1 << 20, maximum + 1 - retained)
            buffer = ctypes.create_string_buffer(capacity)
            count = self.wintypes.DWORD()
            if not self.ReadFile(handle, buffer, capacity, ctypes.byref(count), None):
                raise self._failure("workspace file read failed")
            if count.value == 0:
                return b"".join(chunks)
            chunks.append(buffer.raw[:count.value])
            retained += int(count.value)
            if retained > maximum:
                raise WorkspacePathError("workspace file exceeds its operation bound")

    def write(self, handle: int, data: bytes) -> None:
        offset = 0
        while offset < len(data):
            chunk = data[offset:offset + (1 << 20)]
            count = self.wintypes.DWORD()
            buffer = ctypes.create_string_buffer(chunk)
            if not self.WriteFile(handle, buffer, len(chunk), ctypes.byref(count), None) or count.value != len(chunk):
                raise self._failure("workspace file write failed")
            offset += int(count.value)
        if not self.FlushFileBuffers(handle):
            raise self._failure("workspace file flush failed")

    def disposition(self, handle: int) -> None:
        delete = self.wintypes.BOOL(True)
        if not self.SetFileInformationByHandle(
            handle, self.FILE_DISPOSITION_INFO, ctypes.byref(delete), ctypes.sizeof(delete),
        ):
            raise self._failure("workspace exact-handle unlink failed")

    def rename(self, handle: int, target: Path, *, replace: bool) -> None:
        # The documented Win32 FILE_RENAME_INFO contract requires RootDirectory to be NULL.  The
        # absolute destination is nevertheless stable here because the caller holds the verified
        # non-delete-shared directory chain through the operation.
        """FILE_RENAME_INFO(_EX) byte-layout contract (root_offset/length_offset/name_offset, +2 NUL storage) and REPLACE/POSIX-flag vs info-class selection; the NULL-RootDirectory + held-chain safety note."""
        encoded = str(target).encode("utf-16-le")
        pointer_size = ctypes.sizeof(ctypes.c_void_p)
        root_offset = 8 if pointer_size == 8 else 4
        length_offset = root_offset + pointer_size
        name_offset = length_offset + ctypes.sizeof(ctypes.c_uint32)
        # FileNameLength excludes the terminator, but SetFileInformationByHandle requires storage for
        # one trailing UTF-16 NUL.  Omitting it makes Windows consume adjacent bytes into the name.
        buffer = ctypes.create_string_buffer(name_offset + len(encoded) + 2)
        if replace:
            ctypes.c_uint32.from_buffer(buffer, 0).value = (
                self.FILE_RENAME_FLAG_REPLACE_IF_EXISTS | self.FILE_RENAME_FLAG_POSIX_SEMANTICS
            )
        else:
            ctypes.c_uint32.from_buffer(buffer, 0).value = 0
        ctypes.c_void_p.from_buffer(buffer, root_offset).value = None
        ctypes.c_uint32.from_buffer(buffer, length_offset).value = len(encoded)
        ctypes.memmove(ctypes.addressof(buffer) + name_offset, encoded, len(encoded))
        information_class = self.FILE_RENAME_INFO_EX if replace else self.FILE_RENAME_INFO
        if not self.SetFileInformationByHandle(handle, information_class, buffer, ctypes.sizeof(buffer)):
            raise self._failure("workspace atomic rename failed")



__all__ = [
    "FileIdentity",
    "MAX_AUTHORITY_BYTES",
    "MAX_RELATIVE_BYTES",
    "MAX_RELATIVE_PARTS",
    "Path",
    "StableRead",
    "WorkspacePathError",
    "WorkspaceProcessLock",
    "_SHA256",
    "_WindowsApi",
    "_WindowsHandleError",
    "_WorkspaceRecoveryRequired",
    "_bound",
    "_directory",
    "_identity",
    "_read_fd",
    "_regular",
    "_relative_parts",
    "_try_file_lock",
    "contextmanager",
    "hashlib",
    "os",
    "secrets",
    "threading",
]
