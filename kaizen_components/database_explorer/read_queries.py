"""SQL composition for the read engines: identifier quoting, filter predicates, and keyset paging over validated names.

Every builder answers statement text with its bound parameters. A caller never supplies SQL text; it names a table and
columns that the live catalog validated and the builders quote them.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

FILTER_EQUALS = "equals"
FILTER_CONTAINS = "contains"
FILTER_OPERATORS = (FILTER_EQUALS, FILTER_CONTAINS)
# A rowid table exposes its row key under these names unless a user column shadows one of them.
ROWID_ALIASES = ("rowid", "_rowid_", "oid")
SQLITE_HEADER = b"SQLite format 3\x00"
SQLITE_HEADER_LENGTH = len(SQLITE_HEADER)
CATALOG_SQL = "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
TABLE_SQL = "SELECT type, name, sql FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?"
TABLE_INDEX_SQL = "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ?"
TABLE_TRIGGER_SQL = "SELECT name, tbl_name, sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = ? ORDER BY name"
SCHEMA_PROBE_SQL = "SELECT count(*) FROM sqlite_master"
_WITHOUT_ROWID = re.compile(r"\bWITHOUT\s+ROWID\b", re.IGNORECASE)


def quote(identifier: str) -> str:
    """Quote one identifier the live catalog validated."""
    return '"' + identifier.replace('"', '""') + '"'


def has_sqlite_header(head: bytes) -> bool:
    return head[:SQLITE_HEADER_LENGTH] == SQLITE_HEADER


def declares_without_rowid(sql: str | None) -> bool:
    return bool(sql) and _WITHOUT_ROWID.search(sql) is not None


def rowid_key(column_names: Sequence[str]) -> str:
    """The rowid alias no user column shadows; the first alias when every alias is shadowed."""
    lowered = {name.lower() for name in column_names}
    for alias in ROWID_ALIASES:
        if alias not in lowered:
            return alias
    return ROWID_ALIASES[0]


def key_reference(name: str, column_names: Sequence[str]) -> str:
    """A key column as SQL names it: bare when it is a rowid alias outside the column list, quoted otherwise."""
    if name in ROWID_ALIASES and name.lower() not in {column.lower() for column in column_names}:
        return name
    return quote(name)


def pragma_sql(pragma: str, name: str) -> str:
    return f"PRAGMA {pragma}({quote(name)})"


def count_sql(name: str) -> str:
    return f"SELECT COUNT(*) FROM {quote(name)}"


def filter_predicates(filters) -> tuple[list[str], list[Any]]:
    """One predicate per filter term, its value bound as a parameter; a substring match is case-insensitive."""
    predicates: list[str] = []
    params: list[Any] = []
    for term in filters:
        column = quote(term.column)
        if term.operator == FILTER_CONTAINS:
            predicates.append(f"instr(lower(CAST({column} AS TEXT)), lower(?)) > 0")
            params.append(str(term.value))
        elif term.value is None:
            predicates.append(f"{column} IS NULL")
        else:
            predicates.append(f"{column} = ?")
            params.append(term.value)
    return predicates, params


def filtered_count_sql(name: str, filters) -> tuple[str, list[Any]]:
    predicates, params = filter_predicates(filters)
    where = f" WHERE {' AND '.join(predicates)}" if predicates else ""
    return f"{count_sql(name)}{where}", params


def after_predicate(references: Sequence[str], values: Sequence[Any]) -> tuple[str, list[Any]]:
    """Lexicographic 'key > values' over the key columns, nested so no engine needs row-value syntax."""
    head, *rest = references
    value, *rest_values = values
    if not rest:
        return f"{head} > ?", [value]
    inner, params = after_predicate(rest, rest_values)
    return f"({head} > ? OR ({head} = ? AND {inner}))", [value, value, *params]


def keyset_predicate(sort: str | None, descending: bool, references: Sequence[str],
                     after: Sequence[Any]) -> tuple[str, list[Any]]:
    """Rows after the cursor in (sort, key) order; nulls sort first ascending and last descending."""
    if sort is None:
        return after_predicate(references, after)
    sort_value, key_values = after[0], after[1:]
    tail, params = after_predicate(references, key_values)
    if sort_value is None:
        if descending:
            return f"({sort} IS NULL AND {tail})", params
        return f"(({sort} IS NULL AND {tail}) OR {sort} IS NOT NULL)", params
    if descending:
        return f"({sort} < ? OR ({sort} = ? AND {tail}) OR {sort} IS NULL)", [sort_value, sort_value, *params]
    return f"({sort} > ? OR ({sort} = ? AND {tail}))", [sort_value, sort_value, *params]


def page_sql(name: str, columns: Sequence[str], key_columns: Sequence[str], request, limit: int) -> tuple[str, list[Any]]:
    """One page: the key columns first, then every column, keyset-paged when the object has a key and offset-paged otherwise."""
    references = [key_reference(key, columns) for key in key_columns]
    select = ", ".join([*references, *(quote(column) for column in columns)])
    predicates, params = filter_predicates(request.filters)
    sort = quote(request.sort_column) if request.sort_column else None
    order: list[str] = []
    if sort:
        order.append(f"{sort} {'DESC' if request.sort_descending else 'ASC'}")
    if references:
        if request.after_key is not None:
            predicate, more = keyset_predicate(sort, request.sort_descending, references, request.after_key)
            predicates.append(predicate)
            params.extend(more)
        order.extend(f"{reference} ASC" for reference in references)
    where = f" WHERE {' AND '.join(predicates)}" if predicates else ""
    order_by = f" ORDER BY {', '.join(order)}" if order else ""
    sql = f"SELECT {select} FROM {quote(name)}{where}{order_by} LIMIT ?"
    params.append(limit)
    if not references:
        sql += " OFFSET ?"
        params.append(request.offset)
    return sql, params
