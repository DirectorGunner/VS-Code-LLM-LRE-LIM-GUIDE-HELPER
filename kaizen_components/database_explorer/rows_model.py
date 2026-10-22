"""The grid model over one table: pages arrive through canFetchMore and fetchMore, sort and filter state live here.

Every page is a PageRequest to the engine and a PageResult back; the model never composes SQL. The first page also
decides the kind of every column, so each cell shows the wording of its kind with the whole value on the tooltip,
numbers align right, booleans centre, identifiers, hashes, timestamps, and paths take the monospace font, hashes
and nulls are muted, and the delegate reads the kind and tone roles to paint chips. A sort or filter change resets
the model and fetches the first page again, and a refused read is reported through a signal instead of an
exception so the view can show the refusal with a retry.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont

from .column_kinds import (
    CHIP_KINDS, DISPLAY_LENGTH, ELLIPSIS, KIND_BOOLEAN, KIND_HASH, KIND_NUMBER, KIND_TEXT, MONOSPACE_KINDS,
    TONE_NEUTRAL, ColumnKind, infer_kinds, kind_display, kind_tone, one_line,
)
from .explorer_text import text
from .explorer_theme import ThemeTokens
from .read_contract import (
    DEFAULT_PAGE_SIZE, FilterTerm, PageRequest, PageResult, ReadEngine, ReadRefusal, TableSchema,
)

TOOLTIP_LENGTH = 2000
RAW_ROLE = Qt.ItemDataRole.UserRole + 1
KIND_ROLE = Qt.ItemDataRole.UserRole + 2
TONE_ROLE = Qt.ItemDataRole.UserRole + 3


def display_text(value: Any, limit: int = DISPLAY_LENGTH) -> str:
    """One line of at most limit characters for a cell without a kind; null and binary values name themselves."""
    return one_line(value, limit)


def tooltip_text(value: Any, limit: int = TOOLTIP_LENGTH) -> str:
    """The whole value for the tooltip, bounded so a huge text cannot freeze the window."""
    if value is None or isinstance(value, (bytes, bytearray, memoryview)):
        return one_line(value)
    whole = str(value)
    return whole if len(whole) <= limit else whole[: limit - 1] + ELLIPSIS


def raw_text(value: Any) -> str:
    """The value as copied: text as is, a number in its plain form, binary as hex, NULL as empty text."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return str(value)


class RowsModel(QAbstractTableModel):
    page_loaded = Signal(int, int)
    read_refused = Signal(object)

    def __init__(self, engine: ReadEngine, table: str, tokens: ThemeTokens, page_size: int = DEFAULT_PAGE_SIZE,
                 filters: tuple[FilterTerm, ...] = (), parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.table = table
        self.tokens = tokens
        self.page_size = page_size
        self.schema: TableSchema | None = None
        self.columns: tuple[str, ...] = ()
        self.kinds: tuple[ColumnKind, ...] = ()
        self.sort_column: str | None = None
        self.sort_descending = False
        self.filters: tuple[FilterTerm, ...] = tuple(filters)
        self.rows: list[tuple[Any, ...]] = []
        self.keys: list[tuple[Any, ...]] = []
        self.next_key: tuple[Any, ...] | None = None
        self.next_offset = 0
        self.exhausted = False
        self.total_count = 0
        self.last_refusal: ReadRefusal | None = None
        self.reload()

    def reload(self) -> None:
        """Forget every loaded row, fetch the first page under the current sort and filters, and infer the kinds."""
        self.beginResetModel()
        self.rows, self.keys, self.kinds = [], [], ()
        self.next_key, self.next_offset, self.exhausted, self.last_refusal = None, 0, False, None
        try:
            self.schema = self.engine.table_schema(self.table)
            self.columns = tuple(column.name for column in self.schema.columns)
            self.kinds = infer_kinds(self.schema)
            page = self._fetch()
            self.kinds = infer_kinds(self.schema, page.rows)
        except ReadRefusal as refusal:
            page = None
            self._refuse(refusal)
        finally:
            self.endResetModel()
        if page is not None:
            self._absorb(page)

    def canFetchMore(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> bool:
        return not parent.isValid() and not self.exhausted and self.last_refusal is None and bool(self.rows)

    def fetchMore(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> None:
        if not self.canFetchMore(parent):
            return
        try:
            page = self._fetch()
        except ReadRefusal as refusal:
            self._refuse(refusal)
            return
        if page.rows:
            self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows) + len(page.rows) - 1)
            self._absorb(page)
            self.endInsertRows()
        else:
            self._absorb(page)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        value = self.rows[index.row()][index.column()]
        kind = self.kind_at(index.column()).kind
        if role == Qt.ItemDataRole.DisplayRole:
            return kind_display(kind, value)
        if role == Qt.ItemDataRole.ToolTipRole:
            return tooltip_text(value)
        if role == RAW_ROLE:
            return value
        if role == KIND_ROLE:
            return kind
        if role == TONE_ROLE:
            return kind_tone(value) if kind in CHIP_KINDS and value is not None else TONE_NEUTRAL
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if kind == KIND_BOOLEAN:
                horizontal = Qt.AlignmentFlag.AlignHCenter
            elif kind == KIND_NUMBER or isinstance(value, (int, float)):
                horizontal = Qt.AlignmentFlag.AlignRight
            else:
                horizontal = Qt.AlignmentFlag.AlignLeft
            return int(horizontal | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.FontRole and kind in MONOSPACE_KINDS:
            return QFont(self.tokens.monospace_family, self.tokens.monospace_size_points, self.tokens.font_weight)
        if role == Qt.ItemDataRole.ForegroundRole and (value is None or kind == KIND_HASH):
            return QBrush(QColor(self.tokens.text_muted))
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation == Qt.Orientation.Vertical:
            return str(section + 1) if role == Qt.ItemDataRole.DisplayRole else None
        if section >= len(self.columns):
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            name = self.columns[section]
            if name != self.sort_column:
                return name
            return text("header.sorted_descending" if self.sort_descending else "header.sorted_ascending", name=name)
        if role == Qt.ItemDataRole.ToolTipRole:
            kind = self.kind_at(section)
            return text("header.column_tooltip", kind=text(f"kind.{kind.kind}"),
                        type=kind.declared_type or text("kind.type_unknown"))
        return None

    def kind_at(self, column: int) -> ColumnKind:
        """The inferred kind of one column position; a position outside the kinds reads as plain text."""
        if 0 <= column < len(self.kinds):
            return self.kinds[column]
        name = self.columns[column] if 0 <= column < len(self.columns) else ""
        return ColumnKind(name, KIND_TEXT, "")

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        name = self.columns[column] if 0 <= column < len(self.columns) else None
        self.set_sort(name, order == Qt.SortOrder.DescendingOrder)

    def set_sort(self, column: str | None, descending: bool = False) -> None:
        if (column, descending) == (self.sort_column, self.sort_descending):
            return
        self.sort_column, self.sort_descending = column, descending
        self.reload()

    def set_filters(self, filters: tuple[FilterTerm, ...]) -> None:
        if filters == self.filters:
            return
        self.filters = tuple(filters)
        self.reload()

    def add_filter(self, term: FilterTerm) -> None:
        if term not in self.filters:
            self.set_filters(self.filters + (term,))

    def remove_filter(self, term: FilterTerm) -> None:
        self.set_filters(tuple(kept for kept in self.filters if kept != term))

    def set_tokens(self, tokens: ThemeTokens) -> None:
        """Repaint fonts and muted cells for a new theme."""
        self.tokens = tokens
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, max(len(self.columns) - 1, 0)),
                                  [Qt.ItemDataRole.FontRole, Qt.ItemDataRole.ForegroundRole])

    def key_at(self, row: int) -> tuple[Any, ...]:
        return self.keys[row]

    def row_values(self, row: int) -> dict[str, Any]:
        return dict(zip(self.columns, self.rows[row]))

    def loaded_count(self) -> int:
        return len(self.rows)

    def uses_keyset_paging(self) -> bool:
        return bool(self.schema and self.schema.key_columns)

    def _request(self) -> PageRequest:
        return PageRequest(self.table, page_size=self.page_size, after_key=self.next_key, offset=self.next_offset,
                           sort_column=self.sort_column, sort_descending=self.sort_descending, filters=self.filters)

    def _fetch(self) -> PageResult:
        return self.engine.read_page(self._request())

    def _absorb(self, page: PageResult) -> None:
        self.rows.extend(page.rows)
        self.keys.extend(page.keys)
        self.next_key, self.next_offset = page.next_key, page.next_offset
        self.exhausted = page.exhausted or (self.uses_keyset_paging() and page.next_key is None) or not page.rows
        self.total_count = page.total_count
        self.page_loaded.emit(len(self.rows), self.total_count)

    def _refuse(self, refusal: ReadRefusal) -> None:
        self.last_refusal = refusal
        self.exhausted = True
        self.read_refused.emit(refusal)
