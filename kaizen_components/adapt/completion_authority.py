"""Adapt completion authority."""
from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any
from kaizen_components.adapt.completion_questions import question_patterns
from kaizen_components.denials import KaizenDenied
from kaizen_components.plan_aggregate_records import COMPLETION_QUESTION_PREFIX


def _require_owner_completion_authority(conn: Any, record_id: str, content_hash: str) -> None:
    """Require approval on the record's latest completion question, pinned to the current content.

    The CLI records a declared decision. It does not authenticate a human caller.
    """

    patterns = question_patterns(COMPLETION_QUESTION_PREFIX)
    predicate = " OR ".join("question LIKE ? ESCAPE '\\'" for _ in patterns)
    row = conn.execute(
        "SELECT decision,status,answered_at_revision_content_hash FROM plan_qa "
        "WHERE record_id=? AND (" + predicate + ") ORDER BY question_number DESC LIMIT 1",
        (record_id, *patterns),
    ).fetchone()
    if row is not None and tuple(row) == ("approved", "answered", content_hash):
        return
    raise KaizenDenied(
        "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED",
        {
            "id": record_id,
            "content_hash": content_hash,
            "required_action": (
                word('runtime.adapt.planning.completion_authority', COMPLETION_QUESTION_PREFIX=word('runtime.adapt.planning.completion_prefix'), command_scope_question_ask=command('scope', 'question', 'ask'), decision_field=word('field.decision'), approved=word('choice.decision.approved'))
            ),
        },
        exit_code=2,
    )

__all__ = []

