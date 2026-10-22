"""The catalog tree: group nodes for tables, views, indexes, and triggers, each object under its group with its row
count, and tables sharing a name prefix nested under one family node with the member count and the summed rows.

The model is a standard item tree with two columns, name and rows; the rows column is right-aligned and muted, an
empty table is muted, a family or group heading is muted, and every table, view, index, and trigger carries its whole
name on its tooltip ahead of any detail line. The filter proxy matches the search text against every level, so a
typed fragment keeps every ancestor of a match.
"""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor, QStandardItem, QStandardItemModel

from .explorer_text import text
from .explorer_theme import ThemeTokens
from .read_contract import Catalog, TableSummary

KIND_ROLE = Qt.ItemDataRole.UserRole + 1
NAME_ROLE = Qt.ItemDataRole.UserRole + 2
TABLE_ROLE = Qt.ItemDataRole.UserRole + 3
MUTED_ROLE = Qt.ItemDataRole.UserRole + 4
KIND_GROUP = "group"
KIND_FAMILY = "family"
KIND_TABLE = "table"
KIND_VIEW = "view"
KIND_INDEX = "index"
KIND_TRIGGER = "trigger"
HEADING_KINDS = frozenset((KIND_GROUP, KIND_FAMILY))
COLUMN_NAME = 0
COLUMN_ROWS = 1
FAMILY_MIN_MEMBERS = 3


def family_prefix(name: str) -> str:
    """The part of a table name before its first underscore, or nothing for a name without one."""
    return name.split("_", 1)[0] if "_" in name else ""


def families(tables: Sequence[TableSummary]) -> dict[str, list[TableSummary]]:
    """Every prefix shared by at least three tables, with its members in catalog order."""
    members: dict[str, list[TableSummary]] = {}
    for table in tables:
        prefix = family_prefix(table.name)
        if prefix:
            members.setdefault(prefix, []).append(table)
    return {prefix: found for prefix, found in members.items() if len(found) >= FAMILY_MIN_MEMBERS}


class CatalogModel(QStandardItemModel):
    """Two columns over the grouped catalog; load() rebuilds it from a Catalog record."""

    def __init__(self, tokens: ThemeTokens, parent=None) -> None:
        super().__init__(parent)
        self.tokens = tokens
        self.setHorizontalHeaderLabels([text("catalog.column.name"), text("catalog.column.rows")])

    def load(self, catalog: Catalog) -> None:
        self.removeRows(0, self.rowCount())
        self.appendRow(self._tables_group(catalog.tables))
        views = self._heading("catalog.group.views", len(catalog.views))
        for view in catalog.views:
            views.appendRow([self._object(view.name, KIND_VIEW, view.name, "", view.row_count == 0),
                             self._count(view.row_count)])
        self.appendRow([views, self._muted_item("", KIND_GROUP, "", "")])
        for kind, label_key, entries, tooltip_key in (
                (KIND_INDEX, "catalog.group.indexes", catalog.indexes, "catalog.index_of"),
                (KIND_TRIGGER, "catalog.group.triggers", catalog.triggers, "catalog.trigger_of")):
            group = self._heading(label_key, len(entries))
            for entry in entries:
                item = self._object(entry.name, kind, entry.table_name, text(tooltip_key, table=entry.table_name))
                group.appendRow([item, self._count(None, blank=True)])
            self.appendRow([group, self._muted_item("", KIND_GROUP, "", "")])

    def set_tokens(self, tokens: ThemeTokens) -> None:
        """Recolour every muted cell for a new theme."""
        self.tokens = tokens
        muted = QBrush(QColor(tokens.text_muted))
        self._recolour(self.invisibleRootItem(), muted)

    def _tables_group(self, tables: Sequence[TableSummary]) -> list[QStandardItem]:
        group = self._heading("catalog.group.tables", len(tables))
        nested = families(tables)
        placed: set[str] = set()
        for table in tables:
            prefix = family_prefix(table.name)
            if prefix in nested and prefix in placed:
                continue
            if prefix in nested:
                placed.add(prefix)
                members = nested[prefix]
                family = self._muted_item(text("catalog.family", prefix=prefix, count=len(members)), KIND_FAMILY,
                                          prefix, "")
                family.setToolTip(text("catalog.family_tooltip", prefix=prefix, count=len(members)))
                for member in members:
                    family.appendRow(self._table_row(member))
                known = [member.row_count for member in members if member.row_count is not None]
                group.appendRow([family, self._count(sum(known) if known else None)])
            else:
                group.appendRow(self._table_row(table))
        return [group, self._muted_item("", KIND_GROUP, "", "")]

    def _table_row(self, table: TableSummary) -> list[QStandardItem]:
        detail = text("catalog.without_rowid") if table.without_rowid else ""
        return [self._object(table.name, KIND_TABLE, table.name, detail, table.row_count == 0),
                self._count(table.row_count)]

    def _heading(self, label_key: str, count: int) -> QStandardItem:
        return self._muted_item(text("catalog.group_count", label=text(label_key), count=count), KIND_GROUP, "", "")

    def _object(self, name: str, kind: str, table_name: str, detail: str, muted: bool = False) -> QStandardItem:
        """One table, view, index, or trigger entry; its tooltip carries its whole name ahead of any detail line."""
        item = self._item(name, kind, name, table_name)
        item.setToolTip(text("catalog.object_tooltip", name=name, detail=detail) if detail else name)
        if muted:
            self._mute(item)
        return item

    def _count(self, row_count: int | None, blank: bool = False) -> QStandardItem:
        shown = "" if blank else (text("catalog.count_unknown") if row_count is None else f"{row_count:,}")
        item = self._muted_item(shown, KIND_GROUP, "", "")
        item.setData(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), Qt.ItemDataRole.TextAlignmentRole)
        if row_count is not None and not blank:
            item.setData(row_count, Qt.ItemDataRole.UserRole)
        return item

    def _muted_item(self, label: str, kind: str, name: str, table_name: str) -> QStandardItem:
        item = self._item(label, kind, name, table_name)
        self._mute(item)
        return item

    def _mute(self, item: QStandardItem) -> None:
        item.setData(True, MUTED_ROLE)
        item.setData(QBrush(QColor(self.tokens.text_muted)), Qt.ItemDataRole.ForegroundRole)

    @staticmethod
    def _item(label: str, kind: str, name: str, table_name: str) -> QStandardItem:
        item = QStandardItem(label)
        item.setEditable(False)
        item.setData(kind, KIND_ROLE)
        item.setData(name, NAME_ROLE)
        item.setData(table_name, TABLE_ROLE)
        return item

    def _recolour(self, parent: QStandardItem, muted: QBrush) -> None:
        for row in range(parent.rowCount()):
            for column in range(parent.columnCount()):
                item = parent.child(row, column)
                if item is not None and item.data(MUTED_ROLE):
                    item.setData(muted, Qt.ItemDataRole.ForegroundRole)
            child = parent.child(row, COLUMN_NAME)
            if child is not None and child.hasChildren():
                self._recolour(child, muted)


class CatalogFilterProxy(QSortFilterProxyModel):
    """Case-insensitive search over every level of the catalog tree."""

    def __init__(self, source: CatalogModel, parent=None) -> None:
        super().__init__(parent)
        self.setSourceModel(source)
        self.setRecursiveFilteringEnabled(True)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterKeyColumn(COLUMN_NAME)

    def set_search(self, search: str) -> None:
        self.setFilterFixedString(search.strip())


def entry_at(model: Any, index: QModelIndex) -> tuple[str, str, str]:
    """The kind, object name, and owning table of one index of the tree or its proxy; a heading answers its kind
    with the family prefix as its name."""
    if not index.isValid():
        return KIND_GROUP, "", ""
    name_index = index.siblingAtColumn(COLUMN_NAME)
    return (str(model.data(name_index, KIND_ROLE) or KIND_GROUP), str(model.data(name_index, NAME_ROLE) or ""),
            str(model.data(name_index, TABLE_ROLE) or ""))
