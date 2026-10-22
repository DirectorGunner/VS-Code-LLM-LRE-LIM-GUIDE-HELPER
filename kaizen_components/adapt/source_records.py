"""Adapt source records."""
from __future__ import annotations

from kaizen_components.db import read_retry
from kaizen_components.intake_store_reads import select_units
from kaizen_components.planning_support import reject_unknown
from kaizen_components.intake_records import _package


def conform_read(payload: dict) -> dict:
    """Return an exact package identity and a bounded selection of original units."""
    selectors = {"offset", "limit", "kind", "text", "at_seconds"}
    reject_unknown(payload, {"store_id", "object_key", "generation", *selectors})
    _, binding, package = read_retry(lambda conn: _package(conn, payload))
    result = select_units(package, **{key: payload[key] for key in selectors if key in payload})
    return {"status": "OK", "binding": binding, "source_key": package["source_key"],
            "video_url": package["video_url"], "object_sha256": package["package_sha256"], **result}


def submit_candidate(payload: dict) -> dict:
    """Persist an authored research assertion with exact source-unit references."""
    from kaizen_components.adapt.source_evidence import submit_selection
    return submit_selection(payload)

