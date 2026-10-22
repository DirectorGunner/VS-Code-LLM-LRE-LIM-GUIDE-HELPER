"""Bounded top-level function fragments for kaizen_components.composer_profile_store."""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from ..composer_profile_support import (
    CONFLICT_CHOICES,
    KaizenDenied,
    MAX_PROFILE_COUNT,
    _clean_id,
)
from .state_and_bundles import (
    normalize_state,
)
def _conflict_decisions(
    conflicts: list[dict[str, Any]],
    policy: str,
    value: object,
) -> dict[str, dict[str, str]]:
    if policy == "abort":
        return {}
    if policy in {"keep-existing", "replace-existing"}:
        choice = "existing" if policy == "keep-existing" else "imported"
        return {
            conflict["imported"]["id"]: {
                "choice": choice,
                **({"existingId": conflict["existing"][0]["id"]} if choice == "existing" else {}),
            }
            for conflict in conflicts
        }
    if not isinstance(value, list) or len(value) > MAX_PROFILE_COUNT:
        raise _conflict_resolution_denial(conflicts)
    expected = {conflict["imported"]["id"]: conflict for conflict in conflicts}
    decisions: dict[str, dict[str, str]] = {}
    for candidate in value:
        if not isinstance(candidate, dict):
            raise _conflict_resolution_denial(conflicts)
        imported_id = _clean_id(candidate.get("importedId"))
        choice = candidate.get("choice")
        existing_id = _clean_id(candidate.get("existingId"))
        conflict = expected.get(imported_id or "")
        if not imported_id or imported_id in decisions or choice not in CONFLICT_CHOICES or conflict is None:
            raise _conflict_resolution_denial(conflicts)
        if choice == "existing":
            allowed = {row["id"] for row in conflict["existing"]}
            if existing_id not in allowed:
                raise _conflict_resolution_denial(conflicts)
            decisions[imported_id] = {"choice": "existing", "existingId": str(existing_id)}
        elif existing_id is not None:
            raise _conflict_resolution_denial(conflicts)
        else:
            decisions[imported_id] = {"choice": "imported"}
    if set(decisions) != set(expected):
        raise _conflict_resolution_denial(conflicts)
    owners: dict[str, str] = {}
    for imported_id, conflict in expected.items():
        for row in conflict["existing"]:
            previous = owners.setdefault(row["id"], imported_id)
            if previous != imported_id:
                raise KaizenDenied(
                    "DENIED_PROFILE_BUNDLE_CONFLICT_COMPLEX",
                    {"required_action": word('runtime.core.required_action.resolve_duplicate_workspace_profile')},
                    exit_code=2,
                )
    return decisions
def _conflict_resolution_denial(conflicts: list[dict[str, Any]]) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_PROFILE_BUNDLE_CONFLICT_RESOLUTION",
        {"conflicts": conflicts, "required_action": word('runtime.core.required_action.choose_exactly_imported_workspace')},
        exit_code=2,
    )
def _profile_conflicts(existing: list[dict[str, Any]], imported: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for candidate in imported:
        matches = [row for row in existing if _profile_matches(row, candidate)]
        if matches:
            conflicts.append({
                "imported": _profile_metadata(candidate),
                "existing": [_profile_metadata(row) for row in matches],
            })
    return conflicts
def _profile_metadata(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        field: profile[field]
        for field in ("id", "serviceValue", "name", "authMode", "createdAt", "updatedAt", "lastUsedAt")
        if field in profile
    }
def _profile_matches(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return left["id"] == right["id"] or (
        left["serviceValue"] == right["serviceValue"] and left["name"].casefold() == right["name"].casefold()
    )
def _validate_transfer_profiles(value: object) -> list[dict[str, Any]]:
    normalized = normalize_state({"profiles": value})["profiles"]
    if not isinstance(value, list) or len(normalized) != len(value):
        raise ValueError("invalid transfer profiles")
    seen_names: set[tuple[str, str]] = set()
    for profile in normalized:
        key = (profile["serviceValue"], profile["name"].casefold())
        if key in seen_names:
            raise ValueError("duplicate transfer profile")
        seen_names.add(key)
    return normalized
