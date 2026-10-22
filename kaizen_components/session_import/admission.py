"""Shape admission and value validation for provider transcript sources."""

from kaizen_components.message_display import Message, text
from kaizen_components.denial_display import attach_denial

import json
import math
from typing import Any

from ..denials import KaizenDenied


def admit_source(provider: str, data: bytes) -> None:
    """Reject known history/response logs without rejecting new transcript event kinds."""
    for raw in data.split(b"\n"):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(row, dict):
            continue
        history = (("display" in row and "sessionId" in row and "type" not in row)
                   or {"session_id", "text", "ts"}.issubset(row))
        response = (str(row.get("type", "")).startswith("response.")
                    or ("metadata" in row and ("response" in row or "usage" in row)
                        and "payload" not in row))
        if history or response:
            raise attach_denial(KaizenDenied("DENIED_IMPORT_SOURCE_KIND", {
                "provider": provider,
                "required_action": (text('runtime.manage.session_intake.source.kind')).canonical,
            }, exit_code=2), required_action=text('runtime.manage.session_intake.source.kind'))
        kind = row.get("type")
        if provider == "codex":
            payload = row.get("payload")
            identity = payload.get("id") if isinstance(payload, dict) else None
            if kind == "session_meta" and isinstance(identity, str) and identity:
                return
        elif (isinstance(kind, str) and kind and isinstance(row.get("sessionId"), str) and row["sessionId"]) or \
                (kind in ("started", "result") and row.get("key")):
            return


def validate_value(value: Any, field: str) -> None:
    """Refuse values SQLite cannot represent without changing provider evidence."""
    reason = None
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            reason = text('runtime.manage.session_intake.value.unicode')
    elif isinstance(value, int):
        if not -(2 ** 63) <= value < 2 ** 63:
            reason = text('runtime.manage.session_intake.value.integer')
    elif isinstance(value, float):
        if not math.isfinite(value):
            reason = text('runtime.manage.session_intake.value.finite')
    elif value is not None:
        reason = text('runtime.manage.session_intake.value.scalar')
    if reason:
        raise attach_denial(KaizenDenied("DENIED_IMPORT_SOURCE_VALUE", {
            "field": field, "reason": reason.canonical if isinstance(reason, Message) else reason,
            "required_action": (text('runtime.manage.session_intake.value.action')).canonical,
        }, exit_code=2), reason=reason, required_action=text('runtime.manage.session_intake.value.action'))
