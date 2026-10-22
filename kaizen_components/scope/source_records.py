"""Scope source records."""
from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import flag, word

from kaizen_components import db
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import validate_text_fields
from kaizen_components.task_records import _text_arg

if TYPE_CHECKING:
    import argparse


def source_add(args: argparse.Namespace) -> dict[str, Any]:
    for field in ("source_id", "authority_tier", "url_or_repository", "summary"):
        if not getattr(args, field, None):
            raise KaizenDenied("DENIED_REQUIRED_FIELDS", {"fields": [field], "required_action": word('runtime.scope.records.source_field', field=word("field." + field), flag_input_json=flag("--input_json"))}, exit_code=2)
    body = _text_arg(args, "body", "")
    validate_text_fields({"summary": args.summary, "body": body}, record_type="source_lock")
    from kaizen_components.schemas import validate_record

    validate_record(
        "source_lock",
        {
            k: v
            for k, v in {
                "source_id": args.source_id,
                "authority_tier": args.authority_tier,
                "url_or_repository": args.url_or_repository,
                "version_or_commit": getattr(args, "version_or_commit", None),
                "retrieved_at": getattr(args, "retrieved_at", None),
                "content_hash": getattr(args, "content_hash", None),
                "license": getattr(args, "license", None),
                "supersedes": getattr(args, "supersedes", None),
                "summary": args.summary,
                "body": body,
            }.items()
            if v not in (None, "")
        },
    )
    record_id = db.new_id("s")
    created = db.now()

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO source_locks "
            "(id, created_at, source_id, authority_tier, url_or_repository, version_or_commit, retrieved_at, "
            "content_hash, license, supersedes, summary, body) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id,
                created,
                args.source_id,
                args.authority_tier,
                args.url_or_repository,
                args.version_or_commit,
                args.retrieved_at,
                args.content_hash,
                args.license,
                args.supersedes,
                args.summary,
                body,
            ),
        )

    db.write_tx(op)
    return {"status": "OK", "id": record_id, "source_id": args.source_id}

