"""Lex pipe-delimited rows into cells, honouring C++ literals, operators, and container prefixes."""

from __future__ import annotations

import re
from .block_containers import _quote_close
from .cpp_patterns import _CPP_NUMERIC_UDL_RE, _CPP_QUOTED_UDL_RE
from .document_model import _Cell, _LexedRow
from .link_scanner import _link_data
from .text_scanning import _exact_backtick_close, _is_escaped


def _has_cpp_literal_prefix(source: str, quote_index: int, quote: str) -> bool:
    """Return whether ``quote_index`` follows a standalone C++ literal prefix."""

    prefixes = r"(?:u8|u|U|L|R)" if quote == '"' else r"(?:u8|u|U|L)"
    return bool(re.search(rf"(?<![A-Za-z0-9_]){prefixes}$", source[:quote_index]))


def _table_operator_end(source: str, pipe_index: int) -> int | None:
    """Return the end of a C++ ``operator|`` token starting at this pipe."""

    if source[pipe_index] != "|" or re.search(
        r"(?<![A-Za-z0-9_])operator[ \t]*$", source[:pipe_index]
    ) is None:
        return None
    if source.startswith(("||", "|="), pipe_index):
        return pipe_index + 2
    return pipe_index + 1


def _cpp_raw_string_end(source: str, start: int) -> int | None:
    """Return a C++ raw literal end, ``-1`` if unclosed, or ``None``.

    The delimiter grammar and 16-character limit follow the C++ raw-string
    token.  A recognized opener with no exact ``)delimiter\"`` terminator is
    deliberately distinct from ordinary text so table classification can fail
    closed instead of treating content pipes as Markdown delimiters.
    """

    if start and (source[start - 1].isalnum() or source[start - 1] == "_"):
        return None
    prefix = next(
        (
            candidate
            for candidate in ("u8R", "uR", "UR", "LR", "R")
            if source.startswith(candidate + '"', start)
        ),
        None,
    )
    if prefix is None:
        return None

    delimiter_start = start + len(prefix) + 1
    opening_paren = source.find("(", delimiter_start, delimiter_start + 17)
    if opening_paren < 0:
        return None
    delimiter = source[delimiter_start:opening_paren]
    if len(delimiter) > 16 or any(
        char in " ()\\\t\v\f\r\n" for char in delimiter
    ):
        return None
    terminator = ")" + delimiter + '"'
    close = source.find(terminator, opening_paren + 1)
    if close < 0:
        return -1
    return close + len(terminator)


def _cpp_literal_udl_ranges(source: str) -> list[tuple[int, int]]:
    """Return complete C++ literal plus user-defined-literal suffix ranges."""

    raw_literals: list[tuple[int, int]] = []
    raw_udls: list[tuple[int, int]] = []
    position = 0
    while position < len(source):
        end = _cpp_raw_string_end(source, position)
        if end is None or end < 0:
            position += 1
            continue
        literal_end = end
        suffix = re.match(r"[A-Za-z_][A-Za-z0-9_]*", source[end:])
        if suffix is not None:
            suffix_end = end + suffix.end()
            if suffix_end == len(source) or not (
                source[suffix_end].isalnum() or source[suffix_end] == "_"
            ):
                raw_udls.append((position, suffix_end))
                literal_end = suffix_end
        raw_literals.append((position, literal_end))
        position = literal_end

    # Raw-string contents may contain arbitrary quotes.  Mask complete raw
    # tokens before scanning ordinary quoted literals so a closing raw quote
    # cannot pair with a later opening quote and hide that later UDL.
    masked = list(source)
    for start, end in raw_literals:
        masked[start:end] = " " * (end - start)
    searchable = "".join(masked)
    ranges = list(raw_udls)
    # Plain quoted literals are blanked for the quoted scan, paired left to right, so a closing quote never
    # opens the next literal and a letter after a later opening quote is no suffix.
    ranges.extend(
        (match.start(), match.end())
        for match in _CPP_QUOTED_UDL_RE.finditer(_mask_plain_literals(searchable))
    )
    ranges.extend((match.start(), match.end()) for match in _CPP_NUMERIC_UDL_RE.finditer(searchable))
    return ranges


_LITERAL_OPENER_RE = re.compile(r"""(?<![A-Za-z0-9_])(?:u8|u|U|L)?["']""")


def _mask_plain_literals(source: str) -> str:
    """Blank every quoted literal that no suffix follows, pairing quotes left to right.

    A closing quote then never opens the next literal, so a letter after a later opening quote is no suffix:
    in ``"aT.*" < Letters 'a' and 'T'. "a-zT.*"`` nothing is a user-defined literal. A quote inside a word,
    as in ``writer's``, opens nothing, and a literal left open on its line is left as it is.
    """

    masked = list(source)
    position = 0
    while (opener := _LITERAL_OPENER_RE.search(source, position)) is not None:
        quote = source[opener.end() - 1]
        close = opener.end()
        while close < len(source) and source[close] not in "\r\n" and (
            source[close] != quote or _is_escaped(source, close)
        ):
            close += 1
        if close >= len(source) or source[close] != quote:
            position = opener.end()
            continue
        if not re.match(r"[A-Za-z_]", source[close + 1:close + 2]):
            masked[opener.start():close + 1] = " " * (close + 1 - opener.start())
        position = close + 1
    return "".join(masked)


def _table_lex(body: str) -> _LexedRow | None:
    """Split a row while honoring source-owned Markdown and C++ tokens."""

    if "|" not in body:
        return None
    link_ends = {
        link.start: link.end
        for link in _link_data(body)
        if (link.complete or link.form == "malformed")
        and link.end > link.start
        and not (
            link.form == "shortcut-reference"
            and not link.is_image
            and link.start > 0
            and (body[link.start - 1].isalnum() or body[link.start - 1] == "_")
        )
    }
    delimiters: list[int] = []
    quote: str | None = None
    index = 0
    while index < len(body):
        link_end = link_ends.get(index)
        if link_end is not None:
            index = link_end
            continue
        raw_end = _cpp_raw_string_end(body, index)
        if raw_end == -1:
            return _LexedRow((_Cell(0, len(body)),), ambiguous=True)
        if raw_end is not None:
            index = raw_end
            continue
        char = body[index]
        if char == "\\" and index + 1 < len(body):
            index += 2
            continue
        if quote is not None:
            if char == quote and not _is_escaped(body, index):
                quote = None
            index += 1
            continue
        if char == "`":
            end = index + 1
            while end < len(body) and body[end] == "`":
                end += 1
            close = _exact_backtick_close(body, end, end - index)
            index = close + (end - index) if close is not None else end
            continue
        word_preceded_quote = bool(
            index > 0
            and (body[index - 1].isalnum() or body[index - 1] == "_")
        )
        next_char = body[index + 1] if index + 1 < len(body) else ""
        literal_prefix = bool(
            char in {'"', "'"}
            and next_char
            and not next_char.isspace()
            and _has_cpp_literal_prefix(body, index, char)
        )
        word_preceded_apostrophe = bool(
            char == "'" and word_preceded_quote and not literal_prefix
        )
        isolated_double_quote = bool(
            char == '"'
            and word_preceded_quote
            and not literal_prefix
            and (
                index + 1 == len(body)
                or next_char.isspace()
                or (not next_char.isalnum() and next_char != "_")
            )
        )
        if (
            char in {'"', "'"}
            and not word_preceded_apostrophe
            and not isolated_double_quote
            and _quote_close(body, index, char) is not None
        ):
            quote = char
            index += 1
            continue
        if char == "|" and quote is None:
            operator_end = _table_operator_end(body, index)
            if operator_end is not None:
                index = operator_end
                continue
            delimiters.append(index)
        index += 1

    if not delimiters:
        return None

    boundaries: list[tuple[int, int]] = []
    left = 0
    for delimiter in delimiters:
        boundaries.append((left, delimiter))
        left = delimiter + 1
    boundaries.append((left, len(body)))

    if boundaries and not body[boundaries[0][0] : boundaries[0][1]].strip():
        boundaries.pop(0)
    if boundaries and not body[boundaries[-1][0] : boundaries[-1][1]].strip():
        boundaries.pop()
    if not boundaries:
        return None
    return _LexedRow(tuple(_Cell(start, end) for start, end in boundaries))


def table_cell_ranges(body: str) -> tuple[tuple[int, int], ...] | None:
    """Return exact half-open physical cell ranges for one Markdown row.

    Escaped pipes, pipes inside balanced quotes, and pipes inside backtick code
    spans with an exact closing run are not delimiters.  Unmatched backticks
    are literal text.  Leading and trailing empty outer cells are omitted;
    whitespace inside each returned range is preserved byte-for-character.
    ``None`` means that the row has no unescaped table delimiter.
    """

    if not isinstance(body, str):
        raise TypeError("body must be a string")
    row = _table_lex(body)
    if row is None or row.ambiguous:
        return None
    return tuple((cell.start, cell.end) for cell in row.cells)
