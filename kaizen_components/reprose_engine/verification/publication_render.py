"""Render the exact publication bytes a candidate must reproduce, marker lines included."""

from __future__ import annotations

from .verdicts import Finding
from .verdicts import _SpanView
from .verdicts import _finding
from collections.abc import Callable
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from .document_checks import _byte_line_records, _reference_area

# The lines an earlier staging step wrote, which the content templates declare in common/staging_lines.toml: the
# publication marker, its sentence wherever it stands and a split part's origin line, beside the words that make a
# quoted line read as a marker.
STAGING_PATTERNS = {"marker": "common.staging_lines.marker", "claim": "common.staging_lines.claim",
                    "part": "common.staging_lines.part"}
MARKER_WORDS = "common.staging_lines.marker_words"


def _staging() -> tuple[dict[str, Any], tuple[str, ...]]:
    """The staging line patterns and the marker words of the active catalog, or of the engine's current catalog when
    the active one is a retained catalog that lacks any of them, since it predates them."""

    from ..classification.catalog import _pattern, active_catalog, default_catalog, definition

    catalog = active_catalog()
    if not (set(STAGING_PATTERNS.values()) <= set(catalog.patterns) and MARKER_WORDS in catalog.words):
        catalog = default_catalog()
    patterns = {name: _pattern(key, catalog.patterns[key]["expression"], catalog.patterns[key].get("flags", 0))
                for name, key in STAGING_PATTERNS.items()}
    return patterns, tuple(definition("words", MARKER_WORDS, catalog))


def _text(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def _marker_like_line(text: str, words: Sequence[str], part: Any) -> bool:
    """Whether a quoted line holds a marker word and is no split part line, so it reads as a marker."""

    return (text.lstrip(" \t").startswith(">") and part.fullmatch(text) is None
            and any(word in text for word in words))


def _claims(claim: Any, raw: bytes) -> int:
    """How often the marker's sentence stands in the bytes, counted line by line, since it holds no line break."""

    return sum(len(list(claim.finditer(_text(body)))) for _start, body, _ending in _byte_line_records(raw))


def _publication_render(
    rel: str, source_raw: bytes, candidate_raw: bytes | None
) -> tuple[bytes | None, list[Finding]]:
    """Remove the engine-owned stale marker from final reference bytes.

    A source reference may carry one publication marker, the line an earlier
    staging step wrote and no engine code writes, in a form the content
    templates declare (``_staging``).  A source without any marker line or
    claim renders as it is.  A present marker must be exact, bound to the
    reference path's area, which it names alone or after a qualifier such
    as the product's name, and followed by one blank line, and the candidate
    keeps it exactly once until it is dropped here.  A split part line the
    same step wrote is no second marker: it stays, and conformance removes it.

    The marker block is kept and dropped by its exact bytes.  The caller
    invokes this only after normal rendering, fidelity, originality,
    encoding, and Markdown-structure checks have examined ``candidate_raw``.
    A ``candidate_raw`` of None checks the source alone.
    """

    area = _reference_area(rel)
    if area is None:
        return candidate_raw, []

    patterns, words = _staging()
    findings: list[Finding] = []
    records = _byte_line_records(source_raw)
    strict_lines: list[tuple[int, int, bytes, Any]] = []
    marker_like_count = 0
    for record_index, (start, body, ending) in enumerate(records):
        scan_body = body
        marker_start = start
        if start == 0 and body.startswith(b"\xef\xbb\xbf"):
            scan_body = body[3:]
            marker_start = 3
        text = _text(scan_body)
        match = patterns["marker"].fullmatch(text)
        if match is not None:
            strict_lines.append((record_index, marker_start, ending, match))
        if _marker_like_line(text, words, patterns["part"]):
            marker_like_count += 1

    claim_count = _claims(patterns["claim"], source_raw)
    if not strict_lines and not marker_like_count and not claim_count:
        return candidate_raw, findings
    if not area:
        return candidate_raw, [
            _finding(
                "SRC",
                "SRC_PUBLICATION_MARKER_PATH",
                "The publication marker area cannot be bound to the reference path.",
                rel=rel,
            )
        ]
    if len(strict_lines) > 1 or claim_count > 1 or marker_like_count > 1:
        findings.append(
            _finding(
                "SRC",
                "SRC_PUBLICATION_MARKER_DUPLICATE",
                "A source reference holds one standardized publication marker at most.",
                strict_markers=len(strict_lines),
                marker_like_lines=marker_like_count,
                claim_occurrences=claim_count,
            )
        )
        return candidate_raw, findings

    if not strict_lines:
        findings.append(
            _finding(
                "SRC",
                "SRC_PUBLICATION_MARKER_ALTERED",
                "The source reference publication marker does not match its exact standardized form.",
                expected_area=area,
                marker_like_lines=marker_like_count,
                claim_occurrences=claim_count,
            )
        )
        return candidate_raw, findings

    record_index, marker_start, marker_ending, marker_match = strict_lines[0]
    actual_area = marker_match.group("area")
    if actual_area != area and not actual_area.endswith(" " + area):
        findings.append(
            _finding(
                "SRC",
                "SRC_PUBLICATION_MARKER_ALTERED",
                "The source reference marker area is not bound to its reference path.",
                expected_area=area,
                actual_area=actual_area,
            )
        )
        return candidate_raw, findings

    if (
        marker_ending not in {b"\n", b"\r\n"}
        or record_index + 1 >= len(records)
        or records[record_index + 1][1] != b""
        or records[record_index + 1][2] != marker_ending
    ):
        findings.append(
            _finding(
                "SRC",
                "SRC_PUBLICATION_MARKER_ALTERED",
                "The source marker must be followed immediately by one blank line using the same newline style.",
                newline=(
                    "CRLF" if marker_ending == b"\r\n" else
                    "LF" if marker_ending == b"\n" else "unsupported"
                ),
            )
        )
        return candidate_raw, findings

    blank_start, _, blank_ending = records[record_index + 1]
    marker_end = blank_start + len(blank_ending)
    marker_block = source_raw[marker_start:marker_end]

    if candidate_raw is None:
        return None, findings

    exact_count = candidate_raw.count(marker_block)
    candidate_claim_count = _claims(patterns["claim"], candidate_raw)
    if exact_count > 1 or candidate_claim_count > 1:
        findings.append(
            _finding(
                "FID",
                "FID_PUBLICATION_MARKER_DUPLICATE",
                "The pre-publication candidate contains a duplicate source marker.",
                exact_blocks=exact_count,
                claim_occurrences=candidate_claim_count,
            )
        )
        return candidate_raw, findings
    if exact_count != 1 or candidate_claim_count != 1:
        findings.append(
            _finding(
                "FID",
                "FID_PUBLICATION_MARKER_ALTERED",
                "The pre-publication candidate did not preserve the exact source marker bytes.",
                exact_blocks=exact_count,
                claim_occurrences=candidate_claim_count,
            )
        )
        return candidate_raw, findings

    candidate_start = candidate_raw.find(marker_block)
    return (
        candidate_raw[:candidate_start]
        + candidate_raw[candidate_start + len(marker_block):],
        findings,
    )


def _load_markdown_api() -> tuple[Callable[..., Any], Callable[..., Any]]:
    from ..markdown.document_api import parse_document, render_document

    return parse_document, render_document


def _expected_render(
    source_raw: bytes,
    document_text: str,
    document_prefix: bytes,
    spans: Sequence[_SpanView],
    patch_map: Mapping[str, str],
    offset_mode: str,
) -> bytes:
    selected = [span for span in spans if span.span_id in patch_map]
    if offset_mode == "char":
        pieces: list[str] = []
        cursor = 0
        for span in selected:
            pieces.append(document_text[cursor : span.start])
            pieces.append(patch_map[span.span_id])
            cursor = span.end
        pieces.append(document_text[cursor:])
        return document_prefix + "".join(pieces).encode("utf-8", errors="strict")
    if offset_mode == "byte":
        payload = source_raw[len(document_prefix) :]
        byte_pieces: list[bytes] = [document_prefix]
        cursor = 0
        for span in selected:
            byte_pieces.append(payload[cursor : span.start])
            byte_pieces.append(patch_map[span.span_id].encode("utf-8", errors="strict"))
            cursor = span.end
        byte_pieces.append(payload[cursor:])
        return b"".join(byte_pieces)
    raise ValueError(f"unsupported offset mode: {offset_mode!r}")


def _render_bytes(value: Any) -> bytes:
    if type(value) is bytes:
        return value
    if isinstance(value, bytes):
        return memoryview(value).tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, str):
        return value.encode("utf-8", errors="strict")
    raise TypeError(f"renderer returned {type(value).__name__}, expected bytes or str")
