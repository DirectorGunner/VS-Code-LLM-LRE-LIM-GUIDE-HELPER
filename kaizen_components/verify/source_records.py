"""Verify source records."""
from __future__ import annotations

from typing import Any
from kaizen_components.planning_support import reject_unknown, required_id, required_text
from kaizen_components.verification_receipts import _COMMON_FIELDS
from kaizen_components.verification_receipts import _SHA256
from kaizen_components.verification_receipts import _deny
from kaizen_components.verification_receipts import record_receipt
_SOURCE_FIELDS = frozenset({"candidate_id", "object_sha256", "to_store_id", "object_key"})


def record_source_conformance(payload: dict[str, Any]) -> dict[str, Any]:
    """Record a conformance decision; intake separately checks the exact candidate before admission."""
    reject_unknown(payload, _COMMON_FIELDS | _SOURCE_FIELDS)
    evidence = {"kind": "source-conformance", "candidate_id": required_id(payload, "candidate_id"),
                "object_sha256": required_text(payload, "object_sha256"),
                "to_store_id": required_id(payload, "to_store_id"), "object_key": required_text(payload, "object_key")}
    if _SHA256.fullmatch(evidence["object_sha256"]) is None:
        _deny("DENIED_SOURCE_CONFORMANCE_INVALID", field="object_sha256")
    return record_receipt({key: value for key, value in payload.items() if key not in _SOURCE_FIELDS}, [evidence],
                          source_command="verify source record")

