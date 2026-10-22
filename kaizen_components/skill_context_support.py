"""Plan, persist, query, and inspect validated skill-context snapshots.

The external skill store remains authoritative. This module stores only portable metadata and
hashes; SKILL.md text is read from disk after a live hash check and is never persisted here.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from kaizen_components.skill_management import (
    SkillManagementError,
    discover_skills,
    plan_sha256,
    validate_skill_package,
)

from .db import new_id, now, read_retry, schema_status, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .paths import DATA_ROOT, DB_PATH, TOOL_ROOT


_HOSTS = ("codex", "claude")
_SURFACE_ROOT = {"codex": ".agents", "claude": ".claude"}
_SURFACE_STATUSES = {"missing", "correct", "wrong_target", "dangling_link", "real_directory"}
_PUBLICATION_STATUSES = ("published", "staged")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SAFE_REASON = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_WORDS = re.compile(r"[a-z0-9]+")
_QUERY_STOPWORDS = frozenset(
    {
        "a",
        "also",
        "an",
        "and",
        "by",
        "even",
        "for",
        "in",
        "not",
        "of",
        "on",
        "or",
        "other",
        "the",
        "to",
        "use",
        "using",
        "when",
        "with",
        "work",
        "working",
    }
)


def _public_value(name: str, default: Any) -> Any:
    public_module = sys.modules.get("kaizen_components.skill_context")
    return getattr(public_module, name, default) if public_module is not None else default



__all__ = [
    "Any",
    "DATA_ROOT",
    "DB_PATH",
    "KaizenDenied",
    "Path",
    "PurePosixPath",
    "SkillManagementError",
    "TOOL_ROOT",
    "_HEX64",
    "_HOSTS",
    "_PUBLICATION_STATUSES",
    "_QUERY_STOPWORDS",
    "_SAFE_REASON",
    "_SURFACE_ROOT",
    "_SURFACE_STATUSES",
    "_WORDS",
    "__all__",
    "_public_value",
    "agent_serving_state",
    "annotations",
    "discover_skills",
    "hashlib",
    "json",
    "new_id",
    "now",
    "os",
    "plan_sha256",
    "re",
    "read_retry",
    "schema_status",
    "utc_text_hash",
    "validate_skill_package",
    "write_tx",
]


# Agent serving is snapshot state; junction presence is irrelevant. Junction/surface
# checks remain only for host-native invocation reporting. agent-rules-books is
# hard-excluded.
AGENT_RULES_BOOKS = "agent-rules-books"


def agent_serving_state(name: str, snapshot_valid: bool) -> tuple[str, str | None]:
    """One shared eligibility verdict: ('full'|'none', reason)."""
    if name == AGENT_RULES_BOOKS:
        return "none", "agent_rules_books_excluded"
    if not snapshot_valid:
        return "none", "invalid"
    return "full", None

