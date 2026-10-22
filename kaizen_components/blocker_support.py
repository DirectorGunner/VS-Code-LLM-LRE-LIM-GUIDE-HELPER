"""Blocker classification, revision validation, and event hashing."""

from __future__ import annotations

from typing import Any, NoReturn

from kaizen_components.language_text import word
from .denials import KaizenDenied
from .hashing import utc_text_hash


BLOCKER_CATEGORIES = frozenset({"decision", "approval", "guidance", "dependency", "terminal_failure"})


BLOCKER_STATES = frozenset({"open", "resolved", "superseded"})


# Classification bases come from deterministic callers, not command payloads.
AUTOMATIC_BLOCKER_BASES: dict[str, str] = {
    "unanswered_decision": "decision",
    "unanswered_approval": "approval",
    "absent_required_guidance": "guidance",
    "absent_required_dependency": "dependency",
    "terminal_failure_prevents_safe_progress": "terminal_failure",
}


NON_BLOCKER_CLASSIFICATIONS = frozenset({
    "warning", "expected_negative_test", "recovered_transient_failure", "suspicion", "future_dependency",
})


_HEAD_COLUMNS = (
    "id", "task_revision_id", "created_at", "updated_at", "category", "state", "title", "summary",
    "body", "current_event_id", "content_hash", "model_execution_id", "machine_id_hash", "creator_kind",
)


_EVENT_COLUMNS = (
    "id", "blocker_id", "event_number", "created_at", "event_kind", "summary", "content_hash",
    "previous_hash", "model_execution_id", "machine_id_hash", "creator_kind",
)


_MUTATION_FIELDS = frozenset({"expected_state", "expected_event_id", "summary"})


def classify_automatic_blocker(automatic_basis: Any) -> dict[str, Any]:
    """Classify one trusted deterministic condition against the closed automatic boundary."""

    if not isinstance(automatic_basis, str):
        return {
            "qualified": False,
            "automatic_basis": None,
            "category": None,
            "reason": "basis_must_be_an_exact_string",
            "actual_type": type(automatic_basis).__name__,
        }
    category = AUTOMATIC_BLOCKER_BASES.get(automatic_basis)
    if category is not None:
        return {
            "qualified": True,
            "automatic_basis": automatic_basis,
            "category": category,
            "reason": "objectively_blocking_condition",
        }
    return {
        "qualified": False,
        "automatic_basis": automatic_basis,
        "category": None,
        "reason": (
            "explicitly_excluded_condition"
            if automatic_basis in NON_BLOCKER_CLASSIFICATIONS
            else "unsupported_condition"
        ),
    }


def _deny(code: str, *, exit_code: int = 2, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=exit_code)


def _category(value: Any) -> str:
    if not isinstance(value, str) or value not in BLOCKER_CATEGORIES:
        _deny("DENIED_BLOCKER_CATEGORY_INVALID", category=value, allowed=sorted(BLOCKER_CATEGORIES))
    return value


def _state(value: Any, field: str = "expected_state") -> str:
    if not isinstance(value, str) or value not in BLOCKER_STATES:
        _deny("DENIED_BLOCKER_STATE_INVALID", field=field, state=value, allowed=sorted(BLOCKER_STATES))
    return value


def _optional_id(payload: dict[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        _deny("DENIED_FIELD_VALUE", field=field, expected=word('runtime.core.answer.nonblank_identifier_null'))
    return value.strip()


def _event_hash(
    *,
    event_id: str,
    blocker_id: str,
    event_number: int,
    created_at: str,
    event_kind: str,
    summary: str,
    previous_hash: str | None,
    provenance: dict[str, Any],
) -> str:
    return utc_text_hash(
        {
            "kind": "blocker_event",
            "id": event_id,
            "blocker_id": blocker_id,
            "event_number": event_number,
            "created_at": created_at,
            "event_kind": event_kind,
            "summary": summary,
            "previous_hash": previous_hash,
            **provenance,
        }
    )


def _head_hash(
    *,
    blocker_id: str,
    task_revision_id: str,
    created_at: str,
    updated_at: str,
    category: str,
    state: str,
    title: str,
    summary: str,
    body: str,
    current_event_id: str,
    current_event_hash: str,
    provenance: dict[str, Any],
) -> str:
    return utc_text_hash(
        {
            "kind": "blocker",
            "id": blocker_id,
            "task_revision_id": task_revision_id,
            "created_at": created_at,
            "updated_at": updated_at,
            "category": category,
            "state": state,
            "title": title,
            "summary": summary,
            "body": body,
            "current_event_id": current_event_id,
            "current_event_hash": current_event_hash,
            **provenance,
        }
    )


def _task_revision(conn: Any, revision_id: str) -> dict[str, Any]:
    # The task row names its plan, which holds the task set; the task's and the plan's states live on their head rows.
    row = conn.execute(
        "SELECT tr.id,tr.task_id,tr.plan_id,t.plan_id,t.current_revision_id,t.state,"
        "p.current_revision_id,p.plan_type,p.state "
        "FROM task_revision tr JOIN tasks t ON t.id=tr.task_id "
        "JOIN plans p ON p.id=tr.plan_id "
        "WHERE tr.id=?",
        (revision_id,),
    ).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=revision_id, table="task_revision")
    return dict(
        zip(
            (
                "id", "task_id", "plan_id", "task_plan_id", "task_current_revision_id", "task_state",
                "plan_current_revision_id", "plan_type", "plan_state",
            ),
            row,
            strict=True,
        )
    )


def _validate_active_task(conn: Any, task_revision: dict[str, Any]) -> None:
    """Require the revision to be its task's current one, with the task ready and its plan ready or progressing."""

    current_plan_revision = conn.execute(
        "SELECT plan_id,plan_type FROM plan_revision WHERE id=?",
        (task_revision["plan_current_revision_id"],),
    ).fetchone()
    current_revision_owned = (
        current_plan_revision is not None
        and current_plan_revision[0] == task_revision["plan_id"]
        and current_plan_revision[1] in {"plan", "research"}
    )
    active = (
        task_revision["task_current_revision_id"] == task_revision["id"]
        and task_revision["task_plan_id"] == task_revision["plan_id"]
        and task_revision["task_state"] == "ready"
        and task_revision["plan_type"] in {"plan", "research"}
        and task_revision["plan_state"] in ("ready", "progressing")
        and current_revision_owned
    )
    if not active:
        _deny(
            "DENIED_BLOCKER_TASK_NOT_ACTIVE",
            task_revision_id=task_revision["id"],
            task_id=task_revision["task_id"],
            task_current_revision_id=task_revision["task_current_revision_id"],
            task_plan_id=task_revision["task_plan_id"],
            task_state=task_revision["task_state"],
            plan_id=task_revision["plan_id"],
            plan_current_revision_id=task_revision["plan_current_revision_id"],
            plan_type=task_revision["plan_type"],
            plan_state=task_revision["plan_state"],
            current_plan_revision_owned=current_revision_owned,
        )


def _head_row(conn: Any, blocker_id: str) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {','.join(_HEAD_COLUMNS)} FROM blocker WHERE id=?", (blocker_id,)
    ).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=blocker_id, table="blocker")
    return dict(zip(_HEAD_COLUMNS, row, strict=True))


def _expected_head(conn: Any, blocker_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    expected_state = _state(payload.get("expected_state"))
    expected_event_id = _optional_id(payload, "expected_event_id")
    head = _head_row(conn, blocker_id)
    if head["state"] != expected_state or (
        expected_event_id is not None and head["current_event_id"] != expected_event_id
    ):
        _deny(
            "DENIED_BLOCKER_STATE_CHANGED",
            id=blocker_id,
            expected_state=expected_state,
            current_state=head["state"],
            expected_event_id=expected_event_id,
            current_event_id=head["current_event_id"],
        )
    return head


def _event_number_and_hash(conn: Any, blocker_id: str) -> tuple[int, str | None]:
    row = conn.execute(
        "SELECT event_number,content_hash FROM blocker_event WHERE blocker_id=? "
        "ORDER BY event_number DESC LIMIT 1",
        (blocker_id,),
    ).fetchone()
    return (1, None) if row is None else (int(row[0]) + 1, str(row[1]))


def _insert_event(
    conn: Any,
    *,
    event_id: str,
    blocker_id: str,
    event_number: int,
    created_at: str,
    event_kind: str,
    summary: str,
    event_hash: str,
    previous_hash: str | None,
    provenance: dict[str, Any],
) -> None:
    conn.execute(
        "INSERT INTO blocker_event "
        "(id,blocker_id,event_number,created_at,event_kind,summary,content_hash,previous_hash,"
        "model_execution_id,machine_id_hash,creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            event_id,
            blocker_id,
            event_number,
            created_at,
            event_kind,
            summary,
            event_hash,
            previous_hash,
            provenance["model_execution_id"],
            provenance["machine_id_hash"],
            provenance["creator_kind"],
        ),
    )


