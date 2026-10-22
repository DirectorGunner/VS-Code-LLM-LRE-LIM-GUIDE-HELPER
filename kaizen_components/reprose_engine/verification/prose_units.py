"""Group a document's rewriteable prose into the logical units verification compares."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from collections.abc import Sequence
import re
from typing import Any
from .owned_ranges import (
    _line_body_bounds,
    _line_starts,
    _markdown_owned_ranges,
    _render_text_range,
)
from .text_signature_spans import _visible_markdown_text
from .verdicts import _OwnedMarkdownRange, _SpanView


_INDEX_GAP_RE = re.compile(
    r"[ \t,;]*\[[ \t]*(?:[A-Za-z_][A-Za-z0-9_]*|[0-9]+)[ \t]*\][ \t,;]*"
)


def _indexed_filler_text(
    source: str,
    spans: Sequence[_SpanView],
    patch_map: Mapping[str, str],
    offset: int,
) -> tuple[str, str]:
    """Retain pristine simple indices that separate otherwise adjacent words."""

    cursor = offset
    pristine = True
    for span in spans:
        if not (cursor <= span.start <= span.end <= offset + len(source)) or (
            source[span.start - offset : span.end - offset] != span.text
        ):
            pristine = False
            break
        cursor = span.end
    source_parts: list[str] = []
    candidate_parts: list[str] = []
    for index, span in enumerate(spans):
        if index:
            gap = source[spans[index - 1].end - offset : span.start - offset]
            # Other immutable content retains the existing prose-only handling.
            separator = gap if pristine and _INDEX_GAP_RE.fullmatch(gap) else " "
            source_parts.append(separator)
            candidate_parts.append(separator)
        source_parts.append(span.text)
        candidate_parts.append(patch_map.get(span.span_id, span.text))
    return "".join(source_parts), "".join(candidate_parts)


def _logical_prose_units(
    spans: Sequence[_SpanView],
    patch_map: Mapping[str, str],
    document_text: str,
) -> tuple[dict[str, Any], ...]:
    """Reconstruct source-owned visible prose within a paragraph or cell.

    Soft-wrapped lines in the same Markdown paragraph are one originality and
    fidelity unit.  Blank lines, headings, table cells, list-item starts,
    fences, code blocks, and container changes remain hard boundaries.  Cell
    geometry comes from the parser's public table lexer, and candidate text is
    assembled only from pristine offsets plus source-bound patches.
    """

    owned_ranges = _markdown_owned_ranges(document_text)
    from ..classification.prose_boundaries import split_owned_ranges

    owned_ranges = split_owned_ranges(owned_ranges, document_text)
    starts = _line_starts(document_text)
    units: dict[int, dict[str, Any]] = {}
    for span in spans:
        if span.kind != "prose":
            continue
        matching_index = next(
            (
                index
                for index, owned in enumerate(owned_ranges)
                if owned.start <= span.start and span.end <= owned.end
            ),
            None,
        )
        if matching_index is None:
            # A parser/verifier ownership disagreement fails closed to the
            # whole physical line; it never creates a smaller bypass unit.
            line_number = bisect_right(starts, span.start)
            line_start, line_end = _line_body_bounds(
                document_text, starts, line_number
            )
            owned = _OwnedMarkdownRange(
                line_start,
                line_end,
                line_number,
                line_number,
                -1,
                "fallback",
            )
            owned_ranges = (*owned_ranges, owned)
            matching_index = len(owned_ranges) - 1
        owned = owned_ranges[matching_index]
        unit = units.setdefault(
            matching_index,
            {
                "kind": owned.kind,
                "line_index": owned.line_index,
                "line_end_index": owned.line_end_index,
                "cell_index": owned.cell_index,
                "start": owned.start,
                "end": owned.end,
                "span_ids": [],
                "spans": [],
            },
        )
        unit["span_ids"].append(span.span_id)
        unit["spans"].append(span)

    result: list[dict[str, Any]] = []
    for unit in sorted(
        units.values(), key=lambda item: (item["start"], item["end"])
    ):
        unit_spans = tuple(unit["spans"])
        source_raw = document_text[unit["start"] : unit["end"]]
        candidate_raw = _render_text_range(
            document_text,
            unit["start"],
            unit["end"],
            unit_spans,
            patch_map,
        )
        result.append(
            {
                "kind": unit["kind"],
                "line_index": unit["line_index"],
                "line_end_index": unit["line_end_index"],
                "cell_index": unit["cell_index"],
                "span_ids": list(unit["span_ids"]),
                "spans": unit_spans,
                "start": unit["start"],
                "end": unit["end"],
                "source": _visible_markdown_text(source_raw),
                "candidate": _visible_markdown_text(candidate_raw),
                "source_raw": source_raw,
                "candidate_raw": candidate_raw,
                "candidate_prose": " ".join(
                    patch_map.get(span.span_id, span.text)
                    for span in unit_spans
                ),
                "source_prose": " ".join(span.text for span in unit_spans),
                "filler_text": _indexed_filler_text(
                    source_raw, unit_spans, patch_map, unit["start"]
                ),
            }
        )
    return tuple(result)
