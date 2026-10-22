"""Resolve Markdown link constructs and project a line to the text a renderer makes visible."""

from __future__ import annotations

from html import unescape
from .document_model import _LinkData
from .block_patterns import _ENTITY_RE, _HTML_TOKEN_RE
from .text_scanning import _inline_code_ranges, _is_escaped


def _link_data(source: str) -> list[_LinkData]:
    """Return source-owned Markdown links and reference-identity metadata."""

    code_ends = dict(_inline_code_ranges(source))
    bracket_closes: dict[int, int] = {}
    bracket_stack: list[int] = []
    cursor = 0
    while cursor < len(source):
        code_end = code_ends.get(cursor)
        if code_end is not None:
            cursor = code_end
            continue
        if source[cursor] == "\\":
            cursor += 2
            continue
        if source[cursor] == "[":
            bracket_stack.append(cursor)
        elif source[cursor] == "]" and bracket_stack:
            bracket_closes[bracket_stack.pop()] = cursor
        cursor += 1

    links: list[_LinkData] = []
    position = 0
    while position < len(source):
        code_end = code_ends.get(position)
        if code_end is not None:
            position = code_end
            continue
        if source[position] != "[" or _is_escaped(source, position):
            position += 1
            continue
        is_image = bool(
            position > 0
            and source[position - 1] == "!"
            and not _is_escaped(source, position - 1)
        )
        link_start = position - 1 if is_image else position
        cursor = bracket_closes.get(position)
        if cursor is None:
            links.append(
                _LinkData(
                    start=link_start,
                    end=len(source),
                    label_start=position + 1,
                    label_end=len(source),
                    is_image=is_image,
                    form="malformed",
                    identity_start=None,
                    identity_end=None,
                    complete=False,
                )
            )
            position += 1
            continue

        link_end = cursor + 1
        form = "shortcut-reference"
        identity_start = position + 1
        identity_end = cursor
        complete = True
        suffix = link_end
        while suffix < len(source) and source[suffix] in " \t":
            suffix += 1
        if suffix < len(source) and source[suffix] == "(":
            paren_depth = 1
            target = suffix + 1
            while target < len(source):
                if source[target] == "\\":
                    target += 2
                    continue
                if source[target] == "(":
                    paren_depth += 1
                elif source[target] == ")":
                    paren_depth -= 1
                    if paren_depth == 0:
                        link_end = target + 1
                        form = "inline"
                        identity_start = suffix + 1
                        identity_end = target
                        break
                target += 1
            if paren_depth:
                link_end = len(source)
                form = "malformed"
                identity_start = suffix + 1
                identity_end = len(source)
                complete = False
        elif suffix < len(source) and source[suffix] == "[":
            target = bracket_closes.get(suffix)
            if target is not None:
                link_end = target + 1
                explicit = source[suffix + 1 : target]
                if explicit.strip():
                    form = "full-reference"
                    identity_start = suffix + 1
                    identity_end = target
                else:
                    form = "collapsed-reference"
                    identity_start = position + 1
                    identity_end = cursor
        links.append(
            _LinkData(
                start=link_start,
                end=link_end,
                label_start=position + 1,
                label_end=cursor,
                is_image=is_image,
                form=form,
                identity_start=identity_start,
                identity_end=identity_end,
                complete=complete,
            )
        )
        position = max(link_end, position + 1)
    return links


def _link_ranges(source: str) -> list[tuple[int, int]]:
    """Return complete inline/reference link ranges, including multiline labels."""

    return [(link.start, link.end) for link in _link_data(source)]


def _visible_markdown_text(source: str) -> str:
    """Project Markdown to the words a renderer makes visible.

    Destinations, reference identities, tags/attributes, comments, and markup
    delimiters do not contribute to the Gate-B-sized eligibility threshold.
    Visible link/image labels and inline-code contents do contribute.
    """

    code_by_start: dict[int, tuple[int, int]] = {}
    for start, end in _inline_code_ranges(source):
        width = 1
        while start + width < end and source[start + width] == "`":
            width += 1
        if end - start >= 2 * width and source[end - width : end] == "`" * width:
            code_by_start[start] = (end, width)
    links_by_start = {
        link.start: link
        for link in _link_data(source)
        if link.complete and link.end > link.start
    }

    output: list[str] = []
    position = 0
    while position < len(source):
        code = code_by_start.get(position)
        if code is not None:
            end, width = code
            output.append(source[position + width : end - width])
            position = end
            continue
        link = links_by_start.get(position)
        if link is not None:
            output.append(
                _visible_markdown_text(source[link.label_start : link.label_end])
            )
            position = link.end
            continue
        html_token = _HTML_TOKEN_RE.match(source, position)
        if html_token is not None:
            position = html_token.end()
            continue
        entity = _ENTITY_RE.match(source, position)
        if entity is not None:
            output.append(unescape(entity.group(0)))
            position = entity.end()
            continue
        if source[position] == "\\" and position + 1 < len(source):
            output.append(source[position + 1])
            position += 2
            continue
        if source[position] in "*_~":
            output.append(" ")
        else:
            output.append(source[position])
        position += 1
    return "".join(output)
