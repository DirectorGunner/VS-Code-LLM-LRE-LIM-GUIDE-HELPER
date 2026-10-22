"""Read the plan revision column archive: the receipt that holds the plan and revision rows as they stood before
three columns left them, authenticated on every read, for the hashes of the archived revisions and the purge guard."""

from __future__ import annotations

from kaizen_components.message_display import text
from kaizen_components.denial_display import attach_denial

import json
from typing import Any

from .denials import KaizenDenied
from .hashing import utc_text_hash
from .plan_task_support import _plan_hash


RECEIPT_ID = "plan-revision-column-archive"
ARCHIVE_FIELDS = ("rule_categories", "rule_ids", "doctrine_sync_id")
# The content fields the archived receipt rows were hashed from, beside ARCHIVE_FIELDS.
ARCHIVED_PLAN_FIELDS = (
    "plan_type", "plan_group_id", "title", "summary", "body",
    "executor", "design_spec_json",
)
_TABLES = ("plans", "plan_revision")
_PROVENANCE = ("model_execution_id", "machine_id_hash", "creator_kind")
_OPERATION = "plan_revision_archive"
TEXT = {
    "receipt": "plan revision archive receipt does not verify",
    "original": "plan revision archive input does not verify",
    "referenced": "retained plan history still requires this archive receipt",
    "repair": "inspect the plan revision archive and restore verified recovery evidence before retrying",
    "retain": "retain the archive receipt while any archived plan or revision survives",
}

_ORIGINAL_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _display_message(name):
    """Retain custom maps and members as opaque; project only explicit source defaults."""
    if TEXT is not _ORIGINAL_TEXT or TEXT[name] != _DEFAULT_TEXT[name]:
        return None
    return {
        'receipt': lambda: text('runtime.neutral.plan_revision_archive.receipt'),
        'original': lambda: text('runtime.neutral.plan_revision_archive.original'),
        'referenced': lambda: text('runtime.neutral.plan_revision_archive.referenced'),
        'repair': lambda: text('runtime.neutral.plan_revision_archive.repair'),
        'retain': lambda: text('runtime.neutral.plan_revision_archive.retain'),
    }[name]()



def _deny(reason: str, **facts: Any) -> KaizenDenied:
    return attach_denial(KaizenDenied(
        "DENIED_PLAN_REVISION_ARCHIVE",
        {"reason": TEXT[reason], "receipt_id": RECEIPT_ID, **facts,
         "required_action": TEXT["retain" if reason == "referenced" else "repair"]},
        exit_code=2,
    ), reason=_display_message(reason), required_action=_display_message("retain" if reason == "referenced" else "repair"))


def _original_hash(row: dict[str, Any]) -> str:
    fields = {key: row[key] for key in (*ARCHIVED_PLAN_FIELDS, *ARCHIVE_FIELDS)}
    # A row archived while plan revisions carried a task manifest was hashed with it, so it joins the digest of
    # exactly the rows that hold it; the digest sorts its keys, so the field's place in the input does not matter.
    if "task_manifest_hash" in row:
        fields["task_manifest_hash"] = row["task_manifest_hash"]
    return _plan_hash(
        row["plan_id"], row["id"], row["revision_number"], row["created_at"], fields,
        row["previous_hash"], {key: row[key] for key in _PROVENANCE},
        owner_explicit=bool(row["owner_explicit"]),
    )


def _validate_originals(evidence: dict[str, Any]) -> None:
    if set(evidence) != set(_TABLES):
        raise _deny("receipt")
    for table in _TABLES:
        rows = evidence[table]
        required = {"id", "content_hash", *ARCHIVED_PLAN_FIELDS, *ARCHIVE_FIELDS}
        if table == "plan_revision":
            required.update(("plan_id", "revision_number", "created_at", "previous_hash",
                             "owner_explicit", *_PROVENANCE))
        if not isinstance(rows, list) or any(not isinstance(row, dict) or not required <= row.keys() for row in rows):
            raise _deny("receipt")
        ids = [row["id"] for row in rows]
        if any(not isinstance(key, str) or not key for key in ids) or ids != sorted(set(ids)):
            raise _deny("receipt")
    for row in evidence["plan_revision"]:
        if _original_hash(row) != row["content_hash"]:
            raise _deny("original", revision_id=row["id"])


def archived_rows(conn: Any) -> dict[str, list[dict[str, Any]]] | None:
    """Read and authenticate immutable migration evidence; expose no archive through plan reads."""
    row = conn.execute(
        "SELECT operation,action,state,payload_hash,result_hash,reconciliation_facts "
        "FROM operation_receipt WHERE request_id=?", (RECEIPT_ID,),
    ).fetchone()
    if row is None:
        return None
    try:
        evidence = json.loads(row[5])
        if row[:3] != (_OPERATION, "reconcile", "completed") or not isinstance(evidence, dict):
            raise _deny("receipt")
        digest = utc_text_hash(evidence)
        if row[3] != digest or row[4] != digest:
            raise _deny("receipt")
        _validate_originals(evidence)
        return evidence
    except (TypeError, ValueError, KeyError) as error:
        raise _deny("receipt") from error


def hash_fields(conn: Any, revision_id: str, current: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct the exact hash input of an archived revision without extending the current definition."""
    archive = archived_rows(conn)
    for row in archive["plan_revision"] if archive else ():
        if row["id"] == revision_id:
            return {**current, **{key: row[key] for key in ARCHIVE_FIELDS}}
    return current


def protect_archive(conn: Any, selected: dict[str, Any]) -> None:
    """Prevent removal of the receipt while an archived head or revision remains."""
    if not any(row.get("request_id") == RECEIPT_ID for row in selected.get("operation_receipt", {}).values()):
        return
    evidence = archived_rows(conn)
    for table in _TABLES:
        removed = {row["id"] for row in selected.get(table, {}).values()}
        for row in evidence[table] if evidence else ():
            if row["id"] not in removed and conn.execute(
                f"SELECT 1 FROM {table} WHERE id=?", (row["id"],),
            ).fetchone() is not None:
                raise _deny("referenced", table=table, id=row["id"])
