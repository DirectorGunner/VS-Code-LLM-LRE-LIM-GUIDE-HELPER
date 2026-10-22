"""Decide which pipe-delimited regions are narrative tables and which columns carry prose."""

from __future__ import annotations

import re
from .code_detection import _is_formula, _is_functional_line
from .document_model import _Cell, _ContainerView, _LexedRow, _Line, _TableData, _WORD_RE
from .block_patterns import _TABLE_DELIMITER_RE
from .table_lexer import _table_lex


def _shift_row(row: _LexedRow, offset: int) -> _LexedRow:
    return _LexedRow(
        tuple(_Cell(cell.start + offset, cell.end + offset) for cell in row.cells),
        ambiguous=row.ambiguous,
    )


def _is_delimiter_row(body: str, row: _LexedRow) -> bool:
    return not row.ambiguous and bool(row.cells) and all(
        _TABLE_DELIMITER_RE.fullmatch(body[cell.start : cell.end]) for cell in row.cells
    )


def _normalize_header(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    value = value.replace("`", " ").replace("*", " ").replace("_", " ")
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _narrative_columns(body: str, row: _LexedRow) -> frozenset[int]:
    accepted = {"remark", "remarks", "description", "descriptions", "note", "notes", "overview", "overviews"}
    result: set[int] = set()
    for index, cell in enumerate(row.cells):
        words = set(_normalize_header(body[cell.start : cell.end]).split())
        if words & accepted:
            result.add(index)
    return frozenset(result)


def _looks_like_table_header(body: str, row: _LexedRow) -> bool:
    raw_values = [body[cell.start : cell.end].strip() for cell in row.cells]
    normalized = [_normalize_header(value) for value in raw_values]
    known = {
        "area",
        "default",
        "description",
        "descriptions",
        "field",
        "flags",
        "include path",
        "key",
        "kind",
        "name",
        "note",
        "notes",
        "overview",
        "overviews",
        "payload",
        "remark",
        "remarks",
        "symbol",
        "token",
        "type",
        "specifiers",
        "value",
    }
    if any(value in known for value in normalized):
        return True
    return bool(
        raw_values
        and all(
            value
            and len(value) <= 40
            and len(normalized_value.split()) <= 4
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9 _/-]*", value)
            for value, normalized_value in zip(raw_values, normalized, strict=True)
        )
    )


def _analyze_tables(
    lines: tuple[_Line, ...], views: tuple[_ContainerView, ...], frozen: set[int]
) -> tuple[dict[int, _TableData], set[int]]:
    data: dict[int, _TableData] = {}
    table_structure: set[int] = set()
    index = 0
    while index + 1 < len(lines):
        if index in frozen or index + 1 in frozen:
            index += 1
            continue
        header_local = _table_lex(views[index].content)
        delimiter_local = _table_lex(views[index + 1].content)
        if (
            header_local is None
            or delimiter_local is None
            or header_local.ambiguous
            or delimiter_local.ambiguous
            or len(header_local.cells) < 2
            or len(header_local.cells) != len(delimiter_local.cells)
            or views[index].container_key != views[index + 1].container_key
            or not _is_delimiter_row(views[index + 1].content, delimiter_local)
        ):
            index += 1
            continue

        header = _shift_row(header_local, views[index].content_start)
        table_structure.update({index, index + 1})
        columns = _narrative_columns(lines[index].body, header)
        cursor = index + 2
        while cursor < len(lines):
            if not lines[cursor].body.strip():
                cursor += 1
                continue
            if cursor in frozen:
                break
            row_local = _table_lex(views[cursor].content)
            if (
                row_local is None
                or row_local.ambiguous
                or views[cursor].container_key != views[index].container_key
            ):
                break
            if cursor + 1 < len(lines):
                next_row = _table_lex(views[cursor + 1].content)
                if (
                    next_row is not None
                    and not next_row.ambiguous
                    and views[cursor + 1].container_key == views[cursor].container_key
                    and len(next_row.cells) == len(row_local.cells)
                    and _is_delimiter_row(views[cursor + 1].content, next_row)
                    and _looks_like_table_header(views[cursor].content, row_local)
                ):
                    break
            if _is_delimiter_row(views[cursor].content, row_local):
                table_structure.add(cursor)
                cursor += 1
                continue
            logical = _logical_table_columns(
                physical_count=len(row_local.cells),
                header_count=len(header.cells),
                narrative_columns=columns,
                row_values=tuple(
                    views[cursor].content[cell.start : cell.end]
                    for cell in row_local.cells
                ),
            )
            if logical is None:
                # Malformed table fragments stay immutable, but they do not
                # discard the known header context for later recoverable rows.
                cursor += 1
                continue
            row = _shift_row(row_local, views[cursor].content_start)
            data[cursor] = _TableData(
                row=row,
                narrative_columns=columns,
                logical_columns=logical,
            )
            cursor += 1
        index = max(cursor, index + 2)
    return data, table_structure


def _logical_table_columns(
    *,
    physical_count: int,
    header_count: int,
    narrative_columns: frozenset[int],
    row_values: tuple[str, ...] = (),
) -> tuple[int, ...] | None:
    if physical_count < header_count:
        return None
    if len(narrative_columns) != 1:
        return tuple(range(header_count)) if physical_count == header_count else None
    narrative = next(iter(narrative_columns))
    if physical_count == header_count:
        if narrative and row_values:
            previous = row_values[narrative - 1].strip()
            first_narrative = row_values[narrative].strip()
            if _delimiter_crosses_code_opener(
                previous, first_narrative
            ) or _delimiter_crosses_comma_expression(previous, first_narrative):
                # An exact physical-cell count is not proof that the would-be
                # Remarks boundary is structural.  A bare grouping/cast or
                # comma expression can contribute the apparent final cell.
                return None
        return tuple(range(header_count))
    if narrative and row_values:
        first_narrative = row_values[narrative].strip()
        previous = row_values[narrative - 1].strip()
        boundary_join = f"{previous} | {first_narrative}"
        if (
            not first_narrative
            or _is_functional_line(first_narrative)
            or _is_formula(boundary_join)
            or (
                _is_functional_line(boundary_join)
                and sum(1 for _ in _WORD_RE.finditer(boundary_join)) <= 24
            )
            or _delimiter_crosses_code_opener(previous, first_narrative)
            or _delimiter_crosses_comma_expression(previous, first_narrative)
            or re.search(r"\boperator[ \t]*$", previous) is not None
            or first_narrative.startswith(
                ("(", ")", "=", ",", ";", "->", "::", "[", "]", "{", "}")
            )
        ):
            # The extra delimiter can belong to a signature/formula column
            # before Remarks.  There is no source-owned way to disambiguate
            # that layout, so keep the malformed row wholly immutable.
            return None
    suffix_count = header_count - narrative - 1
    narrative_physical_end = physical_count - suffix_count
    if narrative_physical_end <= narrative:
        return None
    if row_values:
        for boundary in range(narrative, narrative_physical_end - 1):
            left = " | ".join(row_values[narrative : boundary + 1]).strip()
            right = row_values[boundary + 1].strip()
            joined = f"{left} | {right}"
            if (
                _is_formula(joined)
                or _delimiter_crosses_code_opener(left, right)
                or re.search(r"\boperator[ \t]*$", left) is not None
            ):
                return None
    result = list(range(narrative))
    result.extend([narrative] * (narrative_physical_end - narrative))
    result.extend(range(narrative + 1, header_count))
    return tuple(result)


def _delimiter_crosses_code_opener(previous: str, following: str) -> bool:
    """Detect a would-be table pipe that splits a C++ expression token."""

    candidates = (
        (
            "(",
            ")",
            r"(?:^|[A-Za-z0-9_>:)\]}=&|+*/%!,?~-])\s*\([^)]*$",
        ),
        ("<", ">", r"[A-Za-z_][A-Za-z0-9_:]*\s*<[^>]*$"),
        (
            "{",
            "}",
            r"(?:^|[A-Za-z0-9_>:)\]}=,])\s*\{[^}]*$",
        ),
        (
            "[",
            "]",
            r"(?:^|[A-Za-z0-9_>:)\]}=,])\s*\[[^]]*$",
        ),
    )
    for opener, closer, code_pattern in candidates:
        balance = previous.count(opener) - previous.count(closer)
        if (
            balance > 0
            and following.count(closer) >= balance
            and re.search(code_pattern, previous) is not None
        ):
            return True
    if (
        re.search(r"\?[^:]*$", previous) is not None
        and re.search(r"^[^:]*:(?!:)", following) is not None
    ):
        return True
    return False


def _delimiter_crosses_comma_expression(previous: str, following: str) -> bool:
    """Detect a pipe before a bare C++ comma-expression continuation."""

    identifier = r"[A-Za-z_][A-Za-z0-9_:]*"
    postfix_operand = (
        rf"(?:"
        rf"\(\s*\*?\s*{identifier}\s*\)"
        rf"|"
        rf"\*?\s*{identifier}"
        rf"(?:\s*->\s*{identifier}|\s*\[(?:[^\[\]()]|\([^()]*\))*\]"
        rf"|\s*\([^()]*\))*"
        rf"\s*(?:\+\+|--)?"
        rf")"
    )
    return bool(
        re.fullmatch(postfix_operand, previous.strip())
        and re.fullmatch(
            rf"{identifier}(?:\s*,\s*{identifier})+",
            following.strip(),
        )
    )
