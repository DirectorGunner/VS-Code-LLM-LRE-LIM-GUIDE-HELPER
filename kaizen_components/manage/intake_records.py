"""Manage intake records."""
from __future__ import annotations

from kaizen_components.db import fetch_all, read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.intake_io import object_path
from kaizen_components import intake_store as storage
from kaizen_components.intake_store_reads import verify_assets
from kaizen_components.planning_support import reject_unknown, required_id
from kaizen_components.intake_records import _store


def stage_object(payload: dict) -> dict:
    from kaizen_components.manage.intake_operations import run_intake
    return run_intake(payload, "stage")


def admit_object(payload: dict) -> dict:
    from kaizen_components.manage.intake_operations import run_intake
    return run_intake(payload, "admit")


def reconcile_intake(payload: dict) -> dict:
    """Report immutable package, asset and interrupted-operation findings."""
    reject_unknown(payload, {"store_id"})
    store_id = required_id(payload, "store_id")
    store = read_retry(lambda conn: _store(conn, store_id))
    bindings = fetch_all("SELECT object_key,generation,object_sha256 FROM content_store_object "
                         "WHERE content_store_id=? ORDER BY object_key,generation", (store_id,))
    findings, indexed = [], {}
    if not object_path(store["location"]).is_file():
        findings.append({"observed": "store_absent", "location": store["location"]})
    else:
        indexed = {(row["object_key"], row["generation"]): row
                   for row in storage.package_index(store["location"], store["role"])}
    for key, generation, expected in bindings:
        entry = indexed.pop((key, generation), None)
        if entry is None:
            findings.append({"object_key": key, "generation": generation, "observed": "package_absent"})
            continue
        try:
            package = storage.read_package(store["location"], store["role"], key, generation)
            if package["package_sha256"] != expected:
                findings.append({"object_key": key, "generation": generation, "observed": "hash_mismatch"})
            findings.extend({"object_key": key, "generation": generation, **item} for item in verify_assets(package))
        except KaizenDenied as error:
            findings.append({"object_key": key, "generation": generation, "observed": error.code})
    findings.extend({"object_key": key, "generation": generation, "observed": "binding_absent"}
                    for key, generation in indexed)
    pending = fetch_all("SELECT request_id,action,object_key FROM operation_receipt WHERE operation='intake' "
                        "AND content_store_id=? AND state='prepared' ORDER BY created_at,request_id", (store_id,))
    if object_path(store["location"]).is_file():
        recorded = read_retry(lambda conn: conn.execute(
            "SELECT current_digest FROM content_store WHERE id=?", (store_id,)).fetchone()[0])
        actual = storage.store_digest(store["location"], store["role"])
        if actual != recorded:
            findings.append({"observed": "catalog_digest_mismatch", "recorded_sha256": recorded, "actual_sha256": actual})
    return {"status": "OK", "store_id": store_id, "role": store["role"],
            **({"findings": findings} if findings else {}),
            **({"pending": [dict(zip(("request_id", "action", "object_key"), row)) for row in pending]} if pending else {})}

