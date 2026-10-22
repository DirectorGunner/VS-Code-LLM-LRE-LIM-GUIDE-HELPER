"""Record evidence explicitly owned by an immutable research-plan revision."""
from __future__ import annotations

import json
from kaizen_components.denials import KaizenDenied
from kaizen_components.plan_task_support import _PLAN_FIELDS, _plan_hash
from kaizen_components.plan_revision_archive import hash_fields
from kaizen_components.savmi.catalogue import word


_PROVENANCE = ("model_execution_id", "machine_id_hash", "creator_kind")
_REVISION_COLUMNS = ("id", "plan_id", "revision_number", "created_at", *_PLAN_FIELDS,
                     "previous_hash", "content_hash", "owner_explicit", *_PROVENANCE)
_REVISION_SQL = "SELECT " + ",".join(_REVISION_COLUMNS) + " FROM plan_revision WHERE id=?"


def _reject_domain_receipts(evidence):
    pending = list(evidence)
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if item.get("kind") in ("delegation-review", "source-conformance", "research-evidence", "source-selection"):
                raise KaizenDenied("DENIED_RESEARCH_EVIDENCE_DOMAIN", {
                    "required_action": word("evidence.research.domain")}, exit_code=2)
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            try:
                decoded = json.loads(item)
            except (ValueError, RecursionError):
                continue
            if isinstance(decoded, (dict, list, str)) and decoded != item:
                pending.append(decoded)


def _revision(conn, row, revision_id):
    source = dict(zip(_REVISION_COLUMNS, row, strict=True)) if row is not None else {}
    valid = source.get("plan_type") == "research"
    if valid:
        digest = _plan_hash(source["plan_id"], source["id"], source["revision_number"], source["created_at"],
                            hash_fields(conn, source["id"], {key: source[key] for key in _PLAN_FIELDS}),
                            source["previous_hash"], {key: source[key] for key in _PROVENANCE},
                            owner_explicit=bool(source["owner_explicit"]))
        valid = digest == source["content_hash"]
    if not valid:
        raise KaizenDenied("DENIED_RESEARCH_EVIDENCE_BINDING", {
            "research_revision_id": revision_id, "required_action": word("evidence.research.binding")}, exit_code=2)
    return source

