"""Bounded skill_context implementation functions."""

from __future__ import annotations

from ..skill_context_support import (
    KaizenDenied,
    _POLICY_STATES,
    _PUBLICATION_STATUSES,
    _SURFACE_STATUSES,
    json,
)
from .inventory import (
    _discover_snapshot,
    _hosts,
    _store_root,
)
from .planning import (
    _current_rows,
)
from .query import (
    _live_skill,
)
def context_status(args: Any) -> dict[str, Any]:
    """SK8: compare the current persisted snapshot with a fresh read-only package inventory."""
    try:
        root = _store_root(args)
        sync, contexts, surfaces = _current_rows()
    except KaizenDenied as error:
        if error.code not in {
            "DENIED_SKILL_STORE_NOT_FOUND",
            "DENIED_SKILL_CONTEXT_SCHEMA_REQUIRED",
            "DENIED_SKILL_CONTEXT_INTEGRITY",
        }:
            raise
        return {
            "status": "OK",
            "available": False,
            "current": False,
            "skill_count": 0,
            "surface_count": 0,
            "reason": error.code,
            "required_action": error.fields.get("required_action"),
        }
    if sync is None:
        return {
            "status": "OK",
            "available": False,
            "current": False,
            "skill_count": 0,
            "surface_count": 0,
            "reason": "no_applied_snapshot",
            "required_action": "run SK6 --action plan, review it, then apply the confirmed snapshot",
        }
    hosts = _hosts(args)
    stored_hosts = json.loads(sync[8])
    host_scope_drift = stored_hosts != list(hosts)
    normalized_records, orphan_surfaces, surface_conflicts, live_inventory_hash = _discover_snapshot(root, hosts)
    live_records = {record["name"]: record for record in normalized_records}
    stored_names = {row[1] for row in contexts}
    fresh = stale = missing = invalid = 0
    details: list[dict[str, str]] = []
    for row in contexts:
        (
            _context_id,
            name,
            _description,
            _covers_json,
            relpath,
            expected_hash,
            package_hash,
            validation,
            _validation_errors_json,
            stored_publication,
            _stored_publication_reason,
            _hash,
        ) = row
        live = live_records.get(name)
        path, observed, _body = _live_skill(root, relpath)
        state = "fresh"
        if live is not None and live["validation_status"] != "valid":
            state = "invalid"
            invalid += 1
        elif path is None or live is None:
            state = "missing"
            missing += 1
        elif (
            validation != live["validation_status"]
            or observed != expected_hash
            or live["package_sha256"] != package_hash
        ):
            state = "stale"
            stale += 1
        else:
            fresh += 1
        details.append(
            {
                "name": name,
                "state": state,
                "publication_status": live["publication_status"] if live is not None else stored_publication,
            }
        )
    unsynced = sorted(set(live_records) - stored_names, key=str.casefold)
    invalid += sum(live_records[name]["validation_status"] != "valid" for name in unsynced)
    context_names = {row[0]: row[1] for row in contexts}
    stored_surface_states = {
        (context_names[context_id], host): (relpath, path_kind, status)
        for context_id, host, relpath, path_kind, status, _policy_state, _content_hash in surfaces
        if context_id in context_names and host in hosts
    }
    live_surface_states = {
        (name, surface["host"]): (
            surface["surface_relpath"],
            surface["path_kind"],
            surface["validation_status"],
        )
        for name, record in live_records.items()
        for surface in record["surfaces"]
    }
    surface_drift = sum(
        stored_surface_states.get(key) != live_surface_states.get(key)
        for key in set(stored_surface_states) | set(live_surface_states)
    )
    stored_policy_states = {
        (context_names[context_id], host): policy_state
        for context_id, host, _relpath, _path_kind, _status, policy_state, _content_hash in surfaces
        if context_id in context_names and host in hosts
    }
    live_policy_states = {
        (name, surface["host"]): surface["policy_state"]
        for name, record in live_records.items()
        for surface in record["surfaces"]
    }
    policy_drift = sum(
        stored_policy_states.get(key) != live_policy_states.get(key)
        for key in set(stored_policy_states) | set(live_policy_states)
    )
    stored_publication_states = {row[1]: (row[9], row[10]) for row in contexts}
    live_publication_states = {
        name: (record["publication_status"], record["publication_reason"])
        for name, record in live_records.items()
    }
    publication_drift = sum(
        stored_publication_states.get(name) != live_publication_states.get(name)
        for name in set(stored_publication_states) | set(live_publication_states)
    )
    policy_counts = {state: 0 for state in _POLICY_STATES}
    for state in live_policy_states.values():
        policy_counts[state] += 1
    publication_counts = {state: 0 for state in _PUBLICATION_STATUSES}
    for status in live_publication_states.values():
        publication_counts[status[0]] += 1
    automatic_context_surfaces = sum(
        record["validation_status"] == "valid"
        and surface["validation_status"] == "correct"
        and surface["policy_state"] == "on"
        for record in live_records.values()
        for surface in record["surfaces"]
    )
    surface_counts = {state: 0 for state in sorted(_SURFACE_STATUSES)}
    for record in live_records.values():
        for surface in record["surfaces"]:
            surface_counts[surface["validation_status"]] += 1
    return {
        "status": "OK",
        "available": True,
        "current": live_inventory_hash == sync[5] and not host_scope_drift and not orphan_surfaces,
        "sync_id": sync[0],
        "plan_sha256": sync[4],
        "inventory_hash": sync[5],
        "observed_inventory_hash": live_inventory_hash,
        "inventory_hash_match": live_inventory_hash == sync[5],
        "hosts": stored_hosts,
        "skill_count": len(contexts),
        "surface_count": len(surfaces),
        "fresh": fresh,
        "stale": stale,
        "missing": missing,
        "invalid": invalid,
        "validation_healthy": invalid == 0,
        "surface_drift": surface_drift,
        "surface_counts": surface_counts,
        "policy_drift": policy_drift,
        "publication_drift": publication_drift,
        "policy_counts": policy_counts,
        "publication_counts": publication_counts,
        "automatic_context_surfaces": automatic_context_surfaces,
        "policy_restricted_surfaces": sum(policy_counts[state] for state in _POLICY_STATES if state != "on"),
        "host_scope_drift": host_scope_drift,
        "orphan_surface_count": len(orphan_surfaces),
        "orphan_surfaces": orphan_surfaces,
        "surface_conflict_count": len(surface_conflicts),
        "surface_conflicts": surface_conflicts,
        "unsynced": unsynced,
        "skills": details,
    }
