"""Check that a parsed document is intact and that it owns every span a submission claims."""

from __future__ import annotations

import re
from .owned_ranges import _line_starts
from .unicode_security import _member
from .verdicts import Finding
from .verdicts import _SpanView
from .verdicts import _exact_bytes_equal
from .verdicts import _exact_text_equal
from .verdicts import _finding
from bisect import bisect_right
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any


def _valid_rel(rel: str) -> bool:
    if not rel or "\\" in rel or rel.startswith("/") or ":" in rel:
        return False
    parts = rel.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return False
    return PurePosixPath(rel).as_posix() == rel


def _reference_area(rel: str) -> str | None:
    """Return the source-bound display area for a reference path."""

    if type(rel) is not str:
        return None
    parts = PurePosixPath(rel).parts
    reference_indexes = [
        index for index, part in enumerate(parts) if part == "references"
    ]
    if not reference_indexes:
        return None
    if len(reference_indexes) != 1 or reference_indexes[0] == 0:
        return ""
    area_slug = parts[reference_indexes[0] - 1]
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", area_slug) is None:
        return ""
    return area_slug.replace("-", " ").title()


def _byte_line_records(raw: bytes) -> tuple[tuple[int, bytes, bytes], ...]:
    """Return ``(start, body, ending)`` records without changing bytes."""

    records: list[tuple[int, bytes, bytes]] = []
    start = 0
    for line in raw.splitlines(keepends=True):
        if line.endswith(b"\r\n"):
            body, ending = line[:-2], b"\r\n"
        elif line.endswith(b"\n"):
            body, ending = line[:-1], b"\n"
        elif line.endswith(b"\r"):
            body, ending = line[:-1], b"\r"
        else:
            body, ending = line, b""
        records.append((start, body, ending))
        start += len(line)
    return tuple(records)


def _validate_document(
    document: Any,
    source_raw: bytes,
    source_text: str,
    rel: str,
) -> tuple[tuple[_SpanView, ...], str | None, str, bytes, list[Finding]]:
    findings: list[Finding] = []
    raw = _member(document, "raw", None)
    text = _member(document, "text", None)
    document_rel = _member(document, "rel", None)
    raw_matches = type(raw) is bytes and _exact_bytes_equal(raw, source_raw)
    if not raw_matches:
        findings.append(
            _finding(
                "SRC",
                "SRC_DOCUMENT_RAW_MISMATCH",
                "Parsed document is not bound to the supplied pristine bytes.",
            )
        )
    document_text = text if type(text) is str else source_text
    encoded_document_text: bytes | None
    try:
        encoded_document_text = document_text.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        encoded_document_text = None
    if (
        encoded_document_text is None
        or len(encoded_document_text) > len(source_raw)
        or not source_raw.endswith(encoded_document_text)
    ):
        document_prefix = b""
        findings.append(
            _finding(
                "SRC",
                "SRC_DOCUMENT_TEXT_MISMATCH",
                "Parsed document text is not an exact suffix decode of pristine bytes.",
            )
        )
    else:
        document_prefix = source_raw[: len(source_raw) - len(encoded_document_text)]
        if document_prefix not in {b"", b"\xef\xbb\xbf"}:
            findings.append(
                _finding(
                    "SRC",
                    "SRC_DOCUMENT_PREFIX_INVALID",
                    "Parsed document removed bytes other than a leading UTF-8 BOM.",
                    prefix_hex=document_prefix.hex(),
                )
            )
        declared_bom = _member(document, "bom", document_prefix)
        if type(declared_bom) is not bytes or not _exact_bytes_equal(
            declared_bom, document_prefix
        ):
            findings.append(
                _finding(
                    "SRC",
                    "SRC_DOCUMENT_BOM_MISMATCH",
                    "Parsed document BOM metadata does not match pristine bytes.",
                    declared=(declared_bom.hex() if type(declared_bom) is bytes else repr(declared_bom)),
                    actual=document_prefix.hex(),
                )
            )
    if type(document_rel) is not str or not _exact_text_equal(document_rel, rel):
        findings.append(
            _finding(
                "SRC",
                "SRC_DOCUMENT_REL_MISMATCH",
                "Parsed document rel does not match the bound source identity.",
                expected=rel,
                actual=document_rel,
            )
        )

    raw_spans = _member(document, "spans", None)
    if not isinstance(raw_spans, Sequence) or isinstance(raw_spans, (str, bytes)):
        findings.append(
            _finding(
                "SRC",
                "SRC_SPANS_INVALID",
                "Parsed document must expose an ordered span sequence.",
            )
        )
        return (), None, document_text, document_prefix, findings

    spans: list[_SpanView] = []
    seen: set[str] = set()
    structurally_valid = True
    for index, value in enumerate(raw_spans):
        span_id = _member(value, "span_id", None)
        kind = _member(value, "kind", None)
        start = _member(value, "start", None)
        end = _member(value, "end", None)
        span_text = _member(value, "text", None)
        line_index = _member(value, "line_index", None)
        cell_index = _member(value, "cell_index", None)
        if (
            type(span_id) is not str
            or not span_id
            or type(kind) is not str
            or kind not in {"immutable", "prose"}
            or type(start) is not int
            or type(end) is not int
            or type(span_text) is not str
            or type(line_index) is not int
            or (cell_index is not None and type(cell_index) is not int)
            or start < 0
            or end <= start
        ):
            findings.append(
                _finding(
                    "SRC",
                    "SRC_SPAN_SCHEMA",
                    "Parser emitted an invalid span.",
                    index=index,
                )
            )
            structurally_valid = False
            continue
        if span_id in seen:
            findings.append(
                _finding(
                    "SRC",
                    "SRC_SPAN_ID_DUPLICATE",
                    "Source-defined span IDs must be unique.",
                    span_id=span_id,
                )
            )
            structurally_valid = False
            continue
        seen.add(span_id)
        spans.append(
            _SpanView(
                span_id,
                kind,
                start,
                end,
                span_text,
                line_index,
                cell_index,
            )
        )

    if not structurally_valid:
        return tuple(spans), None, document_text, document_prefix, findings
    positions = [(span.start, span.end) for span in spans]
    if positions != sorted(positions):
        findings.append(
            _finding(
                "SRC",
                "SRC_SPAN_ORDER",
                "Parser spans are not in source order.",
            )
        )
    cursor = 0
    for span in spans:
        if span.start != cursor:
            findings.append(
                _finding(
                    "SRC",
                    "SRC_SPAN_PARTITION",
                    "Parser spans must form a gapless, non-overlapping partition.",
                    span_id=span.span_id,
                    expected_start=cursor,
                    actual_start=span.start,
                )
            )
        cursor = max(cursor, span.end)
    if cursor != len(document_text):
        findings.append(
            _finding(
                "SRC",
                "SRC_SPAN_PARTITION",
                "Parser spans must cover all decoded source text.",
                expected_end=len(document_text),
                actual_end=cursor,
            )
        )
    line_starts = _line_starts(document_text)
    for span in spans:
        expected_line_index = bisect_right(line_starts, span.start)
        if span.line_index != expected_line_index:
            findings.append(
                _finding(
                    "SRC",
                    "SRC_SPAN_LINE_INDEX",
                    "Span line_index does not match its source offset.",
                    span_id=span.span_id,
                    expected=expected_line_index,
                    actual=span.line_index,
                )
            )

    char_mode = all(
        span.end <= len(document_text)
        and _exact_text_equal(document_text[span.start : span.end], span.text)
        for span in spans
    )
    byte_mode = True
    for span in spans:
        payload = source_raw[len(document_prefix) :]
        if span.end > len(payload):
            byte_mode = False
            break
        try:
            sliced = payload[span.start : span.end].decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            byte_mode = False
            break
        if not _exact_text_equal(sliced, span.text):
            byte_mode = False
            break
    if char_mode:
        offset_mode: str | None = "char"
    elif byte_mode:
        offset_mode = "byte"
    else:
        offset_mode = None
        findings.append(
            _finding(
                "SRC",
                "SRC_SPAN_RANGE_MISMATCH",
                "Span ranges/text do not bind to pristine source bytes or text.",
            )
        )
    return tuple(spans), offset_mode, document_text, document_prefix, findings


def _validate_required_span_ids(
    required_span_ids: Sequence[str] | None,
    prose_spans: Sequence[_SpanView],
) -> tuple[tuple[str, ...] | None, list[Finding]]:
    if required_span_ids is None:
        return None, []
    if isinstance(required_span_ids, (str, bytes)) or not isinstance(
        required_span_ids, Sequence
    ):
        return None, [
            _finding(
                "ORG",
                "ORG_REQUIRED_SPAN_SCHEMA",
                "required_span_ids must be an ordered string sequence.",
            )
        ]
    required = tuple(required_span_ids)
    if any(type(item) is not str or not item for item in required):
        return None, [
            _finding(
                "ORG",
                "ORG_REQUIRED_SPAN_SCHEMA",
                "required_span_ids entries must be non-empty strings.",
            )
        ]
    if len(set(required)) != len(required):
        return required, [
            _finding(
                "ORG",
                "ORG_REQUIRED_SPAN_DUPLICATE",
                "required_span_ids may not contain duplicates.",
            )
        ]
    source_ids = [span.span_id for span in prose_spans]
    unknown = [item for item in required if item not in source_ids]
    if unknown:
        return required, [
            _finding(
                "SRC",
                "SRC_REQUIRED_SPAN_UNKNOWN",
                "required_span_ids contains a non-prose or unknown source span.",
                span_ids=unknown,
            )
        ]
    expected = tuple(item for item in source_ids if item in set(required))
    if required != expected:
        return required, [
            _finding(
                "ORG",
                "ORG_REQUIRED_SPAN_ORDER",
                "required_span_ids must follow source-defined order.",
                expected=list(expected),
                actual=list(required),
            )
        ]
    return required, []
