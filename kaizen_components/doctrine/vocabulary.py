"""Closed doctrine vocabularies and category canonicalization."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json
from typing import Iterable

from ..denials import KaizenDenied


# The doctrine category vocabulary is CLOSED. 'all'-tagged rules are always included in any
# category slice, and untagged rules read as ('all',).
DOCTRINE_CATEGORIES: tuple[str, ...] = (
    "all",
    "cli",
    "extension",
    "database",
    "testing",
    "docs",
    "process",
    "skills",
    "fleet",
    "setup",
)

RULE_FAMILIES: tuple[str, ...] = ("EXT", "FLT", "KAI", "INS", "KS", "SKILL")

# Conflict-check lifecycle for private policies; NULL reads as 'unverified' at serving time.
CONFLICT_CHECK_UNVERIFIED = "unverified"
CONFLICT_CHECK_STATES: tuple[str, ...] = (CONFLICT_CHECK_UNVERIFIED, "clear", "conflict-found")

# Machine identity sources: Windows MachineGuid, /etc/machine-id, IOPlatformUUID.
MACHINE_PLATFORMS: tuple[str, ...] = ("windows", "linux", "darwin")


def _projection_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def normalize_categories(values: Iterable[str] | None) -> str:
    """Canonical JSON storage form: sorted, deduplicated, vocabulary-validated; empty input reads as ('all',)."""
    tags = sorted({value.strip() for value in (values or ()) if value and value.strip()})
    if not tags:
        tags = ["all"]
    unknown = [tag for tag in tags if tag not in DOCTRINE_CATEGORIES]
    if unknown:
        raise _projection_denial(
            "DENIED_UNKNOWN_CATEGORY",
            {
                "unknown": unknown,
                "vocabulary": list(DOCTRINE_CATEGORIES),
                "required_action": display.text('core.manage.projection_messages.categories.allowed'),
            },
            exit_code=2,
        )
    return json_text(tags, separators=(",", ":"))


def parse_categories(stored: str | None) -> tuple[str, ...]:
    """Read the canonical JSON form back; NULL/absent reads as ('all',)."""
    if not stored:
        return ("all",)
    return tuple(json.loads(stored))
