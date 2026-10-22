"""Undo cp1252 misdecoding in source text, one line at a time.

Mojibake of this shape is UTF-8 bytes that were once decoded as cp1252, so the repair is to encode
back through cp1252 and decode as UTF-8. Every check in `encoding_checks` compares source against
candidate, which by construction can never see damage that was already in the source. This is the
absolute reading: it looks at the source alone.

Repair is per line so that a document mixing damaged and undamaged text is still repaired, and so
that the line count never moves. A span's `line_index` addresses its source, and a repair that
shifted lines would invalidate every coordinate the parser recorded.
"""

from __future__ import annotations

from .unicode_tables import _MOJIBAKE_MARKERS


def _marker_count(text: str) -> int:
    return sum(text.count(marker) for marker in _MOJIBAKE_MARKERS)


def repair_line(line: str) -> str:
    """Return the repaired line, or the line unchanged when the repair does not clearly apply.

    A line is only rewritten when it carries a marker, survives the cp1252 round-trip, and comes
    out with strictly fewer markers than it went in with. Text that legitimately spells a marker
    character, such as a Unicode reference documenting it, fails that last test and is left alone.
    """

    if not _marker_count(line):
        return line
    try:
        candidate = line.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return line
    if candidate == line or _marker_count(candidate) >= _marker_count(line):
        return line
    return candidate


def repair_text(text: str) -> tuple[str, bool]:
    """Return the repaired text and whether any line changed."""

    if not _marker_count(text):
        return text, False
    lines = text.split("\n")
    repaired = [repair_line(line) for line in lines]
    if repaired == lines:
        return text, False
    return "\n".join(repaired), True


def repair_bytes(raw: bytes) -> tuple[bytes, bool]:
    """Return the repaired UTF-8 bytes and whether any line changed.

    Bytes that are not valid UTF-8 are returned untouched: this repairs a decoding mistake that
    already produced valid UTF-8, and refusing undecodable input is the parser's job, not this one.
    """

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw, False
    repaired, changed = repair_text(text)
    if not changed:
        return raw, False
    return repaired.encode("utf-8"), True


__all__ = ["repair_bytes", "repair_line", "repair_text"]
