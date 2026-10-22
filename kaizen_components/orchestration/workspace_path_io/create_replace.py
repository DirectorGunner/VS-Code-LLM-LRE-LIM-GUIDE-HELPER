"""Bounded WorkspacePathAuthority implementation fragment."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..workspace_path_support import (
    FileIdentity,
    StableRead,
    WorkspacePathError,
    _SHA256,
    _WorkspaceRecoveryRequired,
    _bound,
    _identity,
    _read_fd,
    _regular,
    _relative_parts,
    hashlib,
    os,
    secrets,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.workspace_path_authority_shared import WorkspacePathAuthorityShared
else:
    WorkspacePathAuthorityShared = object


class WorkspacePathAuthorityCreateReplacePart(WorkspacePathAuthorityShared):

    def create_exact_exclusive(
        self,
        relative: str | os.PathLike[str],
        data: bytes,
        *,
        max_bytes: int,
    ) -> StableRead:
        """Create one caller-named staged file and prove the exact durable bytes written."""

        maximum = _bound(max_bytes)
        if not isinstance(data, bytes) or len(data) > maximum:
            raise WorkspacePathError("staged bytes are invalid or oversized")
        parts = _relative_parts(relative)
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                return self._create_exact_windows(parts, data, maximum)
            return self._create_exact_posix(parts, data, maximum)

    def _create_exact_posix(
        self, parts: tuple[str, ...], data: bytes, maximum: int,
    ) -> StableRead:
        with self._posix_parent(parts) as (parent, name):
            flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) \
                | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
            descriptor: int | None = None
            completed = False
            try:
                descriptor = os.open(name, flags, 0o600, dir_fd=parent)
                offset = 0
                while offset < len(data):
                    count = os.write(descriptor, data[offset:])
                    if count <= 0:
                        raise WorkspacePathError("staged file write was incomplete")
                    offset += count
                os.fsync(descriptor)
                before = os.fstat(descriptor)
                os.lseek(descriptor, 0, os.SEEK_SET)
                verified = _read_fd(descriptor, maximum)
                after = os.fstat(descriptor)
                identity = _identity(before)
                if not _regular(before) or _identity(after) != identity \
                        or self._posix_identity_at(parent, name) != identity or verified != data:
                    raise WorkspacePathError("staged file could not be verified")
                try:
                    os.fsync(parent)
                except OSError:
                    pass
                completed = True
                return StableRead(verified, identity, hashlib.sha256(verified).hexdigest(), len(verified))
            except WorkspacePathError:
                raise
            except OSError as error:
                raise WorkspacePathError("exclusive staged file creation failed") from error
            finally:
                if descriptor is not None:
                    if not completed:
                        try:
                            opened = _identity(os.fstat(descriptor))
                            if self._posix_identity_at(parent, name) == opened:
                                os.unlink(name, dir_fd=parent)
                        except (OSError, WorkspacePathError):
                            pass
                    os.close(descriptor)

    def _create_exact_windows(
        self, parts: tuple[str, ...], data: bytes, maximum: int,
    ) -> StableRead:
        assert self._windows is not None
        with self._windows_parent(parts) as (_parent, path, name):
            target = path / name
            handle = self._windows.open(
                target,
                self._windows.GENERIC_READ | self._windows.GENERIC_WRITE | self._windows.DELETE
                | self._windows.FILE_READ_ATTRIBUTES,
                self._windows.SHARE_READ,
                self._windows.CREATE_NEW,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
            completed = False
            try:
                self._windows.write(handle, data)
                before = self._windows.verify_file(handle, target)
                verified = self._windows.read(handle, maximum)
                after = self._windows.verify_file(handle, target)
                if before != after or before.size != len(data) or verified != data:
                    raise WorkspacePathError("staged file could not be verified")
                completed = True
                return StableRead(verified, before, hashlib.sha256(verified).hexdigest(), len(verified))
            finally:
                try:
                    if not completed:
                        self._windows.disposition(handle)
                finally:
                    self._windows.close(handle)

    @staticmethod
    def _expected_target(
        expected: StableRead | None,
    ) -> tuple[FileIdentity | None, StableRead | None]:
        if expected is None:
            return None, None
        if isinstance(expected, StableRead):
            if expected.size != len(expected.data) or expected.identity.size != expected.size \
                    or _SHA256.fullmatch(expected.sha256) is None \
                    or hashlib.sha256(expected.data).hexdigest() != expected.sha256:
                raise WorkspacePathError("expected destination proof is invalid")
            return expected.identity, expected
        raise WorkspacePathError("expected destination proof is invalid")

    def replace_from_exact(
        self,
        staged_relative: str | os.PathLike[str],
        target_relative: str | os.PathLike[str],
        *,
        staged_sha256: str,
        staged_size: int,
        expected_target: StableRead | None,
        max_bytes: int,
    ) -> FileIdentity:
        """Promote a caller-journaled staged file after exact source and target proof.

        Ancestor directory handles remain held across the mutation.  Existing destinations require
        the identity, SHA-256, and size proof returned by ``read``.  On Windows, replacement removes
        the exact proven target before a no-clobber promotion, so callers must journal recovery bytes
        first.  POSIX refuses existing destinations before target mutation.
        """

        maximum = _bound(max_bytes)
        if not isinstance(staged_sha256, str) or _SHA256.fullmatch(staged_sha256) is None \
                or isinstance(staged_size, bool) or not isinstance(staged_size, int) \
                or not (0 <= staged_size <= maximum):
            raise WorkspacePathError("staged file evidence is invalid")
        expected_identity, expected_read = self._expected_target(expected_target)
        staged_parts = _relative_parts(staged_relative)
        target_parts = _relative_parts(target_relative)
        staged_key = tuple(os.path.normcase(part) for part in staged_parts) if os.name == "nt" \
            else staged_parts
        target_key = tuple(os.path.normcase(part) for part in target_parts) if os.name == "nt" \
            else target_parts
        if staged_key == target_key:
            raise WorkspacePathError("staged and destination paths must differ")
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                return self._promote_windows(
                    staged_parts, target_parts, staged_sha256, staged_size,
                    expected_identity, expected_read, maximum,
                )
            if expected_identity is not None:
                raise WorkspacePathError(
                    "POSIX existing-destination promotion is unsupported safely"
                )
            return self._promote_posix(
                staged_parts, target_parts, staged_sha256, staged_size, maximum,
            )

    def _promote_posix(
        self,
        staged_parts: tuple[str, ...],
        target_parts: tuple[str, ...],
        digest: str,
        size: int,
        maximum: int,
    ) -> FileIdentity:
        with self._posix_parent(staged_parts) as (source_parent, source_name), \
                self._posix_parent(target_parts) as (target_parent, target_name):
            source_current = self._posix_identity_at(source_parent, source_name)
            if source_current is None or source_current.size != size:
                raise WorkspacePathError("staged file identity or size does not match")
            source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) \
                | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
            try:
                source = os.open(source_name, source_flags, dir_fd=source_parent)
            except OSError as error:
                raise WorkspacePathError("staged file could not be opened safely") from error
            try:
                source_opened = os.fstat(source)
                source_data = _read_fd(source, maximum)
                source_after = os.fstat(source)
                if not _regular(source_opened) or _identity(source_opened) != source_current \
                        or _identity(source_after) != source_current or len(source_data) != size \
                        or hashlib.sha256(source_data).hexdigest() != digest:
                    raise WorkspacePathError("staged file hash or identity does not match")

                if self._posix_identity_at(source_parent, source_name) != source_current:
                    raise WorkspacePathError("staged file path changed before promotion")
                self._require_expected(self._posix_identity_at(target_parent, target_name), None)
                # linkat is the portable stdlib no-clobber primitive.  It also leaves both exact
                # names recoverable if the process stops before the staged name unlink.
                os.link(
                    source_name, target_name,
                    src_dir_fd=source_parent, dst_dir_fd=target_parent,
                    follow_symlinks=False,
                )
                linked = self._posix_identity_at(target_parent, target_name)
                if linked != source_current \
                        or self._posix_identity_at(source_parent, source_name) != source_current:
                    raise WorkspacePathError(
                        "no-clobber promotion link could not be verified; recovery is required"
                    )
                os.unlink(source_name, dir_fd=source_parent)
                final = self._posix_identity_at(target_parent, target_name)
                os.lseek(source, 0, os.SEEK_SET)
                final_data = _read_fd(source, maximum)
                if final != source_current or _identity(os.fstat(source)) != source_current \
                        or self._posix_identity_at(source_parent, source_name) is not None \
                        or len(final_data) != size or hashlib.sha256(final_data).hexdigest() != digest:
                    raise WorkspacePathError("promoted file could not be verified; recovery is required")
                try:
                    os.fsync(target_parent)
                    if source_parent != target_parent:
                        os.fsync(source_parent)
                except OSError:
                    pass
                return source_current
            except WorkspacePathError:
                raise
            except OSError as error:
                raise WorkspacePathError("exact staged file promotion failed") from error
            finally:
                os.close(source)

    def _promote_windows(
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
        with self._windows_parent(staged_parts) as (_source_parent, source_path, source_name), \
                self._windows_parent(target_parts) as (_target_parent, target_path, target_name):
            source_target = source_path / source_name
            destination = target_path / target_name
            source = self._windows.open(
                source_target,
                self._windows.GENERIC_READ | self._windows.DELETE | self._windows.FILE_READ_ATTRIBUTES,
                self._windows.SHARE_READ,
                self._windows.OPEN_EXISTING,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
            target: int | None = None
            target_disposed = False
            try:
                source_identity = self._windows.verify_file(source, source_target)
                source_data = self._windows.read(source, maximum)
                if self._windows.verify_file(source, source_target) != source_identity \
                        or source_identity.size != size or len(source_data) != size \
                        or hashlib.sha256(source_data).hexdigest() != digest:
                    raise WorkspacePathError("staged file hash or identity does not match")

                target_digest: str | None = None
                if expected is None:
                    self._require_expected(self._windows_identity_at(destination), None)
                else:
                    target = self._windows.open(
                        destination,
                        self._windows.GENERIC_READ | self._windows.DELETE
                        | self._windows.FILE_READ_ATTRIBUTES,
                        self._windows.SHARE_READ,
                        self._windows.OPEN_EXISTING,
                        self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
                    )
                    self._require_expected(self._windows.verify_file(target, destination), expected)
                    if expected.size > maximum:
                        raise WorkspacePathError("expected destination exceeds its operation bound")
                    target_data = self._windows.read(target, maximum)
                    if self._windows.verify_file(target, destination) != expected \
                            or len(target_data) != expected.size:
                        raise WorkspacePathError("expected destination changed while read")
                    target_digest = hashlib.sha256(target_data).hexdigest()
                    if expected_read is not None and (
                        expected_read.size != len(target_data) or expected_read.sha256 != target_digest
                    ):
                        raise WorkspacePathError("expected destination bytes changed")

                if self._windows.verify_file(source, source_target) != source_identity:
                    raise WorkspacePathError("staged file changed before promotion")
                repeated_source = self._windows.read(source, maximum)
                if len(repeated_source) != size or hashlib.sha256(repeated_source).hexdigest() != digest:
                    raise WorkspacePathError("staged file bytes changed before promotion")
                if target is None:
                    self._require_expected(self._windows_identity_at(destination), None)
                else:
                    self._require_expected(self._windows.verify_file(target, destination), expected)
                    repeated_target = self._windows.read(target, maximum)
                    if hashlib.sha256(repeated_target).hexdigest() != target_digest:
                        raise WorkspacePathError("expected destination changed before promotion")
                    self._windows.disposition(target)
                    target_disposed = True
                    self._windows.close(target)
                    target = None
                    try:
                        self._require_expected(self._windows_identity_at(destination), None)
                    except WorkspacePathError as error:
                        raise _WorkspaceRecoveryRequired(
                            "exact destination disposition is pending; recovery is required",
                            staged_parts,
                        ) from error
                try:
                    self._windows.rename(source, destination, replace=False)
                except WorkspacePathError as error:
                    if target_disposed:
                        raise _WorkspaceRecoveryRequired(
                            "exact destination was removed but no-clobber promotion failed; "
                            "recovery is required",
                            staged_parts,
                        ) from error
                    raise
                final = self._windows.verify_file(source, destination)
                final_data = self._windows.read(source, maximum)
                if final != source_identity or len(final_data) != size \
                        or hashlib.sha256(final_data).hexdigest() != digest \
                        or self._windows_identity_at(source_target) is not None:
                    raise WorkspacePathError("promoted file could not be verified; recovery is required")
                return final
            finally:
                if target is not None:
                    self._windows.close(target)
                self._windows.close(source)

    def atomic_replace(
        self,
        relative: str | os.PathLike[str],
        data: bytes,
        *,
        expected: StableRead | None,
        max_bytes: int,
    ) -> FileIdentity:
        """Atomically replace private single-writer state after exact content reproving.

        This method is intentionally narrower than ``replace_from_exact``: it is for Kaizen-owned
        private registry state protected by a process lock, not proposal-controlled workspace
        files.  Its final rename is crash-atomic, so the destination is either the old complete file
        or the new complete file and is never intentionally absent.
        """

        maximum = _bound(max_bytes)
        if not isinstance(data, bytes) or len(data) > maximum:
            raise WorkspacePathError("replacement bytes are invalid or oversized")
        expected_identity, expected_read = self._expected_target(expected)
        parts = _relative_parts(relative)
        temporary_parts = parts[:-1] + (f".kaizen-{os.getpid()}-{secrets.token_hex(12)}.tmp",)
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                staged = self._create_exact_windows(temporary_parts, data, maximum)
            else:
                staged = self._create_exact_posix(temporary_parts, data, maximum)
            try:
                if self._windows is not None:
                    return self._atomic_replace_windows(
                        temporary_parts, parts, staged.sha256, staged.size,
                        expected_identity, expected_read, maximum,
                    )
                return self._atomic_replace_posix(
                    temporary_parts, parts, staged.sha256, staged.size,
                    expected_identity, expected_read, maximum,
                )
            except Exception:
                try:
                    if self._windows is not None:
                        self._unlink_windows(temporary_parts, staged.sha256, staged.size, maximum)
                    else:
                        self._unlink_posix(temporary_parts, staged.sha256, staged.size, maximum)
                except WorkspacePathError as cleanup_error:
                    raise WorkspacePathError(
                        "atomic replacement staging cleanup failed; recovery is required"
                    ) from cleanup_error
                raise

