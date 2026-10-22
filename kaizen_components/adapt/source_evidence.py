"""Adapt source evidence."""
from __future__ import annotations

from kaizen_components.planning_support import required_id
from kaizen_components.savmi.catalogue import word
from kaizen_components.intake_evidence import _shape
from kaizen_components.intake_evidence import bind_selection
from kaizen_components.denials import KaizenDenied
from kaizen_components.research_evidence import _REVISION_SQL
from kaizen_components.research_evidence import _revision
from kaizen_components.db import read_retry
from kaizen_components.verification_receipts import record_receipt


def submit_selection(payload: dict) -> dict:
    """Reject ordinary plans and preserve the exact research revision in the receipt hash."""
    _shape(payload)
    selection = payload
    payload = {"research_revision_id": selection["research_revision_id"],
               "summary": selection["statement"], "body": selection["rationale"]}
    revision_id = required_id(payload, "research_revision_id")
    source = read_retry(lambda conn: _revision(conn, conn.execute(_REVISION_SQL, (revision_id,)).fetchone(),
                                                revision_id))
    binding = {"kind": "research-evidence", "research_id": source["plan_id"],
               "research_revision_id": revision_id, "research_revision_hash": source["content_hash"]}
    selected = read_retry(lambda conn: bind_selection(conn, source, selection))

    def validate(conn):
        current = _revision(conn, conn.execute(_REVISION_SQL, (revision_id,)).fetchone(), revision_id)
        if current != source:
            raise KaizenDenied("DENIED_RESEARCH_EVIDENCE_BINDING", {
                "research_revision_id": revision_id,
                "required_action": word("evidence.research.binding")}, exit_code=2)
        if bind_selection(conn, current, selection) != selected:
            raise KaizenDenied("DENIED_INTAKE_OWNERSHIP", {
                "required_action": word("intake.ownership")}, exit_code=2)

    common = {key: value for key, value in payload.items() if key not in {"research_revision_id", "evidence"}}
    evidence = [binding, selected]
    command = "adapt source submit"
    return record_receipt(common, evidence, source_command=command, validate=validate)
