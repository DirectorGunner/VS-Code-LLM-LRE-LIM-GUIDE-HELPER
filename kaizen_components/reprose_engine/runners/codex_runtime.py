"""Own, create, quarantine, and remove one private Codex runtime."""

from __future__ import annotations

import os
import re
import shutil
import stat
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_publication_guard import (
    DirectoryIdentity,
    GuardedDirectory,
    held_directory_guard,
)

if os.name == "nt":
    from codex_windows_cleanup import delete_owned_child
if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.contained_io import FileStat


_RUNTIME_NAME = re.compile(r"[0-9a-f]{32}")
_QUARANTINE_NAME = re.compile(r"\.cleanup-[0-9a-f]{32}-[0-9a-f]{32}")
_CONTROL_FLOW = (KeyboardInterrupt, SystemExit)


class CodexRuntimeCleanupError(RuntimeError):
    """Retain the runner and owned identity so cleanup can be retried safely."""

    retryable = True

    def __init__(
        self,
        runner: Any,
        target: Path,
        identity: DirectoryIdentity | None,
        reason: str,
    ) -> None:
        super().__init__(f"private Codex runtime cleanup failed for {target}: {reason}")
        self.runner = runner
        self.target = target
        self.identity = identity
        self.scratch_identity = getattr(runner, "runtime_scratch_identity", None)
        self.parent_identity = getattr(runner, "runtime_parent_identity", None)
        self.home_identity = getattr(runner, "runtime_home_identity", None)
        self.temp_identity = getattr(runner, "runtime_temp_identity", None)
        self.acquisition_started = getattr(
            runner,
            "runtime_creation_started",
            False,
        )
        self.absence_unproved = getattr(runner, "runtime_absence_unproved", False)

    def retry_cleanup(self) -> None:
        remove_private_runtime(self.runner)


def _set_runtime_paths(runner: Any, runtime: Path) -> None:
    runner.runtime_root = runtime
    runner.runtime_home = runtime / "home"
    runner.runtime_temp = runtime / "tmp"


def _clear_runtime(runner: Any) -> None:
    runner.runtime_root = None
    runner.runtime_home = None
    runner.runtime_temp = None
    runner.runtime_identity = None
    runner.runtime_scratch_identity = None
    runner.runtime_parent_identity = None
    runner.runtime_home_identity = None
    runner.runtime_temp_identity = None
    runner.runtime_creation_started = False
    runner.runtime_absence_unproved = False


def _redirected(info: FileStat) -> bool:
    return bool(
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _matches_identity(info: FileStat, expected: DirectoryIdentity) -> bool:
    generation = (
        getattr(info, "st_birthtime_ns", 0)
        if expected.platform == "windows"
        else getattr(info, "st_ctime_ns", 0)
    )
    return bool(
        stat.S_ISDIR(info.st_mode)
        and not _redirected(info)
        and int(info.st_dev) == expected.device
        and int(info.st_ino) == expected.inode
        and int(generation) == expected.generation
    )


def _same_directory_object(info: FileStat, expected: DirectoryIdentity) -> bool:
    return bool(
        stat.S_ISDIR(info.st_mode)
        and not _redirected(info)
        and int(info.st_dev) == expected.device
        and int(info.st_ino) == expected.inode
    )


def _same_persisted_object(info: FileStat, expected: DirectoryIdentity) -> bool:
    if not _same_directory_object(info, expected):
        return False
    return bool(
        expected.platform == "posix"
        or getattr(info, "st_birthtime_ns", 0) == expected.generation
    )


def _same_persisted_identity(
    current: DirectoryIdentity,
    expected: DirectoryIdentity,
) -> bool:
    return bool(
        current.platform == expected.platform
        and current.device == expected.device
        and current.inode == expected.inode
        and (
            expected.platform == "posix"
            or current.generation == expected.generation
        )
    )


def _require_persisted_identity(
    current: DirectoryIdentity,
    expected: DirectoryIdentity | None,
    label: str,
) -> None:
    if expected is None or not _same_persisted_identity(current, expected):
        raise ControllerError(f"private runtime {label} directory was replaced")


def _identity_from_stat(info: FileStat, platform: str) -> DirectoryIdentity:
    if platform not in {"posix", "windows"} or not stat.S_ISDIR(info.st_mode):
        raise ControllerError("private runtime ownership evidence is not a directory")
    if _redirected(info):
        raise ControllerError("private runtime ownership evidence is redirected")
    generation = (
        getattr(info, "st_birthtime_ns", 0)
        if platform == "windows"
        else getattr(info, "st_ctime_ns", 0)
    )
    return DirectoryIdentity(
        platform,
        int(info.st_dev),
        int(info.st_ino),
        int(generation),
    )


def _refresh_held_identity(directory: GuardedDirectory) -> DirectoryIdentity:
    """Refresh a mutable POSIX generation through the still-held directory."""

    expected = directory.identities[-1]
    if expected.platform == "windows":
        if directory._windows_handle is None:
            raise ControllerError("private runtime Windows directory is not held")
        return expected
    if expected.platform != "posix" or directory._directory_fd is None:
        raise ControllerError("private runtime POSIX directory is not held")
    found = os.fstat(directory._directory_fd)
    if not _same_directory_object(found, expected):
        raise ControllerError("held private runtime directory identity changed")
    return DirectoryIdentity(
        "posix",
        int(found.st_dev),
        int(found.st_ino),
        int(found.st_ctime_ns),
    )


def _identity_after_rename(
    info: FileStat,
    expected: DirectoryIdentity,
) -> DirectoryIdentity:
    if not _same_directory_object(info, expected):
        raise ControllerError("quarantined path does not name the owned runtime")
    return _identity_from_stat(info, expected.platform)


def _valid_runtime_target(parent: Path, target: Path) -> bool:
    return bool(
        target.parent == parent
        and (
            _RUNTIME_NAME.fullmatch(target.name)
            or _QUARANTINE_NAME.fullmatch(target.name)
        )
    )


def _rename_child(parent: GuardedDirectory, source: str, target: str) -> None:
    if parent._directory_fd is not None and os.rename in os.supports_dir_fd:
        os.rename(
            source,
            target,
            src_dir_fd=parent._directory_fd,
            dst_dir_fd=parent._directory_fd,
        )
        return
    os.rename(parent.path / source, parent.path / target)


def _remove_tree(parent: GuardedDirectory, name: str) -> None:
    if parent._directory_fd is not None:
        shutil.rmtree(name, dir_fd=parent._directory_fd)
        return
    shutil.rmtree(parent.path / name)


def _remove_owned_tree(
    runner: Any,
    parent: GuardedDirectory,
    target: Path,
) -> None:
    identity = runner.runtime_identity
    if identity is None:
        raise ControllerError("private runtime ownership identity is unavailable")
    expected = parent.entry_stat(target.name)
    if not _same_persisted_object(expected, identity):
        raise ControllerError("private runtime changed before recursive cleanup")
    if parent._windows_handle is not None:
        delete_owned_child(parent._windows_handle, target.name, expected)
        return
    with parent.subdirectory(target.name, expected) as held:
        current = held.revalidated_identity()
        if not _same_persisted_identity(current, identity):
            raise ControllerError("private runtime changed before recursive cleanup")
        runner.runtime_identity = current
        try:
            _remove_tree(parent, target.name)
            descriptor = held._directory_fd
            assert descriptor is not None  # a POSIX guard holds its directory descriptor
            deletion = os.fstat(descriptor)
            if getattr(deletion, "st_nlink", 1) != 0:
                raise ControllerError("owned runtime deletion was not proved")
        except BaseException as removal:
            try:
                current = _refresh_held_identity(held)
                remaining = parent.entry_stat(target.name)
                if _same_directory_object(remaining, current):
                    runner.runtime_identity = _identity_after_rename(
                        remaining,
                        current,
                    )
            except FileNotFoundError:
                pass
            except BaseException as refresh:
                removal.add_note(f"runtime ownership refresh failed: {shown_error(refresh)}")
            raise


def _locate_after_rename(
    parent: GuardedDirectory,
    candidates: tuple[Path, Path],
    identity: DirectoryIdentity,
) -> tuple[Path, DirectoryIdentity] | None:
    matched: list[tuple[Path, DirectoryIdentity]] = []
    for candidate in candidates:
        try:
            found = parent.entry_stat(candidate.name)
        except FileNotFoundError:
            continue
        if _same_directory_object(found, identity):
            matched.append((candidate, _identity_after_rename(found, identity)))
    return matched[0] if len(matched) == 1 else None


def _ensure_runtime_child(
    runner: Any,
    owned: GuardedDirectory,
    name: str,
) -> DirectoryIdentity:
    try:
        with owned.ensure_subdirectory(name) as child:
            child_identity = child.revalidated_identity()
    except BaseException as creation:
        try:
            runner.runtime_identity = _refresh_held_identity(owned)
        except BaseException as refresh:
            creation.add_note(f"runtime identity refresh also failed: {shown_error(refresh)}")
        raise
    runner.runtime_identity = _refresh_held_identity(owned)
    return child_identity


def _capture_acquired_runtime(
    runner: Any,
    parent: GuardedDirectory,
    target: Path,
) -> None:
    try:
        found = parent.entry_stat(target.name)
    except FileNotFoundError:
        return
    parent_identity = runner.runtime_parent_identity
    if parent_identity is None:
        raise ControllerError("private runtime parent identity is unavailable")
    runner.runtime_identity = _identity_from_stat(found, parent_identity.platform)


def create_private_runtime(runner: Any) -> None:
    """Create a held runtime after recording ownership of its lexical target."""

    scratch = Path(runner.scratch).resolve(strict=True)
    runtime = scratch / "codex-runtime" / uuid4().hex
    _set_runtime_paths(runner, runtime)
    runner.runtime_identity = None
    runner.runtime_scratch_identity = None
    runner.runtime_parent_identity = None
    runner.runtime_home_identity = None
    runner.runtime_temp_identity = None
    runner.runtime_creation_started = False
    runner.runtime_absence_unproved = False
    try:
        scratch_evidence = scratch.lstat()
        with held_directory_guard(scratch, ()) as scratch_guard:
            if not scratch_guard.matches_stat(scratch_evidence):
                raise ControllerError("private runtime scratch changed before creation")
            with scratch_guard.ensure_subdirectory("codex-runtime") as parent:
                runner.runtime_scratch_identity = scratch_guard.revalidated_identity()
                runner.runtime_parent_identity = parent.revalidated_identity()
                runner.runtime_creation_started = True
                try:
                    with parent.ensure_subdirectory(runtime.name) as owned:
                        runner.runtime_identity = _refresh_held_identity(owned)
                        runner.runtime_home_identity = _ensure_runtime_child(
                            runner,
                            owned,
                            "home",
                        )
                        runner.runtime_temp_identity = _ensure_runtime_child(
                            runner,
                            owned,
                            "tmp",
                        )
                        runner.runtime_scratch_identity = (
                            scratch_guard.revalidated_identity()
                        )
                        runner.runtime_parent_identity = parent.revalidated_identity()
                        runner.runtime_identity = owned.revalidated_identity()
                except BaseException as acquisition:
                    try:
                        _capture_acquired_runtime(runner, parent, runtime)
                    except BaseException as evidence:
                        acquisition.add_note(
                            f"runtime acquisition evidence failed: {shown_error(evidence)}"
                        )
                    raise
    except _CONTROL_FLOW as interruption:
        cleanup_private_runtime_after_interrupt(runner, interruption)
        raise
    except BaseException as creation:
        try:
            remove_private_runtime(runner)
        except CodexRuntimeCleanupError as cleanup:
            cleanup.add_note(f"runtime creation also failed: {shown_error(creation)}")
            raise cleanup from creation
        raise


def _remove_owned_runtime(runner: Any, scratch: Path, target: Path) -> None:
    parent_path = scratch / "codex-runtime"
    if not _valid_runtime_target(parent_path, target):
        raise ControllerError("private runtime is not a lexical direct child")
    identity = runner.runtime_identity
    scratch_identity = runner.runtime_scratch_identity
    parent_identity = runner.runtime_parent_identity
    with held_directory_guard(scratch, ()) as scratch_guard:
        _require_persisted_identity(
            scratch_guard.revalidated_identity(),
            scratch_identity,
            "scratch",
        )
        try:
            parent_evidence = scratch_guard.entry_stat("codex-runtime")
        except FileNotFoundError as exc:
            raise ControllerError("private runtime parent directory is absent") from exc
        with scratch_guard.subdirectory(
            "codex-runtime",
            parent_evidence,
        ) as parent:
            current_parent = parent.revalidated_identity()
            _require_persisted_identity(
                current_parent,
                parent_identity,
                "parent",
            )
            try:
                found = parent.entry_stat(target.name)
            except FileNotFoundError:
                if identity is None and not runner.runtime_absence_unproved:
                    _clear_runtime(runner)
                    return
                raise ControllerError("owned runtime absence is unproved")
            if identity is None:
                identity = _identity_from_stat(found, current_parent.platform)
            elif not _same_persisted_object(found, identity):
                raise ControllerError(
                    "private runtime path no longer names its owned directory"
                )
            with parent.subdirectory(target.name, found) as held:
                current = held.revalidated_identity()
                if not _same_persisted_identity(current, identity):
                    raise ControllerError(
                        "private runtime path no longer names its owned directory"
                    )
            identity = current
            runner.runtime_identity = identity
            if (
                parent._windows_handle is None
                and not _QUARANTINE_NAME.fullmatch(target.name)
            ):
                runner.runtime_absence_unproved = True
                quarantine = parent_path / f".cleanup-{target.name}-{uuid4().hex}"
                try:
                    _rename_child(parent, target.name, quarantine.name)
                except BaseException as rename:
                    try:
                        located = _locate_after_rename(parent, (target, quarantine), identity)
                        if located is not None:
                            _set_runtime_paths(runner, located[0])
                            runner.runtime_identity = located[1]
                    except BaseException as locate:
                        if isinstance(locate, _CONTROL_FLOW) and not isinstance(rename, _CONTROL_FLOW):
                            locate.add_note(f"runtime rename also failed: {shown_error(rename)}")
                            raise
                        rename.add_note(f"runtime location recovery also failed: {shown_error(locate)}")
                    raise
                _set_runtime_paths(runner, quarantine)
                target = quarantine
                try:
                    moved = parent.entry_stat(target.name)
                except FileNotFoundError as exc:
                    raise ControllerError(
                        "quarantined private runtime disappeared"
                    ) from exc
                identity = _identity_after_rename(moved, identity)
                runner.runtime_identity = identity
            runner.runtime_absence_unproved = True
            _remove_owned_tree(runner, parent, target)
            runner.runtime_absence_unproved = False
            _clear_runtime(runner)
        try:
            if scratch_guard._directory_fd is not None:
                os.rmdir("codex-runtime", dir_fd=scratch_guard._directory_fd)
            else:
                parent_path.rmdir()
        except OSError:
            pass


def remove_private_runtime(runner: Any) -> None:
    """Quarantine and remove only the retained lexical runtime identity."""

    target = runner.runtime_root
    if target is None:
        return
    if not runner.runtime_creation_started:
        _clear_runtime(runner)
        return
    identity = runner.runtime_identity
    try:
        scratch = Path(runner.scratch).resolve(strict=True)
        _remove_owned_runtime(runner, scratch, Path(target))
    except _CONTROL_FLOW as interruption:
        owner = CodexRuntimeCleanupError(
            runner,
            Path(runner.runtime_root or target),
            runner.runtime_identity or identity,
            f"cleanup interrupted: {shown_error(interruption)}",
        )
        interruption.add_note(str(owner))
        setattr(interruption, "runtime_cleanup_owner", owner)
        raise
    except CodexRuntimeCleanupError:
        raise
    except BaseException as exc:
        raise CodexRuntimeCleanupError(
            runner,
            Path(runner.runtime_root or target),
            runner.runtime_identity or identity,
            shown_error(exc),
        ) from exc


def cleanup_private_runtime_after_interrupt(
    runner: Any,
    interruption: KeyboardInterrupt | SystemExit,
) -> None:
    """Attempt cleanup without replacing the caller's control-flow interruption."""

    original_target = runner.runtime_root
    try:
        remove_private_runtime(runner)
    except BaseException as cleanup:
        owner = getattr(cleanup, "runtime_cleanup_owner", None)
        if not isinstance(owner, CodexRuntimeCleanupError):
            if isinstance(cleanup, CodexRuntimeCleanupError):
                owner = cleanup
            else:
                retained_target = runner.runtime_root or original_target
                if retained_target is None:
                    interruption.add_note(
                        f"private runtime cleanup was interrupted: {shown_error(cleanup)}"
                    )
                    return
                target = Path(retained_target)
                owner = CodexRuntimeCleanupError(
                    runner,
                    target,
                    runner.runtime_identity,
                    shown_error(cleanup),
                )
        interruption.add_note(f"private runtime cleanup did not complete: {shown_error(cleanup)}")
        setattr(interruption, "runtime_cleanup_owner", owner)


__all__ = (
    "CodexRuntimeCleanupError",
    "cleanup_private_runtime_after_interrupt",
    "create_private_runtime",
    "remove_private_runtime",
)
