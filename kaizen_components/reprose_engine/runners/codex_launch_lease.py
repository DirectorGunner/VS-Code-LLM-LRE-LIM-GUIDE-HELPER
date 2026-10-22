"""Hold and revalidate the complete private Codex runtime during one provider call."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_publication_guard import (
    DirectoryIdentity,
    GuardedDirectory,
    held_directory_guard,
)


def _same_owned(current: DirectoryIdentity, expected: DirectoryIdentity | None) -> bool:
    return bool(
        expected is not None
        and current.platform == expected.platform
        and current.device == expected.device
        and current.inode == expected.inode
        and (
            expected.platform == "posix"
            or current.generation == expected.generation
        )
    )


def _require_owned(
    directory: GuardedDirectory,
    expected: DirectoryIdentity | None,
    label: str,
) -> DirectoryIdentity:
    current = directory.revalidated_identity()
    if not _same_owned(current, expected):
        raise ControllerError(f"private Codex {label} directory was replaced")
    return current


def _revalidate_launch_chain(
    runner: Any,
    scratch: GuardedDirectory,
    parent: GuardedDirectory,
    runtime: GuardedDirectory,
    home: GuardedDirectory,
    temporary: GuardedDirectory,
) -> None:
    _require_owned(scratch, runner.runtime_scratch_identity, "scratch")
    _require_owned(parent, runner.runtime_parent_identity, "runtime parent")
    runner.runtime_identity = _require_owned(
        runtime,
        runner.runtime_identity,
        "runtime",
    )
    runner.runtime_home_identity = _require_owned(
        home,
        runner.runtime_home_identity,
        "home",
    )
    runner.runtime_temp_identity = _require_owned(
        temporary,
        runner.runtime_temp_identity,
        "temporary",
    )


@contextmanager
def held_runtime_launch_lease(runner: Any) -> Iterator[GuardedDirectory]:
    """Hold every runtime directory across provider admission and execution."""

    scratch_path = Path(runner.scratch).resolve(strict=True)
    runtime_path = Path(runner.runtime_root)
    if (
        runtime_path.parent != scratch_path / "codex-runtime"
        or runner.runtime_home != runtime_path / "home"
        or runner.runtime_temp != runtime_path / "tmp"
    ):
        raise ControllerError("private Codex runtime launch paths are invalid")
    with held_directory_guard(scratch_path, ()) as scratch:
        parent_info = scratch.entry_stat("codex-runtime")
        with scratch.subdirectory("codex-runtime", parent_info) as parent:
            runtime_info = parent.entry_stat(runtime_path.name)
            with parent.subdirectory(runtime_path.name, runtime_info) as runtime:
                home_info = runtime.entry_stat("home")
                with runtime.subdirectory("home", home_info) as home:
                    temp_info = runtime.entry_stat("tmp")
                    with runtime.subdirectory("tmp", temp_info) as temporary:
                        _revalidate_launch_chain(
                            runner,
                            scratch,
                            parent,
                            runtime,
                            home,
                            temporary,
                        )
                        try:
                            yield temporary
                        except BaseException as primary:
                            try:
                                _revalidate_launch_chain(
                                    runner,
                                    scratch,
                                    parent,
                                    runtime,
                                    home,
                                    temporary,
                                )
                            except BaseException as validation:
                                primary.add_note(
                                    f"private Codex launch lease failed: {shown_error(validation)}"
                                )
                            raise
                        _revalidate_launch_chain(
                            runner,
                            scratch,
                            parent,
                            runtime,
                            home,
                            temporary,
                        )


__all__ = ("held_runtime_launch_lease",)
