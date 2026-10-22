"""Bounded WorkspacePathAuthority implementation fragment."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..workspace_path_support import (
    FileIdentity,
    StableRead,
    WorkspacePathError,
    _SHA256,
    _bound,
    _identity,
    _read_fd,
    _regular,
    _relative_parts,
    hashlib,
    os,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.workspace_path_authority_shared import WorkspacePathAuthorityShared
else:
    WorkspacePathAuthorityShared = object


class WorkspacePathAuthorityAtomicUnlinkPart(WorkspacePathAuthorityShared):

    def _atomic_replace_posix(
        self,
        staged_parts: tuple[str, ...],
        target_parts: tuple[str, ...],
        digest: str,
        size: int,
        expected: FileIdentity | None,
        expected_read: StableRead | None,
        maximum: int,
    ) -> FileIdentity:
        if staged_parts[:-1] != target_parts[:-1]:
            raise WorkspacePathError("private atomic staging must share the destination parent")
        with self._posix_parent(target_parts) as (parent, target_name):
            source_name = staged_parts[-1]
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) \
                | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
            try:
                source = os.open(source_name, flags, dir_fd=parent)
            except OSError as error:
                raise WorkspacePathError("private atomic staging could not be opened") from error
            target: int | None = None
            try:
                source_identity = _identity(os.fstat(source))
                source_data = _read_fd(source, maximum)
                if not _regular(os.fstat(source)) or source_identity.size != size \
                        or len(source_data) != size \
                        or hashlib.sha256(source_data).hexdigest() != digest \
                        or self._posix_identity_at(parent, source_name) != source_identity:
                    raise WorkspacePathError("private atomic staging proof failed")

                self._require_expected(self._posix_identity_at(parent, target_name), expected)
                if expected is not None:
                    try:
                        target = os.open(target_name, flags, dir_fd=parent)
                    except OSError as error:
                        raise WorkspacePathError("private atomic target could not be opened") from error
                    target_data = _read_fd(target, maximum)
                    if not _regular(os.fstat(target)) or _identity(os.fstat(target)) != expected \
                            or expected_read is None or len(target_data) != expected_read.size \
                            or hashlib.sha256(target_data).hexdigest() != expected_read.sha256:
                        raise WorkspacePathError("private atomic target proof failed")

                if self._posix_identity_at(parent, source_name) != source_identity:
                    raise WorkspacePathError("private atomic staging changed before rename")
                self._require_expected(self._posix_identity_at(parent, target_name), expected)
                if target is not None:
                    assert expected_read is not None  # the target proof above required it
                    os.lseek(target, 0, os.SEEK_SET)
                    repeated_target = _read_fd(target, maximum)
                    if _identity(os.fstat(target)) != expected \
                            or hashlib.sha256(repeated_target).hexdigest() != expected_read.sha256:
                        raise WorkspacePathError("private atomic target changed before rename")
                os.replace(source_name, target_name, src_dir_fd=parent, dst_dir_fd=parent)
                final = self._posix_identity_at(parent, target_name)
                os.lseek(source, 0, os.SEEK_SET)
                final_data = _read_fd(source, maximum)
                if final != source_identity or _identity(os.fstat(source)) != source_identity \
                        or self._posix_identity_at(parent, source_name) is not None \
                        or len(final_data) != size or hashlib.sha256(final_data).hexdigest() != digest:
                    raise WorkspacePathError(
                        "private atomic replacement could not be verified; recovery is required"
                    )
                try:
                    os.fsync(parent)
                except OSError:
                    pass
                return source_identity
            except WorkspacePathError:
                raise
            except OSError as error:
                raise WorkspacePathError("private atomic replacement failed") from error
            finally:
                if target is not None:
                    os.close(target)
                os.close(source)

    def _atomic_replace_windows(
        self,
        staged_parts: tuple[str, ...],
        target_parts: tuple[str, ...],
        digest: str,
        size: int,
        expected: FileIdentity | None,
        expected_read: StableRead | None,
        maximum: int,
    ) -> FileIdentity:
        assert self._windows is not None
        if staged_parts[:-1] != target_parts[:-1]:
            raise WorkspacePathError("private atomic staging must share the destination parent")
        with self._windows_parent(target_parts) as (_parent, path, target_name):
            source_path = path / staged_parts[-1]
            destination = path / target_name
            source = self._windows.open(
                source_path,
                self._windows.GENERIC_READ | self._windows.DELETE | self._windows.FILE_READ_ATTRIBUTES,
                self._windows.SHARE_READ,
                self._windows.OPEN_EXISTING,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
            target: int | None = None
            try:
                source_identity = self._windows.verify_file(source, source_path)
                source_data = self._windows.read(source, maximum)
                if self._windows.verify_file(source, source_path) != source_identity \
                        or source_identity.size != size or len(source_data) != size \
                        or hashlib.sha256(source_data).hexdigest() != digest:
                    raise WorkspacePathError("private atomic staging proof failed")

                if expected is None:
                    self._require_expected(self._windows_identity_at(destination), None)
                else:
                    target = self._windows.open(
                        destination,
                        self._windows.GENERIC_READ | self._windows.FILE_READ_ATTRIBUTES,
                        self._windows.SHARE_READ | self._windows.SHARE_DELETE,
                        self._windows.OPEN_EXISTING,
                        self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
                    )
                    self._require_expected(self._windows.verify_file(target, destination), expected)
                    target_data = self._windows.read(target, maximum)
                    if self._windows.verify_file(target, destination) != expected \
                            or expected_read is None or len(target_data) != expected_read.size \
                            or hashlib.sha256(target_data).hexdigest() != expected_read.sha256:
                        raise WorkspacePathError("private atomic target proof failed")

                if self._windows.verify_file(source, source_path) != source_identity:
                    raise WorkspacePathError("private atomic staging changed before rename")
                repeated_source = self._windows.read(source, maximum)
                if len(repeated_source) != size or hashlib.sha256(repeated_source).hexdigest() != digest:
                    raise WorkspacePathError("private atomic staging bytes changed before rename")
                if target is None:
                    self._require_expected(self._windows_identity_at(destination), None)
                else:
                    self._require_expected(self._windows.verify_file(target, destination), expected)
                    assert expected_read is not None  # the target proof above required it
                    repeated_target = self._windows.read(target, maximum)
                    if hashlib.sha256(repeated_target).hexdigest() != expected_read.sha256:
                        raise WorkspacePathError("private atomic target changed before rename")
                self._windows.rename(source, destination, replace=target is not None)
                final = self._windows.verify_file(source, destination)
                final_data = self._windows.read(source, maximum)
                if final != source_identity or len(final_data) != size \
                        or hashlib.sha256(final_data).hexdigest() != digest \
                        or self._windows_identity_at(source_path) is not None:
                    raise WorkspacePathError(
                        "private atomic replacement could not be verified; recovery is required"
                    )
                return final
            finally:
                if target is not None:
                    self._windows.close(target)
                self._windows.close(source)

    @staticmethod
    def _require_expected(current: FileIdentity | None, expected: FileIdentity | None) -> None:
        if current != expected:
            raise WorkspacePathError("workspace destination identity changed")

    def unlink_exact(
        self,
        relative: str | os.PathLike[str],
        *,
        sha256: str,
        size: int,
        max_bytes: int,
    ) -> bool:
        maximum = _bound(max_bytes)
        if not isinstance(sha256, str) or _SHA256.fullmatch(sha256) is None \
                or isinstance(size, bool) or not isinstance(size, int) or not (0 <= size <= maximum):
            raise WorkspacePathError("exact unlink evidence is invalid")
        parts = _relative_parts(relative)
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                return self._unlink_windows(parts, sha256, size, maximum)
            return self._unlink_posix(parts, sha256, size, maximum)

    def _unlink_posix(self, parts: tuple[str, ...], digest: str, size: int, maximum: int) -> bool:
        with self._posix_parent(parts) as (parent, name):
            current = self._posix_identity_at(parent, name)
            if current is None:
                return False
            if current.size != size or current.size > maximum:
                raise WorkspacePathError("exact unlink size does not match")
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0) \
                | getattr(os, "O_NOFOLLOW", 0)
            try:
                descriptor = os.open(name, flags, dir_fd=parent)
            except OSError as error:
                raise WorkspacePathError("exact unlink target could not be opened") from error
            try:
                opened = os.fstat(descriptor)
                data = _read_fd(descriptor, maximum)
                after = os.fstat(descriptor)
                if not _regular(opened) or _identity(opened) != current or _identity(after) != current \
                        or len(data) != size or hashlib.sha256(data).hexdigest() != digest \
                        or self._posix_identity_at(parent, name) != current:
                    raise WorkspacePathError("exact unlink hash or identity does not match")
                try:
                    os.unlink(name, dir_fd=parent)
                except OSError as error:
                    raise WorkspacePathError("exact unlink failed") from error
                if self._posix_identity_at(parent, name) is not None or _identity(os.fstat(descriptor)) != current:
                    raise WorkspacePathError("exact unlink could not be verified; recovery is required")
            finally:
                os.close(descriptor)
            return True

    def _unlink_windows(self, parts: tuple[str, ...], digest: str, size: int, maximum: int) -> bool:
        assert self._windows is not None
        with self._windows_parent(parts) as (_parent, path, name):
            target = path / name
            if self._windows_identity_at(target) is None:
                return False
            handle = self._windows.open(
                target,
                self._windows.GENERIC_READ | self._windows.DELETE | self._windows.FILE_READ_ATTRIBUTES,
                self._windows.SHARE_READ,
                self._windows.OPEN_EXISTING,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
            try:
                before = self._windows.verify_file(handle, target)
                if before.size != size or before.size > maximum:
                    raise WorkspacePathError("exact unlink size does not match")
                data = self._windows.read(handle, maximum)
                after = self._windows.verify_file(handle, target)
                if after != before or len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                    raise WorkspacePathError("exact unlink hash or identity does not match")
                self._windows.disposition(handle)
            finally:
                self._windows.close(handle)
            if self._windows_identity_at(target) is not None:
                raise WorkspacePathError("exact unlink could not be verified; recovery is required")
            return True


__all__ = [
    "WorkspacePathAuthorityAtomicUnlinkPart",
]
