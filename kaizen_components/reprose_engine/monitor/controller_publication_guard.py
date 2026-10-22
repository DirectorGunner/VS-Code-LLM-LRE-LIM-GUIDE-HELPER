"""Hold directory chains against path replacement during guarded I/O."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.message_display import Message, capture as owned_capture, exception as display_exception, text as owned_text

import os
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Callable, Iterator
from uuid import uuid4

from .contained_io import bound_binary_handle, bound_binary_reader
from .controller_bounds import ControllerError
from .controller_guard_support import DirectoryIdentity
from .controller_guard_support import GuardCleanupError
from .controller_guard_support import close_native_handles
from .controller_guard_support import component_paths as _component_paths
from .controller_guard_support import guard_paths
from .controller_guard_support import posix_flags as _posix_flags
from .controller_guard_support import posix_identity as _posix_identity
from .controller_guard_support import revalidate_held_paths


if os.name == "nt":
    from . import windows_directory_io
    from . import windows_directory_open
if TYPE_CHECKING:
    from .contained_io import FileStat


class GuardedDirectory:
    """Inspect files relative to a verified held directory chain."""

    def __init__(
        self,
        path: Path,
        identities: tuple[DirectoryIdentity, ...],
        *,
        directory_fd: int | None = None,
        windows_handle: int | None = None,
        directory_stat: FileStat | None = None,
    ) -> None:
        self.path = path
        self.identities = identities
        self._directory_fd = directory_fd
        self._windows_handle = windows_handle
        self._directory_stat = directory_stat
        self._active = True

    def _require_active(self) -> None:
        if not self._active:
            raise display_exception(ControllerError, 'guard.directory.inactive')

    def _invalidate(self) -> None:
        self._active = False
        self._directory_fd = None
        self._windows_handle = None

    def matches_stat(self, expected: os.stat_result, strict: bool = True) -> bool:
        """Return whether path evidence identifies this exact held real directory."""

        self._require_active()
        held = self._directory_stat
        if held is None:
            return False
        if self._windows_handle is not None:
            assert not isinstance(held, os.stat_result)  # a held Windows directory keeps its native stat
            return windows_directory_io.matches_path_stat(held, expected)
        assert isinstance(held, os.stat_result)  # a POSIX or path guard keeps Python stat evidence
        return (
            stat.S_ISDIR(expected.st_mode)
            and not stat.S_ISLNK(expected.st_mode)
            and os.path.samestat(expected, held)
            and (not strict or expected.st_ctime_ns == held.st_ctime_ns)
        )

    def revalidated_identity(self) -> DirectoryIdentity:
        """Return current held identity after proving the lexical path still names it."""

        self._require_active()
        if self._windows_handle is None and self._directory_fd is None:
            raise display_exception(ControllerError, 'guard.directory.no_native_identity')
        try:
            current = self.path.lstat()
            if self._windows_handle is not None:
                held = self._directory_stat
            else:
                descriptor = self._directory_fd
                assert descriptor is not None  # refused above when neither native identity exists
                held = os.fstat(descriptor)
        except OSError as error:
            raise display_exception(ControllerError, 'guard.directory.revalidate', error=owned_capture(error)) from error
        self._directory_stat = held
        if held is None or not self.matches_stat(current, False):
            raise display_exception(ControllerError, 'guard.directory.path_changed')
        if self._windows_handle is not None:
            assert not isinstance(held, os.stat_result)  # a held Windows directory keeps its native stat
            return DirectoryIdentity(
                "windows", held.st_dev, held.st_ino, held.st_birthtime_ns
            )
        assert isinstance(held, os.stat_result)  # read by os.fstat above
        return _posix_identity(held)

    @staticmethod
    def _entry_name(name: str) -> str:
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            raise display_exception(ControllerError, 'guard.directory.entry_name')
        return name

    def scan_names(self, limit: int) -> tuple[tuple[str, ...], bool]:
        """Return at most ``limit`` names and whether another entry exists."""

        self._require_active()
        if type(limit) is not int or limit < 1:
            raise display_exception(ControllerError, 'guard.directory.scan_limit')
        if self._windows_handle is not None:
            return windows_directory_open.scan_names(self._windows_handle, limit)
        source: int | Path = self.path if self._directory_fd is None else self._directory_fd
        names: list[str] = []
        with os.scandir(source) as entries:
            for inspected, entry in enumerate(entries):
                if inspected >= limit:
                    return tuple(names), True
                names.append(entry.name)
        return tuple(names), False

    def entry_stat(self, name: str) -> FileStat:
        """Inspect one immediate child without following its final path entry."""

        self._require_active()
        selected = self._entry_name(name)
        if self._windows_handle is not None:
            return windows_directory_io.stat_relative(self._windows_handle, selected)
        if self._directory_fd is None:
            return (self.path / selected).lstat()
        return os.stat(selected, dir_fd=self._directory_fd, follow_symlinks=False)

    @contextmanager
    def binary_reader(
        self,
        name: str,
        expected: FileStat,
        *,
        label: str | Message,
    ) -> Iterator[BinaryIO]:
        """Open one immediate child through the held directory."""

        self._require_active()
        selected = self._entry_name(name)
        if self._windows_handle is not None:
            handle, found = windows_directory_open.open_relative_binary(
                self._windows_handle,
                selected,
            )
            if not windows_directory_io.matches_file_snapshot(found, expected):
                problem = display_exception(ControllerError, 'guard.file.identity_changed')
                try:
                    handle.close()
                except BaseException as cleanup:
                    problem.add_note(f"guarded file cleanup failed: {shown_error(cleanup)}")
                raise problem
            with bound_binary_handle(handle, found, label=label) as bound:
                yield bound
            return
        if self._directory_fd is None:
            with bound_binary_reader(
                self.path / selected,
                expected,
                label=label,
            ) as handle:
                yield handle
            return
        if not hasattr(os, "O_NONBLOCK"):
            raise display_exception(ControllerError, 'guard.file.platform_open')
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC") | getattr(os, "O_NOFOLLOW") | getattr(os, "O_NONBLOCK")
        descriptor = os.open(selected, flags, dir_fd=self._directory_fd)
        try:
            handle = os.fdopen(descriptor, "rb")
        except BaseException as exc:
            try:
                os.close(descriptor)
            except BaseException as cleanup:
                exc.add_note(f"guarded file descriptor cleanup failed: {shown_error(cleanup)}")
            raise
        with bound_binary_handle(handle, expected, label=label) as bound:
            yield bound

    @contextmanager
    def subdirectory(
        self,
        name: str,
        expected: FileStat,
    ) -> Iterator[GuardedDirectory]:
        """Hold one checked immediate child and expose handle-relative traversal."""

        self._require_active()
        selected = self._entry_name(name)
        child_path = self.path / selected
        if self._windows_handle is not None:
            handle, found = windows_directory_open.open_relative_directory(
                self._windows_handle,
                selected,
            )
            identity = DirectoryIdentity(
                "windows", found.st_dev, found.st_ino, found.st_birthtime_ns
            )
            child = GuardedDirectory(
                child_path,
                self.identities + (identity,),
                windows_handle=handle,
                directory_stat=found,
            )
            with _closing_guarded_child(child, handle, windows=True):
                if not windows_directory_io.matches_path_stat(found, expected):
                    raise display_exception(ControllerError, 'guard.directory.child_changed')
                yield child
            return
        if self._directory_fd is None:
            raise display_exception(ControllerError, 'guard.directory.platform_traverse')
        descriptor = os.open(selected, _posix_flags(), dir_fd=self._directory_fd)
        found = _inspect_posix_child(descriptor)
        identity = _posix_identity(found)
        child = GuardedDirectory(
            child_path,
            self.identities + (identity,),
            directory_fd=descriptor,
            directory_stat=found,
        )
        with _closing_guarded_child(child, descriptor, windows=False):
            assert isinstance(expected, os.stat_result)  # a POSIX guard reads Python stat evidence
            if (
                not os.path.samestat(expected, found)
                or expected.st_ctime_ns != found.st_ctime_ns
            ):
                raise display_exception(ControllerError, 'guard.directory.child_changed')
            yield child

    @contextmanager
    def ensure_subdirectory(self, name: str) -> Iterator[GuardedDirectory]:
        """Create if absent and hold one child relative to the guarded directory."""

        self._require_active()
        selected = self._entry_name(name)
        child_path = self.path / selected
        if self._windows_handle is not None:
            handle, found = windows_directory_open.open_or_create_relative_directory(
                self._windows_handle,
                selected,
            )
            identity = DirectoryIdentity(
                "windows", found.st_dev, found.st_ino, found.st_birthtime_ns
            )
            child = GuardedDirectory(
                child_path,
                self.identities + (identity,),
                windows_handle=handle,
                directory_stat=found,
            )
            with _closing_guarded_child(child, handle, windows=True):
                yield child
            return
        if self._directory_fd is None:
            raise display_exception(ControllerError, 'guard.directory.platform_create')
        try:
            os.mkdir(selected, dir_fd=self._directory_fd)
        except FileExistsError:
            pass
        descriptor = os.open(selected, _posix_flags(), dir_fd=self._directory_fd)
        found = _inspect_posix_child(descriptor)
        identity = _posix_identity(found)
        child = GuardedDirectory(
            child_path,
            self.identities + (identity,),
            directory_fd=descriptor,
            directory_stat=found,
        )
        with _closing_guarded_child(child, descriptor, windows=False):
            yield child


@contextmanager
def _closing_guarded_child(
    child: GuardedDirectory,
    handle: int,
    *,
    windows: bool,
) -> Iterator[GuardedDirectory]:
    primary: BaseException | None = None
    try:
        yield child
    except BaseException as exc:
        primary = exc
        raise
    finally:
        child._invalidate()
        closer = windows_directory_open.close_handle if windows else os.close
        close_native_handles(
            (handle,), closer, label=owned_text('guard.label.child'), primary=primary
        )


class GuardedPublication(GuardedDirectory):
    """Publish through a verified held directory chain."""

    def __init__(
        self,
        runs: Path,
        identities: tuple[DirectoryIdentity, ...],
        *,
        runs_fd: int | None = None,
        windows_handle: int | None = None,
    ) -> None:
        super().__init__(
            runs,
            identities,
            directory_fd=runs_fd,
            windows_handle=windows_handle,
        )
        self.runs = runs

    def publish(
        self,
        path: Path,
        raw: bytes,
        path_publisher: Callable[[Path, bytes], None],
    ) -> None:
        """Publish bytes without resolving outside the held runs directory."""

        self._require_active()
        if path.parent != self.runs:
            raise display_exception(ControllerError, 'guard.publication.outside')
        if self._directory_fd is None:
            path_publisher(path, raw)
            return
        _posix_atomic_bytes(self._directory_fd, path.name, raw)


def _inspect_posix_child(descriptor: int) -> os.stat_result:
    try:
        return os.fstat(descriptor)
    except BaseException as exc:
        close_native_handles(
            (descriptor,), os.close, label=owned_text('guard.label.child_inspection'), primary=exc
        )
        raise


def _open_posix_chain(paths: tuple[Path, ...]) -> list[int]:
    flags = _posix_flags()
    opened: list[int] = []
    try:
        opened.append(os.open(paths[0], flags))
        for path in paths[1:]:
            opened.append(os.open(path.name, flags, dir_fd=opened[-1]))
        return opened
    except BaseException as exc:
        close_native_handles(
            opened, os.close, label=owned_text('guard.label.acquisition'), primary=exc
        )
        if isinstance(exc, OSError):
            raise display_exception(ControllerError, 'guard.directory.acquire', error=owned_capture(exc)) from exc
        raise


def _posix_atomic_bytes(directory: int, filename: str, raw: bytes) -> None:
    if os.rename not in os.supports_dir_fd or os.unlink not in os.supports_dir_fd:
        raise display_exception(ControllerError, 'guard.publication.platform_relative')
    temporary = f".{filename}.{os.getpid()}.{uuid4().hex}.tmp"
    descriptor: int | None = None
    handle: BinaryIO | None = None
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC")
        descriptor = os.open(temporary, flags, 0o666, dir_fd=directory)
        handle = os.fdopen(descriptor, "wb")
        descriptor = None
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        handle = None
        os.replace(
            temporary,
            filename,
            src_dir_fd=directory,
            dst_dir_fd=directory,
        )
    except BaseException as exc:
        problems: list[str] = []
        if handle is not None:
            try:
                handle.close()
            except BaseException as cleanup:
                problems.append(f"cannot close temporary file: {shown_error(cleanup)}")
        if descriptor is not None:
            try:
                os.close(descriptor)
            except BaseException as cleanup:
                problems.append(f"cannot close temporary descriptor: {shown_error(cleanup)}")
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass
        except BaseException as cleanup:
            problems.append(f"cannot remove temporary file: {shown_error(cleanup)}")
        if problems:
            exc.add_note("publication cleanup failed: " + "; ".join(problems))
        raise


@contextmanager
def _held_directory_paths(
    paths: tuple[Path, ...],
    expected: tuple[DirectoryIdentity, ...] | None,
) -> Iterator[GuardedDirectory]:
    if os.name == "nt":
        opened: list[int] = []
        primary: BaseException | None = None
        guard: GuardedDirectory | None = None
        try:
            by_path: dict[Path, DirectoryIdentity] = {}
            handles: dict[Path, int] = {}
            stats: dict[Path, FileStat] = {}
            guarded_paths = guard_paths(paths)
            for path in guarded_paths:
                handle, found = windows_directory_io.open_absolute_directory(path)
                opened.append(handle)
                handles[path] = handle
                by_path[path] = DirectoryIdentity(
                    "windows",
                    found.st_dev,
                    found.st_ino,
                    found.st_birthtime_ns,
                )
                stats[path] = found
            found = tuple(by_path[path] for path in paths)
            if expected is not None and found != expected:
                raise display_exception(ControllerError, 'guard.directory.identity_changed')
            guard = GuardedDirectory(
                paths[-1],
                found,
                windows_handle=opened[-1],
                directory_stat=stats[paths[-1]],
            )
            yield guard
            revalidate_held_paths(
                guarded_paths,
                handles,
                stats,
                windows_match=windows_directory_io.matches_path_stat,
            )
        except BaseException as exc:
            primary = exc
            raise
        finally:
            if guard is not None:
                guard._invalidate()
            close_native_handles(
                opened,
                windows_directory_open.close_handle,
                label=owned_text('guard.label.directory_handles'),
                primary=primary,
            )
        return
    if os.name != "posix":
        raise display_exception(ControllerError, 'guard.directory.platform_chains')
    guarded_paths = guard_paths(paths)
    opened = _open_posix_chain(guarded_paths)
    primary: BaseException | None = None
    guard = None
    try:
        path_stats = {
            path: os.fstat(descriptor)
            for path, descriptor in zip(guarded_paths, opened, strict=True)
        }
        handles = dict(zip(guarded_paths, opened, strict=True))
        by_path = {path: _posix_identity(info) for path, info in path_stats.items()}
        found = tuple(by_path[path] for path in paths)
        if expected is not None and found != expected:
            raise display_exception(ControllerError, 'guard.directory.identity_changed')
        guard = GuardedDirectory(
            paths[-1],
            found,
            directory_fd=opened[-1],
            directory_stat=path_stats[paths[-1]],
        )
        yield guard
        revalidate_held_paths(guarded_paths, handles, path_stats)
    except BaseException as exc:
        primary = exc
        raise
    finally:
        if guard is not None:
            guard._invalidate()
        close_native_handles(
            opened, os.close, label=owned_text('guard.label.directory_handles'), primary=primary
        )


@contextmanager
def held_directory_guard(
    root: Path,
    components: tuple[str, ...],
    expected: tuple[DirectoryIdentity, ...] | None = None,
) -> Iterator[GuardedDirectory]:
    """Hold a lexical directory and ancestors, then expose descriptor-bound child reads."""

    with _held_directory_paths(
        _component_paths(root, components),
        expected,
    ) as guard:
        yield guard


__all__ = (
    "DirectoryIdentity",
    "GuardCleanupError",
    "GuardedDirectory",
    "GuardedPublication",
    "held_directory_guard",
)
