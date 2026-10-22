"""Verify source checks."""
from __future__ import annotations

from kaizen_components.db import read_retry
from kaizen_components.intake_store_reads import verify_assets
from kaizen_components.planning_support import reject_unknown
from kaizen_components.intake_records import _package


def source_check(payload: dict) -> dict:
    """Check structured hashes and file references without a semantic verdict."""
    reject_unknown(payload, {"store_id", "object_key", "generation"})
    _, binding, package = read_retry(lambda conn: _package(conn, payload))
    findings = verify_assets(package)
    return {"status": "OK", "verdict": "mismatch" if findings else "match",
            "candidate_id": binding["id"], "store_id": binding["content_store_id"],
            "object_key": binding["object_key"], "generation": binding["generation"],
            "object_sha256": binding["object_sha256"], **({"findings": findings} if findings else {})}

