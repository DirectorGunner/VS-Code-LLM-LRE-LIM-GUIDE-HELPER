"""Bind a plan or research record created before work_path existed to its work folder, once.

work_path sits outside the hashed revision content, so the binding writes no revision: it sets the head row's
work_path and records an allocation for the folder when none exists. Several older records may share one folder,
so the one-plan-per-folder check of creation does not apply here.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import word
from kaizen_components.paths import WORK_ROOT
from kaizen_components.plan_task_support import _plan_row
from kaizen_components.planning_support import creator_provenance

_STAMPED_FOLDER = re.compile(r"\d{12}_(?P<words>.+)")


def _folder_words(work_path: Any) -> str:
    """The words of work/<yyyyMMddHHmm>_<words> naming an existing folder directly under the work root."""

    parts = PurePosixPath(work_path).parts if isinstance(work_path, str) else ()
    folder = parts[1] if len(parts) == 2 and parts[0] == "work" else ""
    match = _STAMPED_FOLDER.fullmatch(folder)
    if match is None or not (WORK_ROOT / folder).is_dir():
        raise KaizenDenied(
            "DENIED_WORK_PATH_INVALID",
            {"work_path": work_path, "required_action": word('runtime.scope.request.work_path_invalid')},
            exit_code=2,
        )
    return match["words"]


def bind_work_path(plan_id: str, work_path: object, *, plan_type: str | None = None) -> dict[str, Any]:
    """Set the record's work_path once and record the folder's allocation when no row holds it."""

    created_at = now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        plan = _plan_row(conn, plan_id, plan_type)
        if plan["work_path"] is not None:
            raise KaizenDenied(
                "DENIED_WORK_PATH_SET",
                {"id": plan_id, "work_path": plan["work_path"],
                 "required_action": word('runtime.scope.request.work_path_set', work_path=plan["work_path"])},
                exit_code=2,
            )
        words = _folder_words(work_path)
        allocation = conn.execute("SELECT id FROM work_allocation WHERE work_path=?", (work_path,)).fetchone()
        if allocation is None:
            allocation_id = new_id("wa")
            conn.execute(
                "INSERT INTO work_allocation (id,work_path,words,created_at,model_execution_id,machine_id_hash,"
                "creator_kind) VALUES (?,?,?,?,?,?,?)",
                (allocation_id, work_path, words, created_at, provenance["model_execution_id"],
                 provenance["machine_id_hash"], provenance["creator_kind"]),
            )
        else:
            allocation_id = allocation[0]
        conn.execute("UPDATE plans SET work_path=?,updated_at=? WHERE id=? AND work_path IS NULL",
                     (work_path, created_at, plan_id))
        return {"status": "OK", "id": plan_id, "revision_id": plan["current_revision_id"], "work_path": work_path,
                "allocation_id": allocation_id}

    return write_tx(operation)


__all__ = ["bind_work_path"]
