"""Provide deterministic content hashes and text-field validation gates."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any
from .language_text import word
from kaizen_components.message_display import exception

from .configuration_settings import integer, integers
from .denials import KaizenDenied


# Text bounds are declared in configuration.toml and resolved by configuration_settings.
# Spelling a number here would put a limit somewhere no operator looks.
_SUMMARY_CHARACTER_KEY = "record_text.summary_character_limit"
_FIELD_CHARACTER_KEY = "record_text.field_character_limit"


def utc_text_hash(payload: dict[str, Any]) -> str:
    """Canonical-JSON (sort_keys, compact, UTF-8) SHA-256 of payload dict; deterministic. "utc_" prefix carries no time semantics."""
    normalized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    """Streaming 1 MiB-chunk SHA-256 of file at path; returns hex digest."""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def word_count(text: str) -> int:
    """Count whitespace-delimited tokens; return zero for empty input."""
    if not isinstance(text, str):
        raise exception(TypeError, "runtime.savmi.text_errors.string_required")
    return len(text.split())


def character_count(text: str) -> int:
    """Count Unicode code points; return zero for empty input."""
    if not isinstance(text, str):
        raise exception(TypeError, "runtime.savmi.text_errors.string_required")
    return len(text)


def validate_summary(summary: str, *, required: bool = True, where: str | None = None) -> None:
    """Raises KaizenDenied if required-and-empty (SUMMARY_REQUIRED) or over the summary character limit; else None.

    The bound is operator-adjustable and applies to the summary of every record type.

    ``where`` names which record the summary belongs to. One payload can carry a plan and its
    tasks, so a denial reporting only "summary" leaves the caller to guess which of them it means.
    """
    field = f"{where}.summary" if where else "summary"
    if not summary and required:
        raise KaizenDenied(
            "DENIED_SUMMARY_REQUIRED",
            {"field": field, "required_action": word('runtime.savmi.boundary.summary_required')},
            exit_code=2,
        )
    if summary:
        validate_character_limit(field, summary, limit=integer(_SUMMARY_CHARACTER_KEY))


def _splittable(field: str) -> bool:
    """Whether a field can be split into child entries.

    The field may arrive qualified by the record it belongs to, as in ``tasks[0].body``. Whether
    it can be split is a property of the field, not of which record carries it.
    """
    bare = field.rsplit(".", 1)[-1]
    return bare == "body" or bare == "text" or bare.endswith("_body")


def _character_chunks(value: str, limit: int) -> int | None:
    """Count the children that hold the value's words in order, each within the character limit.

    Words are joined by single spaces. Return ``None`` when one word alone exceeds the limit,
    because no split at word boundaries can then fit, or when the words fit one child.
    """
    chunks, used = 0, 0
    for token in value.split():
        size = len(token)
        if size > limit:
            return None
        if chunks and used + 1 + size <= limit:
            used += 1 + size
        else:
            chunks, used = chunks + 1, size
    return chunks if chunks > 1 else None


def validate_character_limit(field: str, value: str, *, limit: int) -> None:
    """Deny a field holding more Unicode code points than its limit.

    The character count alone decides whether a value is refused. A body/text field over 130% is
    offered child splitting, counted at word boundaries, when its words can fit the limit.
    """
    value = value or ""
    characters = character_count(value)
    if characters <= limit:
        return
    chunks = _character_chunks(value, limit) if _splittable(field) and characters > int(limit * 1.3) else None
    if chunks is None:
        raise KaizenDenied(
            "DENIED_FIELD_CHARACTER_LIMIT",
            {
                "field": field,
                "characters": characters,
                "limit": limit,
                "required_action": word('runtime.savmi.boundary.field_characters', field=field, limit=limit),
            },
            exit_code=2,
        )
    raise KaizenDenied(
        "DENIED_FIELD_SPLIT_REQUIRED",
        {
            "field": field,
            "characters": characters,
            "words": word_count(value),
            "limit": limit,
            "required_action": word('runtime.savmi.boundary.field_split', chunks=chunks),
        },
        exit_code=2,
    )


def validate_word_limit(field: str, value: str, *, limit: int) -> None:
    """Deny over-limit atomic fields; suggest child splitting only for body/text fields over 130%."""
    words = word_count(value or "")
    if words <= limit:
        return
    split_threshold = int(limit * 1.3)
    if words <= split_threshold or not _splittable(field):
        raise KaizenDenied(
            "DENIED_FIELD_WORD_LIMIT",
            {
                "field": field,
                "words": words,
                "limit": limit,
                "required_action": word('runtime.savmi.boundary.field_words', field=field, limit=limit),
            },
            exit_code=2,
        )
    chunks = math.ceil(words / limit)
    raise KaizenDenied(
        "DENIED_FIELD_SPLIT_REQUIRED",
        {
            "field": field,
            "words": words,
            "limit": limit,
            "required_action": word('runtime.savmi.boundary.field_split', chunks=chunks),
        },
        exit_code=2,
    )


def validate_text_fields(
    fields: dict[str, str], *, summary_required: bool = True, where: str | None = None,
    record_type: str | None = None,
) -> None:
    """Validate summary and each field against its configured bound.

    record_type selects record_text.<type>_<field>_character_limit; an omitted type uses the
    shared field character fallback. where labels denials independently of the configuration
    key. Resolve the non-summary bounds together so each comes from the same snapshot.
    """
    validate_summary(fields.get("summary", ""), required=summary_required, where=where)
    remaining = [name for name in fields if name != "summary"]
    if not remaining:
        return
    keys = {name: f"record_text.{record_type}_{name}_character_limit" if record_type else _FIELD_CHARACTER_KEY
            for name in remaining}
    bounds = integers(*dict.fromkeys(keys.values()))
    for name in remaining:
        validate_character_limit(f"{where}.{name}" if where else name, fields[name] or "", limit=bounds[keys[name]])
