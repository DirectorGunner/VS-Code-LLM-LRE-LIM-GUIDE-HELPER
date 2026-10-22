"""One row projected for the inspector: ordered field entries carrying the kind and tone of their column, the groups
the inspector shows them in, and the references that leave or enter the row.

A field takes its column's inferred kind, a null value reads as the null kind, and a text value that parses as a
JSON object or array reads as JSON whatever its column. Without column kinds a value classifies on its own as null,
number, blob, json, long_text, or text. References come from the foreign keys every table declares, and for the
control database also from the reference pairs kaizen_components.db_schema declares, indexed once per session in
both directions.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from kaizen_components.json_text import json_text
from .column_kinds import (
    CHIP_KINDS, KIND_BLOB, KIND_BOOLEAN, KIND_ENUMERATION, KIND_HASH, KIND_IDENTIFIER, KIND_JSON, KIND_LONG_TEXT,
    KIND_NUMBER, KIND_TEXT, KIND_TIMESTAMP, TONE_NEUTRAL, ColumnKind, kind_display, kind_tone, parse_json,
)
from .read_contract import FilterTerm, ReadEngine, ReadRefusal, TableSchema
from .read_queries import FILTER_EQUALS

KIND_NULL = "null"
LONG_TEXT_LENGTH = 200
BLOB_PREFIX_BYTES = 16
DIRECTION_OUT = "out"
DIRECTION_IN = "in"
JSON_INDENT = 2
GROUP_IDENTITY = "identity"
GROUP_STATE = "state"
GROUP_TIME = "time"
GROUP_CONTENT = "content"
GROUP_NUMBERS = "numbers"
GROUP_EMPTY = "empty"
GROUP_ORDER = (GROUP_IDENTITY, GROUP_STATE, GROUP_TIME, GROUP_CONTENT, GROUP_NUMBERS, GROUP_EMPTY)
GROUP_OF_KIND = {
    KIND_IDENTIFIER: GROUP_IDENTITY, KIND_HASH: GROUP_IDENTITY, KIND_ENUMERATION: GROUP_STATE,
    KIND_BOOLEAN: GROUP_STATE, KIND_TIMESTAMP: GROUP_TIME, KIND_NUMBER: GROUP_NUMBERS, KIND_NULL: GROUP_EMPTY,
}


@dataclass(frozen=True)
class FieldEntry:
    name: str
    value: Any
    kind: str
    display: str
    tone: str = TONE_NEUTRAL


@dataclass(frozen=True)
class ReferencePair:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


@dataclass(frozen=True)
class ReferenceEntry:
    direction: str
    table: str
    column: str
    value: Any
    count: int
    via: str = ""


def classify(value: Any) -> tuple[str, str]:
    """The kind of one value on its own and the text the inspector shows for it."""
    if value is None:
        return KIND_NULL, ""
    if isinstance(value, bool):
        return KIND_NUMBER, str(int(value))
    if isinstance(value, (int, float)):
        return KIND_NUMBER, str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return KIND_BLOB, bytes(value)[:BLOB_PREFIX_BYTES].hex()
    text_value = str(value)
    parsed = parse_json(text_value)
    if parsed is not None:
        return KIND_JSON, pretty_json(parsed)
    if len(text_value) > LONG_TEXT_LENGTH:
        return KIND_LONG_TEXT, text_value
    return KIND_TEXT, text_value


def pretty_json(parsed: Any) -> str:
    return json_text(parsed, indent=JSON_INDENT)


def field_entry(name: str, value: Any, kind: ColumnKind | None) -> FieldEntry:
    """One field under its column kind; the value alone decides when the column has no kind."""
    if value is None:
        return FieldEntry(name, None, KIND_NULL, "")
    if kind is None:
        found, display = classify(value)
        return FieldEntry(name, value, found, display)
    found = kind.kind
    if found == KIND_BLOB or isinstance(value, (bytes, bytearray, memoryview)):
        return FieldEntry(name, value, KIND_BLOB, bytes(value)[:BLOB_PREFIX_BYTES].hex())
    parsed = parse_json(str(value)) if found in (KIND_JSON, KIND_TEXT, KIND_LONG_TEXT) else None
    if parsed is not None:
        return FieldEntry(name, value, KIND_JSON, pretty_json(parsed))
    if found in (KIND_TIMESTAMP, KIND_NUMBER, KIND_BOOLEAN):
        display = kind_display(found, value)
    else:
        display = str(value)
    tone = kind_tone(value) if found in CHIP_KINDS else TONE_NEUTRAL
    return FieldEntry(name, value, found, display, tone)


def project_row(columns: Sequence[str], row: Sequence[Any], kinds: Sequence[ColumnKind] = ()) -> tuple[FieldEntry, ...]:
    """Every column of one row as a field entry, in column order."""
    by_name = {kind.name: kind for kind in kinds}
    return tuple(field_entry(name, value, by_name.get(name)) for name, value in zip(columns, row))


def group_entries(entries: Sequence[FieldEntry]) -> tuple[tuple[str, tuple[FieldEntry, ...]], ...]:
    """The non-empty groups in display order: identity, state, time, content, numbers, then every null field."""
    groups: dict[str, list[FieldEntry]] = {name: [] for name in GROUP_ORDER}
    for entry in entries:
        groups[GROUP_OF_KIND.get(entry.kind, GROUP_CONTENT)].append(entry)
    return tuple((name, tuple(members)) for name, members in groups.items() if members)


def row_document(entries: Sequence[FieldEntry]) -> dict[str, Any]:
    """The row as one JSON-ready object: binary values as hex, everything else as stored."""
    return {entry.name: bytes(entry.value).hex() if isinstance(entry.value, (bytes, bytearray, memoryview))
            else entry.value for entry in entries}


def control_database_pairs(path: Path) -> tuple[ReferencePair, ...]:
    """The pairs kaizen_components.db_schema declares, only for the file at the control database path."""
    from .. import paths

    if Path(path).resolve() != paths.DB_PATH.resolve():
        return ()
    from ..db_schema import REFERENCES

    return tuple(ReferencePair(*pair) for pair in REFERENCES)


class ReferenceIndex:
    """Every reference pair of one session in both directions, from foreign keys and the declared pairs."""

    def __init__(self, pairs: Sequence[ReferencePair]) -> None:
        self.pairs = tuple(dict.fromkeys(pairs))

    @classmethod
    def build(cls, engine: ReadEngine, declared: Sequence[ReferencePair] = ()) -> "ReferenceIndex":
        return cls.from_schemas([engine.table_schema(table.name) for table in engine.catalog().tables], declared)

    @classmethod
    def from_schemas(cls, schemas: Sequence[TableSchema], declared: Sequence[ReferencePair] = ()) -> "ReferenceIndex":
        pairs = [ReferencePair(reference.from_table, reference.from_column, reference.to_table, reference.to_column)
                 for schema in schemas for reference in schema.references]
        return cls(pairs + list(declared))

    def outgoing(self, table: str) -> tuple[ReferencePair, ...]:
        return tuple(pair for pair in self.pairs if pair.from_table == table)

    def incoming(self, table: str) -> tuple[ReferencePair, ...]:
        return tuple(pair for pair in self.pairs if pair.to_table == table)


def references_for(engine: ReadEngine, index: ReferenceIndex, schema: TableSchema,
                   row: dict[str, Any]) -> tuple[ReferenceEntry, ...]:
    """Outgoing entries for the row's non-null foreign values, then incoming entries for rows that point at it; each
    names the column of the inspected row it goes through."""
    entries: list[ReferenceEntry] = []
    for pair in index.outgoing(schema.table.name):
        value = row.get(pair.from_column)
        if value is not None:
            entries.append(ReferenceEntry(DIRECTION_OUT, pair.to_table, pair.to_column, value,
                                          _count(engine, pair.to_table, pair.to_column, value), pair.from_column))
    for pair in index.incoming(schema.table.name):
        value = row.get(pair.to_column)
        if value is not None:
            entries.append(ReferenceEntry(DIRECTION_IN, pair.from_table, pair.from_column, value,
                                          _count(engine, pair.from_table, pair.from_column, value), pair.to_column))
    return tuple(entries)


def _count(engine: ReadEngine, table: str, column: str, value: Any) -> int:
    """Rows of the target that carry the value; a target the file lacks counts as none."""
    try:
        return engine.count_rows(table, (FilterTerm(column, FILTER_EQUALS, value),))
    except ReadRefusal:
        return 0
