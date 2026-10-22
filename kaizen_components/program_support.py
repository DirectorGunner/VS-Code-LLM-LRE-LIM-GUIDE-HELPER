"""Shared validation, hashing, and query helpers for program records and their member manifests."""

from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any

from .denials import KaizenDenied
from .hashing import utc_text_hash, validate_text_fields
from .planning_support import optional_text, reject_unknown, required_id, required_text

# The content a program revision holds. The record's state lives on its head row and enters no digest.
_PROGRAM_FIELDS = ("plan_group_id", "title", "summary", "body")
# The plan types a program runs: every record of its group is one of its members.
_MEMBER_TYPES = ("plan", "research")
# One member of a revision's manifest: its position, the plan and the exact plan revision pinned, and that
# revision's digest, so the manifest digest covers the content it pinned.
_MEMBER_KEYS = ("execution_order", "plan_id", "plan_revision_id", "plan_revision_hash")
_CHECKPOINT_COLUMNS = (
    "id", "program_id", "checkpoint_number", "created_at", "resume_context", "content_hash", "previous_hash",
    "model_execution_id", "machine_id_hash", "creator_kind",
)


def _program_definition(payload: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """The content fields of a program revision from a payload, over the current revision when revising."""

    base = current or {}
    if current is None:
        group = payload.get("plan_group_id")
        if not isinstance(group, str) or not group.strip():
            raise KaizenDenied(
                "DENIED_REQUIRED_FIELDS",
                {"fields": ["plan_group_id"],
                 "required_action": word('runtime.scope.program.group_required')},
                exit_code=2,
            )
        group = group.strip()
    else:
        # A program keeps its plan group: the group names which records it orders.
        group = base["plan_group_id"]
    title = required_text(payload, "title") if "title" in payload else str(base.get("title", ""))
    summary = required_text(payload, "summary") if "summary" in payload else str(base.get("summary", ""))
    body = optional_text(payload, "body", str(base.get("body", "")))
    if not title or not summary:
        missing = [name for name, value in (("title", title), ("summary", summary)) if not value]
        raise KaizenDenied("DENIED_REQUIRED_FIELDS",
                           {"fields": missing, "required_action": word('runtime.scope.program.required_fields', fields=word('runtime.savmi.list.and').join(missing))},
                           exit_code=2)
    validate_text_fields({"title": title, "summary": summary, "body": body}, where="program", record_type="program")
    return {"plan_group_id": group, "title": title, "summary": summary, "body": body}


def _member_inputs(payload: dict[str, Any]) -> list[dict[str, str]]:
    """The members a payload lists, each naming a plan and the plan revision pinned, in list order."""

    raw = payload.get("members", [])
    if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
        raise KaizenDenied(
            "DENIED_PROGRAM_MEMBER_MANIFEST_TYPE",
            {"required_action": word('runtime.scope.program.members_shape')},
            exit_code=2,
        )
    members: list[dict[str, str]] = []
    for item in raw:
        reject_unknown(item, ("plan_id", "plan_revision_id"))
        member = {"plan_id": required_id(item, "plan_id"), "plan_revision_id": required_id(item, "plan_revision_id")}
        for key in ("plan_id", "plan_revision_id"):
            if any(listed[key] == member[key] for listed in members):
                raise KaizenDenied(
                    "DENIED_DUPLICATE_REFERENCE",
                    {"field": "members", key: member[key],
                     "required_action": word('runtime.scope.program.member_duplicate', command_scope_program_reorder=command('scope', 'program', 'reorder'))},
                    exit_code=2,
                )
        members.append(member)
    return members


def _validated_members(conn: Any, plan_group_id: str, inputs: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The manifest the inputs name, each member a plan or research record of the program's group at an exact
    revision of its own, taking its list position as execution_order."""

    members: list[dict[str, Any]] = []
    for order, item in enumerate(inputs, start=1):
        row = conn.execute(
            "SELECT r.content_hash FROM plan_revision r JOIN plans p ON p.id=r.plan_id "
            "WHERE r.id=? AND r.plan_id=? AND p.plan_type IN ('plan','research') AND p.plan_group_id=?",
            (item["plan_revision_id"], item["plan_id"], plan_group_id),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_PROGRAM_MEMBER_REVISION_INVALID",
                {"plan_id": item["plan_id"], "plan_revision_id": item["plan_revision_id"],
                 "plan_group_id": plan_group_id,
                 "required_action": word('runtime.scope.program.member_revision', command_scope_plan_return=command('scope', 'plan', 'return'))},
                exit_code=2,
            )
        members.append({"execution_order": order, "plan_id": item["plan_id"],
                        "plan_revision_id": item["plan_revision_id"], "plan_revision_hash": str(row[0])})
    return members


def _member_manifest_hash(members: list[dict[str, Any]]) -> str:
    return utc_text_hash({"kind": "program_member_manifest",
                          "members": [{key: member[key] for key in _MEMBER_KEYS} for member in members]})


def _program_hash(program_id: str, revision_id: str, revision_number: int, created_at: str,
                  fields: dict[str, Any], member_manifest_hash: str, previous_hash: str | None,
                  provenance: dict[str, Any]) -> str:
    """Digest of one program revision from its own row and its member manifest; the state is a fact the head
    row holds, so it is not content."""

    return utc_text_hash({
        "kind": "program_revision", "program_id": program_id, "revision_id": revision_id,
        "revision_number": revision_number, "created_at": created_at,
        **{key: fields[key] for key in _PROGRAM_FIELDS},
        "member_manifest_hash": member_manifest_hash, "previous_hash": previous_hash, **provenance,
    })


def _checkpoint_hash(checkpoint: dict[str, Any]) -> str:
    return utc_text_hash({
        "kind": "program_checkpoint",
        **{key: checkpoint[key] for key in _CHECKPOINT_COLUMNS if key != "content_hash"},
    })


def _insert_program_revision(conn: Any, *, program_id: str, revision_id: str, revision_number: int,
                             created_at: str, fields: dict[str, Any], members: list[dict[str, Any]],
                             previous_hash: str | None, provenance: dict[str, Any]) -> str:
    """Write one program revision with its member manifest; return the revision's content hash."""

    manifest_hash = _member_manifest_hash(members)
    content_hash = _program_hash(
        program_id, revision_id, revision_number, created_at, fields, manifest_hash, previous_hash, provenance,
    )
    conn.execute(
        "INSERT INTO program_revision "
        "(id,program_id,created_at,revision_number,plan_group_id,title,summary,body,member_manifest_hash,"
        "content_hash,previous_hash,model_execution_id,machine_id_hash,creator_kind) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            revision_id, program_id, created_at, revision_number, fields["plan_group_id"], fields["title"],
            fields["summary"], fields["body"], manifest_hash, content_hash, previous_hash,
            provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"],
        ),
    )
    for member in members:
        conn.execute(
            "INSERT INTO program_member (program_revision_id,execution_order,plan_id,plan_revision_id) "
            "VALUES (?,?,?,?)",
            (revision_id, member["execution_order"], member["plan_id"], member["plan_revision_id"]),
        )
    return content_hash


_PROGRAM_COLUMNS = (
    "id", "created_at", "updated_at", "plan_group_id", "state", "title", "summary", "body",
    "current_revision_id", "content_hash", "abandon_reason", "abandoned_by",
)


def _program_row(conn: Any, program_id: str) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {','.join(_PROGRAM_COLUMNS)} FROM programs WHERE id=?", (program_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": program_id, "table": "programs",
             "required_action": word('runtime.scope.program.record_unknown', command_scope_program_search=command('scope', 'program', 'search'))},
            exit_code=1,
        )
    return dict(zip(_PROGRAM_COLUMNS, row, strict=True))


def _group_program(conn: Any, plan_group_id: str) -> dict[str, Any] | None:
    """The program of a plan group, if the group has one."""

    row = conn.execute("SELECT id FROM programs WHERE plan_group_id=?", (plan_group_id,)).fetchone()
    return None if row is None else _program_row(conn, str(row[0]))


def _manifest(conn: Any, program_revision_id: str) -> list[dict[str, Any]]:
    """The member manifest a program revision holds, in execution order, each member with the digest of the
    plan revision it pins."""

    if conn.execute("SELECT 1 FROM program_revision WHERE id=?", (program_revision_id,)).fetchone() is None:
        raise KaizenDenied("DENIED_PROGRAM_REVISION_NOT_FOUND", {"program_revision_id": program_revision_id},
                           exit_code=1)
    rows = conn.execute(
        "SELECT m.execution_order,m.plan_id,m.plan_revision_id,r.content_hash FROM program_member m "
        "LEFT JOIN plan_revision r ON r.id=m.plan_revision_id "
        "WHERE m.program_revision_id=? ORDER BY m.execution_order",
        (program_revision_id,),
    ).fetchall()
    members: list[dict[str, Any]] = [dict(zip(_MEMBER_KEYS, row, strict=True)) for row in rows]
    if [member["execution_order"] for member in members] != list(range(1, len(members) + 1)):
        raise KaizenDenied("DENIED_STORED_ORDER_INVALID", {"program_revision_id": program_revision_id},
                           exit_code=1)
    return members


__all__ = [
    "_CHECKPOINT_COLUMNS", "_MEMBER_KEYS", "_MEMBER_TYPES", "_PROGRAM_FIELDS",
    "_checkpoint_hash", "_group_program", "_insert_program_revision", "_manifest", "_member_inputs",
    "_member_manifest_hash", "_program_definition", "_program_hash", "_program_row", "_validated_members",
]
