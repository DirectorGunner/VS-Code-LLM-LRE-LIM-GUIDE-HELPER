"""Adapt learning records."""
from __future__ import annotations

from kaizen_components.language_text import flag, word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import validate_text_fields
from kaizen_components.glld_records import LIFECYCLE_TABLES, deny_evidence_edit, normalize_category, normalize_priority, optional_text, revision_hash, revision_status
from kaizen_components.task_records import _insert_prepared_lifecycle_conn
from kaizen_components.task_records import _prepare_lifecycle_record


# The revise leaf of the LEARNING kind, stamped on a revision whose caller names no operation.
_REVISE_LEAVES = {'learning': 'adapt learning revise'}


def create_learning(args: Any, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Insert a lifecycle head + revision 1 atomically."""

    prepared = _prepare_lifecycle_record("learning", args, extra=extra)

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        return _insert_prepared_lifecycle_conn(conn, prepared)

    return write_tx(op)


def revise_learning(args: Any) -> dict[str, Any]:
    """Append one revision and update its head, preserving the stored prior hash as the chain link.

    A LEARNING revision may change summary, body, category, priority, and status; its evidence is
    write-once. It admits only LEARNING statuses.
    """
    table, rev_table, rev_fk, prefix = LIFECYCLE_TABLES['learning']
    record_id = getattr(args, "id", None)
    if not record_id:
        raise KaizenDenied("DENIED_ID_REQUIRED", {"required_action": word('runtime.savmi.records.record_id', flag_id=flag('--id'))}, exit_code=2)
    deny_evidence_edit(args)
    summary_value = optional_text(args, "summary")
    body_value = optional_text(args, "body")
    status_value = revision_status('learning', getattr(args, "status", None))
    category_value = getattr(args, "category", None)
    priority_value = getattr(args, "priority", None)
    if category_value is not None:
        category_value = normalize_category(category_value)
    if priority_value is not None:
        priority_value = normalize_priority(priority_value)
    revision_id = new_id(f"{prefix}r")
    created = now()

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        select_columns = ["summary", "body", "status", "content_hash"]
        select_columns.extend(["category", "priority"])
        current = conn.execute(
            f"SELECT {', '.join(select_columns)} FROM {table} WHERE id = ?",
            (record_id,),
        ).fetchone()
        if current is None:
            raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": record_id, "table": table}, exit_code=1)
        summary = current[0] if summary_value is None else summary_value
        body = current[1] if body_value is None else body_value
        status = current[2] if status_value is None else status_value
        validate_text_fields({"summary": summary, "body": body},
                             record_type='learning')
        revision_number = int(conn.execute(
            f"SELECT COALESCE(MAX(revision_number), 0) FROM {rev_table} WHERE {rev_fk} = ? AND EXISTS ("
            f"SELECT 1 FROM {table} root WHERE root.id = {rev_table}.{rev_fk})",
            (record_id,),
        ).fetchone()[0]) + 1

        triage: dict[str, Any] | None = None
        triage = {
            "category": normalize_category(current[4] if category_value is None else category_value),
            "priority": normalize_priority(current[5] if priority_value is None else priority_value),
        }

        content_hash = revision_hash(
            'learning',
            record_id,
            summary=summary,
            body=body,
            status=status,
            timestamp=created,
            revision_number=revision_number,
            triage=triage,
        )
        update_columns = [
            "updated_at = ?",
            "summary = ?",
            "body = ?",
            "status = ?",
            "content_hash = ?",
            "current_revision_id = ?",
        ]
        update_values: list[Any] = [created, summary, body, status, content_hash, revision_id]
        if triage is not None:
            update_columns.extend(["category = ?", "priority = ?"])
            update_values.extend([triage["category"], triage["priority"]])
        update_values.append(record_id)
        conn.execute(
            f"UPDATE {table} SET {', '.join(update_columns)} WHERE id = ?",
            tuple(update_values),
        )
        revision_columns = [
            "id",
            rev_fk,
            "created_at",
            "revision_number",
            "summary",
            "body",
            "status",
            "content_hash",
            "previous_hash",
            "source_command",
        ]
        revision_values: list[Any] = [
            revision_id,
            record_id,
            created,
            revision_number,
            summary,
            body,
            status,
            content_hash,
            current[3],
            getattr(args, "operation", None) or _REVISE_LEAVES['learning'],
        ]
        if triage is not None:
            revision_columns.extend(["category", "priority"])
            revision_values.extend([triage["category"], triage["priority"]])
        conn.execute(
            f"INSERT INTO {rev_table} ({', '.join(revision_columns)}) "
            f"VALUES ({', '.join('?' for _ in revision_values)})",
            tuple(revision_values),
        )
        result = {
            "status": "OK",
            "id": record_id,
            "revision_id": revision_id,
            "revision_number": revision_number,
            "content_hash": content_hash,
        }
        if triage is not None:
            result.update(category=triage["category"], priority=triage["priority"])
        return result

    return write_tx(op)

__all__ = ['create_learning', 'revise_learning']

