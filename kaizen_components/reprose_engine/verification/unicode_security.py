"""Report unsafe controls, confusable skeletons, normalization traps, and script mixing."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from .cpp_patterns import _UNICODE_TOKEN_RE
from .markdown_patterns import _FENCE_OPEN_RE
from .unicode_tables import _BIDI_CONTROLS, _CONFUSABLE_ASCII
from .verdicts import Finding, _SpanView, _exact_text_equal, _finding


def _is_escaped_character(value: str, index: int) -> bool:
    backslashes = 0
    cursor = index - 1
    while cursor >= 0 and value[cursor] == "\\":
        backslashes += 1
        cursor -= 1
    return backslashes % 2 == 1


def _extract_fenced_blocks(text: str) -> tuple[str, ...]:
    lines = text.splitlines(keepends=True)
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index].rstrip("\r\n")
        opening = _FENCE_OPEN_RE.match(line)
        if not opening:
            index += 1
            continue
        marker = opening.group(2)
        character = marker[0]
        minimum = len(marker)
        start = index
        index += 1
        while index < len(lines):
            possible_close = lines[index].rstrip("\r\n")
            if re.match(
                rf"^ {{0,3}}{re.escape(character)}{{{minimum},}}[ \t]*$",
                possible_close,
            ):
                index += 1
                break
            index += 1
        blocks.append("".join(lines[start:index]))
    return tuple(blocks)


def _unescaped_pipe_count(line: str) -> int:
    count = 0
    backslashes = 0
    for character in line:
        if character == "\\":
            backslashes += 1
            continue
        if character == "|" and backslashes % 2 == 0:
            count += 1
        backslashes = 0
    return count


def _unsafe_controls(text: str) -> list[str]:
    result: list[str] = []
    for character in text:
        if character in {"\n", "\r", "\t", "\ufeff"} or character in _BIDI_CONTROLS:
            continue
        if unicodedata.category(character) in {"Cc", "Cf", "Cs"}:
            result.append(character)
    return result


def _is_default_ignorable(character: str) -> bool:
    codepoint = ord(character)
    if unicodedata.category(character) == "Cf":
        return True
    return (
        codepoint == 0x034F
        or 0x115F <= codepoint <= 0x1160
        or 0x17B4 <= codepoint <= 0x17B5
        or 0x180B <= codepoint <= 0x180F
        or 0x3164 == codepoint
        or 0xFE00 <= codepoint <= 0xFE0F
        or 0xFFA0 == codepoint
        or 0x1BCA0 <= codepoint <= 0x1BCA3
        or 0x1D173 <= codepoint <= 0x1D17A
        or 0xE0000 <= codepoint <= 0xE0FFF
    )


def _unicode_token_sequences(text: str) -> tuple[str, ...]:
    tokens: list[str] = []
    start: int | None = None
    for index, character in enumerate(text):
        category = unicodedata.category(character)
        token_character = (
            category[0] in {"L", "M", "N"}
            or category == "Pc"
            or _is_default_ignorable(character)
        )
        if token_character and start is None:
            start = index
        elif not token_character and start is not None:
            tokens.append(text[start:index])
            start = None
    if start is not None:
        tokens.append(text[start:])
    return tuple(tokens)


def _normalization_sensitive_sequence(text: str) -> tuple[str, ...]:
    return tuple(
        token
        for token in _unicode_token_sequences(text)
        if any(
            unicodedata.normalize(form, token) != token
            for form in ("NFC", "NFD", "NFKC", "NFKD")
        )
    )


def _unicode_security_findings(
    span: _SpanView,
    candidate: str,
) -> list[Finding]:
    findings: list[Finding] = []
    source_tokens = [match.group(0) for match in _UNICODE_TOKEN_RE.finditer(span.text)]
    candidate_tokens = [match.group(0) for match in _UNICODE_TOKEN_RE.finditer(candidate)]
    source_token_set = set(source_tokens)
    source_ascii = {token for token in source_tokens if token.isascii()}

    confusable_pairs: list[dict[str, str]] = []
    mixed_tokens: list[str] = []
    for token in candidate_tokens:
        if token in source_token_set:
            continue
        scripts = _token_scripts(token)
        if len(scripts) > 1:
            mixed_tokens.append(token)
        if not token.isascii():
            skeleton = _confusable_skeleton(token)
            if skeleton.isascii() and skeleton in source_ascii and skeleton != token:
                confusable_pairs.append({"source": skeleton, "candidate": token})
    if confusable_pairs:
        findings.append(
            _finding(
                "ENC",
                "ENC_CONFUSABLE_INTRODUCED",
                "Candidate replaces an ASCII source token with Unicode lookalikes.",
                span_id=span.span_id,
                pairs=confusable_pairs[:16],
            )
        )
    if mixed_tokens:
        findings.append(
            _finding(
                "ENC",
                "ENC_MIXED_SCRIPT_INTRODUCED",
                "Candidate introduces a mixed-script token.",
                span_id=span.span_id,
                tokens=mixed_tokens[:16],
            )
        )

    canonical_pairs = _canonical_equivalent_pairs(span.text, candidate)
    if canonical_pairs:
        findings.append(
            _finding(
                "ENC",
                "ENC_CANONICAL_EQUIVALENCE_DRIFT",
                "Canonically equivalent text uses different Unicode code points.",
                span_id=span.span_id,
                pairs=canonical_pairs[:16],
            )
        )
    return findings


def _token_scripts(token: str) -> frozenset[str]:
    scripts: set[str] = set()
    for character in token:
        if not character.isalpha():
            continue
        name = unicodedata.name(character, "")
        for script in ("LATIN", "CYRILLIC", "GREEK"):
            if script in name:
                scripts.add(script)
                break
    return frozenset(scripts)


def _confusable_skeleton(token: str) -> str:
    output: list[str] = []
    for character in token:
        if character in _CONFUSABLE_ASCII:
            output.append(_CONFUSABLE_ASCII[character])
            continue
        compatibility = unicodedata.normalize("NFKC", character)
        output.append(compatibility if compatibility.isascii() else character)
    return "".join(output)


def _canonical_equivalent_pairs(source: str, candidate: str) -> list[dict[str, str]]:
    pairs: list[dict[str, str]] = []
    if not _exact_text_equal(source, candidate) and (
        unicodedata.normalize("NFC", source) == unicodedata.normalize("NFC", candidate)
        or unicodedata.normalize("NFD", source) == unicodedata.normalize("NFD", candidate)
    ):
        pairs.append({"source": source, "candidate": candidate})
        return pairs

    source_by_nfd: dict[str, list[str]] = {}
    for match in _UNICODE_TOKEN_RE.finditer(source):
        value = match.group(0)
        source_by_nfd.setdefault(unicodedata.normalize("NFD", value), []).append(value)
    # A token drifts only in a form its source never uses: a source that shows a character both precomposed and
    # decomposed holds each form exactly.
    for match in _UNICODE_TOKEN_RE.finditer(candidate):
        value = match.group(0)
        equivalents = source_by_nfd.get(unicodedata.normalize("NFD", value), ())
        if equivalents and not any(_exact_text_equal(source_value, value) for source_value in equivalents):
            pairs.append({"source": equivalents[0], "candidate": value})
    return pairs


def _non_ascii_space_positions(value: str) -> tuple[tuple[int, str], ...]:
    """Return source-relative positions of every non-ASCII whitespace code point."""

    return tuple(
        (index, character)
        for index, character in enumerate(value)
        if ord(character) > 0x7F
        and (character.isspace() or unicodedata.category(character) == "Zs")
    )


def _substring_positions(value: str, marker: str) -> list[int]:
    positions: list[int] = []
    start = 0
    while True:
        index = value.find(marker, start)
        if index < 0:
            return positions
        positions.append(index)
        start = index + max(1, len(marker))


def _visible_positioned_characters(
    values: Sequence[tuple[int, str]],
) -> list[dict[str, Any]]:
    return [
        {"index": index, "character": _visible_unicode(character)}
        for index, character in values
    ]


def _counter_chars(counter: Counter[str]) -> list[dict[str, Any]]:
    return [
        {"character": _visible_unicode(character), "count": counter[character]}
        for character in sorted(counter, key=ord)
    ]


def _visible_unicode(value: str) -> str:
    return " ".join(f"U+{ord(character):04X}" for character in value)


def _visible_sequence(value: Sequence[str]) -> list[str]:
    return [_visible_unicode(character) for character in value]


def _ordered_counter_items(
    values: Sequence[tuple[str, str]],
    wanted: Counter[tuple[str, str]],
) -> list[tuple[str, str]]:
    remaining = wanted.copy()
    result: list[tuple[str, str]] = []
    for value in values:
        if remaining[value] > 0:
            result.append(value)
            remaining[value] -= 1
    return result


def _token_details(tokens: Sequence[tuple[str, str]]) -> list[dict[str, str]]:
    return [
        {"kind": kind, "value": value}
        for kind, value in list(tokens)[:32]
    ]


def _member(value: Any, name: str, default: Any) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)
