"""Measure verbatim overlap between source and rewrite, ignoring text no patch touched."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from .markdown_patterns import _WORD_RE


def _alphanumeric_shadow(value: str) -> str:
    """Return a connector-insensitive, case-insensitive alphanumeric view."""

    return "".join(
        character.casefold()
        for character in value
        if character.isalnum()
    )


def _alphanumeric_shadow_with_positions(value: str) -> tuple[str, list[int]]:
    """Return the shadow plus the source offset for every shadow code point."""

    characters: list[str] = []
    positions: list[int] = []
    for index, character in enumerate(value):
        if not character.isalnum():
            continue
        folded = character.casefold()
        characters.append(folded)
        positions.extend([index] * len(folded))
    return "".join(characters), positions


def _verbatim_overlap(
    source: str, candidate: str, run_length: int
) -> tuple[int, int, list[str], str] | None:
    source_words = [match.group(0) for match in _WORD_RE.finditer(source)]
    candidate_words = [match.group(0) for match in _WORD_RE.finditer(candidate)]
    if len(source_words) < run_length:
        return None
    source_folded = [word.casefold() for word in source_words]
    candidate_folded = [word.casefold() for word in candidate_words]
    candidates: dict[tuple[str, ...], int] = {}
    if len(candidate_folded) >= run_length:
        for index in range(len(candidate_folded) - run_length + 1):
            candidates.setdefault(
                tuple(candidate_folded[index : index + run_length]), index
            )
    for source_index in range(len(source_folded) - run_length + 1):
        window = tuple(source_folded[source_index : source_index + run_length])
        if window in candidates:
            return (
                source_index,
                candidates[window],
                source_words[source_index : source_index + run_length],
                "word",
            )

    # Exact word tokenization is intentionally not the only originality view.
    # Without this second projection, inserting/removing ASCII whitespace or a
    # connector inside one copied word conceals an otherwise verbatim run.  The
    # comparison stays within the caller's source-owned logical prose unit.
    candidate_shadow, shadow_positions = _alphanumeric_shadow_with_positions(
        candidate
    )
    if not candidate_shadow:
        return None
    candidate_matches = list(_WORD_RE.finditer(candidate))
    for source_index in range(len(source_words) - run_length + 1):
        source_window = source_words[source_index : source_index + run_length]
        shadow_window = "".join(
            _alphanumeric_shadow(word) for word in source_window
        )
        if not shadow_window:
            continue
        shadow_index = candidate_shadow.find(shadow_window)
        if shadow_index < 0:
            continue
        source_offset = shadow_positions[shadow_index]
        candidate_word_index = sum(
            1 for match in candidate_matches if match.end() <= source_offset
        )
        return (
            source_index,
            candidate_word_index,
            source_window,
            "alphanumeric-shadow",
        )
    return None


def _sentinel_word(index: int) -> str:
    letters = []
    value = index
    while True:
        letters.append(chr(97 + value % 26))
        value //= 26
        if value == 0:
            break
    return "qsentinelq" + "".join(reversed(letters))


def _overlap_only_in_unpatched_text(
    document_text: str,
    unit: Mapping[str, Any],
    patch_map: Mapping[str, str],
    run_length: int,
    required_span_ids: tuple[str, ...] | None,
) -> bool:
    """Return whether authenticated model-owned prose has no prohibited run."""

    authenticated, overlap = _model_owned_overlap(
        document_text, unit, patch_map, run_length, required_span_ids
    )
    return authenticated and overlap is None


def _model_owned_overlap(
    document_text: str,
    unit: Mapping[str, Any],
    patch_map: Mapping[str, str],
    run_length: int,
    required_span_ids: tuple[str, ...] | None,
) -> tuple[bool, tuple[int, int, list[str], str] | None]:
    """Measure overlap using words from authenticated authored spans only.

    Source-owned words between authored spans become unequal boundary words, so
    they neither contribute to a run nor let two authored fragments on opposite
    sides of immutable prose form one. Punctuation-only gaps preserve adjacency.
    Missing authentication or malformed reconstruction fails closed by telling
    the caller to retain its full-unit finding.
    """

    try:
        if not required_span_ids:
            return False, None
        from ..campaign.span_selection import is_model_owned_span

        required_ids = frozenset(required_span_ids)
        patched_ids = frozenset(patch_map)
        required_spans = [
            span
            for span in unit["spans"]
            if is_model_owned_span(span, required_ids)
        ]
        patched_spans = [
            span
            for span in unit["spans"]
            if is_model_owned_span(span, patched_ids)
        ]
        if (
            not required_spans
            or {span.span_id for span in patched_spans}
            != {span.span_id for span in required_spans}
        ):
            return False, None
        spans = required_spans
        source_parts: list[str] = []
        candidate_parts: list[str] = []
        previous_end: int | None = None
        for index, span in enumerate(spans):
            start = span.start
            end = span.end
            if (
                type(start) is not int
                or type(end) is not int
                or start < 0
                or end < start
                or end > len(document_text)
                or (previous_end is not None and start < previous_end)
            ):
                return False, None
            if previous_end is not None:
                gap = document_text[previous_end:start]
                if _WORD_RE.search(gap):
                    source_parts.append(f" qsourceboundary{_sentinel_word(index)} ")
                    candidate_parts.append(f" qcandidateboundary{_sentinel_word(index)} ")
                else:
                    source_parts.append(" ")
                    candidate_parts.append(" ")
            replacement = patch_map.get(span.span_id)
            if not isinstance(replacement, str) or document_text[start:end] != span.text:
                return False, None
            source_parts.append(span.text)
            candidate_parts.append(replacement)
            previous_end = end
        return True, _verbatim_overlap(
            "".join(source_parts), "".join(candidate_parts), run_length
        )
    except Exception:
        return False, None
