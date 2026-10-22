"""Plan-owned task attachment for the ``session/govern`` loopback operation.

The boundary accepts only the exact current revision of an open plan-owned task and stores the
session relationship in ``session_task``. Task completion and abandonment remain on
`adapt task complete` and `adapt task abandon`, so this runtime path cannot bypass the deterministic
planning lifecycle.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from kaizen_components.language_text import word
from ..db import read_retry, write_tx
from ..denials import KaizenDenied
from ..model_execution_completion import complete_model_execution_conn
from ..model_execution_records import validate_active_implementation_model_execution_conn
from ..session_attachment_records import (
    attach_governed_session_task_conn,
    validate_session_attachment_conn,
)

DENIED_GOVERNED_ALREADY = "DENIED_GOVERNED_ALREADY"
DENIED_GOVERNED_BINDING_AMBIGUOUS = "DENIED_GOVERNED_BINDING_AMBIGUOUS"
DENIED_GOVERNED_BINDING_INVALID = "DENIED_GOVERNED_BINDING_INVALID"
DENIED_GOVERNED_TASK_OPEN = "DENIED_GOVERNED_TASK_OPEN"
DENIED_GOVERNED_TURN_ACTIVE = "DENIED_GOVERNED_TURN_ACTIVE"
DENIED_GOVERNED_FIELDS = "DENIED_GOVERNED_FIELDS"
DENIED_GOVERNED_NOT_GOVERNED = "DENIED_GOVERNED_NOT_GOVERNED"
DENIED_GOVERNED_PLAN_OWNED_TASK_REQUIRED = "DENIED_GOVERNED_PLAN_OWNED_TASK_REQUIRED"
DENIED_GOVERNED_MODEL_EXECUTION_REQUIRED = "DENIED_GOVERNED_MODEL_EXECUTION_REQUIRED"

_ONE_TASK = "repair the session so exactly one governed task is attached"


def _deny(code: str, required_action: str, **fields: Any) -> dict[str, Any]:
    """Shape one structured governed-mode denial."""
    return {"status": "DENIED", "code": code, "required_action": required_action, **fields}


def _task_head_conn(conn: Any, task_revision_id: str) -> dict[str, Any] | None:
    """The revision's task head: which revision is current, and the task's state."""

    row = conn.execute(
        "SELECT tr.task_id,tr.plan_id,t.title,t.current_revision_id,t.state "
        "FROM task_revision tr JOIN tasks t ON t.id=tr.task_id WHERE tr.id=?",
        (task_revision_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "task_revision_id": task_revision_id,
        "task_id": str(row[0]),
        "plan_id": str(row[1]),
        "task_title": row[2],
        "current": row[3] == task_revision_id,
        "state": row[4],
    }


def _governed_bindings_conn(conn: Any, session_id: str | None) -> list[dict[str, Any]]:
    """Return hash-checked governed bindings, each with its task's head state, on one snapshot."""

    if not session_id:
        return []
    attachment_rows = conn.execute(
        "SELECT id FROM session_task WHERE session_id=? AND role='governed' ORDER BY attached_at,id",
        (session_id,),
    ).fetchall()
    bindings: list[dict[str, Any]] = []
    for row in attachment_rows:
        attachment = validate_session_attachment_conn(conn, "session_task", str(row[0]))
        task = _task_head_conn(conn, str(attachment["task_revision_id"]))
        if task is None:
            raise KaizenDenied(
                DENIED_GOVERNED_BINDING_INVALID,
                {
                    "session_id": session_id,
                    "attachment_id": attachment["id"],
                    "required_action": word('runtime.orchestration.required_action.repair_governed_attachment_name'),
                },
                exit_code=2,
            )
        bindings.append({"attachment_id": attachment["id"], **task})
    return bindings


def _governed_bindings(session_id: str | None) -> list[dict[str, Any]]:
    return read_retry(lambda conn: _governed_bindings_conn(conn, session_id))


def governed_task_id(session_id: str | None) -> str | None:
    """Return the one typed governing task id."""

    bindings = _governed_bindings(session_id)
    if len(bindings) > 1:
        raise KaizenDenied(
            DENIED_GOVERNED_BINDING_AMBIGUOUS,
            {
                "session_id": session_id,
                "attachment_ids": [item["attachment_id"] for item in bindings],
                "required_action": _ONE_TASK,
            },
            exit_code=2,
        )
    return str(bindings[0]["task_id"]) if bindings else None


def close_gate(session_id: str | None) -> dict[str, Any] | None:
    """Refuse closing while the attached task is neither completed nor abandoned."""

    bindings = _governed_bindings(session_id)
    if not bindings:
        return None
    if len(bindings) > 1:
        return _deny(
            DENIED_GOVERNED_BINDING_AMBIGUOUS,
            _ONE_TASK,
            session_id=session_id,
            attachment_ids=[item["attachment_id"] for item in bindings],
        )
    binding = bindings[0]
    if binding["state"] != "ready":
        return None
    return _deny(
        DENIED_GOVERNED_TASK_OPEN,
        word('runtime.orchestration.required_action.complete_abandon_task_through'),
        task_id=binding["task_id"],
        task_revision_id=binding["task_revision_id"],
    )


def govern_start(args: Mapping[str, Any], *, get_driven: Callable[[str], Any]) -> dict[str, Any]:
    """Attach a live conversation to the exact current revision of an open plan-owned task."""

    allowed = {"action", "agent_run_id", "task_revision_id", "model_execution_id"}
    if not isinstance(args, Mapping) or not set(args) <= allowed:
        return _deny(
            DENIED_GOVERNED_FIELDS,
            word('runtime.orchestration.required_action.provide_action_agent_run'),
            unsupported_fields=sorted(set(args) - allowed) if isinstance(args, Mapping) else [],
        )
    agent_run_id = str(args.get("agent_run_id") or "")
    task_revision_id = str(args.get("task_revision_id") or "").strip()
    model_execution_id = str(args.get("model_execution_id") or "").strip()
    if not agent_run_id or not task_revision_id or not model_execution_id:
        return _deny(
            DENIED_GOVERNED_MODEL_EXECUTION_REQUIRED,
            word('runtime.orchestration.required_action.name_tasks_current_revision'),
        )
    session = get_driven(agent_run_id)
    if session is None:
        return _deny(DENIED_GOVERNED_FIELDS, word('runtime.orchestration.required_action.govern_live_driven_conversation'), agent_run_id=agent_run_id)
    session_id = str(session.session_id)

    def bind(conn: Any, _attempt: int) -> dict[str, Any]:
        existing = conn.execute(
            "SELECT id FROM session_task WHERE session_id=? AND role='governed' ORDER BY attached_at,id",
            (session_id,),
        ).fetchall()
        if existing:
            return _deny(
                DENIED_GOVERNED_ALREADY,
                word('runtime.orchestration.required_action.conversation_already_governed_task'),
                agent_run_id=agent_run_id,
                attachment_ids=[row[0] for row in existing],
            )
        task = _task_head_conn(conn, task_revision_id)
        if task is None:
            return _deny(
                DENIED_GOVERNED_PLAN_OWNED_TASK_REQUIRED,
                word('runtime.orchestration.required_action.attach_exact_current_revision'),
                task_revision_id=task_revision_id,
            )
        if not task["current"] or task["state"] != "ready":
            return _deny(
                DENIED_GOVERNED_PLAN_OWNED_TASK_REQUIRED,
                word('runtime.orchestration.required_action.attach_tasks_current_revision'),
                task_revision_id=task_revision_id,
                task_id=task["task_id"],
                current=task["current"],
                state=task["state"],
            )
        model_execution = validate_active_implementation_model_execution_conn(
            conn, model_execution_id, session_id=session_id,
        )
        attached = attach_governed_session_task_conn(
            conn, session_id=session_id, task_revision_id=task_revision_id,
        )
        return {
            "status": "OK",
            "agent_run_id": agent_run_id,
            "session_id": session_id,
            "attachment_id": attached["id"],
            "task_id": task["task_id"],
            "task_revision_id": task_revision_id,
            "model_execution_id": model_execution["id"],
            "plan_id": task["plan_id"],
        }

    return write_tx(bind)


def govern_status(args: Mapping[str, Any], *, get_driven: Callable[[str], Any]) -> dict[str, Any]:
    """Project the governed binding for one live conversation (free chat reports governed false)."""
    agent_run_id = str(args.get("agent_run_id") or "")
    if not agent_run_id:
        return _deny(DENIED_GOVERNED_FIELDS, word('runtime.orchestration.required_action.agent_run_id_required'))
    session = get_driven(agent_run_id)
    if session is None:
        return _deny(DENIED_GOVERNED_FIELDS, word('runtime.orchestration.required_action.govern_status_needs_live'), agent_run_id=agent_run_id)
    bindings = _governed_bindings(str(session.session_id))
    if not bindings:
        return {"status": "OK", "governed": False, "agent_run_id": agent_run_id}
    if len(bindings) > 1:
        return _deny(
            DENIED_GOVERNED_BINDING_AMBIGUOUS,
            _ONE_TASK,
            agent_run_id=agent_run_id,
            attachment_ids=[item["attachment_id"] for item in bindings],
        )
    return {"status": "OK", "governed": True, "agent_run_id": agent_run_id, **bindings[0]}


def govern_close(args: Mapping[str, Any], *, get_driven: Callable[[str], Any]) -> dict[str, Any]:
    """Refuse task transitions here; the adapt task verbs remain the sole lifecycle mutation surface."""

    allowed = {"action", "agent_run_id"}
    if not isinstance(args, Mapping) or not set(args) <= allowed:
        return _deny(
            DENIED_GOVERNED_FIELDS,
            word('runtime.orchestration.required_action.provide_action_agent_run_id'),
            unsupported_fields=sorted(set(args) - allowed) if isinstance(args, Mapping) else [],
        )
    agent_run_id = str(args.get("agent_run_id") or "")
    if not agent_run_id:
        return _deny(DENIED_GOVERNED_FIELDS, word('runtime.orchestration.required_action.agent_run_id_required'))
    session = get_driven(agent_run_id)
    if session is None:
        return _deny(DENIED_GOVERNED_FIELDS, word('runtime.orchestration.required_action.govern_close_needs_live'), agent_run_id=agent_run_id)
    if getattr(session, "turn_state", None) == "running":
        return _deny(DENIED_GOVERNED_TURN_ACTIVE, word('runtime.orchestration.required_action.stop_finish_running_turn'),
                     agent_run_id=agent_run_id)
    bindings = _governed_bindings(str(session.session_id))
    if not bindings:
        return _deny(DENIED_GOVERNED_NOT_GOVERNED, word('runtime.orchestration.required_action.conversation_governing_task'),
                     agent_run_id=agent_run_id)
    if len(bindings) > 1:
        return _deny(
            DENIED_GOVERNED_BINDING_AMBIGUOUS,
            _ONE_TASK,
            agent_run_id=agent_run_id,
            attachment_ids=[item["attachment_id"] for item in bindings],
        )
    binding = bindings[0]
    return _deny(
        DENIED_GOVERNED_PLAN_OWNED_TASK_REQUIRED,
        word('runtime.orchestration.required_action.use_adapt_task_complete'),
        task_id=binding["task_id"],
        task_revision_id=binding["task_revision_id"],
    )


def record_turn_ledger(session_id: str | None, agent_run_id: str, turn_id: str | None,
                       result_status: str, log: Callable[[str], None]) -> None:
    """Close exactly one active implementation invocation for each governed turn."""

    del agent_run_id, turn_id, result_status, log
    if not session_id:
        return

    def close_invocation(conn: Any, _attempt: int) -> None:
        bindings = _governed_bindings_conn(conn, session_id)
        if not bindings:
            return
        if len(bindings) != 1:
            raise KaizenDenied(
                DENIED_GOVERNED_BINDING_AMBIGUOUS,
                {
                    "session_id": session_id,
                    "attachment_ids": [item["attachment_id"] for item in bindings],
                    "required_action": _ONE_TASK,
                },
                exit_code=2,
            )
        rows = conn.execute(
            "SELECT id FROM model_execution WHERE session_id=? AND execution_role='implementation' "
            "AND completed_at IS NULL ORDER BY created_at,id",
            (session_id,),
        ).fetchall()
        if len(rows) != 1:
            raise KaizenDenied(
                DENIED_GOVERNED_MODEL_EXECUTION_REQUIRED,
                {
                    "session_id": session_id,
                    "active_model_execution_ids": [row[0] for row in rows],
                    "required_action": (
                        word('runtime.orchestration.required_action.create_exactly_active_implementation')
                    ),
                },
                exit_code=2,
            )
        model_execution_id = str(rows[0][0])
        validate_active_implementation_model_execution_conn(conn, model_execution_id, session_id=session_id)
        complete_model_execution_conn(conn, model_execution_id)

    write_tx(close_invocation)


__all__ = [
    "DENIED_GOVERNED_ALREADY",
    "DENIED_GOVERNED_BINDING_AMBIGUOUS",
    "DENIED_GOVERNED_BINDING_INVALID",
    "DENIED_GOVERNED_FIELDS",
    "DENIED_GOVERNED_NOT_GOVERNED",
    "DENIED_GOVERNED_MODEL_EXECUTION_REQUIRED",
    "DENIED_GOVERNED_PLAN_OWNED_TASK_REQUIRED",
    "DENIED_GOVERNED_TASK_OPEN",
    "DENIED_GOVERNED_TURN_ACTIVE",
    "close_gate",
    "govern_close",
    "govern_start",
    "govern_status",
    "governed_task_id",
    "record_turn_ledger",
]
