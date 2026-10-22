"""Manage gotcha records."""
from __future__ import annotations

from kaizen_components.language_text import flag, word

from typing import Any, Callable
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.glld_records import insert_lifecycle_conn, revision_hash, validate_lifecycle_schema
from kaizen_components.glld_promotion import _fields
from kaizen_components.glld_promotion import _optional_id
from kaizen_components.glld_promotion import _required_id
from kaizen_components.glld_promotion import _required_text
GOTCHA_LEAF = "manage gotcha create"


def promote_learned_to_gotcha(args: Any, *, admitted: Callable[[], None] | None = None) -> dict[str, Any]:
    """Write an active GOTCHA and its first revision from one LEARNED.

    Refused for a LEARNED that does not exist, a LEARNED that already has a GOTCHA, and a named fix
    plan that does not exist. ``admitted`` runs once the payload is admitted and before the
    transaction opens: the leaf confirms the owner's permission there, so a payload that cannot be
    written is refused without asking.
    """

    learned_id = _required_id(args, "learned_id", word('runtime.manage.records.learned_promoted'))
    title = _required_text(args, "title")
    summary = _required_text(args, "summary")
    body = _required_text(args, "body")
    fix_plan_id = _optional_id(args, "fix_plan_id")
    if admitted is not None:
        admitted()
    gotcha_id = new_id("got")
    revision_id = new_id("gotr")
    created = now()

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        source = conn.execute(
            "SELECT scope, source_task_id FROM learned WHERE id = ?", (learned_id,),
        ).fetchone()
        if source is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND", {"id": learned_id, "table": "learned"}, exit_code=1,
            )
        existing = conn.execute(
            "SELECT id FROM gotcha WHERE source_learned_id = ? ORDER BY created_at, id LIMIT 1", (learned_id,),
        ).fetchone()
        if existing is not None:
            raise KaizenDenied(
                "DENIED_LEARNED_ALREADY_PROMOTED",
                {
                    "learned_id": learned_id,
                    "gotcha_id": existing[0],
                    "required_action": word('runtime.manage.records.gotcha_existing'),
                },
                exit_code=2,
            )
        if fix_plan_id is not None and conn.execute("SELECT 1 FROM plans WHERE id = ?", (fix_plan_id,)).fetchone() is None:
            raise KaizenDenied(
                "DENIED_FIX_PLAN_NOT_FOUND",
                {"fix_plan_id": fix_plan_id, "required_action": word('runtime.manage.records.gotcha_plan_missing')},
                exit_code=2,
            )
        fields = _fields(args, kind="gotcha", scope=source[0], task_id=source[1], title=title, summary=summary, body=body, leaf=GOTCHA_LEAF)
        extra: dict[str, Any] = {"source_learned_id": learned_id}
        if fix_plan_id is not None:
            extra["fix_plan_id"] = fix_plan_id
        validate_lifecycle_schema("gotcha", fields, extra)
        content_hash = revision_hash(
            "gotcha", gotcha_id, summary=summary, body=body, status="active", timestamp=created, revision_number=1,
        )
        insert_lifecycle_conn(
            conn,
            "gotcha",
            record_id=gotcha_id,
            revision_id=revision_id,
            created=created,
            fields=fields,
            content_hash=content_hash,
            extra={"source_learned_id": learned_id, "fix_plan_id": fix_plan_id},
        )
        return {
            "status": "OK",
            "id": gotcha_id,
            "revision_id": revision_id,
            "content_hash": content_hash,
            "source_learned_id": learned_id,
            "fix_plan_id": fix_plan_id,
        }

    return write_tx(op)







from typing import Any, Callable
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import validate_text_fields
from kaizen_components.glld_records import LIFECYCLE_TABLES, optional_text, revision_hash, revision_status


# The revise leaf of the GOTCHA kind, stamped on a revision whose caller names no operation.
_REVISE_LEAVES = {'gotcha': 'manage gotcha revise'}


def _optional_plan_id(args: Any) -> str | None:
    value = getattr(args, "fix_plan_id", None)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "fix_plan_id", "expected": word('runtime.manage.answer.nonblank_identifier_null'),
             "required_action": word('runtime.manage.records.gotcha_plan_id')},
            exit_code=2,
        )
    return value.strip()


def revise_gotcha(args: Any, *, admitted: Callable[[], None] | None = None) -> dict[str, Any]:
    """Append one revision and update its head, preserving the stored prior hash as the chain link.

    A GOTCHA revision may change summary, body, fix plan, and status. It admits only GOTCHA statuses.
    ``admitted`` runs once the revision is admitted and before the transaction opens: the GOTCHA
    leaf confirms the owner's permission there.
    """
    table, rev_table, rev_fk, prefix = LIFECYCLE_TABLES['gotcha']
    record_id = getattr(args, "id", None)
    if not record_id:
        raise KaizenDenied("DENIED_ID_REQUIRED", {"required_action": word('runtime.savmi.records.record_id', flag_id=flag('--id'))}, exit_code=2)
    summary_value = optional_text(args, "summary")
    body_value = optional_text(args, "body")
    status_value = revision_status('gotcha', getattr(args, "status", None))
    fix_plan_value = _optional_plan_id(args)
    if admitted is not None:
        admitted()
    revision_id = new_id(f"{prefix}r")
    created = now()

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        select_columns = ["summary", "body", "status", "content_hash"]
        select_columns.append("fix_plan_id")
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
                             record_type='gotcha')
        if fix_plan_value is not None and conn.execute(
            "SELECT 1 FROM plans WHERE id = ?", (fix_plan_value,)
        ).fetchone() is None:
            raise KaizenDenied(
                "DENIED_FIX_PLAN_NOT_FOUND",
                {"fix_plan_id": fix_plan_value, "required_action": word('runtime.manage.records.gotcha_plan_existing')},
                exit_code=2,
            )

        revision_number = int(conn.execute(
            f"SELECT COALESCE(MAX(revision_number), 0) FROM {rev_table} WHERE {rev_fk} = ? AND EXISTS ("
            f"SELECT 1 FROM {table} root WHERE root.id = {rev_table}.{rev_fk})",
            (record_id,),
        ).fetchone()[0]) + 1

        triage: dict[str, Any] | None = None

        content_hash = revision_hash(
            'gotcha',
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
        if fix_plan_value is not None:
            update_columns.append("fix_plan_id = ?")
            update_values.append(fix_plan_value)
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
            getattr(args, "operation", None) or _REVISE_LEAVES['gotcha'],
        ]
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
        result["fix_plan_id"] = current[4] if fix_plan_value is None else fix_plan_value
        return result

    return write_tx(op)




__all__ = ['GOTCHA_LEAF', 'promote_learned_to_gotcha', 'revise_gotcha']
