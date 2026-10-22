"""The normalized shape a parser returns and a writer consumes.

Pure by contract: a parser reads exactly the bytes it is handed and returns these structures. It
never mutates files, environment, database, clock, or runtime state. Raw record bytes never leave
the parser; only bounded normalized values do, each beside the hash and true byte length of its
full original.

A value longer than the bound is stored as a bounded prefix with ``truncated`` set, rather than
refusing the import, since a refusal would make one long tool result enough to
lose a whole session. The hash is always of the full original, so truncation is detectable and the
original remains provable.

Hidden reasoning is never stored: a ``thinking`` or ``reasoning`` part carries a hash and a byte
count with ``value`` left NULL.

Stored text is normalized; the hash beside it is always of the raw original. Normalization strips
the control characters the write guard refuses, which providers do emit inside tool output, so one
stray vertical tab cannot cost a whole session.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any
from kaizen_components.json_text import json_text

MAX_VALUE_BYTES = 16 * 1024
# Control characters the durable write guard refuses. Tab, line feed, and carriage return are the
# three it admits, so everything below U+0020 except those is replaced by a space.
_CONTROL_MAP = {code: " " for code in range(0x20) if code not in (0x09, 0x0A, 0x0D)}
_CONTROL_MAP[0x7F] = " "
# Substrings marking content that must never be normalized into storage.
SECRET_MARKERS = ("sk-ant-", "sk-proj-", "AKIA", "-----BEGIN")
# Part types whose text is reasoning and is therefore hashed but never stored.
HIDDEN_PART_TYPES = frozenset({"thinking", "reasoning", "encrypted_content"})


@dataclass(frozen=True)
class ParsedPart:
    """One element of a record's content, bounded and hashed."""

    part_index: int
    part_type: str
    value: str | None
    value_sha256: str
    value_bytes: int
    truncated: bool
    tool_name: str | None = None
    tool_use_id: str | None = None


@dataclass(frozen=True)
class ParsedRecord:
    """One transcript line, with its child-table payloads attached."""

    native_type: str
    kaizen_family: str
    occurred_at: str
    byte_start: int
    byte_length: int
    line: int
    columns: dict[str, Any] = field(default_factory=dict)
    parts: tuple[ParsedPart, ...] = ()
    children: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedSession:
    """Everything one transcript yields: session columns, records, and session-grained children."""

    provider: str
    native_session_id: str
    columns: dict[str, Any] = field(default_factory=dict)
    records: tuple[ParsedRecord, ...] = ()
    children: dict[str, list] = field(default_factory=dict)
    findings: tuple[str, ...] = ()


def clean_text(value: str) -> str:
    """Replace the control characters the durable write guard refuses with spaces."""
    return value.translate(_CONTROL_MAP)


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


def redacted(value: str) -> bool:
    return any(marker in value for marker in SECRET_MARKERS)


def bound_value(value: str, part_type: str = "") -> tuple[str | None, str, int, bool]:
    """Return ``(stored, sha256_of_full, true_bytes, truncated)`` for one normalized value.

    Hidden reasoning and anything carrying a secret marker store no value at all. Everything else
    stores up to the bound, truncated on a UTF-8 character boundary so the stored prefix is always
    decodable.
    """
    encoded = value.encode("utf-8", "surrogatepass")
    digest = hashlib.sha256(encoded).hexdigest()
    size = len(encoded)
    if part_type in HIDDEN_PART_TYPES or redacted(value):
        return None, digest, size, size > MAX_VALUE_BYTES
    if size <= MAX_VALUE_BYTES:
        return clean_text(value), digest, size, False
    return clean_text(encoded[:MAX_VALUE_BYTES].decode("utf-8", "ignore")), digest, size, True


def part(index: int, part_type: str, value: Any, *, tool_name: str | None = None,
         tool_use_id: str | None = None) -> ParsedPart:
    """Build one bounded part from a raw value of any JSON shape."""
    text = value if isinstance(value, str) else _compact(value)
    stored, digest, size, truncated = bound_value(text, part_type)
    return ParsedPart(
        part_index=index, part_type=part_type, value=stored, value_sha256=digest,
        value_bytes=size, truncated=truncated, tool_name=tool_name, tool_use_id=tool_use_id,
    )


def _compact(value: Any) -> str:
    if value is None:
        return ""
    try:
        return json_text(value, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return str(value)


def text_of(value: Any) -> str:
    """Normalize any JSON value to the text form stored for it."""
    return clean_text(value if isinstance(value, str) else _compact(value))


__all__ = ["HIDDEN_PART_TYPES", "MAX_VALUE_BYTES", "ParsedPart", "ParsedRecord", "ParsedSession",
           "SECRET_MARKERS", "bound_value", "clean_text", "part", "redacted", "sha256_text",
           "text_of"]
