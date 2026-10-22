"""Session attachment operations: derived relationships, listing, pruning, detaching and the typed attach services."""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from .db import connect_readonly, write_tx
from .denials import KaizenDenied
from .session_attachment_records import (
    _GOVERNED_ROLE,
    _SPECS,
    _derive_plan,
    _derived_relationship,
    _node,
    _required,
    _spec,
    attach_session_record,
    validate_session_attachment_conn,
)
from .session_attachment_schema import SESSION_ATTACHMENT_TABLES


def _derive_glld(conn: Any, direct: dict[str, Any]) -> list[dict[str, Any]]:
    attachment_type = str(direct["attachment_type"])
    target_id = str(direct["target_id"])
    path = list(direct["derivation_path"])
    derived: list[dict[str, Any]] = []

    def add(record_type: str, revision_id: Any, parent_path: list[dict[str, str]]) -> None:
        if revision_id is None:
            return
        revision_id = str(revision_id)
        derived.append(
            _derived_relationship(
                conn,
                direct,
                f"session_{record_type}",
                revision_id,
                [*parent_path, _node(f"{record_type}_revision", revision_id)],
            )
        )

    # The lesson pipeline runs LEARNING to LEARNED to GOTCHA: a LEARNED names its LEARNING, and a
    # GOTCHA names its LEARNED.
    if attachment_type == "session_learning":
        stable = conn.execute(
            "SELECT learning_id FROM learning_revision WHERE id=?", (target_id,)
        ).fetchone()
        if stable is not None:
            for row in conn.execute(
                "SELECT id,current_revision_id FROM learned "
                "WHERE source_learning_id=? ORDER BY created_at,id",
                (stable[0],),
            ).fetchall():
                learned_revision_id = row[1]
                add("learned", learned_revision_id, path)
                if learned_revision_id is None:
                    continue
                learned_path = [
                    *path,
                    _node("learned_revision", str(learned_revision_id)),
                ]
                for gotcha in conn.execute(
                    "SELECT current_revision_id FROM gotcha "
                    "WHERE source_learned_id=? ORDER BY created_at,id",
                    (row[0],),
                ).fetchall():
                    add("gotcha", gotcha[0], learned_path)
    elif attachment_type == "session_learned":
        stable = conn.execute(
            "SELECT learned_id FROM learned_revision WHERE id=?", (target_id,)
        ).fetchone()
        if stable is not None:
            learned = conn.execute(
                "SELECT source_learning_id FROM learned WHERE id=?", (stable[0],)
            ).fetchone()
            if learned is not None and learned[0] is not None:
                learning = conn.execute(
                    "SELECT current_revision_id FROM learning WHERE id=?", (learned[0],)
                ).fetchone()
                if learning is not None:
                    add("learning", learning[0], path)
            for row in conn.execute(
                "SELECT current_revision_id FROM gotcha "
                "WHERE source_learned_id=? ORDER BY created_at,id",
                (stable[0],),
            ).fetchall():
                add("gotcha", row[0], path)
    elif attachment_type == "session_gotcha":
        stable = conn.execute(
            "SELECT gotcha_id FROM gotcha_revision WHERE id=?", (target_id,)
        ).fetchone()
        if stable is not None:
            gotcha = conn.execute(
                "SELECT source_learned_id FROM gotcha WHERE id=?", (stable[0],)
            ).fetchone()
            if gotcha is not None and gotcha[0] is not None:
                learned = conn.execute(
                    "SELECT current_revision_id,source_learning_id FROM learned "
                    "WHERE id=?",
                    (gotcha[0],),
                ).fetchone()
                if learned is not None:
                    add("learned", learned[0], path)
                    if learned[1] is not None:
                        learning = conn.execute(
                            "SELECT current_revision_id FROM learning WHERE id=?",
                            (learned[1],),
                        ).fetchone()
                        if learning is not None:
                            add("learning", learning[0], path)
    return derived


def _derived_relationships_conn(conn: Any, direct: dict[str, Any]) -> list[dict[str, Any]]:
    attachment_type = str(direct["attachment_type"])
    target_id = str(direct["target_id"])
    path = list(direct["derivation_path"])
    if attachment_type == "session_plan":
        return _derive_plan(conn, direct, target_id, path)
    if attachment_type == "session_task":
        rows = conn.execute(
            "SELECT p.current_revision_id FROM task_revision tr "
            "JOIN plans p ON p.id=tr.plan_id WHERE tr.id=?",
            (target_id,),
        ).fetchall()
        return [
            _derived_relationship(
                conn,
                direct,
                "session_plan",
                str(row[0]),
                [*path, _node("plan_revision", str(row[0]))],
            )
            for row in rows
        ]
    if attachment_type in {"session_gotcha", "session_learning", "session_learned"}:
        return _derive_glld(conn, direct)
    return []


def list_session_attachments_conn(conn: Any, session_id: str) -> dict[str, Any]:
    """Project direct and exact derived session relationships with revision drift."""

    session_id = _required(session_id, "session_id")
    if conn.execute(
        "SELECT 1 FROM kaizen_agent_sessions WHERE id=?",
        (session_id,),
    ).fetchone() is None:
        raise KaizenDenied(
            "DENIED_SESSION_NOT_FOUND",
            {"session_id": session_id, "required_action": word('runtime.core.required_action.inspect_existing_session')},
            exit_code=1,
        )
    attachments: list[dict[str, Any]] = []
    for attachment_type in _SPECS:
        rows = conn.execute(
            f"SELECT id FROM {attachment_type} "
            "WHERE session_id=? ORDER BY attached_at,id",
            (session_id,),
        ).fetchall()
        for row in rows:
            attachments.append(validate_session_attachment_conn(conn, attachment_type, str(row[0])))
    attachments.sort(key=lambda item: (item["attached_at"], item["attachment_type"], item["id"]))
    derived = [
        item
        for direct in attachments
        for item in _derived_relationships_conn(conn, direct)
    ]
    derived.sort(
        key=lambda item: (
            item["source_attachment_id"],
            tuple((node["record_type"], node["id"]) for node in item["derivation_path"]),
            item["attachment_type"],
            item["target_id"],
        )
    )
    return {
        "status": "OK",
        "session_id": session_id,
        "attachments": attachments,
        "direct_relationships": attachments,
        "derived_relationships": derived,
        "relationships": [*attachments, *derived],
        "count": len(attachments),
        "derived_count": len(derived),
        "relationship_count": len(attachments) + len(derived),
    }


def list_session_attachments(session_id: str) -> dict[str, Any]:
    """Public read service for direct and derived, hash-checked typed relationships."""

    conn = connect_readonly()
    try:
        return list_session_attachments_conn(conn, session_id)
    finally:
        conn.close()


def prune_session_attachments_conn(conn: Any, session_id: str) -> dict[str, int]:
    """Delete relationship rows only; target heads and revisions are never touched."""

    deleted: dict[str, int] = {}
    for table in SESSION_ATTACHMENT_TABLES:
        cursor = conn.execute(f"DELETE FROM {table} WHERE session_id=?", (session_id,))
        deleted[table] = max(0, int(cursor.rowcount))
        remaining = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE session_id=?",
            (session_id,),
        ).fetchone()
        if remaining is None or int(remaining[0]) != 0:
            raise RuntimeError(f"session prune left {table} relationship rows")
    return deleted


def detach_session_attachment(attachment_type: str, attachment_id: str) -> dict[str, Any]:
    """Remove one typed relationship without mutating its durable target."""

    _spec(attachment_type)
    attachment_id = _required(attachment_id, "attachment_id")

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute(
            f"SELECT session_id,role FROM {attachment_type} WHERE id=?",
            (attachment_id,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_SESSION_ATTACHMENT_NOT_FOUND",
                {"attachment_type": attachment_type, "id": attachment_id},
                exit_code=1,
            )
        if attachment_type == "session_task" and row[1] == _GOVERNED_ROLE:
            raise KaizenDenied(
                "DENIED_GOVERNED_ATTACHMENT_AUTHORITY",
                {
                    "attachment_type": attachment_type,
                    "id": attachment_id,
                    "required_action": (
                        word('runtime.core.required_action.complete_abandon_task_through')
                    ),
                },
                exit_code=2,
            )
        conn.execute(f"DELETE FROM {attachment_type} WHERE id=?", (attachment_id,))
        return {
            "status": "OK",
            "attachment_type": attachment_type,
            "id": attachment_id,
            "session_id": row[0],
            "detached": True,
        }

    return write_tx(operation)


def attach_session_goal(session_id: str, goal_revision_id: str, role: str) -> dict[str, Any]:
    return attach_session_record("session_goal", session_id, goal_revision_id, role)


def attach_session_plan(session_id: str, plan_revision_id: str, role: str) -> dict[str, Any]:
    return attach_session_record("session_plan", session_id, plan_revision_id, role)


def attach_session_task(session_id: str, task_revision_id: str, role: str) -> dict[str, Any]:
    return attach_session_record("session_task", session_id, task_revision_id, role)


def attach_session_gotcha(session_id: str, gotcha_revision_id: str, role: str) -> dict[str, Any]:
    return attach_session_record("session_gotcha", session_id, gotcha_revision_id, role)


def attach_session_learning(session_id: str, learning_revision_id: str, role: str) -> dict[str, Any]:
    return attach_session_record("session_learning", session_id, learning_revision_id, role)


def attach_session_learned(session_id: str, learned_revision_id: str, role: str) -> dict[str, Any]:
    return attach_session_record("session_learned", session_id, learned_revision_id, role)
