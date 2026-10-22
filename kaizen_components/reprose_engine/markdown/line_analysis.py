"""Classify every physical line into containers, fences, paragraphs, headings, and prose views."""

from __future__ import annotations

import re
from .block_containers import (
    _blockquote_prefix_end,
    _container_view,
    _fence_close_for_container,
    _fence_container_exited,
    _is_thematic_break,
    _list_continuation_view,
)
from .code_detection import _eligible_visible_prose
from .document_model import _ContainerView, _HeadingData, _Line, _TableData
from .block_patterns import (
    _ATX_HEADING_RE,
    _FENCE_OPEN_RE,
    _HTML_BLOCK_OPEN_RE,
    _HTML_CODE_CLOSE_RE,
    _HTML_CODE_OPEN_RE,
    _HTML_COMMENT_OPEN_RE,
    _REFERENCE_DEF_RE,
    _REFERENCE_DESTINATION_ONLY_RE,
    _REFERENCE_TITLE_CONTINUATION_RE,
    _SETEXT_RE,
)
from .table_analysis import _analyze_tables
from .table_lexer import _table_lex
from .text_scanning import _first_match_outside_inline_code, _inline_code_ranges, _merge_ranges


def _heading_title(body: str) -> str:
    match = _ATX_HEADING_RE.match(body)
    if match is None:
        return body.strip()
    title = re.sub(r"[ \t]+#+[ \t]*$", "", match.group(2))
    return title.strip()


def _paragraph_views(
    lines: tuple[_Line, ...], views: tuple[_ContainerView, ...] | list[_ContainerView]
) -> tuple[list[_ContainerView], set[int]]:
    """Normalize list continuations and identify new list-item boundaries."""

    normalized = list(views)
    new_list_item: set[int] = set()
    active_quote_depth = 0
    active_list_indent: int | None = None
    active_container_key: tuple[str, ...] = ()
    for index, line in enumerate(lines):
        raw_view = _container_view(line.body)
        if not line.body.strip():
            active_quote_depth = 0
            active_list_indent = None
            active_container_key = ()
            continue
        if "list" in raw_view.container_key:
            new_list_item.add(index)
            active_quote_depth = raw_view.container_key.count("blockquote")
            prefix_end = _blockquote_prefix_end(line.body, active_quote_depth)
            if prefix_end is None:
                # A list wrapping a blockquote ("- >") has no leading quote
                # prefix for the simple continuation-column model.  Treat its
                # next line as a fresh block instead of asserting or joining
                # across an uncertain container boundary.
                active_quote_depth = 0
                active_list_indent = None
                active_container_key = ()
            else:
                active_list_indent = raw_view.content_start - prefix_end
                active_container_key = raw_view.container_key
            normalized[index] = raw_view
            continue
        if active_list_indent is not None:
            adjusted = _list_continuation_view(
                line.body,
                quote_depth=active_quote_depth,
                list_indent=active_list_indent,
                container_key=active_container_key,
            )
            if adjusted is not None:
                normalized[index] = adjusted
                continue
            active_quote_depth = 0
            active_list_indent = None
            active_container_key = ()
    return normalized, new_list_item


def _preliminary_multiline_code_ranges(
    lines: tuple[_Line, ...], views: list[_ContainerView]
) -> dict[int, tuple[tuple[int, int], ...]]:
    """Find multiline code spans without crossing higher-priority blocks."""

    paragraph_views, new_list_item = _paragraph_views(lines, views)
    barriers: set[int] = set()
    in_frontmatter = False
    for index, (line, view) in enumerate(zip(lines, paragraph_views, strict=True)):
        content = view.content
        if in_frontmatter:
            barriers.add(index)
            if index > 0 and line.body in {"---", "..."}:
                in_frontmatter = False
            continue
        if index == 0 and line.body == "---":
            barriers.add(index)
            in_frontmatter = True
            continue
        lexed = _table_lex(content)
        starts_html = bool(
            _HTML_BLOCK_OPEN_RE.match(content)
            or re.match(r"^\s*<!--", content)
            or re.match(r"^\s*<code\b", content, re.IGNORECASE)
        )
        ends_html = bool(
            "-->" in content
            or _HTML_CODE_CLOSE_RE.search(content)
            or re.search(
                r"</(?:script|pre|style|textarea)\b", content, re.IGNORECASE
            )
        )
        if (
            not line.body.strip()
            or view.indented_code
            or _FENCE_OPEN_RE.match(content)
            or _ATX_HEADING_RE.match(content)
            or _REFERENCE_DEF_RE.match(content)
            or _is_thematic_break(content)
            or starts_html
            or ends_html
            or (lexed is not None and len(lexed.cells) >= 2)
        ):
            barriers.add(index)

    text = "".join(line.body + line.newline for line in lines)
    protected: dict[int, list[tuple[int, int]]] = {}
    index = 0
    while index < len(lines):
        if index in barriers:
            index += 1
            continue
        container_key = paragraph_views[index].container_key
        group_start = index
        index += 1
        while (
            index < len(lines)
            and index not in barriers
            and index not in new_list_item
            and paragraph_views[index].container_key == container_key
        ):
            index += 1
        group_end = index
        absolute_start = (
            lines[group_start].start + paragraph_views[group_start].content_start
        )
        absolute_end = lines[group_end - 1].body_end
        source = text[absolute_start:absolute_end]
        multiline = [
            (absolute_start + start, absolute_start + end)
            for start, end in _inline_code_ranges(source)
            if "\n" in source[start:end] or "\r" in source[start:end]
        ]
        for line_index in range(group_start, group_end):
            content_start = (
                lines[line_index].start + paragraph_views[line_index].content_start
            )
            body_end = lines[line_index].body_end
            for range_start, range_end in multiline:
                overlap_start = max(content_start, range_start)
                overlap_end = min(body_end, range_end)
                if overlap_end > overlap_start:
                    protected.setdefault(line_index, []).append(
                        (overlap_start - content_start, overlap_end - content_start)
                    )
    return {
        line_index: tuple(_merge_ranges(ranges))
        for line_index, ranges in protected.items()
    }


def _analyze_lines(
    lines: tuple[_Line, ...]
) -> tuple[
    set[int],
    dict[int, str],
    dict[int, _HeadingData],
    dict[int, _TableData],
    set[int],
    tuple[_ContainerView, ...],
]:
    frozen: set[int] = set()
    headings: dict[int, str] = {}
    heading_data: dict[int, _HeadingData] = {}
    views = [_container_view(line.body) for line in lines]
    multiline_code = _preliminary_multiline_code_ranges(lines, views)

    # Block ownership is assigned once, in source order.  An active block owns
    # every line it consumes, so its contents cannot accidentally open a
    # lower-priority fence, HTML element, or comment.  Container exits end an
    # inner block and reprocess the current line at its new container level.
    frontmatter = False
    block_kind: str | None = None
    fence_char: str | None = None
    fence_length = 0
    raw_tag: str | None = None
    block_quote_depth = 0
    block_list_indent: int | None = None
    block_container_key: tuple[str, ...] = ()
    continuation_quote_depth = 0
    continuation_list_indent: int | None = None
    continuation_container_key: tuple[str, ...] = ()

    def bind_container(line: _Line, view: _ContainerView) -> None:
        nonlocal block_quote_depth, block_list_indent, block_container_key
        block_quote_depth = view.container_key.count("blockquote")
        block_container_key = view.container_key
        if "list" in view.container_key:
            prefix_end = _blockquote_prefix_end(line.body, block_quote_depth)
            block_list_indent = (
                view.content_start - prefix_end if prefix_end is not None else None
            )
        else:
            block_list_indent = None

    def clear_block() -> None:
        nonlocal block_kind, fence_char, fence_length, raw_tag
        nonlocal block_quote_depth, block_list_indent, block_container_key
        block_kind = None
        fence_char = None
        fence_length = 0
        raw_tag = None
        block_quote_depth = 0
        block_list_indent = None
        block_container_key = ()

    def preserve_list_continuation() -> None:
        nonlocal continuation_quote_depth, continuation_list_indent
        nonlocal continuation_container_key
        if block_list_indent is not None:
            continuation_quote_depth = block_quote_depth
            continuation_list_indent = block_list_indent
            continuation_container_key = block_container_key

    for index, line in enumerate(lines):
        view = views[index]
        if (
            not frontmatter
            and block_kind is None
            and continuation_list_indent is not None
            and line.body.strip()
        ):
            adjusted = _list_continuation_view(
                line.body,
                quote_depth=continuation_quote_depth,
                list_indent=continuation_list_indent,
                container_key=continuation_container_key,
            )
            if adjusted is None:
                continuation_quote_depth = 0
                continuation_list_indent = None
                continuation_container_key = ()
            else:
                view = adjusted
                views[index] = view

        while True:
            if frontmatter:
                frozen.add(index)
                if index > 0 and line.body in {"---", "..."}:
                    frontmatter = False
                break

            if block_kind is not None and _fence_container_exited(
                line.body,
                view,
                quote_depth=block_quote_depth,
                list_indent=block_list_indent,
            ):
                clear_block()
                continue

            if block_kind == "fence":
                assert fence_char is not None
                frozen.add(index)
                candidate = _fence_close_for_container(
                    line.body,
                    quote_depth=block_quote_depth,
                    list_indent=block_list_indent,
                )
                run = (
                    len(candidate) - len(candidate.lstrip(fence_char))
                    if candidate is not None
                    else 0
                )
                if (
                    candidate is not None
                    and view.container_key.count("blockquote") == block_quote_depth
                    and run >= fence_length
                    and not candidate[run:].strip()
                ):
                    preserve_list_continuation()
                    clear_block()
                break

            if block_kind is not None:
                frozen.add(index)
                candidate = _fence_close_for_container(
                    line.body,
                    quote_depth=block_quote_depth,
                    list_indent=block_list_indent,
                )
                folded = candidate.casefold() if candidate is not None else ""
                same_quote_container = (
                    view.container_key.count("blockquote") == block_quote_depth
                )
                closed = (
                    (
                        block_kind == "comment"
                        and same_quote_container
                        and "-->" in folded
                    )
                    or (
                        block_kind == "code"
                        and same_quote_container
                        and _HTML_CODE_CLOSE_RE.search(folded) is not None
                    )
                    or (
                        block_kind == "raw"
                        and same_quote_container
                        and raw_tag is not None
                        and f"</{raw_tag}" in folded
                    )
                )
                if closed:
                    preserve_list_continuation()
                    clear_block()
                break

            if index == 0 and line.body == "---":
                frontmatter = True
                frozen.add(index)
                break

            # Indented code owns the line but can never start any block state.
            if view.indented_code:
                frozen.add(index)
                break

            match = _FENCE_OPEN_RE.match(view.content)
            if match is not None:
                block_kind = "fence"
                fence_char = match.group(1)[0]
                fence_length = len(match.group(1))
                bind_container(line, view)
                continuation_quote_depth = 0
                continuation_list_indent = None
                continuation_container_key = ()
                frozen.add(index)
                break

            # HTML-like block openers inside exact inline code, or whose '<'
            # is escaped, are literal inline source and cannot claim lines.
            openers: list[tuple[int, int, str, re.Match[str]]] = []
            if "<!--" in view.content:
                comment_match = _first_match_outside_inline_code(
                    _HTML_COMMENT_OPEN_RE,
                    view.content,
                    multiline_code.get(index, ()),
                )
                if comment_match is not None:
                    openers.append((comment_match.start(), 0, "comment", comment_match))
            if re.search(r"<code\b", view.content, re.IGNORECASE):
                code_match = _first_match_outside_inline_code(
                    _HTML_CODE_OPEN_RE,
                    view.content,
                    multiline_code.get(index, ()),
                )
                if code_match is not None:
                    openers.append((code_match.start(), 1, "code", code_match))
            raw_match = _first_match_outside_inline_code(
                _HTML_BLOCK_OPEN_RE,
                view.content,
                multiline_code.get(index, ()),
            )
            if raw_match is not None:
                openers.append((raw_match.start(), 2, "raw", raw_match))
            if not openers:
                break

            _, _, opener_kind, opener = min(openers, key=lambda item: item[:2])
            frozen.add(index)
            closes_on_line = False
            if opener_kind == "comment":
                closes_on_line = view.content.find("-->", opener.end()) >= 0
            elif opener_kind == "code":
                closes_on_line = (
                    _HTML_CODE_CLOSE_RE.search(view.content, opener.end()) is not None
                )
            else:
                opened_tag = opener.group(1).casefold()
                closes_on_line = (
                    view.content.casefold().find(f"</{opened_tag}", opener.end()) >= 0
                )
            if not closes_on_line:
                block_kind = opener_kind
                raw_tag = opener.group(1).casefold() if opener_kind == "raw" else None
                bind_container(line, view)
                continuation_quote_depth = 0
                continuation_list_indent = None
                continuation_container_key = ()
            break

    views, new_list_items = _paragraph_views(lines, views)
    views = tuple(views)

    # Nested headings, setext/thematic lines, and reference definitions are
    # immutable Markdown structure.  Headings also label following spans.
    for index, view in enumerate(views):
        if index in frozen:
            continue
        match = _ATX_HEADING_RE.match(view.content)
        if match is not None:
            title = _heading_title(view.content)
            raw_title = match.group(2)
            closing = re.search(r"[ \t]+#+[ \t]*$", raw_title)
            title_end = match.start(2) + (
                closing.start() if closing is not None else len(raw_title)
            )
            frozen.add(index)
            headings[index] = title
            if _eligible_visible_prose(title):
                heading_data[index] = _HeadingData(
                    title_start=view.content_start + match.start(2),
                    title_end=view.content_start + title_end,
                )
        reference_definition = _REFERENCE_DEF_RE.match(view.content) is not None
        if _is_thematic_break(view.content) or reference_definition:
            frozen.add(index)
        if (
            reference_definition
            and _REFERENCE_DESTINATION_ONLY_RE.fullmatch(view.content)
            and index + 1 < len(lines)
            and index + 1 not in new_list_items
            and not views[index + 1].indented_code
            and views[index + 1].container_key == view.container_key
            and _REFERENCE_TITLE_CONTINUATION_RE.fullmatch(
                views[index + 1].content
            )
        ):
            frozen.add(index + 1)
        if (
            index + 1 < len(lines)
            and index + 1 not in frozen
            and views[index + 1].container_key == view.container_key
            and _SETEXT_RE.match(views[index + 1].content)
        ):
            if view.content.strip():
                title = view.content.strip()
                frozen.update({index, index + 1})
                headings[index] = title
                headings[index + 1] = title
                if _eligible_visible_prose(title):
                    heading_data[index] = _HeadingData(
                        title_start=view.content_start,
                        title_end=view.content_start + len(view.content),
                    )

    table_data, table_structure = _analyze_tables(lines, views, frozen)
    frozen.update(table_structure)
    return frozen, headings, heading_data, table_data, table_structure, views
