"""Stable public capability projection for normal extension connections."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from kaizen_components.language_text import word


WORKFLOW_ROUTES = (
    "launch", "status", "stop", "pause", "resume", "restart", "save", "rerun", "edit",
    "external_discovery", "private_transcript_scan",
)
WORKFLOW_ROUTE_AUTHORITIES = {
    "launch": "sdk_workflow",
    "status": "sdk_workflow",
    "stop": "query.stopTask",
    "pause": "none",
    "resume": "model_mediated_workflow",
    "restart": "model_mediated_workflow",
    "save": "kaizen_revision",
    "rerun": "model_mediated_workflow",
    "edit": "kaizen_revision",
    "external_discovery": "read_only_observation",
    "private_transcript_scan": "read_only_observation",
}


def unavailable_workflow_capabilities(code: str, reason: str) -> dict[str, dict[str, Any]]:
    """Return every workflow route dark with one precise portable reason."""

    return {
        route: {
            "available": False,
            "code": code,
            "reason": reason,
            "authority": "none",
        }
        for route in WORKFLOW_ROUTES
    }


def project_workflow_capabilities(value: Any) -> dict[str, dict[str, Any]]:
    """Normalize provider route evidence; absent, duplicate, unknown, or malformed evidence stays dark."""

    fallback = unavailable_workflow_capabilities(
        "DENIED_WORKFLOW_CAPABILITIES_UNAVAILABLE",
        "the runtime did not return complete workflow route evidence",
    )
    if not isinstance(value, Mapping) or not isinstance(value.get("routes"), list):
        return fallback
    grouped: dict[str, list[Mapping[str, Any]]] = {route: [] for route in WORKFLOW_ROUTES}
    for entry in value["routes"]:
        if not isinstance(entry, Mapping) or entry.get("route") not in grouped \
                or set(entry) - {"route", "available", "authority", "code", "reason"}:
            return fallback
        grouped[str(entry["route"])].append(entry)
    if any(len(entries) != 1 for entries in grouped.values()):
        return fallback
    projected: dict[str, dict[str, Any]] = {}
    for route, entries in grouped.items():
        entry = entries[0]
        if not isinstance(entry.get("available"), bool):
            return fallback
        available = entry["available"]
        authority = entry.get("authority")
        if authority != WORKFLOW_ROUTE_AUTHORITIES[route]:
            return fallback
        if available:
            if route == "pause":
                return fallback
            if "code" in entry:
                return fallback
            projected[route] = {"available": True, "code": None, "reason": "", "authority": authority}
            continue
        code = entry.get("code")
        if not isinstance(code, str) or not code:
            return fallback
        if "reason" in entry and not isinstance(entry.get("reason"), str):
            return fallback
        projected[route] = {
            "available": False,
            "code": code,
            "reason": word('runtime.orchestration.answer.bounded_runtime_probe_proven'),
            "authority": authority,
        }
    return projected


__all__ = ["WORKFLOW_ROUTES", "WORKFLOW_ROUTE_AUTHORITIES", "project_workflow_capabilities", "unavailable_workflow_capabilities"]
