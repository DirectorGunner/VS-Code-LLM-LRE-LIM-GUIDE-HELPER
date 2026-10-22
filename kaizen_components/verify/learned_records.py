"""Verify learned records."""
from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.glld_evidence import citations, resolve_evidence
from kaizen_components.glld_records import insert_lifecycle_conn, optional_text, revision_hash, validate_lifecycle_schema
from kaizen_components.hashing import validate_text_fields
from kaizen_components.glld_promotion import _fields
from kaizen_components.glld_promotion import _required_id
from kaizen_components.glld_promotion import _required_text


# The leaves that perform the promotions, stored on the record each writes so a reader sees which
# surface produced it.
PROMOTION_LEAF = "verify learned create"


def promote_learning_to_learned(args: Any) -> dict[str, Any]:
    """Write an active LEARNED from one LEARNING, once the research behind it is on the record and its evidence still resolves.

    The promotion carries what the LEARNING cannot: the root cause the research established, the
    explanation that research rules out, and the files that discriminate between the two. The shape
    is required because a LEARNED naming no root cause is a LEARNING with a second id, and each cited
    file is read and hashed at promotion so the record names the exact bytes the research read.

    Whether the research was sufficient is the owner's judgement, not this tool's: the record is
    written for their review rather than treated as a verdict. The LEARNING keeps its own status.
    The LEARNED records what the research found, the LEARNING records the observation.
    """

    learning_id = _required_id(args, "learning_id", word('runtime.verify.records.learning_promoted'))
    root_cause = _required_text(args, "root_cause")
    rejected_alternative = _required_text(args, "rejected_alternative")
    validate_text_fields(
        {"root_cause": root_cause, "rejected_alternative": rejected_alternative},
        summary_required=False,
        where="learned", record_type="learned",
    )
    cited = citations(getattr(args, "evidence_paths", None))
    learned_id = new_id("ld")
    learned_revision_id = new_id("ldr")
    created = now()

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        source = conn.execute(
            "SELECT scope, title, summary, body, source_task_id FROM learning WHERE id = ?",
            (learning_id,),
        ).fetchone()
        if source is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND", {"id": learning_id, "table": "learning"}, exit_code=1,
            )
        existing = conn.execute(
            "SELECT id FROM learned WHERE source_learning_id = ? LIMIT 1", (learning_id,),
        ).fetchone()
        if existing is not None:
            raise KaizenDenied(
                "DENIED_LEARNING_ALREADY_PROMOTED",
                {
                    "learning_id": learning_id,
                    "learned_id": existing[0],
                    "required_action": word('runtime.verify.records.learned_existing'),
                },
                exit_code=2,
            )
        resolved, evidence_hash = resolve_evidence(conn, cited)
        evidence_ids = [citation["artifact_id"] for citation in resolved]
        title = optional_text(args, "title") or f"Root cause of LEARNING {learning_id}"
        summary = optional_text(args, "summary") or root_cause
        body = optional_text(args, "body") or (
            f"Root cause: {root_cause}\n\nRuled out: {rejected_alternative}"
        )
        fields = _fields(args, kind="learned", scope=source[0], task_id=source[4], title=title, summary=summary, body=body, leaf=PROMOTION_LEAF)
        validate_lifecycle_schema("learned", fields)
        learned_hash = revision_hash(
            "learned", learned_id, summary=summary, body=body, status="active", timestamp=created, revision_number=1,
        )
        insert_lifecycle_conn(
            conn,
            "learned",
            record_id=learned_id,
            revision_id=learned_revision_id,
            created=created,
            fields=fields,
            content_hash=learned_hash,
            extra={
                "source_learning_id": learning_id,
                "root_cause": root_cause,
                "rejected_alternative": rejected_alternative,
                "evidence_ids": json_text(evidence_ids, separators=(",", ":")),
                "evidence_hash": evidence_hash,
            },
        )
        return {
            "status": "OK",
            "id": learned_id,
            "revision_id": learned_revision_id,
            "content_hash": learned_hash,
            "source_learning_id": learning_id,
            "evidence_ids": evidence_ids,
            "evidence_hash": evidence_hash,
        }

    return write_tx(op)

__all__ = ['PROMOTION_LEAF', 'promote_learning_to_learned']

