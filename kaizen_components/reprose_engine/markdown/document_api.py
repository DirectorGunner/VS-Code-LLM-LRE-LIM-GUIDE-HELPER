"""Parse, validate, render, and package a source-owned Markdown document."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from kaizen_components.json_text import json_text
from .block_containers import _is_thematic_break
from .code_detection import _is_functional_line, _is_functional_path
from .document_model import Document, MarkdownError, PatchError, Span, UTF8_BOM, _Segment
from .doxygen_scan import _newline_metadata, _split_lines, _validate_rel
from .inline_ranges import _document_inline_ranges, _document_link_label_ownership
from .line_analysis import _analyze_lines
from .block_patterns import (
    _ENTITY_RE,
    _HTML_CODE_RE,
    _HTML_TOKEN_RE,
    _REFERENCE_DEF_RE,
    _SETEXT_RE,
    _STANDARD_ATTRIBUTION_RE,
    _STRUCTURAL_PATCH_PREFIX_RE,
)
from .segment_builder import (
    _append_inline_ranges,
    _append_owned_prose_ranges,
    _append_segment,
    _append_table_row,
    _context,
    _span_id,
)
from .table_lexer import _table_lex
from ..classification.ownership import preserved_line


def parse_document(raw: bytes, rel: str, *, catalog=None) -> Document:
    """Parse using one immutable catalog for every nested source view."""
    from ..classification.catalog import active_catalog, using_catalog
    from ..classification.evidence import apply_ownership
    from ..classification.ownership import source_view

    selected = catalog or active_catalog()
    with using_catalog(selected), source_view(rel=rel):
        document = apply_ownership(_parse_document(raw, rel), selected)
        _validate_document(document)
    return document


def _parse_document(raw: bytes, rel: str) -> Document:
    """Parse strict UTF-8 bytes into a complete deterministic span model."""

    if not isinstance(raw, bytes):
        raise TypeError("raw must be bytes")
    _validate_rel(rel)
    bom = UTF8_BOM if raw.startswith(UTF8_BOM) else b""
    payload = raw[len(bom) :]
    text = payload.decode("utf-8", errors="strict")
    lines = _split_lines(text)
    newline_sequences, newline_style, final_newline = _newline_metadata(lines)
    frozen, heading_updates, heading_data, table_data, _, views = _analyze_lines(lines)
    document_inline = _document_inline_ranges(
        text, lines, views, frozen, table_data
    )
    paragraph_labels, link_only_labels = _document_link_label_ownership(
        text, lines, views, frozen, table_data
    )
    functional_path = _is_functional_path(rel)

    segments: list[_Segment] = []
    current_heading: str | None = None
    for zero_index, (line, view) in enumerate(zip(lines, views, strict=True)):
        if zero_index in heading_updates:
            current_heading = heading_updates[zero_index]

        if (
            functional_path
            or _STANDARD_ATTRIBUTION_RE.match(line.body)
            or preserved_line(line.body.strip())
        ):
            _append_segment(
                segments,
                kind="immutable",
                start=line.start,
                end=line.body_end,
                line_index=line.index,
                cell_index=None,
                heading=current_heading,
                text=text,
            )
        elif zero_index in heading_data:
            heading_range = heading_data[zero_index]
            _append_owned_prose_ranges(
                segments,
                line=line,
                ranges=(
                    (
                        line.start + heading_range.title_start,
                        line.start + heading_range.title_end,
                    ),
                ),
                heading=current_heading,
                text=text,
            )
        elif zero_index in frozen:
            _append_segment(
                segments,
                kind="immutable",
                start=line.start,
                end=line.body_end,
                line_index=line.index,
                cell_index=None,
                heading=current_heading,
                text=text,
            )
        elif zero_index in table_data:
            _append_table_row(
                segments,
                line=line,
                table=table_data[zero_index],
                heading=current_heading,
                text=text,
            )
        elif zero_index in link_only_labels:
            _append_owned_prose_ranges(
                segments,
                line=line,
                ranges=link_only_labels[zero_index],
                heading=current_heading,
                text=text,
            )
        else:
            # Any orphan or malformed unescaped table delimiter is immutable;
            # it must never become one editable whole-line prose span.
            lexed = _table_lex(view.content)
            has_table_delimiter = lexed is not None and (
                lexed.ambiguous or len(lexed.cells) >= 2
            )
            remainder_start = line.start + view.content_start
            remainder = text[remainder_start:line.body_end]
            if has_table_delimiter or view.indented_code or _is_functional_line(remainder):
                _append_segment(
                    segments,
                    kind="immutable",
                    start=line.start,
                    end=line.body_end,
                    line_index=line.index,
                    cell_index=None,
                    heading=current_heading,
                    text=text,
                )
            else:
                _append_segment(
                    segments,
                    kind="immutable",
                    start=line.start,
                    end=remainder_start,
                    line_index=line.index,
                    cell_index=None,
                    heading=current_heading,
                    text=text,
                )
                _append_inline_ranges(
                    segments,
                    start=remainder_start,
                    end=line.body_end,
                    line_index=line.index,
                    cell_index=None,
                    heading=current_heading,
                    text=text,
                    protected_ranges=document_inline.get(zero_index, ()),
                    editable_label_ranges=paragraph_labels.get(zero_index, ()),
                )

        _append_segment(
            segments,
            kind="immutable",
            start=line.body_end,
            end=line.end,
            line_index=line.index,
            cell_index=None,
            heading=current_heading,
            text=text,
        )

    spans = tuple(
        Span(
            span_id=_span_id(rel, ordinal, text[segment.start : segment.end]),
            kind=segment.kind,
            start=segment.start,
            end=segment.end,
            text=text[segment.start : segment.end],
            line_index=segment.line_index,
            cell_index=segment.cell_index,
            heading=segment.heading,
            context=segment.context,
        )
        for ordinal, segment in enumerate(segments)
    )
    document = Document(
        raw=raw,
        text=text,
        rel=rel,
        spans=spans,
        bom=bom,
        newline_sequences=newline_sequences,
        newline_style=newline_style,
        final_newline=final_newline,
    )
    _validate_document(document)
    return document


def _validate_document(document: Document) -> None:
    if not isinstance(document, Document):
        raise TypeError("document must be a Document")
    _validate_rel(document.rel)
    if document.bom not in {b"", UTF8_BOM}:
        raise MarkdownError("document has an unsupported BOM")
    expected_raw = document.bom + document.text.encode("utf-8", errors="strict")
    if expected_raw != document.raw:
        raise MarkdownError("document raw bytes do not match its decoded text and BOM")
    lines = _split_lines(document.text)
    if _newline_metadata(lines) != (
        document.newline_sequences,
        document.newline_style,
        document.final_newline,
    ):
        raise MarkdownError("document newline metadata is inconsistent")

    cursor = 0
    for ordinal, span in enumerate(document.spans):
        if span.kind not in {"immutable", "prose"}:
            raise MarkdownError(f"invalid span kind: {span.kind!r}")
        if span.start != cursor or span.end <= span.start or span.end > len(document.text):
            raise MarkdownError("spans must be non-empty, ordered, and gapless")
        source_text = document.text[span.start : span.end]
        if span.text != source_text:
            raise MarkdownError("span text does not match its source offsets")
        if span.span_id != _span_id(document.rel, ordinal, source_text):
            raise MarkdownError("span identity does not match rel, ordinal, and source text")
        if span.context != _context(document.text, span.start, span.end):
            raise MarkdownError("span context does not match its source offsets")
        cursor = span.end
    if cursor != len(document.text):
        raise MarkdownError("spans do not cover the complete decoded document")
    if document.text and not document.spans:
        raise MarkdownError("non-empty document has no spans")


_STRUCTURE_TOKENS = ("`", "~~~", "<!--", "-->", "](", "![", "~~")
_LINK_TEXT_RE = re.compile(r"!?\[[^\]\r\n]*\](?:\s*(?:\([^)]*\)|\[[^\]]*\]))?")
_MATH_RE = re.compile(r"(?<!\\)\$[^$\r\n]+(?<!\\)\$")


def _adds(found, replacement: str, source: str) -> bool:
    """Whether a replacement holds more of a token, or of a pattern's matches, than its source span: a patch keeps the
    structure its source holds, such as an arrow written `-->` or a broken link's residue, and never adds to it."""

    if isinstance(found, str):
        return replacement.count(found) > source.count(found)
    return sum(1 for _ in found.finditer(replacement)) > sum(1 for _ in found.finditer(source))


def _validate_patch_text(document: Document, span: Span, replacement: str) -> None:
    if not isinstance(replacement, str):
        raise PatchError(f"patch {span.span_id!r} text must be a string")
    if not replacement or not replacement.strip():
        raise PatchError(f"patch {span.span_id!r} may not remove an editable prose span")
    if re.search(r"[^\W\d_]+", replacement, re.UNICODE) is None:
        raise PatchError(f"patch {span.span_id!r} must contain an alphabetic word")
    if any(char in replacement for char in "\r\n\x00") or _adds("\ufeff", replacement, span.text):
        raise PatchError(f"patch {span.span_id!r} may not add line or encoding structure")
    if replacement.startswith("\t"):
        raise PatchError(f"patch {span.span_id!r} may not add indented code")
    if replacement.startswith(" "):
        bounded_punctuation = bool(
            not replacement.startswith("  ")
            and not any(char.isalnum() for char in span.text)
            and span.start > 0
            and not document.text[span.start - 1].isspace()
        )
        if not bounded_punctuation:
            raise PatchError(f"patch {span.span_id!r} may not add leading indentation")
    if replacement.endswith((" ", "\t")):
        raise PatchError(f"patch {span.span_id!r} may not add trailing whitespace")
    try:
        replacement.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise PatchError(f"patch {span.span_id!r} is not valid Unicode text") from exc
    if "|" in replacement:
        raise PatchError(f"patch {span.span_id!r} may not add a table delimiter")
    if "\\" in replacement:
        raise PatchError(f"patch {span.span_id!r} may not add a Markdown escape")
    if replacement.endswith("  "):
        raise PatchError(f"patch {span.span_id!r} may not add a hard line break")
    if "*" in replacement or "_" in replacement:
        raise PatchError(f"patch {span.span_id!r} may not add emphasis structure")
    replacement_prefix = _STRUCTURAL_PATCH_PREFIX_RE.match(replacement)
    if replacement_prefix is not None:
        source_prefix = _STRUCTURAL_PATCH_PREFIX_RE.match(span.text)
        if (
            source_prefix is None
            or source_prefix.group(0) != replacement_prefix.group(0)
        ):
            raise PatchError(
                f"patch {span.span_id!r} may not add a Markdown structural prefix"
            )
    if (
        _REFERENCE_DEF_RE.match(replacement)
        or _SETEXT_RE.fullmatch(replacement)
        or _is_thematic_break(replacement)
    ):
        raise PatchError(f"patch {span.span_id!r} may not add block structure")
    if any(_adds(token, replacement, span.text) for token in _STRUCTURE_TOKENS):
        raise PatchError(f"patch {span.span_id!r} may not add Markdown structure")
    if any(_adds(found, replacement, span.text) for found in (_HTML_CODE_RE, _HTML_TOKEN_RE, _LINK_TEXT_RE)):
        raise PatchError(f"patch {span.span_id!r} may not add Markdown structure")
    if _adds(_ENTITY_RE, replacement, span.text):
        raise PatchError(f"patch {span.span_id!r} may not add an entity token")
    if _adds(_MATH_RE, replacement, span.text):
        raise PatchError(f"patch {span.span_id!r} may not add Markdown structure")


def render_document(document: Document, patches: Mapping[str, str]) -> bytes:
    """Render source bytes with validated prose-only patches.

    Reconstruction always walks the complete span partition, even when there
    are no patches.  This makes round-trip verification a proof of coverage.
    """

    _validate_document(document)
    if not isinstance(patches, Mapping):
        raise TypeError("patches must be a mapping of span_id to text")

    by_id = {span.span_id: span for span in document.spans}
    validated: dict[str, str] = {}
    seen: set[str] = set()
    for span_id, replacement in patches.items():
        if not isinstance(span_id, str):
            raise PatchError("patch span_id must be a string")
        if span_id in seen:
            raise PatchError(f"duplicate patch for span_id {span_id!r}")
        seen.add(span_id)
        span = by_id.get(span_id)
        if span is None:
            raise PatchError(f"unknown span_id {span_id!r}")
        if not span.editable:
            raise PatchError(f"span {span_id!r} is immutable")
        _validate_patch_text(document, span, replacement)
        validated[span_id] = replacement

    output: list[bytes] = [document.bom]
    for span in document.spans:
        value = validated.get(span.span_id, span.text)
        output.append(value.encode("utf-8", errors="strict"))
    return b"".join(output)


def packet_dict(document: Document, *, editable_only: bool = False) -> dict[str, Any]:
    """Serialize a document to a JSON-compatible deterministic dictionary."""

    _validate_document(document)
    return document.to_packet(editable_only=editable_only)


def packet_json(document: Document, *, editable_only: bool = False) -> str:
    """Serialize a document packet as canonical UTF-8-capable JSON text."""

    return json_text(packet_dict(document, editable_only=editable_only), sort_keys=True, separators=(",", ":"))


__all__ = [
    "PatchError",
    "_validate_patch_text",
    "parse_document",
    "render_document",
]
