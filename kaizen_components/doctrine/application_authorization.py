"""Consume exact item and container selections recorded by existing owner Scope answers."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json
import re
from typing import Any, NoReturn
from collections.abc import Callable

from ..denials import KaizenDenied
from kaizen_components.scope.plan_qa_records import _ROW_FIELDS
from kaizen_components.scope.plan_qa_records import _ROW_SELECT
from kaizen_components.scope.plan_qa_records import _record_anchor_conn
from ..plan_qa_schema import plan_qa_content_hash
from .authored_hashes import canonical_bytes

SELECTION = re.compile(r"^```kaizen-selection\s*\n(.*?)\n```[ \t]*$", re.MULTILINE | re.DOTALL)
ACTION = "use the existing owner/joint Scope answer identifying these exact item revisions and document operations"


_OWNED_ACTION = ACTION


def _action():
    """Keep explicitly replaced module wording opaque."""
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.bootstrap_messages.authorization.action')


def _deny(**details) -> NoReturn:
    action = _action()
    reason = details.get('reason')
    if isinstance(reason, display.Message):
        details = {**details, 'reason': reason.canonical}
    raise attach_denial(KaizenDenied("DENIED_RULE_APPLICATION_AUTHORIZATION", {
        **details, 'required_action': action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def selection_block(*, namespace_id: str, items: list, documents: list) -> str:
    """This selection belongs in the existing Scope question or answer, not a new approval workflow."""
    content = {"namespace_id": namespace_id, "items": items, "documents": documents}
    return "```kaizen-selection\n" + canonical_bytes(content).decode("utf-8") + "\n```"


def approved_selection(conn, source: dict, *, deny: Callable[..., NoReturn] = _deny,
                       owned_deny: Callable[..., NoReturn] | None = None) -> tuple[dict, object]:
    """The selection an owner or joint Scope answer recorded, with the answer row it came from.

    The answer must be approved, must still anchor the record's current revision, and its question
    or answer must carry exactly one kaizen-selection block. The caller checks the block's contents.
    """
    def reason_denial(reason, **details) -> NoReturn:
        receiver = owned_deny if owned_deny is not None else _deny if deny is _deny else None
        if receiver is None:
            deny(**details, reason=reason.canonical)
        else:
            receiver(**details, reason=reason)

    row = conn.execute(f"SELECT {_ROW_SELECT} FROM plan_qa WHERE id=?", (source["qa_id"],)).fetchone()
    if row is None:
        deny(qa_id=source["qa_id"])
    record: dict[str, Any] = dict(zip(_ROW_FIELDS, row, strict=True))
    if record["content_hash"] != source["content_hash"] or plan_qa_content_hash(record) != source["content_hash"] or \
            record["status"] != "answered" or record["decision"] != "approved" or record["answered_by"] not in ("owner", "joint"):
        deny(qa_id=source["qa_id"])
    current = _record_anchor_conn(conn, record["record_id"])
    if current != (record["answered_at_revision_id"], record["answered_at_revision_content_hash"]):
        reason_denial(display.text('core.manage.bootstrap_messages.authorization.revision'), qa_id=source["qa_id"])
    blocks = SELECTION.findall(record["question"]) + SELECTION.findall(record["answer"] or "")
    if len(blocks) != 1:
        reason_denial(display.text('core.manage.bootstrap_messages.authorization.selection'), qa_id=source["qa_id"])
    try:
        selected = json.loads(blocks[0])
    except ValueError:
        deny(qa_id=source["qa_id"])
    return record, selected


def consume_authorization(conn, sources: list, *, namespace_id: str, items: list, documents: list) -> list[dict]:
    if type(sources) is not list or not sources:
        _deny()
    approved_items, approved_documents, evidence = [], [], []
    seen = set()
    for source in sources:
        if type(source) is not dict or set(source) != {"qa_id", "content_hash"} or \
                any(not isinstance(value, str) for value in source.values()) or source["qa_id"] in seen:
            _deny()
        seen.add(source["qa_id"])
        record, selected = approved_selection(conn, source)
        if type(selected) is not dict or set(selected) != {"namespace_id", "items", "documents"} or \
                selected["namespace_id"] != namespace_id or type(selected["items"]) is not list or type(selected["documents"]) is not list:
            _deny(qa_id=source["qa_id"])
        approved_items.extend(selected["items"])
        approved_documents.extend(selected["documents"])
        evidence.append(record)
    if any(item not in approved_items for item in items) or any(document not in approved_documents for document in documents):
        _deny(reason=display.text('core.manage.bootstrap_messages.authorization.approved'))
    return evidence
