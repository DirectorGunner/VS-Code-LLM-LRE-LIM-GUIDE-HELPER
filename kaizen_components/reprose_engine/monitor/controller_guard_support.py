"""Shared identity and fail-closed cleanup support for held directory guards."""

from __future__ import annotations

from kaizen_components.message_display import Message, capture as owned_capture, exception as display_exception

import os
from dataclasses import dataclass
from pathlib import Path
import stat
from typing import Any, Callable, Mapping, Sequence

from .contained_io import absolute_guard_paths
from .controller_bounds import ControllerError


@dataclass(frozen=True, slots=True)
class DirectoryIdentity:
    """A platform-stable identity for one directory object."""

    platform: str
    device: int
    inode: int
    generation: int


class GuardCleanupError(ControllerError):
    """Report ambiguous native close outcomes that must never be retried."""

    retryable = False
    written = False
    cleanup_unproven = True

    def retry_cleanup(self) -> None:
        """Refuse reuse of native identifiers after an ambiguous close result."""

        raise display_exception(ControllerError, 'guard.cleanup.not_retryable')


def component_paths(root: Path, components: tuple[str, ...]) -> tuple[Path, ...]:
    """Validate immediate names and expand a directory component chain."""

    paths = [Path(root)]
    for component in components:
        if not component or component in {".", ".."} or "/" in component or "\\" in component:
            raise display_exception(ControllerError, 'guard.directory.component')
        paths.append(paths[-1] / component)
    return tuple(paths)


def posix_identity(info: os.stat_result) -> DirectoryIdentity:
    """Return strict POSIX admission identity including mutable change time."""

    if not stat.S_ISDIR(info.st_mode):
        raise display_exception(ControllerError, 'guard.directory.handle_type')
    return DirectoryIdentity("posix", int(info.st_dev), int(info.st_ino), int(info.st_ctime_ns))


def posix_flags() -> int:
    """Return the complete no-follow flag set required for a directory guard."""

    required = ("O_CLOEXEC", "O_DIRECTORY", "O_NOFOLLOW")
    if any(not hasattr(os, name) for name in required):
        raise display_exception(ControllerError, 'guard.directory.platform_nofollow')
    return os.O_RDONLY | getattr(os, "O_CLOEXEC") | getattr(os, "O_DIRECTORY") | getattr(os, "O_NOFOLLOW")


def guard_paths(paths: Sequence[Path]) -> tuple[Path, ...]:
    """Return the absolute lexical chain needed to acquire target paths safely."""

    return absolute_guard_paths(tuple(paths))


def close_native_handles(
    handles: Sequence[int],
    closer: Callable[[int], None],
    *,
    label: str | Message,
    primary: BaseException | None = None,
) -> None:
    """Attempt every close once and surface ambiguous outcomes as nonretryable."""

    failures: list[tuple[int, BaseException]] = []
    for handle in reversed(tuple(handles)):
        try:
            closer(handle)
        except BaseException as error:  # noqa: BLE001 - finish the bounded close pass
            failures.append((handle, error))
    if not failures:
        return
    error = display_exception(GuardCleanupError, 'guard.cleanup.unproven', label=owned_capture(label))
    for handle, failure in failures:
        error.add_note(f"handle {handle}: {type(failure).__name__}: {failure}")
    if primary is not None:
        error.add_note(f"operation also failed: {type(primary).__name__}: {primary}")
        raise error from primary
    raise error


def revalidate_held_paths(
    paths: Sequence[Path],
    handles: Mapping[Path, int],
    held_stats: Mapping[Path, Any],
    *,
    windows_match: Callable[[Any, os.stat_result], bool] | None = None,
) -> None:
    """Prove every lexical path still names its corresponding held directory."""

    for path in paths:
        try:
            current = path.lstat()
            held = held_stats[path] if windows_match else os.fstat(handles[path])
        except (KeyError, OSError) as error:
            raise display_exception(ControllerError, 'guard.directory.revalidate_path', error=owned_capture(error)) from error
        matched = windows_match(held, current) if windows_match else (
            stat.S_ISDIR(current.st_mode)
            and not stat.S_ISLNK(current.st_mode)
            and os.path.samestat(current, held)
        )
        if not matched:
            raise display_exception(ControllerError, 'guard.directory.path_changed')


__all__ = (
    "DirectoryIdentity",
    "GuardCleanupError",
    "close_native_handles",
    "component_paths",
    "guard_paths",
    "posix_flags",
    "posix_identity",
    "revalidate_held_paths",
)
