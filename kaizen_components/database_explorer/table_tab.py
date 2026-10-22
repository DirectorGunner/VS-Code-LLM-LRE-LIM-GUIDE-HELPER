"""One table's workspace tab: filter chips above a virtualised grid over the rows model, a footer with one summary
line, three density toggles, and a column menu, and loading, empty, and refused states shown in place of the grid,
each in a scroll area so a state taller than a short tab scrolls instead of setting a height the filter and footer
rows are then squeezed below.

The grid gives each column a width by its kind or by its content, never narrower than its header caption, scrolls
sideways per pixel, tints the row under the cursor and the current row through its delegate, shows the sort
direction in the sorted column's caption, and copies through the keyboard and a context menu: one cell copies its
raw value, a block copies tab-separated text, and a row copies JSON. Selection changes report the row position so
the window can fill the inspector.
"""

from __future__ import annotations

from itertools import groupby
from typing import Any, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QApplication, QButtonGroup, QFrame, QHeaderView, QLabel, QMenu,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QTableView, QToolButton, QVBoxLayout, QWidget,
)

from kaizen_components.json_text import json_text
from .column_kinds import (
    KIND_BOOLEAN, KIND_HASH, KIND_IDENTIFIER, KIND_JSON, KIND_LONG_TEXT, KIND_NUMBER, KIND_TIMESTAMP,
)
from .explorer_text import refusal_text, text
from .explorer_theme import DENSITY_COMFORTABLE, DENSITY_COMPACT, DENSITY_COZY, ThemeTokens
from .filter_chips import FilterChipRow
from .flow_layout import FlowLayout
from .grid_delegate import KindDelegate
from .read_contract import FilterTerm, ReadEngine, ReadRefusal
from .rows_model import RAW_ROLE, RowsModel, raw_text

DENSITY_KEYS = ((DENSITY_COMPACT, "density.compact"), (DENSITY_COZY, "density.cozy"),
                (DENSITY_COMFORTABLE, "density.comfortable"))
SKELETON_WIDTHS = (320, 260, 300, 200, 340, 240, 280, 220)
SKELETON_HEIGHT = 12
COLUMN_WIDTH_MIN = 60
COLUMN_WIDTH_MAX = 360
DEFAULT_COLUMN_WIDTH = 150
KIND_WIDTHS = {KIND_HASH: 140, KIND_IDENTIFIER: 220, KIND_TIMESTAMP: 170, KIND_BOOLEAN: 70, KIND_NUMBER: 90,
               KIND_JSON: 200, KIND_LONG_TEXT: 360}


class RowsGrid(QTableView):
    copy_requested = Signal()
    hover_left = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_requested.emit()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.hover_left.emit()
        super().leaveEvent(event)


class TableTab(QWidget):
    row_selected = Signal(int)
    status_changed = Signal(str)

    def __init__(self, engine: ReadEngine, table: str, tokens: ThemeTokens, density: str = DENSITY_COZY,
                 filters: Sequence[FilterTerm] = (), parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine, self.table, self.tokens, self.density = engine, table, tokens, density
        self.unfiltered_count = 0
        self.columns_sized = False
        self.model = RowsModel(engine, table, tokens, filters=tuple(filters))
        self.chips = FilterChipRow(tokens)
        self.grid = self._grid()
        self.skeleton = self._skeleton_page()
        self._size_bounds()
        self.empty_page, self.empty_label, _detail, _button = self._state_page(text("state.empty"), "")
        self.error_page, _title, self.error_label, retry_button = self._state_page(
            text("state.error_title"), text("action.retry"))
        assert retry_button is not None
        self.retry_button = retry_button
        self.stack = QStackedWidget()
        for page in (self.grid, self.skeleton, self.empty_page, self.error_page):
            self.stack.addWidget(page)
        self.hide_empty_action: QAction | None = None
        self.show_all_action: QAction | None = None
        self.footer, self.summary_label, self.density_buttons, self.columns_menu = self._footer()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.chips)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.footer)
        self.chips.filter_added.connect(self.add_filter)
        self.chips.filter_removed.connect(self.remove_filter)
        self.chips.filters_cleared.connect(self.clear_filters)
        self.model.modelReset.connect(self._model_reset)
        self.model.page_loaded.connect(self._page_loaded)
        self.model.read_refused.connect(lambda _refusal: self._refresh_state())
        self.retry_button.clicked.connect(self.reload)
        self._count_unfiltered()
        self._model_reset()
        self.set_density(density)

    def reload(self) -> None:
        self.stack.setCurrentWidget(self.skeleton)
        self.model.reload()
        self._refresh_state()

    def refresh(self) -> None:
        self._count_unfiltered()
        self.reload()

    def add_filter(self, term: FilterTerm) -> None:
        self.model.add_filter(term)
        self._refresh_state()

    def remove_filter(self, term: FilterTerm) -> None:
        self.model.remove_filter(term)
        self._refresh_state()

    def clear_filters(self) -> None:
        self.set_filters(())

    def set_filters(self, filters: Sequence[FilterTerm]) -> None:
        self.model.set_filters(tuple(filters))
        self._refresh_state()

    def set_density(self, name: str) -> None:
        self.density = name
        self.grid.verticalHeader().setDefaultSectionSize(self.tokens.row_height(name))
        self.density_buttons[name].setChecked(True)

    def empty_columns(self) -> list[int]:
        """The positions whose every loaded value is NULL."""
        rows, columns = range(self.model.rowCount()), range(self.model.columnCount())
        return [column for column in columns
                if all(self.model.data(self.model.index(row, column), RAW_ROLE) is None for row in rows)]

    def hide_empty_columns(self) -> None:
        for position in self.empty_columns():
            self._column_action(position).setChecked(False)

    def show_all_columns(self) -> None:
        for position in range(self.model.columnCount()):
            self._column_action(position).setChecked(True)

    def set_tokens(self, tokens: ThemeTokens) -> None:
        """Restyle for new tokens; a new font size or weight resizes the bounds and the columns to the new captions."""
        resized = (tokens.font_size_points, tokens.font_weight) != (self.tokens.font_size_points, self.tokens.font_weight)
        self.tokens = tokens
        self.model.set_tokens(tokens)
        self.delegate.set_tokens(tokens)
        self.chips.set_tokens(tokens)
        if resized:
            self._size_bounds()
            self.size_columns()
        self.grid.viewport().update()
        self.set_density(self.density)

    def focus_column(self, column: str) -> None:
        if column not in self.model.columns or self.model.rowCount() == 0:
            return
        index = self.model.index(max(self.grid.currentIndex().row(), 0), self.model.columns.index(column))
        self.grid.setCurrentIndex(index)
        self.grid.scrollTo(index)
        self.grid.setFocus()

    def focus_filter(self) -> None:
        column = self.grid.currentIndex().column()
        if 0 <= column < len(self.model.columns):
            self.chips.set_current_column(self.model.columns[column])
        self.chips.value_edit.setFocus()
        self.chips.value_edit.selectAll()

    def current_row(self) -> int:
        return self.grid.currentIndex().row()

    def copy_cells(self) -> None:
        """Ctrl+C: one selected cell copies its raw value, more copy a tab-separated block."""
        indexes = self.grid.selectionModel().selectedIndexes()
        if len(indexes) <= 1:
            self.copy_cell(indexes[0] if indexes else None)
        else:
            self.copy_selection(indexes)

    def copy_cell(self, index: QModelIndex | None = None) -> None:
        index = self.grid.currentIndex() if index is None else index
        if index.isValid():
            self._to_clipboard(raw_text(self.model.data(index, RAW_ROLE)), text("copy.what.value"))

    def copy_row(self, row: int | None = None) -> None:
        row = self.current_row() if row is None else row
        if 0 <= row < self.model.rowCount():
            payload = json_text(self.model.row_values(row), default=_json_value)
            self._to_clipboard(payload, text("copy.what.row"))

    def copy_selection(self, indexes: Sequence[QModelIndex] | None = None) -> None:
        indexes = sorted(indexes or self.grid.selectionModel().selectedIndexes(),
                         key=lambda index: (index.row(), index.column()))
        if not indexes:
            return
        lines = ["\t".join(raw_text(self.model.data(index, RAW_ROLE)) for index in cells)
                 for _row, cells in groupby(indexes, key=lambda index: index.row())]
        self._to_clipboard("\n".join(lines), text("copy.what.selection", count=len(indexes)))

    def _to_clipboard(self, payload: str, what: str) -> None:
        QApplication.clipboard().setText(payload)
        self.status_changed.emit(text("inspector.copied", what=what))

    def _grid(self) -> RowsGrid:
        grid = RowsGrid()
        grid.setModel(self.model)
        self.delegate = KindDelegate(self.tokens, grid)
        grid.setItemDelegate(self.delegate)
        grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        grid.setAlternatingRowColors(False)
        grid.setShowGrid(False)
        grid.setWordWrap(False)
        grid.setCornerButtonEnabled(False)
        grid.setMouseTracking(True)
        grid.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = grid.horizontalHeader()
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        header.setSectionsMovable(True)
        header.setStretchLastSection(False)
        header.setHighlightSections(False)
        grid.setSortingEnabled(True)
        header.setSortIndicatorShown(False)
        grid.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        grid.verticalHeader().setHighlightSections(False)
        grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        grid.customContextMenuRequested.connect(self._context_menu)
        grid.copy_requested.connect(self.copy_cells)
        grid.entered.connect(self._hovered)
        grid.hover_left.connect(self._hover_left)
        grid.selectionModel().currentRowChanged.connect(self._current_row_changed)
        return grid

    def _skeleton_page(self) -> QScrollArea:
        page = QFrame()
        page.setProperty("role", "state")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addWidget(_role_label(text("state.loading"), "state-detail"))
        self.skeleton_bars = [QFrame() for _width in SKELETON_WIDTHS]
        for bar in self.skeleton_bars:
            bar.setProperty("role", "skeleton")
            layout.addWidget(bar)
        layout.addStretch(1)
        return _scrolled(page)

    def _size_bounds(self) -> None:
        """The header's default and minimum column widths and the loading bars at the current font size; a bar is only
        as wide as the tab allows, so the loading page never sets the workspace's minimum width."""
        header, scaled = self.grid.horizontalHeader(), self.tokens.scaled
        header.setDefaultSectionSize(scaled(DEFAULT_COLUMN_WIDTH))
        header.setMinimumSectionSize(scaled(COLUMN_WIDTH_MIN))
        for bar, width in zip(self.skeleton_bars, SKELETON_WIDTHS):
            bar.setMaximumWidth(scaled(width))
            bar.setFixedHeight(scaled(SKELETON_HEIGHT))

    def _state_page(self, title: str, action: str) -> tuple[QScrollArea, QLabel, QLabel, QPushButton | None]:
        page = QFrame()
        page.setProperty("role", "state")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 48, 24, 24)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        title_label = _role_label(title, "state-title")
        title_label.setWordWrap(True)
        detail = _role_label("", "state-detail")
        detail.setWordWrap(True)
        layout.addWidget(title_label, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(detail, 0, Qt.AlignmentFlag.AlignHCenter)
        button = None
        if action:
            button = QPushButton(action)
            button.setProperty("accent", "true")
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        return _scrolled(page), title_label, detail, button

    def _footer(self) -> tuple[QFrame, QLabel, dict[str, QToolButton], QMenu]:
        """The summary, the density toggles, and the column menu on one line that wraps onto further lines rather than
        squeezing a caption, so the footer never sets a width the workspace must honour."""
        footer = QFrame()
        footer.setProperty("role", "footer")
        footer.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = FlowLayout(footer, spacing=10)
        layout.setContentsMargins(10, 4, 10, 4)
        summary_label = _role_label("", "muted")
        group = QButtonGroup(footer)
        group.setExclusive(True)
        buttons: dict[str, QToolButton] = {}
        density_row = QWidget()
        density_layout = FlowLayout(density_row, spacing=2)
        density_layout.setContentsMargins(0, 0, 0, 0)
        for key, text_key in DENSITY_KEYS:
            button = QToolButton()
            button.setText(text(text_key))
            button.setCheckable(True)
            button.setProperty("role", "toggle")
            button.setProperty("density", key)
            group.addButton(button)
            density_layout.addWidget(button)
            buttons[key] = button
        group.buttonClicked.connect(self._density_clicked)
        columns_button = QToolButton()
        columns_button.setText(text("footer.columns"))
        columns_button.setToolTip(text("footer.columns_tooltip"))
        columns_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        columns_menu = QMenu(columns_button)
        columns_button.setMenu(columns_menu)
        layout.addWidget(summary_label)
        layout.add_stretch()
        layout.addWidget(_role_label(text("footer.density"), "muted"))
        layout.addWidget(density_row)
        layout.addWidget(columns_button)
        return footer, summary_label, buttons, columns_menu

    def _density_clicked(self, button: QAbstractButton) -> None:
        self.set_density(str(button.property("density")))

    def _model_reset(self) -> None:
        self.columns_sized = False
        self.chips.set_columns(self.model.columns)
        self._rebuild_columns_menu()
        self._refresh_state()

    def _page_loaded(self, loaded: int, total: int) -> None:
        if not self.columns_sized:
            self.size_columns()
        self._refresh_state()
        self.status_changed.emit(text("status.loaded", loaded=f"{loaded:,}", total=f"{total:,}", table=self.table))

    def _refresh_state(self) -> None:
        refusal = self.model.last_refusal
        if refusal is not None:
            self.error_label.setText(refusal_text(refusal))
            self.stack.setCurrentWidget(self.error_page)
        elif self.model.rowCount() == 0:
            self.empty_label.setText(text("state.empty_filtered" if self.model.filters else "state.empty"))
            self.stack.setCurrentWidget(self.empty_page)
        else:
            self.stack.setCurrentWidget(self.grid)
        loaded, total = self.model.loaded_count(), self.model.total_count
        counts = (text("footer.total", total=f"{total:,}") if loaded >= total
                  else text("footer.loaded", loaded=f"{loaded:,}", total=f"{total:,}"))
        paging = text("footer.paging_keyset" if self.model.uses_keyset_paging() else "footer.paging_offset")
        self.summary_label.setText(text("footer.summary", counts=counts, paging=paging))
        self.chips.show_filters(self.model.filters, total, self.unfiltered_count)

    def size_columns(self) -> None:
        """A width per kind for hashes, identifiers, timestamps, booleans, numbers, JSON, and long text, the loaded
        content's width for every other kind, each at least its header caption and within the bounds, with the kind
        widths and the bounds scaled to the font size. The window calls this once the tab is in its workspace, because
        the caption width depends on the window's style."""
        self.grid.resizeColumnsToContents()
        header, scaled = self.grid.horizontalHeader(), self.tokens.scaled
        for position in range(self.model.columnCount()):
            kind = self.model.kind_at(position).kind
            width = scaled(KIND_WIDTHS[kind]) if kind in KIND_WIDTHS else header.sectionSize(position)
            width = max(width, header.sectionSizeHint(position), scaled(COLUMN_WIDTH_MIN))
            header.resizeSection(position, min(width, scaled(COLUMN_WIDTH_MAX)))
        self.columns_sized = True

    def _rebuild_columns_menu(self) -> None:
        self.columns_menu.clear()
        self.hide_empty_action = self.columns_menu.addAction(text("footer.hide_empty"))
        self.hide_empty_action.setToolTip(text("footer.hide_empty_tooltip"))
        self.hide_empty_action.triggered.connect(self.hide_empty_columns)
        self.show_all_action = self.columns_menu.addAction(text("footer.show_all"))
        self.show_all_action.triggered.connect(self.show_all_columns)
        self.columns_menu.addSeparator()
        for position, name in enumerate(self.model.columns):
            action = self.columns_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(not self.grid.isColumnHidden(position))
            action.toggled.connect(lambda shown, position=position: self.grid.setColumnHidden(position, not shown))

    def _column_action(self, position: int) -> QAction:
        """The checkable menu action of one column position, after the two commands and the separator."""
        return self.columns_menu.actions()[3 + position]

    def _hovered(self, index: QModelIndex) -> None:
        self.delegate.set_hovered_row(index.row() if index.isValid() else -1)
        self.grid.viewport().update()

    def _hover_left(self) -> None:
        self.delegate.set_hovered_row(-1)
        self.grid.viewport().update()

    def context_menu_at(self, position: QPoint) -> QMenu:
        """The menu for a right click at a viewport position: the cell under it becomes current first, so Copy
        value copies the clicked cell and not the one the keyboard left behind."""
        index = self.grid.indexAt(position)
        if index.isValid():
            self.grid.setCurrentIndex(index)
        menu = QMenu(self)
        menu.addAction(text("copy.cell"), lambda: self.copy_cell())
        menu.addAction(text("copy.row"), lambda: self.copy_row())
        menu.addAction(text("copy.selection"), lambda: self.copy_selection())
        return menu

    def _context_menu(self, position: QPoint) -> None:
        self.context_menu_at(position).exec(self.grid.viewport().mapToGlobal(position))

    def _current_row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        row = current.row() if current.isValid() else -1
        self.delegate.set_current_row(row)
        self.grid.viewport().update()
        self.row_selected.emit(row)

    def _count_unfiltered(self) -> None:
        try:
            self.unfiltered_count = self.engine.count_rows(self.table)
        except ReadRefusal:
            self.unfiltered_count = 0


def _scrolled(page: QFrame) -> QScrollArea:
    """One state page in a scroll area: the page keeps the height its text needs and scrolls within a tab too short
    for it, so it never sets a minimum height the tab's other rows are squeezed below."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(page)
    return area


def _role_label(caption: str, role: str) -> QLabel:
    label = QLabel(caption)
    label.setProperty("role", role)
    return label


def _json_value(value: Any) -> str:
    return bytes(value).hex() if isinstance(value, (bytes, bytearray, memoryview)) else str(value)
