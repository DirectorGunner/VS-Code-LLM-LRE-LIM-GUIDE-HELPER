"""Turn a request file path into a checked, loaded payload before any plan writer runs.

The service hands each `--input_json` path here; the writers keep their payload signatures. A creation reads
PLAN_INITIALIZE.json and TASKLIST.json beside it in the same call. Each file is loaded by the bounded strict JSON
loader and normalized under the leaf, as every `--input_json` body is.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from kaizen_components.db import read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, flag, word
from kaizen_components.paths import DATA_ROOT, WORK_ROOT, shown_error
from kaizen_components.plan_task_support import _plan_row
from kaizen_components.planning_support import load_payload, reject_unknown, required_id
from kaizen_components.savmi.input_translation import normalize_payload
from kaizen_components.plan_request_files import (
    initialize_command,
    resolve_request_file,
    sibling_file,
    unbound_allocations,
    used_name,
)
from kaizen_components.scope.work_initialization import PLAN_INITIALIZE, TASKLIST
from kaizen_components.workspace_allocation import WorkContainmentError, require_work_descendant


def _load(path: Path, leaf: Any) -> dict[str, Any]:
    return normalize_payload(leaf, load_payload(SimpleNamespace(payload_json=None, payload_json_file=str(path))))


def create_from_files(raw_path: str | None, leaf: Any, plan_type: str, *, permids: bool) -> dict[str, Any]:
    """Create a plan or research record from PLAN_INITIALIZE.json in an unbound allocation and TASKLIST.json beside it."""

    from kaizen_components.scope.plan_authoring import create_plan

    if raw_path is None:
        raise KaizenDenied(
            "DENIED_REQUEST_FILE_REQUIRED",
            {"unbound_allocations": read_retry(unbound_allocations),
             "required_action": word('runtime.scope.request.file_required',
                                     command_initialize=initialize_command(plan_type),
                                     flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    resolved = read_retry(lambda conn: resolve_request_file(conn, raw_path, PLAN_INITIALIZE, bound_to=None,
                                                            plan_type=plan_type))
    payload = _load(resolved.path, leaf)
    if "tasks" in payload:
        raise KaizenDenied(
            "DENIED_FIELD_UNKNOWN",
            {"field": "tasks", "path": f"{resolved.work_path}/{PLAN_INITIALIZE}",
             "required_action": word('runtime.scope.tasklist.in_plan_file')},
            exit_code=2,
        )
    tasklist_path = sibling_file(resolved, TASKLIST)
    shown = f"{resolved.work_path}/{TASKLIST}"
    if not tasklist_path.is_file():
        raise KaizenDenied(
            "DENIED_TASKLIST_MISSING",
            {"path": shown, "required_action": word('runtime.scope.tasklist.missing', path=shown)},
            exit_code=2,
        )
    tasklist = _load(tasklist_path, leaf)
    tasks = tasklist.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise KaizenDenied(
            "DENIED_TASKLIST_EMPTY",
            {"path": shown, "minimum_tasks": 1, "required_action": word('runtime.scope.tasklist.empty')},
            exit_code=2,
        )
    payload["tasks"] = tasks
    return create_plan(payload, plan_type, permids=permids, request=resolved)


PLAN_BIND = re.compile(r"PLAN_BIND_\d{14}\.json")
PLAN_REVISION = re.compile(r"PLAN_REVISION_\d{14}\.json")
TASKLIST_REVISION = re.compile(r"TASKLIST_REVISION_\d{14}\.json")


def _unbound(plan_id: str, plan_type: str | None) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_PLAN_UNBOUND",
        {"id": plan_id, "required_name": "PLAN_BIND_<yyyyMMddHHmmss>.json",
         "required_action": word('runtime.scope.request.plan_unbound',
                                 command_revise=command('scope', plan_type or 'plan', 'revise'))},
        exit_code=2,
    )


def _refuse_used(conn: Any, plan_id: str, resolved: Any, prefix: str, suffix: str = ".json") -> None:
    if used_name(conn, plan_id, resolved.path.name):
        next_name = f"{prefix}{datetime.now(timezone.utc):%Y%m%d%H%M%S}{suffix}"
        raise KaizenDenied(
            "DENIED_REQUEST_FILE_USED",
            {"file_name": resolved.path.name, "next_name": next_name,
             "required_action": word('runtime.scope.request.file_used', next_name=next_name)},
            exit_code=2,
        )


def _bind(plan_id: str, raw_path: str, leaf: Any, plan_type: str | None) -> dict[str, Any]:
    """Bind a record created before work_path existed to its folder once, from a PLAN_BIND file inside a work folder."""

    from kaizen_components.scope.work_binding import bind_work_path

    raw = Path(raw_path)
    try:
        path = require_work_descendant(raw if raw.is_absolute() else DATA_ROOT / raw, anchor=WORK_ROOT)
    except WorkContainmentError as error:
        raise KaizenDenied(
            "DENIED_REQUEST_PATH_OUTSIDE_WORK",
            {"path": raw_path, "message": shown_error(error),
             "required_action": word('runtime.scope.request.outside_work',
                                     command_initialize=initialize_command(plan_type or 'plan'))},
            exit_code=2,
        ) from error
    if os.path.normcase(os.path.abspath(path.parent.parent)) != os.path.normcase(os.path.abspath(WORK_ROOT)):
        raise KaizenDenied(
            "DENIED_REQUEST_PATH_OUTSIDE_WORK",
            {"path": raw_path,
             "required_action": word('runtime.scope.request.outside_work',
                                     command_initialize=initialize_command(plan_type or 'plan'))},
            exit_code=2,
        )
    payload = _load(path, leaf)
    reject_unknown(payload, ("expected_revision_id", "work_path"))
    expected = required_id(payload, "expected_revision_id")
    current = read_retry(lambda conn: _plan_row(conn, plan_id, plan_type))["current_revision_id"]
    if expected != current:
        raise KaizenDenied(
            "DENIED_STALE_REVISION",
            {"expected_revision_id": expected, "current_revision_id": current,
             "required_action": word('runtime.scope.planning.plan_stale',
                                     command_scope_plan_return=command('scope', 'plan', 'return'))},
            exit_code=2,
        )
    return bind_work_path(plan_id, payload.get("work_path"), plan_type=plan_type)


def revise_from_file(plan_id: str, raw_path: str, leaf: Any, plan_type: str | None, *,
                     permids: bool) -> dict[str, Any]:
    """Route a plan or research revision file by its name: PLAN_BIND binds an unbound record once, PLAN_REVISION
    revises the record, and TASKLIST_REVISION revises its task list."""

    from kaizen_components.scope.plan_authoring import revise_plan
    from kaizen_components.scope.tasklist_revision import revise_tasklist

    name = Path(raw_path).name
    stored = read_retry(lambda conn: _plan_row(conn, plan_id, plan_type))["work_path"]
    if PLAN_BIND.fullmatch(name):
        if stored is not None:
            raise KaizenDenied(
                "DENIED_WORK_PATH_SET",
                {"id": plan_id, "work_path": stored,
                 "required_action": word('runtime.scope.request.work_path_set', work_path=stored)},
                exit_code=2,
            )
        return _bind(plan_id, raw_path, leaf, plan_type)
    if stored is None:
        raise _unbound(plan_id, plan_type)
    tasklist = name.startswith("TASKLIST_REVISION_")
    pattern, prefix = (TASKLIST_REVISION, "TASKLIST_REVISION_") if tasklist else (PLAN_REVISION, "PLAN_REVISION_")

    def check(conn: Any) -> Any:
        resolved = resolve_request_file(conn, raw_path, pattern, bound_to=plan_id, plan_type=plan_type or "plan")
        _refuse_used(conn, plan_id, resolved, prefix)
        return resolved

    resolved = read_retry(check)
    payload = _load(resolved.path, leaf)
    if tasklist:
        return revise_tasklist(plan_id, payload, request=resolved)
    return revise_plan(plan_id, payload, plan_type, permids=permids, request=resolved)


TASK_REVISION = re.compile(r"TASK_REVISION_\d{14}\.json")
TASK_REVISION_BATCH = re.compile(r"TASK_REVISION_\d{14}\.jsonl")


def _file_required(form: str, work_path: str | None, **fields: Any) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_REQUEST_FILE_REQUIRED",
        {**fields, "required_name": form, "work_path": work_path,
         "required_action": word('runtime.scope.request.revision_file_required', form=form,
                                 work_path=work_path or "work/<folder name>", flag_input_json=flag('--input_json'))},
        exit_code=2,
    )


def revise_task_from_file(task_id: str, raw_path: str | None, leaf: Any) -> dict[str, Any]:
    """Revise one task from a TASK_REVISION file directly in its plan's work folder."""

    from kaizen_components.plan_task_support import _task_row
    from kaizen_components.scope.task_revision import revise_task

    def owner(conn: Any) -> tuple[str, str | None]:
        plan_id = _task_row(conn, task_id)["plan_id"]
        return plan_id, _plan_row(conn, plan_id)["work_path"]

    plan_id, work_path = read_retry(owner)
    form = "TASK_REVISION_<yyyyMMddHHmmss>.json"
    if raw_path is None:
        raise _file_required(form, work_path, id=task_id)
    if work_path is None:
        raise _unbound(plan_id, None)

    def check(conn: Any) -> Any:
        resolved = resolve_request_file(conn, raw_path, TASK_REVISION, bound_to=plan_id)
        _refuse_used(conn, plan_id, resolved, "TASK_REVISION_")
        return resolved

    resolved = read_retry(check)
    return revise_task(task_id, _load(resolved.path, leaf), request=resolved)


def revise_tasks_from_batch(options: dict, leaf: Any) -> dict[str, Any]:
    """Revise many tasks from one TASK_REVISION batch file directly in the work folder of the plan that holds every
    line's task. The file is checked as a single request file is, and the first line written records it as used, so a
    batch refused at its first line can be fixed and sent again under the same name."""

    from kaizen_components.plan_task_support import _task_row
    from kaizen_components.savmi.batch import run_batch
    from kaizen_components.scope.task_revision import revise_task

    held: dict[str, Any] = {}

    def before(requests: list[tuple[int, str, dict[str, Any], dict[str, Any]]]) -> None:
        def owners(conn: Any) -> list[tuple[str, str | None]]:
            plan_ids = sorted({_task_row(conn, task_id)["plan_id"] for _line, task_id, _payload, _authored in requests})
            return [(plan_id, _plan_row(conn, plan_id)["work_path"]) for plan_id in plan_ids]

        plans = read_retry(owners)
        if len(plans) > 1:
            names = [plan_id for plan_id, _work_path in plans]
            raise KaizenDenied("DENIED_BATCH_PLANS_MIXED", {"plans": names, "required_action": word(
                'runtime.scope.request.batch_plans', plans=", ".join(names))}, exit_code=2)
        plan_id, work_path = plans[0]
        if work_path is None:
            raise _unbound(plan_id, None)

        def check(conn: Any) -> Any:
            resolved = resolve_request_file(conn, options["--batch"], TASK_REVISION_BATCH, bound_to=plan_id)
            _refuse_used(conn, plan_id, resolved, "TASK_REVISION_", ".jsonl")
            return resolved

        held["request"] = read_retry(check)

    def apply(task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        answer = revise_task(task_id, payload, request=held.get("request"))
        held.pop("request", None)
        return answer

    return run_batch(leaf, options, apply, before=before)


TASK_CREATE = re.compile(r"TASK_CREATE_\d{14}\.json")


def create_task_from_file(raw_path: str | None, leaf: Any) -> dict[str, Any]:
    """Add one task from a TASK_CREATE file directly in the work folder of the plan the file names."""

    from kaizen_components.scope.task_creation import create_task

    form = "TASK_CREATE_<yyyyMMddHHmmss>.json"
    if raw_path is None:
        raise _file_required(form, None)
    raw = Path(raw_path)
    payload = _load(raw if raw.is_absolute() else DATA_ROOT / raw, leaf)
    plan_id = required_id(payload, "plan_id")
    if read_retry(lambda conn: _plan_row(conn, plan_id))["work_path"] is None:
        raise _unbound(plan_id, None)

    def check(conn: Any) -> Any:
        resolved = resolve_request_file(conn, raw_path, TASK_CREATE, bound_to=plan_id)
        _refuse_used(conn, plan_id, resolved, "TASK_CREATE_")
        return resolved

    resolved = read_retry(check)
    return create_task(payload, request=resolved)


__all__ = ["create_from_files", "create_task_from_file", "revise_from_file", "revise_task_from_file",
           "revise_tasks_from_batch"]
