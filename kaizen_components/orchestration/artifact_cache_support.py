"""Shared declarations for the immutable artifact cache beneath the project data root's runtime folder."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


ARTIFACT_KINDS = ("images", "context", "diffs")
ARTIFACT_ORIGINS = frozenset({"approval_diff", "file", "host", "host_image", "selection"})
CONTEXT_ARTIFACT_ORIGINS = frozenset({"file", "selection"})
assert CONTEXT_ARTIFACT_ORIGINS < ARTIFACT_ORIGINS
PARTIAL_RETENTION = timedelta(hours=24)
ORPHAN_RETENTION = timedelta(hours=24)
LONG_RETENTION = timedelta(days=30)
CLEANUP_INTERVAL = timedelta(hours=24)
_MUTABLE_METADATA_KEYS = frozenset({"approval_id", "state", "resolved_at"})
_CACHE_RELATIVE = Path("runtime") / "orchestration" / "ui-cache"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ArtifactCacheError(ValueError):
    """A cache path, object, or sidecar failed closed."""

    def __init__(self, code: str, reason: str = "", *, rollback_unproven: bool = False) -> None:
        super().__init__(reason or code)
        self.code = code
        self.rollback_unproven = rollback_unproven


@dataclass(frozen=True)
class CachedArtifact:
    """Immutable ref record; ``artifact_ref`` includes the ``sha256:`` prefix."""

    artifact_ref: str
    sha256: str
    bytes: int
    created_at: str
    media_type: str | None = None


def _utc(now: datetime | None = None) -> datetime:
    value = now or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc)


def _utc_text(now: datetime | None = None) -> str:
    return _utc(now).isoformat().replace("+00:00", "Z")


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.endswith("Z"):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc)


def _validate_expected_bytes(value: int | None) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ArtifactCacheError(
            "DENIED_ARTIFACT_SIZE",
            "expected artifact size must be a non-negative integer",
        )
