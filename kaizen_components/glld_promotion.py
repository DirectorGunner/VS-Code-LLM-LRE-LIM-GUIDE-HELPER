"""Atomic promotions along the lesson pipeline: a LEARNING whose root cause the evidence establishes becomes a LEARNED, and a LEARNED becomes a GOTCHA."""
from __future__ import annotations

from typing import Any
from kaizen_components.language_text import flag, word
from kaizen_components.denials import KaizenDenied
from kaizen_components.glld_records import optional_text
from kaizen_components.hashing import validate_text_fields


def _required_id(args: Any, name: str, what: str) -> str:
    value = getattr(args, name, None)
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_ID_REQUIRED",
            {"field": name, "required_action": word('runtime.savmi.boundary.promotion_id', name=name, what=what, flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    return value.strip()


def _optional_id(args: Any, name: str) -> str | None:
    value = getattr(args, name, None)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": name, "expected": word('runtime.core.answer.nonblank_identifier_null'), "required_action": word('runtime.savmi.boundary.optional_id', name=name)},
            exit_code=2,
        )
    return value.strip()


def _required_text(args: Any, name: str) -> str:
    value = optional_text(args, name)
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [name], "required_action": word('runtime.savmi.boundary.required_text', name=name)},
            exit_code=2,
        )
    return value.strip()


def _fields(args: Any, *, kind: str, scope: str, task_id: str, title: str, summary: str, body: str, leaf: str) -> dict[str, Any]:
    validate_text_fields({"title": title, "summary": summary, "body": body}, record_type=kind)
    return {
        "scope": getattr(args, "scope", None) or scope,
        "status": "active",
        "title": title,
        "summary": summary,
        "body": body,
        "source_task_id": getattr(args, "task_id", None) or task_id or "",
        "source_command": leaf,
        "writer_role": getattr(args, "writer_role", None) or "agent",
    }



__all__ = []

