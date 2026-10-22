"""Assemble ordered rewriteable prose segments and their stable span identifiers."""

from __future__ import annotations

from hashlib import sha256
from .code_detection import _is_functional_line, _rewriteable_visible_label_ranges
from .document_model import _CONTEXT_CHARS, _Line, _Segment, _TableData
from .inline_ranges import _mark_inline_ranges
from .block_patterns import _CPP_POINTER_TOKEN_RE
from .text_scanning import _merge_ranges


def _context(text: str, start: int, end: int) -> str:
    return text[max(0, start - _CONTEXT_CHARS) : min(len(text), end + _CONTEXT_CHARS)]


def _append_segment(
    segments: list[_Segment],
    *,
    kind: str,
    start: int,
    end: int,
    line_index: int,
    cell_index: int | None,
    heading: str | None,
    text: str,
) -> None:
    if end <= start:
        return
    context = _context(text, start, end)
    if segments:
        previous = segments[-1]
        if (
            previous.end == start
            and previous.kind == kind
            and previous.line_index == line_index
            and previous.cell_index == cell_index
            and previous.heading == heading
        ):
            segments[-1] = _Segment(
                kind=kind,
                start=previous.start,
                end=end,
                line_index=line_index,
                cell_index=cell_index,
                heading=heading,
                context=_context(text, previous.start, end),
            )
            return
    segments.append(
        _Segment(
            kind=kind,
            start=start,
            end=end,
            line_index=line_index,
            cell_index=cell_index,
            heading=heading,
            context=context,
        )
    )


def _append_plain_range(
    segments: list[_Segment],
    *,
    start: int,
    end: int,
    line_index: int,
    cell_index: int | None,
    heading: str | None,
    text: str,
    punctuation_is_prose: bool = False,
    force_prose: bool = False,
) -> None:
    left = start
    while left < end and text[left].isspace():
        left += 1
    right = end
    while right > left and text[right - 1].isspace():
        right -= 1
    _append_segment(
        segments,
        kind="immutable",
        start=start,
        end=left,
        line_index=line_index,
        cell_index=cell_index,
        heading=heading,
        text=text,
    )
    value = text[left:right]
    # A preselected label range still yields to the functional classifier, so a
    # breadcrumb path or identifier label is never offered as narrative.
    narrative = bool(
        value
        and (force_prose or punctuation_is_prose or any(char.isalpha() for char in value))
        and not _is_functional_line(value)
    )
    _append_segment(
        segments,
        kind="prose" if narrative else "immutable",
        start=left,
        end=right,
        line_index=line_index,
        cell_index=cell_index,
        heading=heading,
        text=text,
    )
    _append_segment(
        segments,
        kind="immutable",
        start=right,
        end=end,
        line_index=line_index,
        cell_index=cell_index,
        heading=heading,
        text=text,
    )


def _append_inline_ranges(segments: list[_Segment], **values) -> None:
    from ..classification.ownership import source_view

    with source_view(heading=values.get("heading")):
        _append_classified_inline_ranges(segments, **values)


def _append_classified_inline_ranges(
    segments: list[_Segment],
    *,
    start: int,
    end: int,
    line_index: int,
    cell_index: int | None,
    heading: str | None,
    text: str,
    protected_ranges: tuple[tuple[int, int], ...] = (),
    force_prose: bool = False,
    expose_visible_labels: bool = False,
    editable_label_ranges: tuple[tuple[int, int], ...] = (),
) -> None:
    source = text[start:end]
    selected_labels = list(editable_label_ranges)
    if expose_visible_labels:
        selected_labels.extend(
            (start + local_start, start + local_end)
            for local_start, local_end in _rewriteable_visible_label_ranges(source)
        )
    selected_labels = _merge_ranges(
        [
            (max(start, label_start), min(end, label_end))
            for label_start, label_end in selected_labels
            if label_end > start and label_start < end
        ]
    )
    local_labels = tuple(
        (label_start - start, label_end - start)
        for label_start, label_end in selected_labels
    )
    marked = _mark_inline_ranges(source, editable_label_ranges=local_labels)
    for protected_start, protected_end in protected_ranges:
        local_start = max(start, protected_start) - start
        local_end = min(end, protected_end) - start
        if local_end <= local_start:
            continue
        fragments = [(local_start, local_end)]
        for label_start, label_end in local_labels:
            next_fragments: list[tuple[int, int]] = []
            for fragment_start, fragment_end in fragments:
                if label_end <= fragment_start or label_start >= fragment_end:
                    next_fragments.append((fragment_start, fragment_end))
                    continue
                if fragment_start < label_start:
                    next_fragments.append((fragment_start, label_start))
                if label_end < fragment_end:
                    next_fragments.append((label_end, fragment_end))
            fragments = next_fragments
        marked.extend(fragments)
    marked = _merge_ranges(marked)
    pointer_ranges = tuple(
        (match.start(), match.end()) for match in _CPP_POINTER_TOKEN_RE.finditer(source)
    )

    def contains_pointer(local_start: int, local_end: int) -> bool:
        return any(
            local_start <= pointer_start and pointer_end <= local_end
            for pointer_start, pointer_end in pointer_ranges
        )

    cursor = 0
    after_pointer = False
    for local_start, local_end in marked:
        _append_plain_range(
            segments,
            start=start + cursor,
            end=start + local_start,
            line_index=line_index,
            cell_index=cell_index,
            heading=heading,
            text=text,
            punctuation_is_prose=after_pointer,
            force_prose=force_prose,
        )
        _append_segment(
            segments,
            kind="immutable",
            start=start + local_start,
            end=start + local_end,
            line_index=line_index,
            cell_index=cell_index,
            heading=heading,
            text=text,
        )
        cursor = local_end
        after_pointer = contains_pointer(local_start, local_end)
    _append_plain_range(
        segments,
        start=start + cursor,
        end=end,
        line_index=line_index,
        cell_index=cell_index,
        heading=heading,
        text=text,
        punctuation_is_prose=after_pointer,
        force_prose=force_prose,
    )


def _append_owned_prose_ranges(
    segments: list[_Segment],
    *,
    line: _Line,
    ranges: tuple[tuple[int, int], ...],
    heading: str | None,
    text: str,
) -> None:
    """Expose only preselected source ranges on an otherwise immutable line."""

    cursor = line.start
    for start, end in ranges:
        _append_segment(
            segments,
            kind="immutable",
            start=cursor,
            end=start,
            line_index=line.index,
            cell_index=None,
            heading=heading,
            text=text,
        )
        _append_inline_ranges(
            segments,
            start=start,
            end=end,
            line_index=line.index,
            cell_index=None,
            heading=heading,
            text=text,
            force_prose=True,
            expose_visible_labels=True,
        )
        cursor = end
    _append_segment(
        segments,
        kind="immutable",
        start=cursor,
        end=line.body_end,
        line_index=line.index,
        cell_index=None,
        heading=heading,
        text=text,
    )


def _append_table_row(
    segments: list[_Segment],
    *,
    line: _Line,
    table: _TableData,
    heading: str | None,
    text: str,
) -> None:
    cursor = 0
    for physical_index, cell in enumerate(table.row.cells):
        cell_index = table.logical_columns[physical_index]
        absolute_start = line.start + cell.start
        absolute_end = line.start + cell.end
        _append_segment(
            segments,
            kind="immutable",
            start=line.start + cursor,
            end=absolute_start,
            line_index=line.index,
            cell_index=None,
            heading=heading,
            text=text,
        )
        cell_value = text[absolute_start:absolute_end]
        visible_labels = _rewriteable_visible_label_ranges(cell_value)
        if cell_index in table.narrative_columns and (
            not _is_functional_line(cell_value) or bool(visible_labels)
        ):
            _append_inline_ranges(
                segments,
                start=absolute_start,
                end=absolute_end,
                line_index=line.index,
                cell_index=cell_index,
                heading=heading,
                text=text,
                expose_visible_labels=bool(visible_labels),
            )
        else:
            _append_segment(
                segments,
                kind="immutable",
                start=absolute_start,
                end=absolute_end,
                line_index=line.index,
                cell_index=cell_index,
                heading=heading,
                text=text,
            )
        cursor = cell.end
    _append_segment(
        segments,
        kind="immutable",
        start=line.start + cursor,
        end=line.body_end,
        line_index=line.index,
        cell_index=None,
        heading=heading,
        text=text,
    )


def _span_id(rel: str, ordinal: int, source_text: str) -> str:
    material = rel.encode("utf-8") + b"\0" + str(ordinal).encode("ascii") + b"\0" + source_text.encode("utf-8")
    return f"span-{ordinal:06d}-{sha256(material).hexdigest()}"
