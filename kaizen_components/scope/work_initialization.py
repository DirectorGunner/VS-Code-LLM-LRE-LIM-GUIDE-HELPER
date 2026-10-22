"""Allocate a plan's work folder and record its allocation.

`scope plan create --initialize <words>` and `scope research create --initialize <words>` land here. The
folder is work/<yyyyMMddHHmm>_<words>/ beneath the project data root, and its work_allocation row holds the
folder as work/<folder name>. An allocation is unbound while no plans row holds its work_path; the plan created
from the folder's PLAN_INITIALIZE.json and TASKLIST.json binds it.
"""
from __future__ import annotations

from typing import Any

from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, flag, word
from kaizen_components.paths import DATA_ROOT, WORK_ROOT, ensure_data_dirs, relative_posix, shown_error
from kaizen_components.planning_support import creator_provenance
from kaizen_components.workspace_allocation import (
    MAX_SUBJECT_LENGTH,
    SUBJECT_PATTERN,
    allocate_work_directory,
    validate_subject,
)

PLAN_INITIALIZE = "PLAN_INITIALIZE.json"
TASKLIST = "TASKLIST.json"


def initialize_work(words: str, plan_type: str) -> dict[str, Any]:
    """Allocate work/<yyyyMMddHHmm>_<words>/, record it, and answer the two file paths to write."""

    try:
        validate_subject(words)
    except ValueError as error:
        raise KaizenDenied(
            "DENIED_WORK_WORDS_INVALID",
            {"words": words, "grammar": SUBJECT_PATTERN.pattern, "limit": MAX_SUBJECT_LENGTH,
             "message": shown_error(error),
             "required_action": word('runtime.scope.initialize.words', limit=MAX_SUBJECT_LENGTH,
                                     command_create=command('scope', plan_type, 'create'),
                                     flag_initialize=flag('--initialize'))},
            exit_code=2,
        ) from error
    if not WORK_ROOT.is_dir():
        ensure_data_dirs()
    allocation = allocate_work_directory(WORK_ROOT, words)
    work_path = relative_posix(DATA_ROOT, allocation.path)
    allocation_id, created_at = new_id("wa"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO work_allocation (id,work_path,words,created_at,model_execution_id,machine_id_hash,"
            "creator_kind) VALUES (?,?,?,?,?,?,?)",
            (allocation_id, work_path, words, created_at, provenance["model_execution_id"],
             provenance["machine_id_hash"], provenance["creator_kind"]),
        )

    try:
        write_tx(operation)
    except BaseException:
        # The folder is new and empty; removing it keeps folder and row in agreement.
        allocation.path.rmdir()
        raise
    plan_initialize_path = f"{work_path}/{PLAN_INITIALIZE}"
    return {
        "status": "OK",
        "work_path": work_path,
        "allocation_id": allocation_id,
        "plan_initialize_path": plan_initialize_path,
        "tasklist_path": f"{work_path}/{TASKLIST}",
        "next_command": f"kaizen.py {command('scope', plan_type, 'create')} {flag('--input_json')} "
                        f"{plan_initialize_path}",
    }


__all__ = ["PLAN_INITIALIZE", "TASKLIST", "initialize_work"]
