"""Read-only continuation for an explicitly selected standalone plan."""

from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any, NoReturn

from kaizen_components.denials import KaizenDenied
from kaizen_components.plan_revision_archive import hash_fields
from kaizen_components.plan_task_support import _PLAN_FIELDS, _plan_hash, _plan_row, _task_hash


def _resume_corrupt(plan_id: str, reason: str, **details: Any) -> NoReturn:
    raise KaizenDenied(
        "DENIED_PLANNING_RECORD_CORRUPT",
        {
            "record_type": "standalone_plan_resume",
            "record_id": plan_id,
            "reason": reason,
            **details,
        },
        exit_code=1,
    )


def resume_standalone_plan(plan_id: str, plan_type: str | None = None) -> dict[str, Any]:
    """Return the current plan revision and its first ready pinned task.

    This is deliberately a standalone projection: it does not consult or require programs, checkpoints, or
    sessions. Stored aggregate identity is checked before any revision is returned so a stale or damaged head
    cannot be treated as resumable. With plan_type, a plan or research record of the other type is refused.
    """

    from kaizen_components.db import read_retry

    plan_revision_columns = (
        "id", "plan_id", "created_at", "revision_number", *_PLAN_FIELDS,
        "content_hash", "previous_hash", "model_execution_id",
        "machine_id_hash", "creator_kind", "owner_explicit",
    )
    member_columns = (
        "task_id", "task_plan_id", "task_order", "task_number", "task_state", "task_current_revision_id",
        "task_content_hash",
        "revision_id", "revision_task_id", "revision_plan_id", "revision_created_at",
        "revision_number", "revision_title", "revision_summary",
        "revision_body", "revision_action", "revision_target", "revision_destination", "revision_content_hash",
        "revision_previous_hash", "revision_model_execution_id", "revision_machine_id_hash",
        "revision_creator_kind",
    )

    def reader(conn: Any) -> dict[str, Any]:
        plan = _plan_row(conn, plan_id, plan_type)
        raw_revision = conn.execute(
            f"SELECT {','.join(plan_revision_columns)} FROM plan_revision WHERE id=?",
            (plan["current_revision_id"],),
        ).fetchone()
        if raw_revision is None:
            _resume_corrupt(plan_id, "current_plan_revision_missing")
        revision = dict(zip(plan_revision_columns, raw_revision, strict=True))
        if revision["plan_id"] != plan_id:
            _resume_corrupt(
                plan_id,
                "current_plan_revision_ownership_mismatch",
                plan_revision_id=revision["id"],
            )
        # The state lives on the plans head row; the revision carries the authored content.
        if any(plan[field] != revision[field] for field in _PLAN_FIELDS):
            _resume_corrupt(plan_id, "plan_head_definition_mismatch", plan_revision_id=revision["id"])
        if plan["state"] not in ("ready", "progressing"):
            details: dict[str, Any] = {"plan_id": plan_id, "state": plan["state"]}
            plan_type_word = word('area.' + f"{plan['plan_type']}")
            if plan["state"] == "abandoned":
                details.update(abandon_reason=plan["abandon_reason"], abandoned_by=plan["abandoned_by"],
                               required_action=word('runtime.adapt.planning.plan_resume_abandoned', plan_type=plan_type_word))
            elif plan["state"] == "implemented":
                details["required_action"] = word('runtime.adapt.planning.plan_resume_implemented', plan_type=plan_type_word)
            elif plan["state"] == "completed":
                details["required_action"] = word('runtime.adapt.planning.plan_resume_completed', plan_type=plan_type_word)
            raise KaizenDenied("DENIED_STANDALONE_PLAN_NOT_EXECUTABLE", details, exit_code=2)

        # The plan's tasks are the tasks table by plan_id and task_order. A task moves to a new revision without a
        # plan revision, so the revision that resumes is the task row's current one, verified from its own row.
        raw_members = conn.execute(
            "SELECT t.id,t.plan_id,t.task_order,t.task_number,t.state,t.current_revision_id,t.content_hash,"
            "r.id,r.task_id,r.plan_id,"
            "r.created_at,r.revision_number,r.title,r.summary,r.body,r.action,r.target,r.destination,"
            "r.content_hash,r.previous_hash,r.model_execution_id,r.machine_id_hash,"
            "r.creator_kind "
            "FROM tasks t "
            "LEFT JOIN task_revision r ON r.id=t.current_revision_id "
            "WHERE t.plan_id=? ORDER BY t.task_order,t.id",
            (plan_id,),
        ).fetchall()
        members = [dict(zip(member_columns, row, strict=True)) for row in raw_members]
        if not members:
            _resume_corrupt(plan_id, "current_task_set_empty", plan_revision_id=revision["id"])
        observed_order = [member["task_order"] for member in members]
        expected_order = list(range(1, len(members) + 1))
        if observed_order != expected_order:
            _resume_corrupt(
                plan_id,
                "current_task_order_sparse",
                plan_revision_id=revision["id"],
                observed_order=observed_order,
                expected_order=expected_order,
            )

        resumable_tasks: list[dict[str, Any]] = []
        plan_provenance = {
            "model_execution_id": revision["model_execution_id"],
            "machine_id_hash": revision["machine_id_hash"],
            "creator_kind": revision["creator_kind"],
        }
        for member in members:
            task_id = member["task_id"]
            task_revision_id = member["task_current_revision_id"]
            if member["revision_id"] is None:
                _resume_corrupt(
                    plan_id,
                    "current_task_revision_missing",
                    task_id=task_id,
                    task_revision_id=task_revision_id,
                )
            if member["revision_task_id"] != task_id or member["revision_plan_id"] != plan_id:
                _resume_corrupt(
                    plan_id,
                    "current_task_revision_ownership_mismatch",
                    task_id=task_id,
                    task_revision_id=task_revision_id,
                )

            task_provenance = {
                "model_execution_id": member["revision_model_execution_id"],
                "machine_id_hash": member["revision_machine_id_hash"],
                "creator_kind": member["revision_creator_kind"],
            }
            task_fields = {
                "title": member["revision_title"],
                "summary": member["revision_summary"],
                "body": member["revision_body"],
                "action": member["revision_action"],
                "target": member["revision_target"],
                "destination": member["revision_destination"],
            }
            task_hash = _task_hash(
                task_id,
                task_revision_id,
                plan_id,
                int(member["revision_number"]),
                member["revision_created_at"],
                task_fields,
                member["revision_previous_hash"],
                task_provenance,
            )
            if task_hash != member["revision_content_hash"] or task_hash != member["task_content_hash"]:
                _resume_corrupt(
                    plan_id,
                    "current_task_revision_hash_mismatch",
                    task_id=task_id,
                    task_revision_id=task_revision_id,
                )
            resumable_tasks.append(
                {
                    "id": task_revision_id,
                    "task_id": task_id,
                    "plan_id": plan_id,
                    "plan_revision_id": revision["id"],
                    "revision_number": int(member["revision_number"]),
                    "task_number": member["task_number"],
                    "state": member["task_state"],
                    "content_hash": task_hash,
                }
            )

        plan_hash = _plan_hash(
            plan_id,
            revision["id"],
            int(revision["revision_number"]),
            revision["created_at"],
            hash_fields(conn, revision["id"], {field: revision[field] for field in _PLAN_FIELDS}),
            revision["previous_hash"],
            plan_provenance,
            owner_explicit=bool(revision["owner_explicit"]),
        )
        if plan_hash != revision["content_hash"] or plan_hash != plan["content_hash"]:
            _resume_corrupt(plan_id, "current_plan_revision_hash_mismatch", plan_revision_id=revision["id"])

        # A completed or abandoned task is excluded from the resume cursor.
        next_task = next((task for task in resumable_tasks if task["state"] == "ready"), None)
        compact_plan_revision = {
            field: revision[field]
            for field in (
                "id", "plan_id", "revision_number", "plan_type", "plan_group_id", "content_hash",
            )
        }
        compact_plan_revision["state"] = plan["state"]
        return {
            "status": "OK",
            "source": "standalone-plan",
            "plan": {
                "id": plan_id,
                "current_revision_id": revision["id"],
                "content_hash": plan_hash,
                "state": plan["state"],
            },
            "current": {
                "plan_revision": compact_plan_revision,
                "task_number": None if next_task is None else next_task["task_number"],
                "task_revision": next_task,
            },
            "task_count": len(resumable_tasks),
            "resume_state": "task" if next_task is not None else "awaiting-task",
        }

    return read_retry(reader)
