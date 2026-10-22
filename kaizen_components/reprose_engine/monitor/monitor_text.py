"""Bound untrusted text before presenting it on monitor GUI surfaces."""

from __future__ import annotations

import unicodedata


OMISSION_SUFFIX = " ... [content omitted by display bound]"


def _escaped_character(character: str) -> str:
    category = unicodedata.category(character)
    if category.startswith("C") or category in {"Zl", "Zp"}:
        value = ord(character)
        return f"\\u{value:04x}" if value <= 0xFFFF else f"\\U{value:08x}"
    return character


def bounded_display_text(value: object, limit: int) -> str:
    """Escape active Unicode and return at most ``limit`` display characters."""

    if type(limit) is not int or limit < len(OMISSION_SUFFIX):
        raise ValueError("display text limit is too small")
    rendered = value if isinstance(value, str) else str(value)
    full: list[str] = []
    count = 0
    for character in rendered:
        escaped = _escaped_character(character)
        if count + len(escaped) > limit:
            break
        full.append(escaped)
        count += len(escaped)
    else:
        return "".join(full)
    budget = limit - len(OMISSION_SUFFIX)
    prefix: list[str] = []
    count = 0
    for character in rendered:
        escaped = _escaped_character(character)
        if count + len(escaped) > budget:
            break
        prefix.append(escaped)
        count += len(escaped)
    return "".join(prefix) + OMISSION_SUFFIX


__all__ = ("OMISSION_SUFFIX", "bounded_display_text")
