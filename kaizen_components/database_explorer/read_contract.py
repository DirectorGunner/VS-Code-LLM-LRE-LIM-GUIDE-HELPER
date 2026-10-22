"""Read-only contract of the explorer: typed refusals, catalog and page records, the session registry, and the engine base.

A driver module fills in how a connection is opened and released; everything else, catalog, schema, counts, and paged
reads over validated names, lives here once so both engines answer the same shapes.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from ..paths import shown_error, shown_path
from . import read_queries

ENGINE_SQLITE = "sqlite"
ENGINE_TURSO = "turso"
SELECTED_BY_DEFAULT = "default"
SELECTED_BY_CHOICE = "choice"
SELECTED_BY_FALLBACK = "fallback"
PAGE_SIZE_LIMIT = 1000
DEFAULT_PAGE_SIZE = 200

# Each refusal key is a text-map key the window renders, and the refusal fields fill its placeholders.
REFUSAL_MISSING_FILE = "refusal.missing_file"
REFUSAL_EMPTY_FILE = "refusal.empty_file"
REFUSAL_NOT_SQLITE = "refusal.not_sqlite_header"
REFUSAL_UNKNOWN_ENGINE = "refusal.unknown_engine"
REFUSAL_LOCKED = "refusal.locked"
REFUSAL_UNREADABLE_SCHEMA = "refusal.unreadable_schema"
REFUSAL_OPEN_FAILED = "refusal.open_failed"
REFUSAL_READ_FAILED = "refusal.read_failed"
REFUSAL_UNKNOWN_TABLE = "refusal.unknown_table"
REFUSAL_UNKNOWN_COLUMN = "refusal.unknown_column"
REFUSAL_INVALID_PAGE = "refusal.invalid_page_request"
REFUSAL_SESSION_CLOSED = "refusal.session_closed"
REFUSAL_KEYS = (
    REFUSAL_MISSING_FILE, REFUSAL_EMPTY_FILE, REFUSAL_NOT_SQLITE, REFUSAL_UNKNOWN_ENGINE, REFUSAL_LOCKED,
    REFUSAL_UNREADABLE_SCHEMA, REFUSAL_OPEN_FAILED, REFUSAL_READ_FAILED, REFUSAL_UNKNOWN_TABLE,
    REFUSAL_UNKNOWN_COLUMN, REFUSAL_INVALID_PAGE, REFUSAL_SESSION_CLOSED,
)
_LOCKED_PATTERN = re.compile(r"\b(?:busy|lock(?:ed|ing)?)\b", re.IGNORECASE)
_UNREADABLE_PATTERN = re.compile(r"not a database|unsupported file format|malformed|file is encrypted", re.IGNORECASE)
REASON_LENGTH = 300


class ReadRefusal(Exception):
    """A typed refusal from the read layer: a text key and the fields that fill it, never a traceback for the window."""

    def __init__(self, key: str, **fields: Any) -> None:
        super().__init__(key)
        self.key = key
        self.fields = fields

    def __str__(self) -> str:
        details = ", ".join(f"{name}={value}" for name, value in self.fields.items())
        return f"{self.key} ({details})" if details else self.key


@dataclass(frozen=True)
class ColumnInfo:
    position: int
    name: str
    declared_type: str
    not_null: bool
    default_value: Any
    primary_key_position: int


@dataclass(frozen=True)
class IndexInfo:
    name: str
    unique: bool
    origin: str
    partial: bool
    columns: tuple[str, ...]
    sql: str | None


@dataclass(frozen=True)
class ReferenceInfo:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


@dataclass(frozen=True)
class CatalogEntry:
    kind: str
    name: str
    table_name: str
    sql: str | None


@dataclass(frozen=True)
class TableSummary:
    name: str
    kind: str
    row_count: int | None
    without_rowid: bool
    sql: str | None


@dataclass(frozen=True)
class Catalog:
    tables: tuple[TableSummary, ...]
    views: tuple[TableSummary, ...]
    indexes: tuple[CatalogEntry, ...]
    triggers: tuple[CatalogEntry, ...]


@dataclass(frozen=True)
class TableSchema:
    table: TableSummary
    columns: tuple[ColumnInfo, ...]
    key_columns: tuple[str, ...]
    indexes: tuple[IndexInfo, ...]
    references: tuple[ReferenceInfo, ...]
    triggers: tuple[CatalogEntry, ...]


@dataclass(frozen=True)
class DatabaseSession:
    path: Path
    engine: str
    engine_version: str
    selected_by: str
    file_size: int
    page_size: int
    page_count: int
    journal_mode: str
    read_only: bool = True


@dataclass(frozen=True)
class FilterTerm:
    column: str
    operator: str
    value: Any


@dataclass(frozen=True)
class PageRequest:
    table: str
    page_size: int = DEFAULT_PAGE_SIZE
    after_key: tuple[Any, ...] | None = None
    offset: int = 0
    sort_column: str | None = None
    sort_descending: bool = False
    filters: tuple[FilterTerm, ...] = ()


@dataclass(frozen=True)
class PageResult:
    columns: tuple[str, ...]
    key_columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    keys: tuple[tuple[Any, ...], ...]
    next_key: tuple[Any, ...] | None
    next_offset: int
    total_count: int
    exhausted: bool


Runner = Callable[..., list]
_OPEN_SESSIONS: dict[int, "ReadEngine"] = {}


def open_sessions() -> tuple["ReadEngine", ...]:
    """Every engine opened and not yet closed, so a window or a test can prove nothing is held."""
    return tuple(_OPEN_SESSIONS.values())


def require_existing_file(path: Path) -> None:
    """Refuse a missing or empty path before any driver touches it; a Turso connect would create the file."""
    if not path.is_file():
        raise ReadRefusal(REFUSAL_MISSING_FILE, path=shown_path(path))
    if path.stat().st_size == 0:
        raise ReadRefusal(REFUSAL_EMPTY_FILE, path=shown_path(path))


def open_refusal(engine: str, path: Path, error: BaseException) -> ReadRefusal:
    """Classify a driver error at open: a held lock, a schema the driver cannot read, or any other failure."""
    reason = shown_error(error)[:REASON_LENGTH]
    if _LOCKED_PATTERN.search(reason):
        key = REFUSAL_LOCKED
    elif _UNREADABLE_PATTERN.search(reason):
        key = REFUSAL_UNREADABLE_SCHEMA
    else:
        key = REFUSAL_OPEN_FAILED
    return ReadRefusal(key, engine=engine, path=shown_path(path), reason=reason)


class ReadEngine:
    """Catalog, schema, counts, and paged reads over one file; a driver subclass supplies the connection."""

    engine_name = ""

    def __init__(self, path: Path, selected_by: str) -> None:
        self.path = path
        self.selected_by = selected_by
        self.closed = False
        _OPEN_SESSIONS[id(self)] = self

    @property
    def driver_errors(self) -> tuple[type[BaseException], ...]:
        raise NotImplementedError

    def engine_version(self) -> str:
        raise NotImplementedError

    def connection(self):
        """A context manager yielding the driver connection, configured read-only."""
        raise NotImplementedError

    def close(self) -> None:
        self.closed = True
        _OPEN_SESSIONS.pop(id(self), None)

    @contextmanager
    def _operation(self) -> Iterator[Runner]:
        """One read operation on one connection; a driver error inside it becomes a typed refusal."""
        if self.closed:
            raise ReadRefusal(REFUSAL_SESSION_CLOSED, path=shown_path(self.path))
        try:
            with self.connection() as connection:
                yield lambda sql, params=(): connection.execute(sql, params).fetchall()
        except ReadRefusal:
            raise
        except self.driver_errors as error:
            raise ReadRefusal(REFUSAL_READ_FAILED, engine=self.engine_name, path=shown_path(self.path),
                              reason=shown_error(error)[:REASON_LENGTH]) from error

    def session(self) -> DatabaseSession:
        with self._operation() as run:
            page_size = run("PRAGMA page_size")[0][0]
            page_count = run("PRAGMA page_count")[0][0]
            journal_mode = run("PRAGMA journal_mode")[0][0]
        return DatabaseSession(path=self.path, engine=self.engine_name, engine_version=self.engine_version(),
                               selected_by=self.selected_by, file_size=self.path.stat().st_size,
                               page_size=int(page_size), page_count=int(page_count), journal_mode=str(journal_mode))

    def catalog(self) -> Catalog:
        tables: list[TableSummary] = []
        views: list[TableSummary] = []
        indexes: list[CatalogEntry] = []
        triggers: list[CatalogEntry] = []
        with self._operation() as run:
            for kind, name, table_name, sql in run(read_queries.CATALOG_SQL):
                if kind in ("table", "view"):
                    summary = TableSummary(name=name, kind=kind, row_count=self._count(run, name),
                                           without_rowid=read_queries.declares_without_rowid(sql), sql=sql)
                    (tables if kind == "table" else views).append(summary)
                elif kind == "index":
                    indexes.append(CatalogEntry(kind, name, table_name, sql))
                elif kind == "trigger":
                    triggers.append(CatalogEntry(kind, name, table_name, sql))
        return Catalog(tuple(tables), tuple(views), tuple(indexes), tuple(triggers))

    def table_schema(self, name: str) -> TableSchema:
        with self._operation() as run:
            return self._schema(run, name)

    def count_rows(self, name: str, filters: tuple[FilterTerm, ...] = ()) -> int:
        with self._operation() as run:
            schema = self._schema(run, name)
            self._validate_columns(schema, filters, None)
            sql, params = read_queries.filtered_count_sql(schema.table.name, filters)
            return int(run(sql, params)[0][0])

    def read_page(self, request: PageRequest) -> PageResult:
        limit = max(1, min(int(request.page_size), PAGE_SIZE_LIMIT))
        with self._operation() as run:
            schema = self._schema(run, request.table)
            self._validate_columns(schema, request.filters, request.sort_column)
            self._validate_cursor(schema, request)
            names = [column.name for column in schema.columns]
            sql, params = read_queries.page_sql(schema.table.name, names, schema.key_columns, request, limit)
            fetched = run(sql, params)
            count_text, count_params = read_queries.filtered_count_sql(schema.table.name, request.filters)
            total = int(run(count_text, count_params)[0][0])
        width = len(schema.key_columns)
        keys = tuple(tuple(row[:width]) for row in fetched)
        rows = tuple(tuple(row[width:]) for row in fetched)
        exhausted = len(fetched) < limit
        next_key = None
        if fetched and not exhausted and width:
            sort_value = (fetched[-1][width + names.index(request.sort_column)],) if request.sort_column else ()
            next_key = (*sort_value, *keys[-1])
        return PageResult(columns=tuple(names), key_columns=schema.key_columns, rows=rows, keys=keys,
                          next_key=next_key, next_offset=request.offset + len(fetched), total_count=total,
                          exhausted=exhausted)

    def _count(self, run: Runner, name: str) -> int | None:
        try:
            return int(run(read_queries.count_sql(name))[0][0])
        except self.driver_errors:
            return None

    def _schema(self, run: Runner, name: str) -> TableSchema:
        found = run(read_queries.TABLE_SQL, (name,))
        if not found:
            raise ReadRefusal(REFUSAL_UNKNOWN_TABLE, table=name)
        kind, exact_name, sql = found[0]
        columns = tuple(
            ColumnInfo(position=int(position), name=column, declared_type=declared or "", not_null=bool(not_null),
                       default_value=default, primary_key_position=int(primary_key))
            for position, column, declared, not_null, default, primary_key
            in run(read_queries.pragma_sql("table_info", exact_name))
        )
        names = [column.name for column in columns]
        without_rowid = kind == "table" and read_queries.declares_without_rowid(sql)
        if kind == "view":
            keys: tuple[str, ...] = ()
        elif without_rowid:
            ordered = sorted((column for column in columns if column.primary_key_position),
                             key=lambda column: column.primary_key_position)
            keys = tuple(column.name for column in ordered) or tuple(names)
        else:
            keys = (read_queries.rowid_key(names),)
        index_sql = dict(run(read_queries.TABLE_INDEX_SQL, (exact_name,)))
        indexes = tuple(
            IndexInfo(name=index_name, unique=bool(unique), origin=str(origin), partial=bool(partial),
                      columns=tuple(str(column) for _, _, column in run(read_queries.pragma_sql("index_info", index_name))),
                      sql=index_sql.get(index_name))
            for _, index_name, unique, origin, partial in run(read_queries.pragma_sql("index_list", exact_name))
        )
        references = tuple(
            ReferenceInfo(from_table=exact_name, from_column=str(from_column), to_table=str(to_table),
                          to_column=str(to_column) if to_column is not None else self._primary_key(run, str(to_table)))
            for _, _, to_table, from_column, to_column, *_ in run(read_queries.pragma_sql("foreign_key_list", exact_name))
        )
        triggers = tuple(CatalogEntry("trigger", trigger, table, trigger_sql)
                         for trigger, table, trigger_sql in run(read_queries.TABLE_TRIGGER_SQL, (exact_name,)))
        summary = TableSummary(name=exact_name, kind=kind, row_count=self._count(run, exact_name),
                               without_rowid=without_rowid, sql=sql)
        return TableSchema(summary, columns, keys, indexes, references, triggers)

    def _primary_key(self, run: Runner, table: str) -> str:
        """The single primary-key column a bare REFERENCES clause points at, else the rowid alias."""
        try:
            info = run(read_queries.pragma_sql("table_info", table))
        except self.driver_errors:
            return read_queries.ROWID_ALIASES[0]
        keyed = [str(row[1]) for row in info if int(row[5]) == 1]
        return keyed[0] if keyed else read_queries.rowid_key([str(row[1]) for row in info])

    @staticmethod
    def _validate_columns(schema: TableSchema, filters: tuple[FilterTerm, ...], sort_column: str | None) -> None:
        names = {column.name for column in schema.columns}
        for term in filters:
            if term.column not in names or term.operator not in read_queries.FILTER_OPERATORS:
                raise ReadRefusal(REFUSAL_UNKNOWN_COLUMN, table=schema.table.name, column=term.column)
        if sort_column is not None and sort_column not in names:
            raise ReadRefusal(REFUSAL_UNKNOWN_COLUMN, table=schema.table.name, column=sort_column)

    @staticmethod
    def _validate_cursor(schema: TableSchema, request: PageRequest) -> None:
        expected = len(schema.key_columns) + (1 if request.sort_column else 0)
        if request.after_key is not None and (not schema.key_columns or len(request.after_key) != expected):
            raise ReadRefusal(REFUSAL_INVALID_PAGE, table=schema.table.name, expected_key_width=expected,
                              received_key_width=len(request.after_key))
        if request.offset < 0:
            raise ReadRefusal(REFUSAL_INVALID_PAGE, table=schema.table.name, offset=request.offset)
