"""Verify research records."""
from __future__ import annotations

from kaizen_components.db import read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import reject_unknown, required_id
from kaizen_components.savmi.catalogue import word
from kaizen_components.verification_receipts import record_receipt
from kaizen_components.research_evidence import _REVISION_SQL
from kaizen_components.research_evidence import _reject_domain_receipts
from kaizen_components.research_evidence import _revision


def record_research_evidence(payload: dict) -> dict:
    """Reject ordinary plans and preserve the exact research revision in the receipt hash."""
    reject_unknown(payload, {"research_revision_id", "summary", "body", "conclusion", "evidence",
                             "findings", "remedies", "evidence_paths"})
    revision_id = required_id(payload, "research_revision_id")
    source = read_retry(lambda conn: _revision(conn, conn.execute(_REVISION_SQL, (revision_id,)).fetchone(),
                                                revision_id))
    supplied = payload.get("evidence", [])
    paths = payload.get("evidence_paths", [])
    if not isinstance(supplied, list) or (not supplied and not paths):
        raise KaizenDenied("DENIED_EVIDENCE_REQUIRED", {
            "required_action": word("evidence.research.required")}, exit_code=2)
    _reject_domain_receipts(supplied)
    binding = {"kind": "research-evidence", "research_id": source["plan_id"],
               "research_revision_id": revision_id, "research_revision_hash": source["content_hash"]}

    def validate(conn):
        current = _revision(conn, conn.execute(_REVISION_SQL, (revision_id,)).fetchone(), revision_id)
        if current != source:
            raise KaizenDenied("DENIED_RESEARCH_EVIDENCE_BINDING", {
                "research_revision_id": revision_id,
                "required_action": word("evidence.research.binding")}, exit_code=2)

    common = {key: value for key, value in payload.items() if key not in {"research_revision_id", "evidence"}}
    evidence = [binding, *supplied]
    command = "verify research record"
    return record_receipt(common, evidence, source_command=command, validate=validate)

