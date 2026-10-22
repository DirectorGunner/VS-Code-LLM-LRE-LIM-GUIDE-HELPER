"""Typed session attachments to exact durable revisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from kaizen_components.language_text import word
from .db import new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .planning_support import creator_provenance
from .session_attachment_schema import SESSION_ATTACHMENT_TABLES


@dataclass(frozen=True)
class _AttachmentSpec:
    target_column: str
    target_table: str


_SPECS = {
    "session_goal": _AttachmentSpec("goal_revision_id", "goal_revision"),
    "session_plan": _AttachmentSpec("plan_revision_id", "plan_revision"),
    "session_task": _AttachmentSpec("task_revision_id", "task_revision"),
    "session_gotcha": _AttachmentSpec("gotcha_revision_id", "gotcha_revision"),
    "session_learning": _AttachmentSpec("learning_revision_id", "learning_revision"),
    "session_learned": _AttachmentSpec("learned_revision_id", "learned_revision"),
}
_GOVERNED_ROLE = "governed"
_GOVERNED_AUTHORITY = object()
_HEAD_SPECS = {
    "session_goal": ("goal_revision", "goal_id", "goals"),
    "session_plan": ("plan_revision", "plan_id", "plans"),
    "session_task": ("task_revision", "task_id", "tasks"),
    "session_gotcha": ("gotcha_revision", "gotcha_id", "gotcha"),
    "session_learning": ("learning_revision", "learning_id", "learning"),
    "session_learned": ("learned_revision", "learned_id", "learned"),
}

if tuple(_SPECS) != SESSION_ATTACHMENT_TABLES:  # import-time contract, no effects
    raise RuntimeError("session attachment service/schema table order drift")


def _required(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [field], "required_action": word('runtime.core.required_action.supply_nonblank', field=field)},
            exit_code=2,
        )
    return value.strip()


def _spec(attachment_type: str) -> _AttachmentSpec:
    try:
        return _SPECS[attachment_type]
    except KeyError as error:
        raise KaizenDenied(
            "DENIED_SESSION_ATTACHMENT_TYPE",
            {"attachment_type": attachment_type, "allowed": list(_SPECS)},
            exit_code=2,
        ) from error


def _hash_payload(
    *,
    attachment_type: str,
    attachment_id: str,
    session_id: str,
    spec: _AttachmentSpec,
    target_id: str,
    role: str,
    attached_at: str,
    provenance: dict[str, Any],
) -> dict[str, Any]:
    return {
        "kind": attachment_type,
        "id": attachment_id,
        "session_id": session_id,
        spec.target_column: target_id,
        "role": role,
        "attached_at": attached_at,
        "model_execution_id": provenance["model_execution_id"],
        "machine_id_hash": provenance["machine_id_hash"],
        "creator_kind": provenance["creator_kind"],
    }


def attach_session_record_conn(
    conn: Any,
    *,
    attachment_type: str,
    session_id: str,
    target_id: str,
    role: str,
    _authority: object | None = None,
) -> dict[str, Any]:
    """Attach one session to one exact typed target on the caller's transaction."""

    spec = _spec(attachment_type)
    session_id = _required(session_id, "session_id")
    target_id = _required(target_id, spec.target_column)
    role = _required(role, "role")
    if len(role) > 80:
        raise KaizenDenied(
            "DENIED_SESSION_ATTACHMENT_ROLE",
            {"maximum_codepoints": 80, "observed_codepoints": len(role)},
            exit_code=2,
        )
    if role == _GOVERNED_ROLE and _authority is not _GOVERNED_AUTHORITY:
        raise KaizenDenied(
            "DENIED_GOVERNED_ATTACHMENT_AUTHORITY",
            {
                "attachment_type": attachment_type,
                "required_action": word('runtime.core.required_action.create_governed_bindings_through'),
            },
            exit_code=2,
        )
    session = conn.execute(
        "SELECT 1 FROM kaizen_agent_sessions WHERE id=?",
        (session_id,),
    ).fetchone()
    if session is None:
        raise KaizenDenied(
            "DENIED_SESSION_NOT_FOUND",
            {"session_id": session_id, "required_action": word('runtime.core.required_action.attach_existing_session')},
            exit_code=1,
        )
    target = conn.execute(
        f"SELECT 1 FROM {spec.target_table} WHERE id=?",
        (target_id,),
    ).fetchone()
    if target is None:
        raise KaizenDenied(
            "DENIED_SESSION_ATTACHMENT_TARGET_NOT_FOUND",
            {"attachment_type": attachment_type, spec.target_column: target_id},
            exit_code=1,
        )
    existing = conn.execute(
        f"SELECT id,attached_at,content_hash FROM {attachment_type} "
        f"WHERE session_id=? AND {spec.target_column}=? AND role=?",
        (session_id, target_id, role),
    ).fetchone()
    if existing is not None:
        return {
            "status": "OK",
            "attachment_type": attachment_type,
            "id": existing[0],
            "session_id": session_id,
            spec.target_column: target_id,
            "role": role,
            "attached_at": existing[1],
            "content_hash": existing[2],
            "replayed": True,
        }

    attachment_id = new_id("sa")
    attached_at = now()
    provenance = creator_provenance().as_dict()
    payload = _hash_payload(
        attachment_type=attachment_type,
        attachment_id=attachment_id,
        session_id=session_id,
        spec=spec,
        target_id=target_id,
        role=role,
        attached_at=attached_at,
        provenance=provenance,
    )
    content_hash = utc_text_hash(payload)
    columns = [
        "id", "session_id", spec.target_column,
        "role", "attached_at", "content_hash", "model_execution_id", "machine_id_hash", "creator_kind",
    ]
    values = [
        attachment_id, session_id, target_id,
        role, attached_at, content_hash, provenance["model_execution_id"],
        provenance["machine_id_hash"], provenance["creator_kind"],
    ]
    placeholders = ",".join("?" for _ in values)
    conn.execute(
        f"INSERT INTO {attachment_type} ({','.join(columns)}) VALUES ({placeholders})",
        tuple(values),
    )
    return {
        "status": "OK",
        "attachment_type": attachment_type,
        "id": attachment_id,
        "session_id": session_id,
        spec.target_column: target_id,
        "role": role,
        "attached_at": attached_at,
        "content_hash": content_hash,
        "replayed": False,
    }


def attach_governed_session_task_conn(
    conn: Any,
    *,
    session_id: str,
    task_revision_id: str,
) -> dict[str, Any]:
    """Trusted governed-mode boundary; public attachment APIs cannot claim this role."""

    return attach_session_record_conn(
        conn,
        attachment_type="session_task",
        session_id=session_id,
        target_id=task_revision_id,
        role=_GOVERNED_ROLE,
        _authority=_GOVERNED_AUTHORITY,
    )


def attach_session_record(
    attachment_type: str,
    session_id: str,
    target_id: str,
    role: str,
) -> dict[str, Any]:
    """Public write service; creator provenance is always derived by the record layer."""

    return write_tx(
        lambda conn, _attempt: attach_session_record_conn(
            conn,
            attachment_type=attachment_type,
            session_id=session_id,
            target_id=target_id,
            role=role,
        )
    )


def _revision_projection(
    conn: Any,
    attachment_type: str,
    target_id: str,
) -> dict[str, Any]:
    head_spec = _HEAD_SPECS.get(attachment_type)
    if head_spec is None:
        return {
            "stable_id": target_id,
            "consumed_revision_id": None,
            "current_revision_id": None,
            "drifted": False,
        }
    revision_table, stable_column, stable_table = head_spec
    row = conn.execute(
        f"SELECT revision.{stable_column},stable.current_revision_id "
        f"FROM {revision_table} AS revision "
        f"JOIN {stable_table} AS stable ON stable.id=revision.{stable_column} "
        "WHERE revision.id=?",
        (target_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_SESSION_ATTACHMENT_TARGET_CORRUPT",
            {
                "attachment_type": attachment_type,
                "target_id": target_id,
                "required_action": word('runtime.core.required_action.repair_exact_revision_current'),
            },
            exit_code=2,
        )
    current_revision_id = str(row[1]) if row[1] is not None else None
    return {
        "stable_id": str(row[0]),
        "consumed_revision_id": target_id,
        "current_revision_id": current_revision_id,
        "drifted": current_revision_id != target_id,
    }


def _node(record_type: str, record_id: str) -> dict[str, str]:
    return {"record_type": record_type, "id": record_id}


def validate_session_attachment_conn(
    conn: Any,
    attachment_type: str,
    attachment_id: str,
) -> dict[str, Any]:
    """Load one direct attachment and fail closed on any content-hash drift."""

    spec = _spec(attachment_type)
    columns = [
        "id", "session_id", spec.target_column,
        "role", "attached_at", "content_hash", "model_execution_id", "machine_id_hash", "creator_kind",
    ]
    row = conn.execute(
        f"SELECT {','.join(columns)} FROM {attachment_type} WHERE id=?",
        (attachment_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_SESSION_ATTACHMENT_NOT_FOUND",
            {"attachment_type": attachment_type, "id": attachment_id},
            exit_code=1,
        )
    item = dict(zip(columns, row, strict=True))
    provenance = {
        "model_execution_id": item["model_execution_id"],
        "machine_id_hash": item["machine_id_hash"],
        "creator_kind": item["creator_kind"],
    }
    expected = utc_text_hash(
        _hash_payload(
            attachment_type=attachment_type,
            attachment_id=item["id"],
            session_id=item["session_id"],
            spec=spec,
            target_id=item[spec.target_column],
            role=item["role"],
            attached_at=item["attached_at"],
            provenance=provenance,
        )
    )
    if item["content_hash"] != expected:
        raise KaizenDenied(
            "DENIED_SESSION_ATTACHMENT_HASH_MISMATCH",
            {
                "attachment_type": attachment_type,
                "id": attachment_id,
                "recorded_hash": item["content_hash"],
                "expected_hash": expected,
                "required_action": word('runtime.core.required_action.repair_remove_corrupted_attachment'),
            },
            exit_code=2,
        )
    path = [
        _node("session", str(item["session_id"])),
        _node(spec.target_table, str(item[spec.target_column])),
    ]
    item.update(
        {
            "attachment_type": attachment_type,
            "target_id": item[spec.target_column],
            "relationship_kind": "direct",
            "hash_ok": True,
            "derivation_path": path,
            **_revision_projection(conn, attachment_type, str(item[spec.target_column])),
        }
    )
    return item


def _derived_relationship(
    conn: Any,
    direct: dict[str, Any],
    attachment_type: str,
    target_id: str,
    path: list[dict[str, str]],
) -> dict[str, Any]:
    spec = _spec(attachment_type)
    return {
        "relationship_kind": "derived",
        "attachment_type": attachment_type,
        "source_attachment_id": direct["id"],
        "session_id": direct["session_id"],
        "role": direct["role"],
        "target_id": target_id,
        spec.target_column: target_id,
        "derivation_path": path,
        **_revision_projection(conn, attachment_type, target_id),
    }


def _derive_plan(
    conn: Any,
    direct: dict[str, Any],
    plan_revision_id: str,
    path: list[dict[str, str]],
) -> list[dict[str, Any]]:
    derived: list[dict[str, Any]] = []
    task_rows = conn.execute(
        "SELECT t.current_revision_id FROM plan_revision pr JOIN tasks t ON t.plan_id=pr.plan_id "
        "WHERE pr.id=? ORDER BY t.task_order,t.id",
        (plan_revision_id,),
    ).fetchall()
    derived.extend(
        _derived_relationship(
            conn,
            direct,
            "session_task",
            str(row[0]),
            [*path, _node("task_revision", str(row[0]))],
        )
        for row in task_rows
    )
    return derived


__all__ = [
    "attach_session_record",
    "attach_session_record_conn",
    "validate_session_attachment_conn",
]
