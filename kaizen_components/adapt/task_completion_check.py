"""The file check `adapt task complete` runs against a task's declared action before the task is written completed.

create requires the target to exist. edit requires it to exist with a hash other than file2edit_sha256, or only to
exist when no hash was taken because the file did not exist when the task was written. move requires the target gone
and the destination present with file2move_sha256, or only those two facts when no hash was taken. delete requires
the target gone once the recycle move has run. A run of a test module file under tests/ requires Kaizen's record of
that module's run since the task was created. A run of any other code file lint audits, kaizen.py aside, is a lint of
that file and requires its lint record: the file as it stands, checked since the task was created, with no finding.
read, query, any other run, and a task without an action pass unchecked.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.language_text import command, word
from kaizen_components.paths import ENGINE_ROOT, SOURCE_ROOT, resolve_user_path

_FILE_ACTIONS = ("create", "edit", "move", "delete")


def _unmet(task: dict[str, Any], found: str) -> KaizenDenied:
    fields = {"task_id": task["id"], "action": task["action"], "target": task["target"]}
    if task.get("destination"):
        fields["destination"] = task["destination"]
    return KaizenDenied("DENIED_TASK_ACTION_UNMET", {
        **fields, "found": found,
        "required_action": word('runtime.adapt.planning.task_action_unmet', task_id=task["id"],
                                action=task["action"], target=task["target"], found=found,
                                command_scope_task_revise=command('scope', 'task', 'revise'))}, exit_code=2)


def _resolve(stored: str) -> Path:
    return resolve_user_path(stored, require_file=False)


def _test_module(target: str) -> str | None:
    """The module a test file under tests/ runs as, records.test_x or test_x, or None for any other target."""

    path = _resolve(target)
    try:
        relative = path.relative_to(ENGINE_ROOT / "tests")
    except ValueError:
        return None
    if path.suffix != ".py" or not path.name.startswith("test_"):
        return None
    return ".".join(relative.with_suffix("").parts)


def _linted(path: Path) -> str | None:
    """The path a lint record keys a code file by, relative to the source root, or None for kaizen.py, which a run task
    names to run a command, and for any file lint does not audit."""

    from kaizen_components.code_classification import classify_file

    root = SOURCE_ROOT.resolve()
    if path == ENGINE_ROOT / "kaizen.py" or not path.is_file() or not classify_file(path, root).is_code:
        return None
    return path.relative_to(root).as_posix()


def _check_lint(task: dict[str, Any], conn: Any, path: Path, key: str) -> dict[str, Any]:
    """A lint of a code file completes only on its lint record, which a lint of a path or paths writes: the file's
    current hash, checked at or after the task was created, with no finding."""

    row = conn.execute("SELECT content_sha256, finding_count, checked_at FROM verification_code_lint_record WHERE path=?",
                       (key,)).fetchone()
    if row is None or row[2] < task["created_at"]:
        found = "unrecorded"
    elif row[0] != file_sha256(path):
        found = "changed"
    elif row[1]:
        found = "findings"
    else:
        return {"checked": "run", "target": task["target"], "lint": key, "checked_at": row[2]}
    raise KaizenDenied("DENIED_TASK_LINT_UNRECORDED", {
        "task_id": task["id"], "target": task["target"], "found": found,
        "checked_at": row[2] if row is not None else None, "finding_count": row[1] if row is not None else None,
        "task_created_at": task["created_at"],
        "required_action": word('runtime.adapt.planning.task_lint_unrecorded', task_id=task["id"], target=task["target"],
                                found=found, command_verify_audit_lint=f"kaizen.py {command('verify', 'audit', 'lint')}")},
        exit_code=2)


def _check_run(task: dict[str, Any], conn: Any) -> dict[str, Any]:
    """A run of a test module completes only on Kaizen's own record of that run: the module's test_timing row, which
    `verify test run` writes, measured at or after the task was created. A run of any other code file lint audits is a
    lint of it and completes only on its lint record. Kaizen keeps no record of other runs, so they pass as before."""

    answer: dict[str, Any] = {"checked": "run", "target": task.get("target")}
    module = _test_module(task["target"]) if task.get("target") else None
    if module is None:
        path = _resolve(task["target"]) if task.get("target") else None
        if path is None:
            return answer
        key = _linted(path)
        return answer if key is None else _check_lint(task, conn, path, key)
    row = conn.execute("SELECT measured_at FROM test_timing WHERE module=?", (module,)).fetchone()
    if row is None or row[0] < task["created_at"]:
        raise KaizenDenied("DENIED_TASK_RUN_UNRECORDED", {
            "task_id": task["id"], "target": task["target"], "module": module,
            "measured_at": row[0] if row is not None else None, "task_created_at": task["created_at"],
            "required_action": word('runtime.adapt.planning.task_run_unrecorded', task_id=task["id"], module=module,
                                    command_verify_test_run=f"kaizen.py {command('verify', 'test', 'run')}")},
            exit_code=2)
    return {**answer, "module": module, "measured_at": row[0]}


def check_completion(task: dict[str, Any], conn: Any) -> dict[str, Any]:
    """Check the task's declared action against the file system, or a test run against Kaizen's record of it, and
    answer what was checked."""

    action = task.get("action")
    if action == "run":
        return _check_run(task, conn)
    if action not in _FILE_ACTIONS:
        return {"checked": action, "target": task.get("target")}
    target = _resolve(task["target"])
    answer: dict[str, Any] = {"checked": action, "target": task["target"]}
    if action == "create":
        if not target.exists():
            raise _unmet(task, "missing")
        if target.is_file():
            answer["sha256"] = file_sha256(target)
    elif action == "edit":
        if not target.is_file():
            raise _unmet(task, "missing")
        digest = file_sha256(target)
        if task["file2edit_sha256"] is not None and digest == task["file2edit_sha256"]:
            raise _unmet(task, "unchanged")
        answer["sha256"] = digest
    elif action == "move":
        if target.exists():
            raise _unmet(task, "source_present")
        destination = _resolve(task["destination"])
        if not destination.exists():
            raise _unmet(task, "missing")
        if destination.is_file():
            digest = file_sha256(destination)
            if task["file2move_sha256"] is not None and digest != task["file2move_sha256"]:
                raise _unmet(task, "hash_mismatch")
            answer["sha256"] = digest
    elif target.exists():
        raise _unmet(task, "present")
    return answer


__all__ = ["check_completion"]
