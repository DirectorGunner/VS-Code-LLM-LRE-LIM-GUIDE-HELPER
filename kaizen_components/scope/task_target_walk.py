"""Refuse a task list whose targets cannot be right, before any plan write.

The walk reads the tasks in list order. A create target must not exist on disk or be created by an earlier task.
An edit, move, delete, read, or run target must exist on disk or be created by an earlier task, and not be moved
away or deleted by one. A move creates its destination and removes its target; a delete removes its target. A
query has no file to check, and a task with no action, created before the action columns existed, is skipped.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, NoReturn

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import word
from kaizen_components.paths import resolve_user_path

_MUST_EXIST = frozenset({"edit", "move", "delete", "read", "run"})


def _key(stored: str) -> str:
    return os.path.normcase(os.fspath(resolve_user_path(stored, require_file=False)))


def _refuse(code: str, spec: dict[str, Any], target: str) -> NoReturn:
    raise KaizenDenied(
        code,
        {"task_number": spec.get("task_number"), "title": spec.get("title"), "action": spec.get("action"),
         "target": target,
         "required_action": word('runtime.scope.tasklist.target', task_number=spec.get("task_number"), target=target)},
        exit_code=2,
    )


def walk_targets(task_specs: list[dict[str, Any]]) -> None:
    """Walk the task specs in order, their targets in stored form, and refuse the first target that cannot be right."""

    created: set[str] = set()
    removed: set[str] = set()
    for spec in task_specs:
        action = spec.get("action")
        if action is None or action == "query":
            continue
        target = spec["target"]
        key = _key(target)
        on_disk = Path(key).exists()
        if action == "create":
            if on_disk or key in created:
                _refuse("DENIED_TARGET_EXISTS", spec, target)
            created.add(key)
            continue
        if action in _MUST_EXIST and ((not on_disk and key not in created) or key in removed):
            _refuse("DENIED_TARGET_MISSING", spec, target)
        if action == "move":
            destination = _key(spec["destination"])
            created.add(destination)
            removed.discard(destination)
        if action in ("move", "delete"):
            removed.add(key)
            created.discard(key)


__all__ = ["walk_targets"]
