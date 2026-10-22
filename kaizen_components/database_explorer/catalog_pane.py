"""The catalog pane: a search box over the grouped catalog tree; double-click or Enter on an entry opens it.

The Name column takes the width the Rows column leaves, so every count stays in view and a name the pane is too narrow
for elides with its whole name on its tooltip. The pane answers the width that shows its widest name beside its widest
count, and it never narrows below the width that keeps the Rows column whole. Every node with children draws a chevron
in its branch area, pointing right when collapsed and down when expanded, in the muted text colour; the indentation
and the chevron grow with the font size. A right click on a table, view, index, or trigger opens a menu that copies
that object's name, and a right click on a heading or on empty space opens nothing.
"""

from __future__ import annotations

from typing import Iterator

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFrame, QHeaderView, QLineEdit, QMenu, QStyleOptionViewItem, QTreeView,
    QVBoxLayout, QWidget,
)

from .catalog_model import COLUMN_NAME, COLUMN_ROWS, HEADING_KINDS, CatalogFilterProxy, CatalogModel, entry_at
from .explorer_text import text
from .explorer_theme import ThemeTokens
from .read_contract import Catalog

INDENTATION = 14
CHEVRON_HALF = 4.0
CHEVRON_PEN = 1.5


def source_rows(model: CatalogModel, parent: QModelIndex | None = None,
                depth: int = 0) -> Iterator[tuple[QModelIndex, int]]:
    """Every name index of the catalog model with its depth below the root, whether or not its parent is open."""
    parent = QModelIndex() if parent is None else parent
    for row in range(model.rowCount(parent)):
        index = model.index(row, COLUMN_NAME, parent)
        yield index, depth
        yield from source_rows(model, index, depth + 1)


def chevron(cell: QRectF, expanded: bool, half: float = CHEVRON_HALF) -> QPolygonF:
    """The open polyline of one chevron of the given half width centred in a branch cell: pointing down when
    expanded, right otherwise."""
    centre = cell.center()
    if expanded:
        points = ((-half, -half / 2), (0.0, half / 2), (half, -half / 2))
    else:
        points = ((-half / 2, -half), (half / 2, 0.0), (-half / 2, half))
    return QPolygonF([centre + QPointF(x, y) for x, y in points])


class CatalogTree(QTreeView):
    """The catalog tree view. The stylesheet's branch rule paints only a background, so the view draws the chevron of
    every node with children over it."""

    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.chevron_colour = QColor(tokens.text_muted)
        self.setIndentation(tokens.scaled(INDENTATION))

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.chevron_colour = QColor(tokens.text_muted)
        self.setIndentation(tokens.scaled(INDENTATION))
        self.viewport().update()

    def drawBranches(self, painter: QPainter, rect: QRect, index: QModelIndex | QPersistentModelIndex) -> None:
        super().drawBranches(painter, rect, index)
        name = index.sibling(index.row(), COLUMN_NAME)
        if not self.model().hasChildren(name):
            return
        cell = QRectF(rect.right() + 1 - self.indentation(), rect.top(), self.indentation(), rect.height())
        ratio = self.indentation() / INDENTATION
        pen = QPen(self.chevron_colour, CHEVRON_PEN * ratio)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(pen)
        painter.drawPolyline(chevron(cell, self.isExpanded(name), CHEVRON_HALF * ratio))
        painter.restore()


class CatalogPane(QFrame):
    entry_activated = Signal(str, str, str)
    status_changed = Signal(str)

    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.model = CatalogModel(tokens)
        self.proxy = CatalogFilterProxy(self.model)
        self.search = QLineEdit()
        self.search.setPlaceholderText(text("catalog.search_placeholder"))
        self.search.setClearButtonEnabled(True)
        self.tree = CatalogTree(tokens)
        self.tree.setModel(self.proxy)
        self.tree.setRootIsDecorated(True)
        self.tree.setItemsExpandable(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(False)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COLUMN_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COLUMN_ROWS, QHeaderView.ResizeMode.ResizeToContents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 0)
        layout.setSpacing(6)
        layout.addWidget(self.search)
        layout.addWidget(self.tree, 1)
        self.search.textChanged.connect(self._search)
        self.tree.doubleClicked.connect(self.activate)
        self.tree.activated.connect(self.activate)
        self.tree.customContextMenuRequested.connect(self._context_menu)

    def load(self, catalog: Catalog) -> None:
        """Groups open and families closed, so a large catalog reads as an overview first; the pane's minimum width
        follows the new counts."""
        self.model.load(catalog)
        self.tree.expandToDepth(0)
        self.setMinimumWidth(self.minimum_width())

    def reload(self, catalog: Catalog) -> None:
        """Load a catalog again in place, keeping what the reader had open and where they were looking. A load rebuilds
        every row, so an index taken before it names nothing afterwards; the open nodes are remembered by the names on
        the path to each one, which the rebuild reproduces."""
        opened = self.opened_paths()
        position = self.tree.verticalScrollBar().value()
        self.load(catalog)
        for index, path in self.rows_with_paths():
            self.tree.setExpanded(index, path in opened)
        self.tree.verticalScrollBar().setValue(position)

    def opened_paths(self) -> set[tuple[str, ...]]:
        """The name path of every node the tree has open."""
        return {path for index, path in self.rows_with_paths() if self.tree.isExpanded(index)}

    def rows_with_paths(self, parent: QModelIndex | None = None,
                        path: tuple[str, ...] = ()) -> Iterator[tuple[QModelIndex, tuple[str, ...]]]:
        """Every proxy row with the names that lead to it, a parent before its children, whether or not it is open."""
        parent = QModelIndex() if parent is None else parent
        for row in range(self.proxy.rowCount(parent)):
            index = self.proxy.index(row, COLUMN_NAME, parent)
            here = path + (str(index.data()),)
            yield index, here
            yield from self.rows_with_paths(index, here)

    def preferred_width(self) -> int:
        """The pane width that shows the widest name at its depth, counting family members whether or not their
        family is open, beside the widest count, the vertical scrollbar, and the pane margins."""
        names, counts, _deepest = self._content_widths()
        return self._chrome_width() + names + counts

    def minimum_width(self) -> int:
        """The narrowest pane that keeps the Rows column whole beside the deepest indentation and the header's minimum
        Name section."""
        _names, counts, deepest = self._content_widths()
        return (self._chrome_width() + counts + (deepest + 1) * self.tree.indentation()
                + self.tree.header().minimumSectionSize())

    def activate(self, index: QModelIndex) -> None:
        """Open the entry at one proxy index; a group or family heading does nothing."""
        kind, name, table = entry_at(self.proxy, index)
        if kind not in HEADING_KINDS:
            self.entry_activated.emit(kind, name, table)

    def context_menu_at(self, position: QPoint) -> QMenu | None:
        """The menu for a right click at one viewport position: a table, view, index, or trigger answers a menu whose
        one entry copies that object's name, while a group or family heading and empty space answer nothing, because
        neither names an object. The menu is answered rather than shown, so a check reads it without a window, and its
        entry carries the name as data rather than in a closure over this pane, because the menu is a child of the pane
        and a closure would leave the pane held by its own child."""
        kind, name, _table = entry_at(self.proxy, self.tree.indexAt(position))
        if kind in HEADING_KINDS or not name:
            return None
        menu = QMenu(self)
        action = menu.addAction(text("copy.name"))
        action.setData(name)
        action.triggered.connect(self._copy_chosen)
        return menu

    def copy_name(self, name: str) -> None:
        """Put one object's name on the clipboard and say which name went there."""
        QApplication.clipboard().setText(name)
        self.status_changed.emit(text("inspector.copied", what=text("copy.what.name", name=name)))

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.model.set_tokens(tokens)
        self.tree.set_tokens(tokens)
        self.setMinimumWidth(self.minimum_width())

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _search(self, search: str) -> None:
        self.proxy.set_search(search)
        self.tree.expandAll()

    def _context_menu(self, position: QPoint) -> None:
        """Show the menu for a right click, when the point answers one."""
        menu = self.context_menu_at(position)
        if menu is not None:
            menu.exec(self.tree.viewport().mapToGlobal(position))

    def _copy_chosen(self) -> None:
        """The chosen entry names the object it stands for; the name is read from the sender, never from a closure."""
        action = self.sender()
        assert isinstance(action, QAction)
        self.copy_name(action.data())

    def _content_widths(self) -> tuple[int, int, int]:
        """The widest name with its indentation, the widest count, and the deepest depth over every model row, each
        width at least its column caption; the delegate measures with the tree's style, font, and item padding."""
        tree, header = self.tree, self.tree.header()
        tree.ensurePolished()
        option = QStyleOptionViewItem()
        tree.initViewItemOption(option)
        delegate = tree.itemDelegate()
        names, counts, deepest = header.sectionSizeHint(COLUMN_NAME), header.sectionSizeHint(COLUMN_ROWS), 0
        for index, depth in source_rows(self.model):
            names = max(names, (depth + 1) * tree.indentation() + delegate.sizeHint(option, index).width())
            counts = max(counts, delegate.sizeHint(option, index.siblingAtColumn(COLUMN_ROWS)).width())
            deepest = max(deepest, depth)
        return names, counts, deepest

    def _chrome_width(self) -> int:
        """The pane margins, the tree frame on both sides, and the vertical scrollbar."""
        layout = self.layout()
        assert layout is not None
        margins = layout.contentsMargins()
        return (margins.left() + margins.right() + 2 * self.tree.frameWidth()
                + self.tree.verticalScrollBar().sizeHint().width())
