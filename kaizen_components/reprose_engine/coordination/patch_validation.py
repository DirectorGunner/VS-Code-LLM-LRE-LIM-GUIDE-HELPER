"""Admit one runner's patches against the packet it claimed.

The scheduler lane and the single-file controller lane both accept runner output, and each used to
carry its own copy of these rules. A rule enforced in only one of them is a rule a runner routes
around by being run through the other lane, so both now call this.
"""

from __future__ import annotations

from typing import Any
from typing import Iterator
from typing import Mapping


# Printable ASCII, which every packet may use whether or not its source span does. The control
# characters are excluded here and refused separately, so a patch cannot smuggle one in as part of
# the always-allowed set.
_ASCII_REPERTOIRE = frozenset(chr(point) for point in range(0x20, 0x7F))

# What a span contributes to the characters its rewrite may use. `text` is the prose being
# rewritten; `heading` and `context` are the surrounding text the runner was shown, so a term
# carried down from either is a term the source document already spells that way.
_REPERTOIRE_FIELDS = ("text", "heading", "context")

FORBIDDEN_WHITESPACE = "\r\n\t"

# How many unusable characters one refusal names before it stops listing them. A refusal exists to
# be acted on, and a runner that introduced two hundred stray characters is fixed by seeing the
# first few.
MAX_REPORTED_CHARACTERS = 8


def span_repertoire(span: Mapping[str, Any]) -> frozenset[str]:
    """Return every character the source already uses at this span, plus printable ASCII.

    The rewrite is prose, so the characters it may spell with are the ones its own source spells
    with. An em-dash, a curly quote, an accented letter, or a micro sign that the source already
    carries stays available; anything genuinely new does not.
    """

    used: set[str] = set()
    for field in _REPERTOIRE_FIELDS:
        value = span.get(field)
        if isinstance(value, str):
            used.update(value)
    return frozenset(_ASCII_REPERTOIRE | used)


def unusable_characters(replacement: str, span: Mapping[str, Any]) -> tuple[str, ...]:
    """Return the characters in `replacement` the source span does not license, in order."""

    allowed = span_repertoire(span)
    return tuple(sorted(set(replacement) - allowed))


def _shaped_patches(
    patches: Any,
    spans: Any,
    *,
    error: type[Exception],
    label: str,
) -> Iterator[tuple[int, dict[str, str], Mapping[str, Any]]]:
    if not isinstance(spans, list):
        raise error("packet spans are absent")
    if not isinstance(patches, list) or len(patches) != len(spans):
        raise error(f"runner {label} count does not match the claimed packet")
    for index, (patch, span) in enumerate(zip(patches, spans, strict=True)):
        if not isinstance(patch, dict) or set(patch) != {"span_id", "replacement_text"}:
            raise error(f"{label} {index} has an invalid schema")
        if not isinstance(span, dict) or patch.get("span_id") != span.get("span_id"):
            raise error(f"{label} {index} is not in claimed span order")
        replacement = patch.get("replacement_text")
        if not isinstance(replacement, str):
            raise error(f"{label} {index} has an empty replacement")
        yield index, {"span_id": patch["span_id"], "replacement_text": replacement}, span


def _content_findings(
    index: int, patch: Mapping[str, str], span: Mapping[str, Any], label: str,
) -> list[dict[str, Any]]:
    replacement = patch["replacement_text"]
    findings: list[dict[str, Any]] = []

    def add(code: str, detail: str, **fields: Any) -> None:
        findings.append({"code": code, "span_id": patch["span_id"], "patch_index": index,
                         "detail": f"{label} {index} {detail}", **fields})

    if not replacement:
        add("RUNNER_PATCH_EMPTY", "has an empty replacement")
    if replacement != replacement.strip() or any(mark in replacement for mark in FORBIDDEN_WHITESPACE):
        add("RUNNER_PATCH_WHITESPACE", "contains forbidden whitespace")
    stray = unusable_characters(replacement, span)
    if stray:
        characters = [f"U+{ord(char):04X}" for char in stray]
        named = " ".join(characters[:MAX_REPORTED_CHARACTERS])
        add("RUNNER_PATCH_CHARACTERS", f"introduces characters its source span does not use: {named}",
            characters=characters)
    if replacement == span.get("text") and span.get("allow_unchanged") is not True:
        add("RUNNER_PATCH_NOOP", "is a no-op")
    return findings


def assess_patch_content(
    patches: Any, spans: Any, *, error: type[Exception], label: str = "patch",
) -> tuple[tuple[dict[str, str], ...], list[dict[str, Any]]]:
    """Authenticate the complete shape before returning exact text and content refusals."""

    rows = tuple(_shaped_patches(patches, spans, error=error, label=label))
    findings = [finding for index, patch, span in rows
                for finding in _content_findings(index, patch, span, label)]
    return tuple(patch for _, patch, _ in rows), findings


def validate_patches(
    patches: Any,
    spans: Any,
    *,
    error: type[Exception],
    label: str = "patch",
) -> tuple[dict[str, str], ...]:
    """Return the normalised patches, or raise `error` naming the first rule the runner broke.

    A patch is admitted when it matches its claimed span one for one, carries exactly the two
    fields, is nonempty, is free of edge and line whitespace, changes something, and spells itself
    with characters its source span already uses.
    """

    normalized: list[dict[str, str]] = []
    for index, patch, span in _shaped_patches(patches, spans, error=error, label=label):
        findings = _content_findings(index, patch, span, label)
        if findings:
            raise error(findings[0]["detail"])
        normalized.append(patch)
    return tuple(normalized)


__all__ = [
    "FORBIDDEN_WHITESPACE",
    "MAX_REPORTED_CHARACTERS",
    "assess_patch_content",
    "span_repertoire",
    "unusable_characters",
    "validate_patches",
]
