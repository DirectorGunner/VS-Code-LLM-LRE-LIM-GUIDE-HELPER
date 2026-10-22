"""The schema side pane: the columns of the current table with their declared type, inferred kind, reference target,
and constraints, its indexes and triggers, and its DDL with SQL colouring. Every section table takes the pane width
split by column weights, wraps or elides its cells with the whole value on the tooltip, and grows to its rows so the
pane scrolls as one, sideways as well where a heading cannot narrow to the pane."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .column_kinds import ColumnKind, infer_kinds
from .elided_label import ElidedLabel
from .explorer_styles import ITEM_PADDING
from .explorer_text import text
from .explorer_theme import ThemeTokens
from .read_contract import ColumnInfo, TableSchema
from .text_highlighters import SqlHighlighter

DDL_MIN_HEIGHT = 120
MIN_COLUMN_WIDTH = 36
MAX_COLUMN_CHARACTERS = 64
ORIGIN_KEYS = {"c": "schema.index.origin.c", "u": "schema.index.origin.u", "pk": "schema.index.origin.pk"}
COLUMN_KEYS = ("name", "type", "kind", "target", "constraints")
COLUMN_KEYS_PLAIN = ("name", "type", "kind", "constraints")
COLUMNS_WEIGHTS = (10, 6, 8, 8, 8)
COLUMNS_PLAIN_WEIGHTS = (12, 7, 9, 10)
INDEXES_WEIGHTS = (5, 5, 2, 4)
TRIGGERS_WEIGHTS = (3, 8)


class FitTable(QTableWidget):
    """A read-only section table without scrollbars of its own: its columns share the viewport width by weight,
    every row is as tall as its wrapped text, and the table is exactly as tall as its rows."""

    def __init__(self, headers: Sequence[str], weights: Sequence[int], min_column_width: int, item_padding: int,
                 parent: QWidget | None = None) -> None:
        super().__init__(0, len(headers), parent)
        self.weights = tuple(weights)
        self.min_column_width = min_column_width
        self.item_padding = item_padding
        self.fitted_width = -1
        self.setHorizontalHeaderLabels(list(headers))
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setShowGrid(False)
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.verticalHeader().setVisible(False)
        header = self.horizontalHeader()
        header.setProperty("role", "fit")
        header.setStretchLastSection(False)
        header.setSectionsClickable(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setTextElideMode(Qt.TextElideMode.ElideRight)

    def add_row(self, values: Sequence[str], wrapped: Sequence[int] = ()) -> None:
        """One row; a cell in a wrapped column keeps its whole text, every other cell keeps its first line."""
        row = self.rowCount()
        self.insertRow(row)
        for column, value in enumerate(values):
            shown = value if column in wrapped else (value.splitlines()[0] if value else "")
            item = QTableWidgetItem(shown)
            item.setToolTip(value)
            self.setItem(row, column, item)

    def refit(self, min_column_width: int, item_padding: int) -> None:
        """Fit again for a new minimum column width, cell padding, and font, as after a font change."""
        self.min_column_width = min_column_width
        self.item_padding = item_padding
        self.fitted_width = -1

    def column_minimums(self) -> list[int]:
        """The width each column needs: room for its own heading and for the longest text in it that cannot break,
        never below the readable minimum."""
        header = self.horizontalHeader()
        return [max(self.min_column_width, header.sectionSizeHint(column), content)
                for column, content in enumerate(self.content_widths())]

    def content_widths(self) -> list[int]:
        """The width each column needs for the longest run of text in it that cannot be broken, bounded to a count of
        characters.

        A cell cuts off only when one unbreakable run is wider than its column, because a value with a space in it
        wraps onto another line instead. Sizing a column to its whole value therefore widens the trigger column to a
        whole line of SQL, which stops that column wrapping at all and leaves the pane scrolling past columns that
        were never in danger of cutting off. The room a cell draws around its text is taken from Qt's own hint for the
        column rather than guessed at."""
        metrics = self.fontMetrics()
        cap = metrics.averageCharWidth() * MAX_COLUMN_CHARACTERS
        widths = []
        for column in range(self.columnCount()):
            texts = [item.text() for row in range(self.rowCount())
                     if (item := self.item(row, column)) is not None]
            whole = max((metrics.horizontalAdvance(one) for one in texts), default=0)
            run = max((metrics.horizontalAdvance(word) for one in texts for word in one.split()), default=0)
            widths.append(min(run + max(0, self.sizeHintForColumn(column) - whole), cap))
        return widths

    def shared_widths(self, inner: int) -> list[int]:
        """The columns sharing one width by weight, each held at what its own heading needs.

        A column whose weight is small against its heading, Unique among the index columns, takes more than its share,
        and the columns that got their full share then carry the row past the width on offer. Taking that excess back
        off the columns still above their own minimum leaves the table wider than the pane only when every column sits
        at its minimum and they still do not fit, which is the one case worth scrolling sideways for."""
        total = sum(self.weights)
        minimums = self.column_minimums()
        widths = [max(minimum, inner * weight // total) for minimum, weight in zip(minimums, self.weights)]
        excess = sum(widths) - inner
        while excess > 0:
            givers = [column for column, width in enumerate(widths) if width > minimums[column]]
            if not givers:
                break
            for column in givers:
                taken = min(max(1, excess // len(givers)), widths[column] - minimums[column], excess)
                widths[column] -= taken
                excess -= taken
                if excess == 0:
                    break
        return widths

    def fit_to(self, available: int) -> None:
        """Lay the columns out for the width the pane offers, and take whatever width that needs.

        The width is given by the pane rather than read from this table. A table that needs more than the pane offers
        widens itself, so a layout measured from its own width would ask for more again on every pass, and a guard
        against that growth would instead freeze whatever the first mid-layout reading happened to be. The pane's width
        does not move when it gains a horizontal scrollbar, so one pass settles.

        The columns share the width inside the frame, which is the width the table adds its frame back onto, so a
        table whose columns fit ends up exactly as wide as the pane offered it."""
        if available <= 0 or available == self.fitted_width:
            return
        self.fitted_width = available
        inner = available - 2 * self.frameWidth()
        widths = self.shared_widths(inner)
        slack = inner - sum(widths)
        if slack > 0:
            widths[0] += slack
        for column, value in enumerate(widths):
            self.setColumnWidth(column, value)
        self.setFixedWidth(sum(widths) + 2 * self.frameWidth())
        self.fit_rows()
        rows_height = sum(self.rowHeight(row) for row in range(self.rowCount()))
        self.setFixedHeight(self.horizontalHeader().sizeHint().height() + rows_height + 2 * self.frameWidth())

    def fit_rows(self) -> None:
        """Give every row the height its text needs in the rect its cells are drawn in.

        Qt measures a wrapped cell across the whole column, while the style draws that text inside the padding the
        column gives it. A cell taking more lines in the narrower rect loses the last of them off the bottom of its
        own row, which is what left a trigger definition reading WHERE id = ... in a narrow pane. No row is shortened,
        so whatever Qt counted into one for a reason of its own still stands."""
        self.resizeRowsToContents()
        metrics = self.fontMetrics()
        for row in range(self.rowCount()):
            self.setRowHeight(row, max(self.rowHeight(row), self.row_height_needed(metrics, row)))

    def row_height_needed(self, metrics: QFontMetrics, row: int) -> int:
        """The height one row needs for the text its cells draw, which is what the tallest of them takes wrapped
        inside the column's padding, plus whatever the row carries above its text, such as the border beneath it.

        That room is taken as the difference between the height Qt gave the row and the height its text takes across
        the whole column, rather than added to Qt's height, because a measurement that already falls short of its own
        text stays short however much is added to it."""
        cells = [(item.text(), self.columnWidth(column))
                 for column in range(self.columnCount()) if (item := self.item(row, column)) is not None]
        if not cells:
            return 0
        whole = max(wrapped_height(metrics, value, width) for value, width in cells)
        drawn = max(wrapped_height(metrics, value, width - 2 * self.item_padding) for value, width in cells)
        return drawn + max(0, self.rowHeight(row) - whole)


class SchemaPane(QFrame):
    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.tokens = tokens
        self.title_label: ElidedLabel | None = None
        self.tables: list[FitTable] = []
        self.highlighter: SqlHighlighter | None = None
        self.ddl: QPlainTextEdit | None = None
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(8, 10, 8, 10)
        self.body_layout.setSpacing(6)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setWidget(self.body)
        self.scroll_area.viewport().installEventFilter(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.scroll_area)
        self.clear()

    def eventFilter(self, watched, event) -> bool:
        """Fit the tables when the scrolled viewport changes width, which is the width they lay out for. Fitting on
        this pane's own resize instead reads the viewport before the pane has laid it out, so the tables settle on the
        width the pane held before and never hear that it changed."""
        if watched is self.scroll_area.viewport() and event.type() == QEvent.Type.Resize:
            self.fit_tables()
        return super().eventFilter(watched, event)

    def fit_tables(self) -> None:
        """Every section table lays out for the width the pane offers inside the body margins, one shared width so the
        sections line up and a table needing more than that is the one that makes the pane scroll."""
        margins = self.body_layout.contentsMargins()
        available = self.scroll_area.viewport().width() - margins.left() - margins.right()
        for table in self.tables:
            table.fit_to(available)

    def clear(self) -> None:
        self._reset()
        self.body_layout.addWidget(_label(text("schema.empty"), "muted"))
        self.body_layout.addStretch(1)

    def show_schema(self, schema: TableSchema, kinds: Sequence[ColumnKind] = (),
                    targets: dict[str, str] | None = None) -> None:
        """The schema with the inferred kind of every column and, when any column references one, a Target column
        naming what it points to."""
        self._reset()
        kinds = tuple(kinds) or infer_kinds(schema)
        kind_by_name = {kind.name: kind.kind for kind in kinds}
        targets = targets or {}
        head = QWidget()
        head_layout = QHBoxLayout(head)
        head_layout.setContentsMargins(0, 0, 0, 0)
        head_layout.setSpacing(8)
        self.title_label = ElidedLabel(text("tab.schema_of", table=schema.table.name))
        self.title_label.setProperty("role", "title")
        head_layout.addWidget(self.title_label, 1)
        if schema.table.without_rowid:
            head_layout.addWidget(_label(text("catalog.without_rowid"), "badge-muted"))
        self.body_layout.addWidget(head)
        yes, no = text("schema.yes"), text("schema.no")
        rows = [[column.name, column.declared_type, text(f"kind.{kind_by_name.get(column.name, 'text')}"),
                 targets.get(column.name, ""), constraints_text(column)] for column in schema.columns]
        keys, weights, wrapped = COLUMN_KEYS, COLUMNS_WEIGHTS, (3, 4)
        if not any(column.name in targets for column in schema.columns):
            rows = [row[:3] + row[4:] for row in rows]
            keys, weights, wrapped = COLUMN_KEYS_PLAIN, COLUMNS_PLAIN_WEIGHTS, (3,)
        self._section(text("schema.columns"), [text(f"schema.column.{key}") for key in keys], weights, rows, wrapped)
        self._section(text("schema.indexes"), [text(f"schema.index.{key}") for key in (
            "name", "columns", "unique", "origin")], INDEXES_WEIGHTS, [
            [index.name, ", ".join(index.columns), yes if index.unique else no,
             text(ORIGIN_KEYS[index.origin]) if index.origin in ORIGIN_KEYS else index.origin]
            for index in schema.indexes], wrapped=(1,))
        self._section(text("schema.triggers"), [text("schema.trigger.name"), text("schema.trigger.sql")],
                      TRIGGERS_WEIGHTS, [[trigger.name, trigger.sql or ""] for trigger in schema.triggers], wrapped=(1,))
        self.body_layout.addWidget(_label(text("schema.ddl"), "section"))
        ddl = QPlainTextEdit(schema.table.sql or text("schema.none"))
        ddl.setReadOnly(True)
        ddl.setProperty("role", "mono")
        ddl.setMinimumHeight(self.tokens.scaled(DDL_MIN_HEIGHT))
        self.ddl = ddl
        self.highlighter = SqlHighlighter(ddl.document(), self.tokens)
        self.body_layout.addWidget(ddl)
        self.body_layout.addStretch(1)
        self.fit_tables()

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.tokens = tokens
        if self.highlighter is not None:
            self.highlighter.set_tokens(tokens)
        if self.ddl is not None:
            self.ddl.setMinimumHeight(tokens.scaled(DDL_MIN_HEIGHT))
        for table in self.tables:
            table.refit(tokens.scaled(MIN_COLUMN_WIDTH), tokens.scaled(ITEM_PADDING))
        self.fit_tables()

    def _section(self, heading: str, headers: Sequence[str], weights: Sequence[int],
                 rows: Sequence[Sequence[str]], wrapped: Sequence[int] = ()) -> None:
        self.body_layout.addWidget(_label(heading, "section"))
        if not rows:
            self.body_layout.addWidget(_label(text("schema.none"), "muted"))
            return
        table = FitTable(headers, weights, self.tokens.scaled(MIN_COLUMN_WIDTH), self.tokens.scaled(ITEM_PADDING))
        for row in rows:
            table.add_row(row, wrapped)
        self.body_layout.addWidget(table)
        self.tables.append(table)

    def _reset(self) -> None:
        self.title_label, self.tables, self.highlighter, self.ddl = None, [], None, None
        while (item := self.body_layout.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()


def wrapped_height(metrics: QFontMetrics, value: str, width: int) -> int:
    """The height one value takes wrapped into a given width."""
    return metrics.boundingRect(QRect(0, 0, max(1, width), 0), Qt.TextFlag.TextWordWrap, value).height()


def constraints_text(column: ColumnInfo) -> str:
    """The primary key position, the not-null flag, and the default of one column as one short line."""
    parts = []
    if column.primary_key_position:
        parts.append(text("schema.constraint.primary_key", index=column.primary_key_position))
    if column.not_null:
        parts.append(text("schema.constraint.not_null"))
    if column.default_value is not None:
        parts.append(text("schema.constraint.default", value=column.default_value))
    return text("schema.constraint.join").join(parts)


def _label(caption: str, role: str) -> QLabel:
    label = QLabel(caption)
    label.setProperty("role", role)
    return label
