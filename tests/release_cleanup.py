"""Release-driver cleanup helpers with exact filesystem ownership."""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path


_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_SYMLINK_TAG = 0xA000000C
_MOUNT_POINT_TAG = 0xA0000003


@dataclass(frozen=True, order=True)
class FilesystemState:
    """One non-followed filesystem entry and its deterministic identity."""

    path: str
    kind: str
    identity: str = ""

    def describe(self) -> str:
        return self.kind if not self.identity else f"{self.kind}:{self.identity}"


@dataclass(frozen=True)
class FilesystemSnapshot:
    """An immutable filesystem state plus any evidence-capture failures."""

    entries: tuple[FilesystemState, ...] = ()
    errors: tuple[str, ...] = ()

    @property
    def paths(self) -> frozenset[str]:
        return frozenset(entry.path for entry in self.entries)

    def by_path(self) -> dict[str, FilesystemState]:
        return {entry.path: entry for entry in self.entries}


def _is_reparse(info: os.stat_result) -> bool:
    attributes = int(getattr(info, "st_file_attributes", 0))
    return stat.S_ISLNK(info.st_mode) or bool(attributes & _REPARSE_ATTRIBUTE)


def _reparse_kind(info: os.stat_result) -> str:
    tag = int(getattr(info, "st_reparse_tag", 0))
    if tag == _SYMLINK_TAG or (not tag and stat.S_ISLNK(info.st_mode)):
        return "symlink"
    if tag == _MOUNT_POINT_TAG:
        return "junction"
    return "reparse"


def _windows_reparse_payload(path: Path) -> bytes:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    device_io = kernel32.DeviceIoControl
    device_io.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPDWORD,
        wintypes.LPVOID,
    )
    device_io.restype = wintypes.BOOL
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL

    absolute = os.path.abspath(os.fspath(path))
    if absolute.startswith("\\\\"):
        absolute = "\\\\?\\UNC\\" + absolute[2:]
    elif not absolute.startswith("\\\\?\\"):
        absolute = "\\\\?\\" + absolute
    handle = create_file(
        absolute,
        0,
        0x00000001 | 0x00000002 | 0x00000004,
        None,
        3,
        0x00200000 | 0x02000000,
        None,
    )
    invalid = wintypes.HANDLE(-1).value
    if handle == invalid:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer = ctypes.create_string_buffer(16 * 1024)
        returned = wintypes.DWORD()
        if not device_io(
            handle,
            0x000900A8,
            None,
            0,
            buffer,
            len(buffer),
            ctypes.byref(returned),
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return buffer.raw[: returned.value]
    finally:
        close_handle(handle)


def _reparse_identity(path: Path, info: os.stat_result) -> str:
    tag = int(getattr(info, "st_reparse_tag", 0))
    if os.name == "nt":
        payload = _windows_reparse_payload(path)
    else:
        payload = os.fsencode(os.readlink(path))
    final = os.lstat(path)
    if _entry_capture_key(info) != _entry_capture_key(final):
        raise OSError("reparse entry changed while capturing identity")
    digest = hashlib.sha256(payload).hexdigest()
    return (
        f"mode={stat.S_IMODE(info.st_mode):o},mtime_ns={info.st_mtime_ns},"
        f"tag={tag:08x},sha256={digest}"
    )


def _directory_identity(info: os.stat_result) -> str:
    return f"mode={stat.S_IMODE(info.st_mode):o},mtime_ns={info.st_mtime_ns}"


def _entry_capture_key(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
        int(getattr(info, "st_reparse_tag", 0)),
    )


def _regular_file_identity(path: Path, _expected: os.stat_result) -> str:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        opened = os.fstat(descriptor)
        opened_key = (
            opened.st_dev,
            opened.st_ino,
            opened.st_mode,
            opened.st_size,
            opened.st_mtime_ns,
        )
        visible = os.lstat(path)
        visible_key = (
            visible.st_dev,
            visible.st_ino,
            visible.st_mode,
            visible.st_size,
            visible.st_mtime_ns,
        )
        if visible_key != opened_key or not stat.S_ISREG(opened.st_mode):
            raise OSError(
                f"entry changed before hashing visible={visible_key!r} opened={opened_key!r}"
            )
        digest = hashlib.sha256()
        while block := os.read(descriptor, 1024 * 1024):
            digest.update(block)
        final = os.fstat(descriptor)
        final_key = (
            final.st_dev,
            final.st_ino,
            final.st_mode,
            final.st_size,
            final.st_mtime_ns,
        )
        final_visible = os.lstat(path)
        final_visible_key = (
            final_visible.st_dev,
            final_visible.st_ino,
            final_visible.st_mode,
            final_visible.st_size,
            final_visible.st_mtime_ns,
        )
        if opened_key != final_key or final_key != final_visible_key:
            raise OSError("entry changed while hashing")
        return (
            f"mode={stat.S_IMODE(final.st_mode):o},size={final.st_size},"
            f"mtime_ns={final.st_mtime_ns},sha256={digest.hexdigest()}"
        )
    finally:
        os.close(descriptor)


def _special_identity(info: os.stat_result) -> tuple[str, str]:
    metadata = f"mode={stat.S_IMODE(info.st_mode):o},mtime_ns={info.st_mtime_ns}"
    if stat.S_ISFIFO(info.st_mode):
        return "fifo", metadata
    if stat.S_ISSOCK(info.st_mode):
        return "socket", metadata
    if stat.S_ISCHR(info.st_mode):
        return "character_device", f"{metadata},device={info.st_rdev}"
    if stat.S_ISBLK(info.st_mode):
        return "block_device", f"{metadata},device={info.st_rdev}"
    return "special", f"{metadata},type={stat.S_IFMT(info.st_mode):o}"


def snapshot_filesystem(root: Path) -> FilesystemSnapshot:
    """Snapshot descendants without following symlinks, junctions, or other reparse points."""

    if not os.path.lexists(root):
        return FilesystemSnapshot()
    try:
        root_info = os.lstat(root)
    except OSError as error:
        return FilesystemSnapshot(errors=(f".: {type(error).__name__}: {error}",))
    if _is_reparse(root_info) or not stat.S_ISDIR(root_info.st_mode):
        return FilesystemSnapshot(errors=(".: snapshot root is not a plain directory",))

    states = [FilesystemState(".", "directory", _directory_identity(root_info))]
    errors: list[str] = []

    def visit(directory: Path, parents: tuple[str, ...]) -> None:
        try:
            with os.scandir(directory) as iterator:
                children = sorted(iterator, key=lambda child: child.name)
        except OSError as error:
            relative = "/".join(parents) or "."
            errors.append(f"{relative}: {type(error).__name__}: {error}")
            return
        for child in children:
            parts = parents + (child.name,)
            relative = "/".join(parts)
            path = Path(child.path)
            try:
                info = os.lstat(path)
                if _is_reparse(info):
                    states.append(FilesystemState(
                        relative,
                        _reparse_kind(info),
                        _reparse_identity(path, info),
                    ))
                elif stat.S_ISDIR(info.st_mode):
                    states.append(FilesystemState(
                        relative,
                        "directory",
                        _directory_identity(info),
                    ))
                    visit(path, parts)
                    if _entry_capture_key(info) != _entry_capture_key(os.lstat(path)):
                        raise OSError("directory changed while snapshotting descendants")
                elif stat.S_ISREG(info.st_mode):
                    states.append(FilesystemState(
                        relative,
                        "file",
                        _regular_file_identity(path, info),
                    ))
                else:
                    kind, identity = _special_identity(info)
                    states.append(FilesystemState(relative, kind, identity))
            except OSError as error:
                errors.append(f"{relative}: {type(error).__name__}: {error}")

    visit(root, ())
    try:
        if _entry_capture_key(root_info) != _entry_capture_key(os.lstat(root)):
            errors.append(".: directory changed while snapshotting descendants")
    except OSError as error:
        errors.append(f".: {type(error).__name__}: {error}")
    return FilesystemSnapshot(tuple(sorted(states)), tuple(sorted(errors)))


def snapshot_entries(root: Path) -> frozenset[str]:
    """Return entry names without traversing reparse points or hashing file contents."""

    if not os.path.lexists(root):
        return frozenset()
    entries: set[str] = set()

    def visit(directory: Path, parents: tuple[str, ...]) -> None:
        try:
            with os.scandir(directory) as iterator:
                children = tuple(iterator)
        except OSError:
            return
        for child in children:
            parts = parents + (child.name,)
            relative = "/".join(parts)
            entries.add(relative)
            try:
                info = os.lstat(child.path)
            except OSError:
                continue
            if stat.S_ISDIR(info.st_mode) and not _is_reparse(info):
                visit(Path(child.path), parts)

    visit(root, ())
    return frozenset(entries)


def snapshot_changes(
    before: FilesystemSnapshot,
    after: FilesystemSnapshot,
) -> tuple[str, ...]:
    """Describe every added, removed, modified, or type-changed entry exactly."""

    old = before.by_path()
    new = after.by_path()
    changes = []
    for path in sorted(old.keys() | new.keys()):
        prior = old.get(path)
        current = new.get(path)
        if prior is None and current is not None:
            changes.append(f"added path={path} state={current.describe()}")
        elif current is None and prior is not None:
            changes.append(f"removed path={path} state={prior.describe()}")
        elif prior is not None and current is not None and prior.kind != current.kind:
            changes.append(
                f"type_changed path={path} before={prior.describe()} after={current.describe()}"
            )
        elif prior is not None and current is not None and prior.identity != current.identity:
            changes.append(
                f"modified path={path} before={prior.describe()} after={current.describe()}"
            )
    return tuple(changes)


def retire_new_empty_directories(root: Path, before: FilesystemSnapshot) -> tuple[str, ...]:
    """Remove only empty, plain directories created beneath ``root`` after a snapshot."""

    current = snapshot_filesystem(root)
    errors = list(current.errors)
    before_paths = before.paths
    candidates = sorted(
        (
            entry.path
            for entry in current.entries
            if entry.kind == "directory"
            and entry.path != "."
            and entry.path not in before_paths
        ),
        key=lambda relative: len(relative.split("/")),
        reverse=True,
    )
    for relative in candidates:
        candidate = root.joinpath(*relative.split("/"))
        try:
            info = os.lstat(candidate)
            if _is_reparse(info) or not stat.S_ISDIR(info.st_mode):
                continue
            candidate.rmdir()
        except FileNotFoundError:
            continue
        except OSError as error:
            try:
                with os.scandir(candidate) as iterator:
                    nonempty = next(iterator, None) is not None
            except FileNotFoundError:
                continue
            except OSError:
                nonempty = False
            if not nonempty:
                errors.append(f"{relative}: {type(error).__name__}: {error}")
    return tuple(sorted(set(errors)))
