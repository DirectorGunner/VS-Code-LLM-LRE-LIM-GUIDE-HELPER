"""Typed source and delegation decisions backed by retained verification receipts.

A caller names the files a receipt rests on by repository path, in evidence_paths and inside a delegation review.
They are read before the write and recorded as artifacts inside it, and the receipt stores their artifact ids, so a
caller never supplies an artifact id itself.
"""
from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word

import json
import re
from typing import Any, Callable, NoReturn
from kaizen_components.artifact_records import cited_files, record_file
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash, validate_text_fields
from kaizen_components.planning_support import reject_unknown, required_text
from kaizen_components.schemas import validate_record


_COMMON_FIELDS = frozenset({"summary", "body", "conclusion", "findings", "remedies", "evidence_paths"})
_RECEIPT_FIELDS = _COMMON_FIELDS | {"task_id", "proof_id", "severity", "scope_label", "actionability"}
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
MESSAGES = {
    "DENIED_EVIDENCE_REQUIRED": "supply the evidence required by the selected receipt writer",
    "DENIED_EVIDENCE_INVALID": "cite nonempty evidence, and name each file by its repository path, never by an artifact id",
    "DENIED_SOURCE_CONFORMANCE_INVALID": "name the exact candidate ID, lowercase SHA-256, destination store, and object key",
}


_RECOVERY_KEYS = {
    "DENIED_EVIDENCE_REQUIRED": "core.verify.evidence.receipt_required",
    "DENIED_EVIDENCE_INVALID": "core.verify.evidence.receipt_invalid",
    "DENIED_SOURCE_CONFORMANCE_INVALID": "core.verify.evidence.source_conformance",
}
_DEFAULT_RECOVERY = {code: MESSAGES[code] for code in _RECOVERY_KEYS}


def _recovery(code: str) -> str:
    value = MESSAGES[code]
    if code not in _DEFAULT_RECOVERY or value != _DEFAULT_RECOVERY[code]:
        return value
    return word(_RECOVERY_KEYS[code])


def _deny(code: str, **facts: Any) -> NoReturn:
    raise KaizenDenied(code, {**facts, "required_action": _recovery(code)}, exit_code=2)


def _artifact_references(evidence: list) -> list[dict]:
    """Discover structured references, including nested JSON-encoded containers."""
    pending, references = list(evidence), []
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if "artifact_id" in item:
                references.append({key: item[key] for key in ("artifact_id", "sha256") if key in item})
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
    return references


def _bound_evidence(conn: Any, evidence: list, artifact_ids: list[str]) -> list:
    """Validate each claim and expose one canonical reference per artifact to receipt consumers."""
    from kaizen_components.delegation_review import proof_artifact_findings

    references = _artifact_references(evidence)
    problems = proof_artifact_findings(conn, references, artifact_ids)
    if problems:
        _deny("DENIED_EVIDENCE_INVALID", **{key: value for key, value in problems[0].items() if key == "artifact_id"})
    identifiers = dict.fromkeys([*artifact_ids, *(item["artifact_id"] for item in references)])
    hashes = {identifier: conn.execute("SELECT sha256 FROM artifacts WHERE id=?", (identifier,)).fetchone()[0]
              for identifier in identifiers}
    bound, exposed = [], set()
    for item in evidence:
        if isinstance(item, dict) and "artifact_id" in item:
            item = {**item, "sha256": hashes[item["artifact_id"]]}
            exposed.add(item["artifact_id"])
            if set(item) == {"artifact_id", "sha256"} and item in bound:
                continue
        bound.append(item)
    bound.extend({"artifact_id": identifier, "sha256": digest} for identifier, digest in hashes.items()
                 if identifier not in exposed)
    return bound


def record_receipt(payload: dict[str, Any], evidence: list, *, source_command: str,
                   validate: Callable[[Any], None] | None = None) -> dict[str, Any]:
    """Persist one validated receipt; the owning writer supplies its subject and transaction check."""
    from kaizen_components.delegation_review import bind_reviews, cite_reviews, validate_review

    reject_unknown(payload, _RECEIPT_FIELDS)
    summary = required_text(payload, "summary")
    body = payload.get("body", "")
    conclusion = payload.get("conclusion", "EVIDENCE_RECORDED")
    findings, remedies = payload.get("findings", []), payload.get("remedies", [])
    paths = payload.get("evidence_paths", [])
    validate_record("verification", {
        **payload, "summary": summary, "body": body, "conclusion": conclusion,
        "evidence": evidence, "findings": findings, "remedies": remedies, "evidence_paths": paths,
    })
    validate_text_fields({"summary": summary, "body": body}, record_type="verification")
    if not evidence and not paths:
        _deny("DENIED_EVIDENCE_REQUIRED")
    if any(not ((isinstance(item, str) and item.strip()) or (isinstance(item, dict) and item)) for item in evidence):
        _deny("DENIED_EVIDENCE_INVALID")
    if _artifact_references(evidence):
        _deny("DENIED_EVIDENCE_INVALID")
    files = cited_files(paths, field="evidence_paths", required=False)
    evidence, review_files = cite_reviews(evidence)
    record_id, created = new_id("qv"), now()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        artifact_ids = list(dict.fromkeys(record_file(conn, file, kind="evidence") for file in files))
        reviewed = bind_reviews(conn, evidence, review_files)
        validate_review(conn, reviewed, conclusion, findings)
        bound = _bound_evidence(conn, reviewed, artifact_ids)
        if validate is not None:
            validate(conn)
        content = {"id": record_id, "conclusion": conclusion, "summary": summary, "body": body,
                   "evidence": bound, "findings": findings, "remedies": remedies}
        content_hash = utc_text_hash(content)
        conn.execute(
            "INSERT INTO verification_events "
            "(id,created_at,task_id,proof_id,source_command,conclusion,evidence_locations_json,"
            "findings_json,remedies_json,severity,scope_label,actionability,summary,body,artifact_ids_json,"
            "content_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (record_id, created, payload.get("task_id"), payload.get("proof_id"), source_command, conclusion,
             json_text(bound), json_text(findings), json_text(remedies), payload.get("severity"),
             payload.get("scope_label"), payload.get("actionability"), summary, body,
             json_text(artifact_ids), content_hash),
        )
        return {"status": "OK", "id": record_id, "content_hash": content_hash}

    return write_tx(operation)

