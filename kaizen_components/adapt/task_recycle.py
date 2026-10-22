"""The recycle move a delete task's completion performs: the target goes into the plan folder's recycle/, never away.

One file: the stored target is resolved and refused when it is a link or junction, under the data root's db/ or
runtime/, or inside a recycle/ folder. Project invocations require the target inside the project or data root;
invocations selecting Kaizen also accept external declared targets. Its size, sha256, times, and
attributes are read, recycle/ is made when missing, and the file is named <task id>_<file name>. The log
<recycled name>.log.json is written first, beside the destination name, with the ten keys of LOG_KEYS in that order.
Then the file moves by one rename on one volume, or by copy, hash, and source removal across volumes. A move that
fails removes the log and changes nothing else. The source must be gone and the recycled file must carry the recorded
hash afterwards.

A folder: every file beneath it, at every level, is recycled one at a time by the same steps; a later file whose name
is taken gets _1, then _2, after the whole name. A folder beneath it that cannot be listed refuses the completion
before anything moves. A target folder that cannot itself be listed shows no file, so its removal decides it, which
the system grants only when it is empty. Before anything is removed, every listed file must have its recycled copy
with the recorded hash and the source tree must hold no file; then the emptied folders go, deepest first, and the
source folder last. A folder the system refuses to remove refuses the completion, and the moved files stay in
recycle/.

A rerun after an interrupted completion finds the target gone and this task's logs present and answers them, moving
nothing. Only a human empties recycle/.
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.db import now
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.language_text import command, word
from kaizen_components.paths import (
    DATA_ROOT, SOURCE_ROOT, named_join, path_in_root, resolve_user_path, stored_path,
)
from kaizen_components.project_selection import KAIZEN, SELECTION

NAME_LIMIT = 255
LOG_SUFFIX = ".log.json"
RECYCLE_FOLDER = "recycle"
# The stable log: every key always present, in this order, and never renamed or removed once built.
LOG_KEYS = ("original_path", "recycled_name", "sha256", "size_bytes", "created_at", "modified_at", "attributes",
            "moved_at", "task_id", "plan_id")


def _is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _unresolved(target: str) -> Path:
    """The target's path before links resolve, read the way resolve_user_path reads it."""

    return named_join(target)[1]


def _utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def _attributes(info: os.stat_result) -> int:
    """The platform's file attribute flags on Windows; elsewhere the permission bits of the mode."""

    flags = getattr(info, "st_file_attributes", None)
    return int(flags) if flags is not None else stat.S_IMODE(info.st_mode)


def _rerun_action(task: dict[str, Any], failed: str, moved: list[dict[str, Any]]) -> str:
    return word('runtime.adapt.planning.recycle_rerun', failed_path=failed, moved_count=len(moved),
                command_adapt_task_complete=command('adapt', 'task', 'complete'), task_id=task["id"])


def _failed(task: dict[str, Any], failed: Path, moved: list[dict[str, Any]]) -> KaizenDenied:
    shown = stored_path(failed)
    return KaizenDenied("DENIED_RECYCLE_FAILED", {
        "task_id": task["id"], "failed_path": shown, "moved": [entry["original_path"] for entry in moved],
        "required_action": _rerun_action(task, shown, moved)}, exit_code=1)


def _outside(task: dict[str, Any]) -> KaizenDenied:
    return KaizenDenied("DENIED_RECYCLE_TARGET_OUTSIDE", {
        "task_id": task["id"], "target": task["target"],
        "required_action": word('runtime.adapt.planning.recycle_outside')}, exit_code=2)


def _check_location(task: dict[str, Any], resolved: Path, recycle: Path) -> None:
    """Apply invocation scope while preserving root, data-store, and recycle guards."""

    roots = [root.resolve() for root in (SOURCE_ROOT, DATA_ROOT)]
    if resolved in roots or resolved == Path(resolved.anchor):
        raise _outside(task)
    if SELECTION.kind != KAIZEN and not any(path_in_root(root, resolved) for root in roots):
        raise _outside(task)
    data_root = DATA_ROOT.resolve()
    if any(path_in_root(data_root / folder, resolved) for folder in ("db", "runtime")):
        raise _outside(task)
    if any(part.casefold() == RECYCLE_FOLDER for part in resolved.parts) or path_in_root(resolved, recycle):
        raise _outside(task)


def _task_logs(recycle: Path, task_id: str) -> list[dict[str, Any]]:
    """Every log recycle/ holds for this task, in recycled name order."""

    if not recycle.is_dir():
        return []
    logs = []
    for path in sorted(recycle.glob(f"{task_id}_*{LOG_SUFFIX}")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("task_id") == task_id:
            logs.append(record)
    return logs


def _answer(recycle: Path, task_id: str) -> dict[str, Any]:
    return {"recycle_folder": stored_path(recycle),
            "recycled": [{"original_path": record["original_path"], "recycled_name": record["recycled_name"],
                          "log": record["recycled_name"] + LOG_SUFFIX} for record in _task_logs(recycle, task_id)]}


def _taken(recycle: Path, name: str) -> bool:
    return (recycle / name).exists() or (recycle / (name + LOG_SUFFIX)).exists()


def _recycled_name(task: dict[str, Any], recycle: Path, source: Path, *, suffixed: bool,
                   moved: list[dict[str, Any]]) -> str:
    base = f"{task['id']}_{source.name}"
    name, number = base, 0
    while _taken(recycle, name):
        if not suffixed:
            raise _failed(task, recycle / name, moved)
        number += 1
        name = f"{base}_{number}"
    longest = name + LOG_SUFFIX
    if len(longest) > NAME_LIMIT:
        raise KaizenDenied("DENIED_RECYCLE_NAME_LENGTH", {
            "task_id": task["id"], "name": longest,
            "required_action": word('runtime.adapt.planning.recycle_name_length', name=longest)}, exit_code=2)
    return name


def _cross_volume(error: OSError) -> bool:
    return error.errno == errno.EXDEV or getattr(error, "winerror", None) == 17


def _move_one(task: dict[str, Any], plan: dict[str, Any], source: Path, recycle: Path, name: str,
              moved: list[dict[str, Any]]) -> None:
    info = source.stat()
    digest = file_sha256(source)
    record: dict[str, Any] = dict(zip(LOG_KEYS, (
        stored_path(source), name, digest, info.st_size, _utc(getattr(info, "st_birthtime", info.st_ctime)),
        _utc(info.st_mtime), _attributes(info), now(), task["id"], plan["id"]), strict=True))
    destination, log_path = recycle / name, recycle / (name + LOG_SUFFIX)
    log_path.write_bytes((json_text(record, indent=2) + "\n").encode("utf-8"))
    try:
        try:
            os.replace(source, destination)
        except OSError as error:
            if not _cross_volume(error):
                raise
            shutil.copy2(source, destination)
            if file_sha256(destination) != digest:
                raise OSError(f"copy of {source.name} does not carry its hash") from error
            source.unlink()
    except OSError as error:
        # Held open by another process, or a copy that failed: the log goes and nothing else changes.
        if source.exists():
            destination.unlink(missing_ok=True)
        log_path.unlink(missing_ok=True)
        raise _failed(task, source, moved) from error
    if source.exists() or not destination.is_file() or file_sha256(destination) != digest:
        raise _failed(task, source, moved)
    moved.append(record)


def _folder_files(task: dict[str, Any], folder: Path) -> list[Path]:
    """Every file beneath the folder at every level, refusing the whole folder when anything in it is a link or
    when a folder beneath it cannot be listed, before anything moves."""

    def unlistable(error: OSError) -> None:
        if Path(error.filename) != folder:
            raise _failed(task, Path(error.filename), []) from error

    files = []
    for directory, folders, names in os.walk(folder, onerror=unlistable):
        for name in (*folders, *names):
            if _is_link(Path(directory) / name):
                raise _outside(task)
        files.extend(Path(directory) / name for name in names)
    return sorted(files, key=lambda path: path.relative_to(folder).as_posix())


def _remove_folder(task: dict[str, Any], folder: Path, moved: list[dict[str, Any]]) -> None:
    """Remove the emptied tree after confirming it holds no file, deepest folder first, the folder itself last."""

    for directory, _folders, names in os.walk(folder):
        if names:
            appeared = stored_path(Path(directory) / sorted(names)[0])
            raise KaizenDenied("DENIED_RECYCLE_FOLDER_CHANGED", {
                "task_id": task["id"], "path": appeared, "target": task["target"],
                "moved": [entry["original_path"] for entry in moved],
                "required_action": word('runtime.adapt.planning.recycle_folder_changed', path=appeared,
                                        target=task["target"],
                                        command_adapt_task_complete=command('adapt', 'task', 'complete'))},
                exit_code=1)
    for directory in sorted((path for path in folder.rglob("*") if path.is_dir()), key=lambda path: len(path.parts),
                            reverse=True):
        _remove_empty(task, directory, moved)
    _remove_empty(task, folder, moved)


def _remove_empty(task: dict[str, Any], directory: Path, moved: list[dict[str, Any]]) -> None:
    """Remove one emptied folder; one the system refuses, held, denied or not empty, refuses the completion."""

    try:
        directory.rmdir()
    except OSError as error:
        raise _failed(task, directory, moved) from error


def recycle_target(task: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """Move a delete task's target into the plan folder's recycle/ and answer every log this task has there."""

    if plan["work_path"] is None:
        raise KaizenDenied("DENIED_PLAN_UNBOUND", {
            "plan_id": plan["id"], "task_id": task["id"],
            "required_action": word('runtime.adapt.planning.plan_unbound')}, exit_code=2)
    recycle = DATA_ROOT / plan["work_path"] / RECYCLE_FOLDER
    resolved = resolve_user_path(task["target"], require_file=False)
    if _is_link(_unresolved(task["target"])):
        raise _outside(task)
    _check_location(task, resolved, recycle.resolve())
    if not resolved.exists():
        if _task_logs(recycle, task["id"]):
            return _answer(recycle, task["id"])
        raise KaizenDenied("DENIED_RECYCLE_TARGET_MISSING", {
            "task_id": task["id"], "target": task["target"],
            "required_action": word('runtime.adapt.planning.recycle_missing', target=task["target"],
                                    task_id=task["id"])}, exit_code=2)
    moved: list[dict[str, Any]] = []
    if resolved.is_dir():
        files = _folder_files(task, resolved)
        recycle.mkdir(parents=True, exist_ok=True)
        for source in files:
            _move_one(task, plan, source, recycle, _recycled_name(task, recycle, source, suffixed=True, moved=moved),
                      moved)
        for record in moved:
            copy = recycle / record["recycled_name"]
            if not copy.is_file() or file_sha256(copy) != record["sha256"]:
                raise _failed(task, copy, moved)
        _remove_folder(task, resolved, moved)
    else:
        recycle.mkdir(parents=True, exist_ok=True)
        _move_one(task, plan, resolved, recycle, _recycled_name(task, recycle, resolved, suffixed=False, moved=moved),
                  moved)
    return _answer(recycle, task["id"])


__all__ = ["LOG_KEYS", "recycle_target"]
