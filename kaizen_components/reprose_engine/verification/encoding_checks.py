"""Report encoding damage, suspicious literals, and mojibake across a rewritten document.

A character a source holds and a rewording must keep, such as a no-break space, a U+FEFF or a replacement character,
is compared by count, never by index, since rewording the text before it moves it; only a leading byte order mark
keeps its place."""

from __future__ import annotations

import unicodedata
from collections import Counter
from .unicode_security import (
    _counter_chars,
    _is_default_ignorable,
    _non_ascii_space_positions,
    _normalization_sensitive_sequence,
    _substring_positions,
    _unicode_security_findings,
    _unsafe_controls,
    _visible_positioned_characters,
    _visible_sequence,
    _visible_unicode,
)
from .unicode_tables import _BIDI_CONTROLS
from .verdicts import Finding, VerificationPolicy, _SpanView, _finding


def _encoding_findings(
    span: _SpanView,
    candidate: str,
    policy: VerificationPolicy,
) -> list[Finding]:
    findings: list[Finding] = []
    markers: list[tuple[str, str, str]] = [
        ("???", "ENC_LITERAL_QMARKS_INTRODUCED", "literal ??? marker")
    ]
    for marker in policy.suspicious_literals:
        markers.append(
            (
                marker,
                (
                    "ENC_REPLACEMENT_INTRODUCED"
                    if marker == "\ufffd"
                    else "ENC_SUSPICIOUS_LITERAL_DRIFT"
                ),
                (
                    "U+FFFD replacement character"
                    if marker == "\ufffd"
                    else "configured suspicious literal"
                ),
            )
        )
    for marker, code, label in markers:
        added = candidate.count(marker) - span.text.count(marker)
        if added > 0:
            findings.append(
                _finding(
                    "ENC",
                    code,
                    f"Candidate introduces a new {label}.",
                    span_id=span.span_id,
                    added=added,
                )
            )
    for marker in policy.mojibake_markers:
        added = candidate.count(marker) - span.text.count(marker)
        if added > 0:
            findings.append(
                _finding(
                    "ENC",
                    "ENC_MOJIBAKE_INTRODUCED",
                    "Candidate introduces a known mojibake marker.",
                    span_id=span.span_id,
                    marker=_visible_unicode(marker),
                    added=added,
                )
            )

    source_controls = Counter(_unsafe_controls(span.text))
    candidate_controls = Counter(_unsafe_controls(candidate))
    introduced_controls = candidate_controls - source_controls
    if introduced_controls:
        findings.append(
            _finding(
                "ENC",
                "ENC_CONTROL_INTRODUCED",
                "Candidate introduces a disallowed control character.",
                span_id=span.span_id,
                characters=_counter_chars(introduced_controls),
            )
        )

    source_bidi = Counter(character for character in span.text if character in _BIDI_CONTROLS)
    candidate_bidi = Counter(character for character in candidate if character in _BIDI_CONTROLS)
    introduced_bidi = candidate_bidi - source_bidi
    if introduced_bidi:
        findings.append(
            _finding(
                "ENC",
                "ENC_BIDI_INTRODUCED",
                "Candidate introduces a bidirectional text control.",
                span_id=span.span_id,
                characters=_counter_chars(introduced_bidi),
            )
        )

    source_marks = Counter(
        character
        for character in span.text
        if unicodedata.category(character).startswith("M")
    )
    candidate_marks = Counter(
        character
        for character in candidate
        if unicodedata.category(character).startswith("M")
    )
    introduced_marks = candidate_marks - source_marks
    removed_marks = source_marks - candidate_marks
    if introduced_marks or removed_marks:
        findings.append(
            _finding(
                "ENC",
                "ENC_COMBINING_MARK_DRIFT",
                "A prose patch introduces or removes Unicode combining marks.",
                span_id=span.span_id,
                introduced=_counter_chars(introduced_marks),
                removed=_counter_chars(removed_marks),
            )
        )

    source_ignorables = Counter(
        character for character in span.text if _is_default_ignorable(character)
    )
    candidate_ignorables = Counter(
        character for character in candidate if _is_default_ignorable(character)
    )
    introduced_ignorables = candidate_ignorables - source_ignorables
    removed_ignorables = source_ignorables - candidate_ignorables
    if introduced_ignorables or removed_ignorables:
        findings.append(
            _finding(
                "ENC",
                "ENC_DEFAULT_IGNORABLE_DRIFT",
                "A prose patch introduces or removes default-ignorable code points.",
                span_id=span.span_id,
                introduced=_counter_chars(introduced_ignorables),
                removed=_counter_chars(removed_ignorables),
            )
        )

    source_unicode_spaces = _non_ascii_space_positions(span.text)
    candidate_unicode_spaces = _non_ascii_space_positions(candidate)
    if Counter(character for _, character in source_unicode_spaces) != Counter(
        character for _, character in candidate_unicode_spaces
    ):
        findings.append(
            _finding(
                "ENC",
                "ENC_UNICODE_WHITESPACE_DRIFT",
                "A prose patch adds, removes or replaces non-ASCII whitespace code points.",
                span_id=span.span_id,
                source=_visible_positioned_characters(source_unicode_spaces),
                candidate=_visible_positioned_characters(candidate_unicode_spaces),
            )
        )

    source_bom = [index for index, character in enumerate(span.text) if character == "\ufeff"]
    candidate_bom = [index for index, character in enumerate(candidate) if character == "\ufeff"]
    if len(source_bom) != len(candidate_bom):
        findings.append(
            _finding(
                "ENC",
                "ENC_BOM_DRIFT",
                "A prose patch adds or removes a UTF-8 BOM code point.",
                span_id=span.span_id,
                source_positions=source_bom,
                candidate_positions=candidate_bom,
            )
        )

    if _normalization_sensitive_sequence(span.text) != _normalization_sensitive_sequence(candidate):
        findings.append(
            _finding(
                "ENC",
                "ENC_NORMALIZATION_DRIFT",
                "Normalization-sensitive Unicode token sequences changed.",
                span_id=span.span_id,
                source=_visible_sequence(_normalization_sensitive_sequence(span.text)),
                candidate=_visible_sequence(_normalization_sensitive_sequence(candidate)),
            )
        )
    findings.extend(_unicode_security_findings(span, candidate))
    return findings


def _whole_document_encoding_findings(
    source: str,
    candidate: str,
    policy: VerificationPolicy,
) -> list[Finding]:
    findings: list[Finding] = []
    source_bom = [index for index, character in enumerate(source) if character == "\ufeff"]
    candidate_bom = [index for index, character in enumerate(candidate) if character == "\ufeff"]
    if (source_bom[:1] == [0]) != (candidate_bom[:1] == [0]) or len(source_bom) != len(candidate_bom):
        findings.append(
            _finding(
                "ENC",
                "ENC_BOM_DRIFT",
                "UTF-8 BOM presence or count changed.",
                source_positions=source_bom,
                candidate_positions=candidate_bom,
            )
        )
    for marker in (*policy.suspicious_literals, *policy.mojibake_markers):
        source_positions = _substring_positions(source, marker)
        candidate_positions = _substring_positions(candidate, marker)
        if len(source_positions) != len(candidate_positions):
            findings.append(
                _finding(
                    "ENC",
                    "ENC_CONFIGURED_LITERAL_DRIFT",
                    "A configured suspicious or mojibake literal was added or removed.",
                    marker=_visible_unicode(marker),
                    source_positions=source_positions,
                    candidate_positions=candidate_positions,
                )
            )
    return findings
