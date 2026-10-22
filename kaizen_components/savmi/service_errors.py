"""Savmi service errors."""
from __future__ import annotations

from kaizen_components.language_text import word

from kaizen_components.denials import KaizenDenied


def _deferred(leaf, reason: str, gate: str) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_DEFERRED_SURFACE",
        {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}", "reason": reason,
         "owner_gate": gate,
         "required_action": word("runtime.savmi.service.deferred")},
        exit_code=2,
    )





from kaizen_components.denials import KaizenDenied


def _no_records(leaf) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_NO_RECORD_IDS",
        {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
         "required_action": word("runtime.savmi.service.no_records")},
        exit_code=2,
    )

