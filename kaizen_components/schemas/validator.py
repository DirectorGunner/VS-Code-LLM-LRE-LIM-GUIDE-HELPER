"""Dependency-light structural validator for durable Kaizen record payloads.

This is the authoritative gate: it enforces required fields, rejects invented
fields, checks field types/enums/ranges, and defers text-length checks to the
existing :mod:`kaizen_components.hashing` helpers so word/sentence limits have a
single source of truth. A JSON Schema accelerator (``jsonschema``) is optional
and layered on top in :mod:`kaizen_components.schemas` -- it never replaces this.
"""

from __future__ import annotations

import json
from typing import Any

from ..denials import KaizenDenied
from ..hashing import validate_summary, validate_word_limit


_PY_TYPES: dict[str, type | tuple[type, ...]] = {
    "str": str,
    "int": int,
    "float": (int, float),
    "bool": bool,
    "list": list,
    "dict": dict,
}

_MODEL_IO_BASE_KEYS = frozenset({
    "model_io_id",
    "direction",
    "boundary_kind",
    "payload_bytes",
    "payload_sha256",
    "previous_delivery_state",
    "delivery_state",
})
_MODEL_IO_OUTBOUND_BOUNDARIES = frozenset({
    "query_configuration", "user_message", "callback_output", "control_request",
})
_MODEL_IO_INBOUND_BOUNDARIES = frozenset({"sdk_message", "callback_input", "control_result"})
_MODEL_IO_REVISION_SOURCES = frozenset({"user_message", "callback_output", "control_request"})
_MODEL_IO_TRANSITIONS = frozenset({
    ("prepared", "accepted"),
    ("prepared", "uncertain"),
    ("accepted", "committed"),
    ("accepted", "uncertain"),
})
_MODEL_IO_MAX_BYTES = 33_554_432


def _deny_model_io_event_body(field: str, reason: str) -> None:
    """Reject an unsafe model-I/O event body without echoing payload bytes or free-form content."""

    raise KaizenDenied(
        "DENIED_MODEL_IO_EVENT_BODY",
        {"field": field, "reason": reason, "required_action": "emit the exact D15 model_io:point body"},
        exit_code=2,
    )


def _is_sha256(value: Any) -> bool:
    """Return whether ``value`` is one lowercase 64-character SHA-256 hexadecimal digest."""

    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def validate_model_io_event_body(raw_body: Any) -> dict[str, Any]:
    """Validate one strict D15 ``model_io:point`` body and return its decoded object.

    The validator accepts a JSON string (the durable ``agent_events.body`` representation) or an
    already-decoded object, rejects every unknown/conditional key combination, enforces creation and
    transition states, and never includes exact model payloads in a denial.
    """

    try:
        body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise KaizenDenied(
            "DENIED_MODEL_IO_EVENT_BODY",
            {"field": "body", "reason": "invalid JSON", "required_action": "emit a JSON object"},
            exit_code=2,
        ) from error
    if not isinstance(body, dict):
        _deny_model_io_event_body("body", "must be a JSON object")

    direction = body.get("direction")
    boundary = body.get("boundary_kind")
    allowed_keys = set(_MODEL_IO_BASE_KEYS)
    if boundary == "query_configuration":
        allowed_keys.add("context_sha256")
    elif direction == "internal" and boundary == "revision":
        allowed_keys.update(("revises_model_io_id", "author"))
    elif direction == "outbound" and boundary in _MODEL_IO_REVISION_SOURCES:
        allowed_keys.add("source_revision_id")
    if set(body) != allowed_keys and not (
        direction == "outbound"
        and boundary in _MODEL_IO_REVISION_SOURCES
        and set(body) == allowed_keys - {"source_revision_id"}
    ):
        _deny_model_io_event_body("keys", "missing, unknown, or invalid conditional keys")

    for field in ("model_io_id", "direction", "boundary_kind", "delivery_state"):
        if not isinstance(body.get(field), str) or not body[field]:
            _deny_model_io_event_body(field, "must be a non-empty string")
    payload_bytes = body.get("payload_bytes")
    if isinstance(payload_bytes, bool) or not isinstance(payload_bytes, int) or not 0 <= payload_bytes <= _MODEL_IO_MAX_BYTES:
        _deny_model_io_event_body("payload_bytes", "must be an integer from 0 through 33554432")
    if not _is_sha256(body.get("payload_sha256")):
        _deny_model_io_event_body("payload_sha256", "must be lowercase SHA-256 hexadecimal")

    state = body["delivery_state"]
    previous = body["previous_delivery_state"]
    if direction == "outbound" and boundary in _MODEL_IO_OUTBOUND_BOUNDARIES:
        if state not in {"prepared", "accepted", "committed", "uncertain"}:
            _deny_model_io_event_body("delivery_state", "invalid outbound state")
        if previous is None and state != "prepared":
            _deny_model_io_event_body("previous_delivery_state", "outbound creation must enter prepared")
        if previous is not None and (previous, state) not in _MODEL_IO_TRANSITIONS:
            _deny_model_io_event_body("delivery_state", "invalid outbound transition")
    elif direction == "inbound" and boundary in _MODEL_IO_INBOUND_BOUNDARIES:
        if previous is not None or state != "committed":
            _deny_model_io_event_body("delivery_state", "inbound creation must be terminal committed")
    elif direction == "internal" and boundary == "revision":
        if previous is not None or state != "recorded":
            _deny_model_io_event_body("delivery_state", "revision creation must be terminal recorded")
    else:
        _deny_model_io_event_body("direction", "direction and boundary_kind do not form a D15 occurrence")

    if boundary == "query_configuration" and not _is_sha256(body.get("context_sha256")):
        _deny_model_io_event_body("context_sha256", "must be lowercase SHA-256 hexadecimal")
    if direction == "internal":
        if not isinstance(body.get("revises_model_io_id"), str) or not body["revises_model_io_id"]:
            _deny_model_io_event_body("revises_model_io_id", "must be a non-empty model-I/O id")
        if body.get("author") != "user":
            _deny_model_io_event_body("author", "must be user")
    source_revision_id = body.get("source_revision_id")
    if source_revision_id is not None and (not isinstance(source_revision_id, str) or not source_revision_id):
        _deny_model_io_event_body("source_revision_id", "must be a non-empty revision id")
    return body


def _type_ok(value: Any, type_name: str) -> bool:
    """Accept six declared types or explicit ``any``; reject unknown names and bool-as-number."""
    if type_name == "any":
        return True
    expected = _PY_TYPES.get(type_name)
    if expected is None:
        return False
    if type_name in ("int", "float") and isinstance(value, bool):
        # bool is a subclass of int; a numeric field should not accept True/False.
        return False
    return isinstance(value, expected)


def validate_against_spec(
    payload: dict[str, Any], spec: dict[str, Any], *, record_type: str,
) -> dict[str, Any]:
    """Validate ``payload`` against a compact Kaizen schema ``spec``.

    Raises :class:`KaizenDenied` (exit code 2) on the first violation; returns the
    payload unchanged on success.

    ``required`` means present and neither ``None`` nor an empty string; falsy-but-valid
    values (``0``, ``False``, ``[]``) count as present.
    """
    if not isinstance(payload, dict):
        raise KaizenDenied(
            "DENIED_SCHEMA_TYPE",
            {
                "record_type": record_type,
                "reason": "payload must be a JSON object",
                "required_action": "resubmit the payload as a JSON object",
            },
            exit_code=2,
        )

    fields: dict[str, Any] = spec.get("fields", {})
    required: list[str] = spec.get("required", [])
    allow_extra: bool = spec.get("allow_extra", False)

    missing = [
        name for name in required
        if payload.get(name) is None or (isinstance(payload.get(name), str) and not payload.get(name).strip())
    ]
    if missing:
        raise KaizenDenied(
            "DENIED_SCHEMA_REQUIRED",
            {
                "record_type": record_type,
                "fields": missing,
                "required_action": f"resubmit with {', '.join('--' + m.replace('_', '-') for m in missing)}",
            },
            exit_code=2,
        )

    if not allow_extra:
        unknown = [name for name in payload if name not in fields]
        if unknown:
            raise KaizenDenied(
                "DENIED_SCHEMA_UNKNOWN_FIELDS",
                {
                    "record_type": record_type,
                    "fields": unknown,
                    "required_action": "remove fields not in the schema; do not invent fields",
                },
                exit_code=2,
            )

    for name, rule in fields.items():
        type_name = rule.get("type", "any")
        if type_name != "any" and type_name not in _PY_TYPES:
            raise KaizenDenied(
                "DENIED_SCHEMA_FIELD_TYPE",
                {
                    "record_type": record_type,
                    "field": name,
                    "expected": type_name,
                    "required_action": "declare a supported schema field type",
                },
                exit_code=2,
            )
        if name not in payload or payload[name] is None:
            continue
        value = payload[name]
        if not _type_ok(value, type_name):
            raise KaizenDenied(
                "DENIED_SCHEMA_FIELD_TYPE",
                {
                    "record_type": record_type,
                    "field": name,
                    "expected": type_name,
                    "required_action": f"resubmit {name} as type {type_name}",
                },
                exit_code=2,
            )

        enum = rule.get("enum")
        if enum is not None and not any(type(value) is type(option) and value == option for option in enum):
            raise KaizenDenied(
                "DENIED_SCHEMA_ENUM",
                {
                    "record_type": record_type,
                    "field": name,
                    "value": value,
                    "allowed": list(enum),
                    "required_action": f"use an allowed value for {name}",
                },
                exit_code=2,
            )

        if isinstance(value, str):
            if value == "" and name not in required:
                continue
            if rule.get("summary"):
                validate_summary(value, required=name in required)
            elif "max_words" in rule:
                maximum_words = rule["max_words"]
                if isinstance(maximum_words, bool) or not isinstance(maximum_words, int) or maximum_words < 0:
                    raise KaizenDenied(
                        "DENIED_SCHEMA_SPEC_INVALID",
                        {"record_type": record_type, "field": name, "reason": "max_words must be a non-negative integer"},
                        exit_code=2,
                    )
                validate_word_limit(name, value, limit=maximum_words)

        if type_name in ("int", "float"):
            for bound_name in ("min", "max"):
                bound = rule.get(bound_name)
                if bound_name in rule and (isinstance(bound, bool) or not isinstance(bound, (int, float))):
                    raise KaizenDenied(
                        "DENIED_SCHEMA_SPEC_INVALID",
                        {"record_type": record_type, "field": name, "reason": f"{bound_name} must be numeric"},
                        exit_code=2,
                    )
            if "min" in rule and value < rule["min"]:
                raise KaizenDenied(
                    "DENIED_SCHEMA_RANGE",
                    {
                        "record_type": record_type,
                        "field": name,
                        "value": value,
                        "min": rule["min"],
                        "required_action": f"{name} must be >= {rule['min']}",
                    },
                    exit_code=2,
                )
            if "max" in rule and value > rule["max"]:
                raise KaizenDenied(
                    "DENIED_SCHEMA_RANGE",
                    {
                        "record_type": record_type,
                        "field": name,
                        "value": value,
                        "max": rule["max"],
                        "required_action": f"{name} must be <= {rule['max']}",
                    },
                    exit_code=2,
                )

    if record_type == "agent_event" and payload.get("event_kind") == "model_io":
        validate_model_io_event_body(payload.get("body"))
    return payload


def to_json_schema(spec: dict[str, Any]) -> dict[str, Any]:
    """Project a compact Kaizen spec onto a Draft 2020-12 JSON Schema.

    Used only by the optional ``jsonschema`` accelerator; the compact spec stays
    authoritative. Only structural rules (type/enum/min/max) are projected -- text-length
    limits (``summary``/``max_words``) remain enforced solely by the stdlib validator.
    """
    json_types = {
        "str": "string",
        "int": "integer",
        "float": "number",
        "bool": "boolean",
        "list": "array",
        "dict": "object",
    }
    properties: dict[str, Any] = {}
    for name, rule in spec.get("fields", {}).items():
        prop: dict[str, Any] = {}
        mapped = json_types.get(rule.get("type", "any"))
        if mapped is not None:
            prop["type"] = mapped
        if "enum" in rule:
            prop["enum"] = list(rule["enum"])
        if "min" in rule:
            prop["minimum"] = rule["min"]
        if "max" in rule:
            prop["maximum"] = rule["max"]
        properties[name] = prop
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": properties,
        "required": list(spec.get("required", [])),
        "additionalProperties": bool(spec.get("allow_extra", False)),
    }
