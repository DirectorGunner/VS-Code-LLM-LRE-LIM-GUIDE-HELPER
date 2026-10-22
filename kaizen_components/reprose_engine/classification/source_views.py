"""Map container-stripped source views back to authoritative character offsets."""
from __future__ import annotations

from ..markdown.block_containers import _container_view


def content_view(text, start=0):
    pieces, offsets = [], []
    cursor = start
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        view = _container_view(body)
        prefix = view.content_start
        # Prefixes are immutable Markdown; the mapping retains exact newlines.
        pieces.append(line[prefix:])
        offsets.extend(range(cursor + prefix, cursor + len(line)))
        cursor += len(line)
    return "".join(pieces), offsets


def paragraph_views(document):
    from ..verification.owned_ranges import _markdown_owned_ranges

    for owned in _markdown_owned_ranges(document.text):
        if owned.cell_index is not None and owned.cell_index >= 0:
            continue
        value, offsets = content_view(document.text[owned.start:owned.end], owned.start)
        if value:
            yield value, offsets, owned.line_index
