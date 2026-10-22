"""Shared static dependencies for FleetStore mixins."""

from __future__ import annotations

import json
import os
import platform
import sys
import threading
import time
from datetime import timedelta
from typing import Any

from kaizen_components.json_text import json_text
from .. import db
from ..db_retry import ATTEMPTS, is_retryable, retry_delay
from ..db_schema import FLEET_DDL, FLEET_INDEXES, FLEET_SCHEMA_VERSION
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..paths import FLEET_DB_PATH
from ..redaction import assert_redacted
from ..schemas import validate_record
from ..schemas.registry import COORD_EVENT_KIND_MARKERS
from . import identity, sync as fleet_sync


def _now() -> str:
    public_module = sys.modules.get("kaizen_components.fleet.store")
    override = getattr(public_module, "_now", None)
    if override is not None and override is not _now:
        return override()
    return db.now()


def _payload_redaction_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Render nested payload values and key/value pairs for the redaction gate."""

    fields: dict[str, Any] = {}

    def visit(value: Any, path: str, key: str | None = None) -> None:
        rendered = value if isinstance(value, str) else json_text(value, sort_keys=True)
        fields[path] = rendered
        if key is not None:
            fields[f"{path}.pair"] = f"{key}: {rendered}"
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                visit(nested_value, f"{path}.{nested_key}", str(nested_key))
        elif isinstance(value, list):
            for index, nested_value in enumerate(value):
                visit(nested_value, f"{path}[{index}]")

    for payload_key, payload_value in payload.items():
        visit(payload_value, f"payload.{payload_key}", str(payload_key))
    return fields


def _parse_iso(text: str | None):
    """Parse an ISO datetime as UTC-aware, accepting ``Z`` and assuming UTC when naive."""

    from datetime import datetime, timezone

    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _age_seconds(last_heartbeat: str | None, now_dt) -> float | None:
    """Return rounded age for UTC-normalized datetimes, or None on invalid input."""

    if not last_heartbeat or now_dt is None:
        return None
    then = _parse_iso(last_heartbeat)
    if then is None:
        return None
    try:
        return round((now_dt - then).total_seconds(), 3)
    except (TypeError, ValueError):
        return None
