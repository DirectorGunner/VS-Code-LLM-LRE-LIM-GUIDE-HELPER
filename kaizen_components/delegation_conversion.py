"""Validate the delegation packet conversion receipt and serve the original rows it holds."""

from __future__ import annotations

from kaizen_components.message_display import text
from kaizen_components.denial_display import attach_denial

import json
from typing import Any

from .delegation_hashes import packet_hash
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .savmi.catalogue import word


RECEIPT_ID = "delegation-packet-conversion"
_OPERATION = "delegation_conversion"
_ORIGINAL_FIELDS = (
    "id", "created_at", "task_id", "packet_type", "status", "title", "summary", "body", "payload_json", "content_hash",
)
_CONTENT_FIELDS = ("id", "title", "summary", "body", "payload_json")


TEXT = {
    "receipt_identity": "conversion receipt identity differs",
    "receipt_digest": "conversion receipt digest differs",
    "receipt_shape": "conversion receipt rows have an unexpected shape",
    "receipt_ids": "conversion receipt identifiers are not unique and ordered",
    "original_content": "conversion receipt original content does not verify",
    "input_fingerprint": "conversion receipt input fingerprint differs",
    "output_fingerprint": "conversion receipt output fingerprint differs",
    "output_mapping": "conversion receipt output mapping differs",
    "receipt_malformed": "conversion receipt is malformed",
}

_ORIGINAL_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _display_message(name):
    """Retain custom maps and members as opaque; project only explicit source defaults."""
    if TEXT is not _ORIGINAL_TEXT or TEXT[name] != _DEFAULT_TEXT[name]:
        return None
    return {
        'receipt_identity': lambda: text('runtime.neutral.delegation_conversion.receipt_identity'),
        'receipt_digest': lambda: text('runtime.neutral.delegation_conversion.receipt_digest'),
        'receipt_shape': lambda: text('runtime.neutral.delegation_conversion.receipt_shape'),
        'receipt_ids': lambda: text('runtime.neutral.delegation_conversion.receipt_ids'),
        'original_content': lambda: text('runtime.neutral.delegation_conversion.original_content'),
        'input_fingerprint': lambda: text('runtime.neutral.delegation_conversion.input_fingerprint'),
        'output_fingerprint': lambda: text('runtime.neutral.delegation_conversion.output_fingerprint'),
        'output_mapping': lambda: text('runtime.neutral.delegation_conversion.output_mapping'),
        'receipt_malformed': lambda: text('runtime.neutral.delegation_conversion.receipt_malformed'),
    }[name]()



def _deny(reason: str, **fields: Any) -> KaizenDenied:
    return attach_denial(KaizenDenied(
        "DENIED_DELEGATION_CONVERSION_INTEGRITY",
        {"reason": TEXT[reason], "required_action": word("deny.delegation_conversion_integrity"),
         **fields}, exit_code=2,
    ), reason=_display_message(reason))


def _converted(row: dict[str, Any]) -> dict[str, Any]:
    result = {field: row[field] for field in _CONTENT_FIELDS}
    result.update(created_at=row["created_at"], packet_type=row["packet_type"],
                  target_id=row["task_id"], request_id=None)
    result["content_hash"] = packet_hash(result)
    return result


def _fingerprint(rows: list[dict[str, Any]]) -> str:
    return utc_text_hash({"rows": rows})


def _validated_receipt(conn: Any) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT operation,action,state,payload_hash,result_hash,reconciliation_facts "
        "FROM operation_receipt WHERE request_id=?", (RECEIPT_ID,),
    ).fetchone()
    if row is None:
        return None
    if row[:3] != (_OPERATION, "reconcile", "completed"):
        raise _deny("receipt_identity")
    try:
        evidence = json.loads(row[5])
        if not isinstance(evidence, dict) or utc_text_hash(evidence) != row[4]:
            raise _deny("receipt_digest")
        original = evidence["before_rows"]
        if not isinstance(original, list) or any(set(item) != set(_ORIGINAL_FIELDS) for item in original):
            raise _deny("receipt_shape")
        identifiers = [item["id"] for item in original]
        if identifiers != sorted(set(identifiers)):
            raise _deny("receipt_ids")
        if any(utc_text_hash({field: item[field] for field in _CONTENT_FIELDS}) != item["content_hash"]
               for item in original):
            raise _deny("original_content")
        converted = [_converted(item) for item in original]
        if evidence["before_sha256"] != _fingerprint(original) or row[3] != evidence["before_sha256"]:
            raise _deny("input_fingerprint")
        if evidence["after_sha256"] != _fingerprint(converted):
            raise _deny("output_fingerprint")
        if evidence["converted"] != [{"id": item["id"], "content_hash": item["content_hash"]} for item in converted]:
            raise _deny("output_mapping")
        return evidence
    except (TypeError, ValueError, KeyError) as error:
        raise _deny("receipt_malformed") from error


def converted_originals(conn: Any) -> dict[str, dict[str, Any]]:
    """Validate the complete immutable conversion receipt once and return its original rows by packet id."""
    evidence = _validated_receipt(conn)
    return {row["id"]: row for row in evidence["before_rows"]} if evidence else {}


def historical_evidence(conn: Any, packet_id: str,
                        originals: dict[str, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Return one packet's provenance from validated originals, validating the receipt when none are passed."""
    row = (converted_originals(conn) if originals is None else originals).get(packet_id)
    if row is None:
        return None
    result = {
        "conversion_receipt_id": RECEIPT_ID, "original_content_hash": row["content_hash"],
        "original_target_id": row["task_id"], "original_target_authenticated": False,
    }
    if row["packet_type"] == "request" and conn.execute(
        "SELECT 1 FROM subagent_packets WHERE request_id=? LIMIT 1", (packet_id,),
    ).fetchone() is None:
        result["historical_unlinked"] = True
    return result


def protect_conversion_receipts(conn: Any, selected: dict[str, Any]) -> None:
    """Refuse a purge that removes conversion evidence while any dependent packet survives."""
    receipts = selected.get("operation_receipt", {})
    if not any(row.get("request_id") == RECEIPT_ID for row in receipts.values()):
        return
    evidence = _validated_receipt(conn)
    removed = {row["id"] for row in selected.get("subagent_packets", {}).values()}
    for row in evidence["before_rows"] if evidence else ():
        if row["id"] not in removed and conn.execute(
            "SELECT 1 FROM subagent_packets WHERE id=?", (row["id"],),
        ).fetchone() is not None:
            raise KaizenDenied(
                "DENIED_DELEGATION_EVIDENCE_REFERENCED",
                {"receipt_id": RECEIPT_ID, "packet_id": row["id"],
                 "required_action": word("deny.delegation_evidence_referenced")}, exit_code=2,
            )
