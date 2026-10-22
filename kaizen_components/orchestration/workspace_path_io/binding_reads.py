"""Bounded WorkspacePathAuthority implementation fragment."""

from __future__ import annotations

from typing import Iterator, Self, TYPE_CHECKING

from ..workspace_path_support import (
    FileIdentity,
    Path,
    StableRead,
    WorkspacePathError,
    WorkspaceProcessLock,
    _WindowsApi,
    _WindowsHandleError,
    _bound,
    _directory,
    _identity,
    _read_fd,
    _regular,
    _relative_parts,
    contextmanager,
    hashlib,
    os,
    threading,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.workspace_path_authority_shared import WorkspacePathAuthorityShared
else:
    WorkspacePathAuthorityShared = object


class WorkspacePathAuthorityBindingReadsPart(WorkspacePathAuthorityShared):
    """Bind one lexical workspace root and perform only handle-anchored file operations."""

    def __init__(self, workspace_root: str | os.PathLike[str]) -> None:
        raw = os.fspath(workspace_root)
        if not isinstance(raw, str) or not raw or "\x00" in raw:
            raise WorkspacePathError("workspace root is invalid")
        self.workspace_root = Path(os.path.abspath(raw))
        self._lock = threading.RLock()
        self._closed = False
        self._windows: _WindowsApi | None = _WindowsApi() if os.name == "nt" else None
        self._windows_root_handles: list[int] = []
        self._posix_root_fd: int | None = None
        try:
            if self._windows is not None:
                self._bind_windows_root()
            else:
                self._posix_root_fd = self._bind_posix_root()
        except Exception:
            self.close()
            raise

    def __enter__(self) -> Self:
        self._ensure_open()
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()

    @contextmanager
    def exclusive(self) -> Iterator[Self]:
        """Hold this authority's process-local critical section across multiple operations."""

        with self._lock:
            self._ensure_open()
            yield self

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._windows is not None:
                for handle in reversed(self._windows_root_handles):
                    self._windows.close(handle)
                self._windows_root_handles.clear()
            if self._posix_root_fd is not None:
                os.close(self._posix_root_fd)
                self._posix_root_fd = None

    def _ensure_open(self) -> None:
        if self._closed:
            raise WorkspacePathError("workspace path authority is closed")

    def _bind_windows_root(self) -> None:
        assert self._windows is not None
        anchor = Path(self.workspace_root.anchor)
        if not anchor.anchor:
            raise WorkspacePathError("Windows workspace root must be absolute")
        paths = [anchor]
        current = anchor
        for part in self.workspace_root.parts[1:]:
            current = current / part
            paths.append(current)
        try:
            for expected in paths:
                handle = self._windows.open(
                    expected,
                    self._windows.FILE_LIST_DIRECTORY | self._windows.FILE_READ_ATTRIBUTES,
                    self._windows.SHARE_READ | self._windows.SHARE_WRITE,
                    self._windows.OPEN_EXISTING,
                    self._windows.FILE_FLAG_BACKUP_SEMANTICS | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
                )
                self._windows_root_handles.append(handle)
                self._windows.verify_directory(handle, expected)
        except Exception:
            for handle in reversed(self._windows_root_handles):
                self._windows.close(handle)
            self._windows_root_handles.clear()
            raise

    def _bind_posix_root(self) -> int:
        if not getattr(os, "O_DIRECTORY", 0) or not getattr(os, "O_NOFOLLOW", 0):
            raise WorkspacePathError("POSIX no-follow directory handles are unavailable")
        required_dir_fd = (os.open, os.stat, os.unlink, os.link, os.rename, os.mkdir)
        if any(function not in os.supports_dir_fd for function in required_dir_fd) \
                or os.stat not in os.supports_follow_symlinks \
                or os.link not in os.supports_follow_symlinks:
            raise WorkspacePathError("required POSIX dir-fd path authority is unavailable")
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0) \
            | getattr(os, "O_NOFOLLOW", 0)
        anchor = self.workspace_root.anchor or os.sep
        try:
            descriptor = os.open(anchor, flags)
        except OSError as error:
            raise WorkspacePathError("workspace root could not be secured") from error
        try:
            try:
                if not _directory(os.fstat(descriptor)):
                    raise WorkspacePathError("workspace root anchor is invalid")
                for part in self.workspace_root.parts[1:]:
                    child = os.open(part, flags, dir_fd=descriptor)
                    os.close(descriptor)
                    descriptor = child
                    if not _directory(os.fstat(descriptor)):
                        raise WorkspacePathError("workspace root contains a redirected component")
            except WorkspacePathError:
                raise
            except OSError as error:
                # ``O_DIRECTORY|O_NOFOLLOW`` answers a symlinked component with ENOTDIR or ELOOP.
                # Callers filter on WorkspacePathError (and the Windows branch already raises it
                # for the same conditions) so a raw OSError must not escape this binding.
                raise WorkspacePathError("workspace root could not be secured") from error
            return descriptor
        except Exception:
            os.close(descriptor)
            raise

    @contextmanager
    def _posix_parent(self, parts: tuple[str, ...]) -> Iterator[tuple[int, str]]:
        assert self._posix_root_fd is not None
        descriptor = os.dup(self._posix_root_fd)
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0) \
            | getattr(os, "O_NOFOLLOW", 0)
        try:
            for part in parts[:-1]:
                child = os.open(part, flags, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
                if not _directory(os.fstat(descriptor)):
                    raise WorkspacePathError("workspace parent contains a redirected component")
            yield descriptor, parts[-1]
        except WorkspacePathError:
            raise
        except OSError as error:
            raise WorkspacePathError("workspace parent could not be secured") from error
        finally:
            os.close(descriptor)

    @contextmanager
    def _windows_parent(self, parts: tuple[str, ...]) -> Iterator[tuple[int, Path, str]]:
        assert self._windows is not None and self._windows_root_handles
        handles: list[int] = []
        current = self.workspace_root
        try:
            for part in parts[:-1]:
                current = current / part
                handle = self._windows.open(
                    current,
                    self._windows.FILE_LIST_DIRECTORY | self._windows.FILE_READ_ATTRIBUTES,
                    self._windows.SHARE_READ | self._windows.SHARE_WRITE,
                    self._windows.OPEN_EXISTING,
                    self._windows.FILE_FLAG_BACKUP_SEMANTICS | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
                )
                handles.append(handle)
                self._windows.verify_directory(handle, current)
            yield handles[-1] if handles else self._windows_root_handles[-1], current, parts[-1]
        finally:
            for handle in reversed(handles):
                self._windows.close(handle)

    def _posix_identity_at(self, parent: int, name: str) -> FileIdentity | None:
        try:
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise WorkspacePathError("workspace destination identity is unavailable") from error
        if not _regular(info):
            raise WorkspacePathError("workspace destination is redirected or invalid")
        return _identity(info)

    def _windows_identity_at(self, target: Path) -> FileIdentity | None:
        assert self._windows is not None
        share = self._windows.SHARE_READ | self._windows.SHARE_WRITE
        try:
            handle = self._windows.open(
                target, self._windows.FILE_READ_ATTRIBUTES, share, self._windows.OPEN_EXISTING,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
        except _WindowsHandleError as error:
            if error.winerror in {self._windows.ERROR_FILE_NOT_FOUND, self._windows.ERROR_PATH_NOT_FOUND}:
                return None
            raise error
        try:
            return self._windows.verify_file(handle, target)
        finally:
            self._windows.close(handle)

    def acquire_process_lock(
        self,
        relative: str | os.PathLike[str],
        *,
        max_bytes: int = 1024,
    ) -> WorkspaceProcessLock:
        """Acquire one nonblocking lifetime lock on a handle-anchored persistent file."""

        maximum = _bound(max_bytes)
        parts = _relative_parts(relative)
        with self._lock:
            self._ensure_open()
            identity = self.identity(relative)
            if identity is None:
                try:
                    identity = self.create_exact_exclusive(
                        relative, b"\0", max_bytes=maximum,
                    ).identity
                except WorkspacePathError:
                    identity = self.identity(relative)
                    if identity is None:
                        raise
            if identity.size < 1 or identity.size > maximum:
                raise WorkspacePathError("workspace process lock file size is invalid")
            if self._windows is not None:
                handle = self._open_windows_process_lock(parts, identity)
            else:
                handle = self._open_posix_process_lock(parts, identity)
            try:
                from ..workspace_path_support import _try_file_lock

                _try_file_lock(handle)
            except Exception:
                handle.close()
                raise
            return WorkspaceProcessLock(handle)

    def _open_posix_process_lock(self, parts: tuple[str, ...], expected: FileIdentity):
        with self._posix_parent(parts) as (parent, name):
            flags = os.O_RDWR | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
            try:
                descriptor = os.open(name, flags, dir_fd=parent)
            except OSError as error:
                raise WorkspacePathError("workspace process lock could not be opened") from error
            try:
                if not _regular(os.fstat(descriptor)) or _identity(os.fstat(descriptor)) != expected \
                        or self._posix_identity_at(parent, name) != expected:
                    raise WorkspacePathError("workspace process lock identity changed")
                return os.fdopen(descriptor, "r+b", buffering=0)
            except Exception:
                os.close(descriptor)
                raise

    def _open_windows_process_lock(self, parts: tuple[str, ...], expected: FileIdentity):
        assert self._windows is not None
        import msvcrt

        with self._windows_parent(parts) as (_parent, path, name):
            target = path / name
            handle = self._windows.open(
                target,
                self._windows.GENERIC_READ | self._windows.GENERIC_WRITE
                | self._windows.FILE_READ_ATTRIBUTES,
                self._windows.SHARE_READ | self._windows.SHARE_WRITE,
                self._windows.OPEN_EXISTING,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
            descriptor: int | None = None
            try:
                if self._windows.verify_file(handle, target) != expected:
                    raise WorkspacePathError("workspace process lock identity changed")
                descriptor = msvcrt.open_osfhandle(
                    int(handle), os.O_RDWR | getattr(os, "O_BINARY", 0),
                )
                handle = 0
                return os.fdopen(descriptor, "r+b", buffering=0)
            except Exception:
                if descriptor is not None:
                    os.close(descriptor)
                elif handle:
                    self._windows.close(handle)
                raise

    def identity(self, relative: str | os.PathLike[str]) -> FileIdentity | None:
        parts = _relative_parts(relative)
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                try:
                    with self._windows_parent(parts) as (_parent, path, name):
                        return self._windows_identity_at(path / name)
                except _WindowsHandleError as error:
                    if error.winerror in {
                        self._windows.ERROR_FILE_NOT_FOUND, self._windows.ERROR_PATH_NOT_FOUND,
                    }:
                        return None
                    raise
            try:
                with self._posix_parent(parts) as (parent, name):
                    return self._posix_identity_at(parent, name)
            except WorkspacePathError as error:
                if isinstance(error.__cause__, FileNotFoundError):
                    return None
                raise

    def ensure_directory(self, relative: str | os.PathLike[str]) -> None:
        """Create an exact workspace-relative directory chain without following redirects."""

        parts = _relative_parts(relative)
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                current = self.workspace_root
                handles: list[int] = []
                try:
                    for part in parts:
                        current = current / part
                        try:
                            handle = self._windows.open(
                                current,
                                self._windows.FILE_LIST_DIRECTORY | self._windows.FILE_READ_ATTRIBUTES,
                                self._windows.SHARE_READ | self._windows.SHARE_WRITE,
                                self._windows.OPEN_EXISTING,
                                self._windows.FILE_FLAG_BACKUP_SEMANTICS
                                | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
                            )
                        except _WindowsHandleError as error:
                            if error.winerror not in {
                                self._windows.ERROR_FILE_NOT_FOUND,
                                self._windows.ERROR_PATH_NOT_FOUND,
                            }:
                                raise
                            self._windows.create_directory(current)
                            handle = self._windows.open(
                                current,
                                self._windows.FILE_LIST_DIRECTORY | self._windows.FILE_READ_ATTRIBUTES,
                                self._windows.SHARE_READ | self._windows.SHARE_WRITE,
                                self._windows.OPEN_EXISTING,
                                self._windows.FILE_FLAG_BACKUP_SEMANTICS
                                | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
                            )
                        handles.append(handle)
                        self._windows.verify_directory(handle, current)
                finally:
                    for handle in reversed(handles):
                        self._windows.close(handle)
                return

            assert self._posix_root_fd is not None
            descriptor = os.dup(self._posix_root_fd)
            flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0) \
                | getattr(os, "O_NOFOLLOW", 0)
            try:
                for part in parts:
                    try:
                        child = os.open(part, flags, dir_fd=descriptor)
                    except FileNotFoundError:
                        os.mkdir(part, 0o700, dir_fd=descriptor)
                        child = os.open(part, flags, dir_fd=descriptor)
                    if not _directory(os.fstat(child)):
                        os.close(child)
                        raise WorkspacePathError("workspace directory contains a redirected component")
                    os.close(descriptor)
                    descriptor = child
            except WorkspacePathError:
                raise
            except OSError as error:
                raise WorkspacePathError("workspace directory could not be secured") from error
            finally:
                os.close(descriptor)

    def read(self, relative: str | os.PathLike[str], max_bytes: int) -> StableRead:
        maximum = _bound(max_bytes)
        parts = _relative_parts(relative)
        with self._lock:
            self._ensure_open()
            if self._windows is not None:
                return self._read_windows(parts, maximum)
            return self._read_posix(parts, maximum)

    def _read_posix(self, parts: tuple[str, ...], maximum: int) -> StableRead:
        with self._posix_parent(parts) as (parent, name):
            before = self._posix_identity_at(parent, name)
            if before is None:
                raise WorkspacePathError("workspace file is missing")
            if before.size > maximum:
                raise WorkspacePathError("workspace file exceeds its operation bound")
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0) \
                | getattr(os, "O_NOFOLLOW", 0)
            try:
                descriptor = os.open(name, flags, dir_fd=parent)
            except OSError as error:
                raise WorkspacePathError("workspace file could not be opened safely") from error
            try:
                opened = os.fstat(descriptor)
                if not _regular(opened) or _identity(opened) != before:
                    raise WorkspacePathError("workspace file changed before read")
                data = _read_fd(descriptor, maximum)
                after = os.fstat(descriptor)
            finally:
                os.close(descriptor)
            current = self._posix_identity_at(parent, name)
            if not _regular(after) or _identity(after) != before or current != before \
                    or len(data) != before.size:
                raise WorkspacePathError("workspace file changed while read")
            return StableRead(data, before, hashlib.sha256(data).hexdigest(), len(data))

    def _read_windows(self, parts: tuple[str, ...], maximum: int) -> StableRead:
        assert self._windows is not None
        with self._windows_parent(parts) as (_parent, path, name):
            target = path / name
            handle = self._windows.open(
                target, self._windows.GENERIC_READ | self._windows.FILE_READ_ATTRIBUTES,
                self._windows.SHARE_READ, self._windows.OPEN_EXISTING,
                self._windows.FILE_ATTRIBUTE_NORMAL | self._windows.FILE_FLAG_OPEN_REPARSE_POINT,
            )
            try:
                before = self._windows.verify_file(handle, target)
                if before.size > maximum:
                    raise WorkspacePathError("workspace file exceeds its operation bound")
                data = self._windows.read(handle, maximum)
                after = self._windows.verify_file(handle, target)
                if after != before or len(data) != before.size:
                    raise WorkspacePathError("workspace file changed while read")
                return StableRead(data, before, hashlib.sha256(data).hexdigest(), len(data))
            finally:
                self._windows.close(handle)

