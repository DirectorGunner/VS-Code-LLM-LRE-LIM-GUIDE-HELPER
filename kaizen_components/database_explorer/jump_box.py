"""The jump palette: Ctrl+K opens a search over every table, view, and column; Enter opens the chosen target.

A search matches by substring first and then by ordered subsequence, ranked by how tightly the typed characters
sit together, so "cdlb" still finds child_labels. Tables and views show their row count and columns their inferred
kind. The palette grows with the font size.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from .column_kinds import infer_kinds
from .explorer_text import text
from .explorer_theme import ThemeTokens
from .read_contract import Catalog, TableSchema, TableSummary

MATCH_LIMIT = 300
PALETTE_SIZE = (560, 400)
PALETTE_MARGIN = 12


@dataclass(frozen=True)
class JumpEntry:
    label: str
    caption: str
    table: str
    column: str


def match_rank(needle: str, label: str) -> tuple[int, int, int] | None:
    """The rank of one label against a lowercased needle: a substring match ranks before a subsequence match, then
    the fewer gaps between matched characters and the earlier start win; None when the label does not match."""
    lowered = label.lower()
    position = lowered.find(needle)
    if position >= 0:
        return (0, 0, position)
    start = last = -1
    for character in needle:
        index = lowered.find(character, last + 1)
        if index < 0:
            return None
        if start < 0:
            start = index
        last = index
    return (1, last - start - len(needle) + 1, start)


def object_caption(summary: TableSummary, kind_text: str) -> str:
    if summary.row_count is None:
        return text("jump.entry", label=summary.name, kind=kind_text)
    return text("jump.entry_rows", label=summary.name, kind=kind_text, count=f"{summary.row_count:,}")


class JumpBox(QDialog):
    jump_activated = Signal(str, str)

    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.entries: list[JumpEntry] = []
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(text("jump.placeholder"))
        self.list = QListWidget()
        self.empty_label = QLabel(text("jump.empty"))
        self.empty_label.setProperty("role", "muted")
        self.empty_label.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(self.edit)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty_label)
        self.set_tokens(tokens)
        self.edit.textChanged.connect(self.set_search)
        self.edit.returnPressed.connect(self.activate_current)
        self.list.itemActivated.connect(self.activate_item)
        self.list.itemClicked.connect(self.activate_item)
        self.edit.installEventFilter(self)

    def set_tokens(self, tokens: ThemeTokens) -> None:
        """The palette size at the current font size, which opening it narrows again to whatever the window holds."""
        self.wanted = QSize(*(tokens.scaled(length) for length in PALETTE_SIZE))
        self.resize(self.wanted)

    def load(self, catalog: Catalog, schemas: dict[str, TableSchema]) -> None:
        """Every table and view by name with its row count, then every column as table.column with its kind."""
        entries = [JumpEntry(table.name, object_caption(table, text("jump.table")), table.name, "")
                   for table in catalog.tables]
        entries += [JumpEntry(view.name, object_caption(view, text("jump.view")), view.name, "")
                    for view in catalog.views]
        for name, schema in schemas.items():
            for kind in infer_kinds(schema):
                label = f"{name}.{kind.name}"
                caption = text("jump.entry_kind", label=label, kind=text("jump.column", table=name),
                               type=text(f"kind.{kind.kind}"))
                entries.append(JumpEntry(label, caption, name, kind.name))
        self.entries = entries
        self.set_search(self.edit.text())

    def matches(self, search: str) -> list[JumpEntry]:
        """The entries matching the search, best rank first; at one rank a table or view precedes a column, then
        load order decides, so columns keep their schema order. An empty search lists every entry in load order."""
        needle = search.strip().lower()
        if not needle:
            return self.entries[:MATCH_LIMIT]
        ranked = []
        for position, entry in enumerate(self.entries):
            rank = match_rank(needle, entry.label)
            if rank is not None:
                ranked.append((rank, bool(entry.column), position, entry))
        ranked.sort(key=lambda found: found[:3])
        return [found[3] for found in ranked[:MATCH_LIMIT]]

    def set_search(self, search: str) -> None:
        self.list.clear()
        for entry in self.matches(search):
            item = QListWidgetItem(entry.caption)
            item.setData(Qt.ItemDataRole.UserRole, (entry.table, entry.column))
            self.list.addItem(item)
        found = self.list.count() > 0
        self.list.setVisible(found)
        self.empty_label.setVisible(not found)
        if found:
            self.list.setCurrentRow(0)

    def open_at(self, anchor: QWidget) -> None:
        self.edit.clear()
        self.set_search("")
        frame = anchor.window().frameGeometry()
        self.resize(min(self.wanted.width(), frame.width() - 2 * PALETTE_MARGIN),
                    min(self.wanted.height(), frame.height() - 2 * PALETTE_MARGIN))
        self.move(self.placed_at(anchor, frame))
        self.show()
        self.edit.setFocus()

    def placed_at(self, anchor: QWidget, frame: QRect) -> QPoint:
        """Under the button with its right edge on the button's own, drawn back inside the window wherever that would
        leave any of the palette outside it. The button sits at the right of the header, so a palette hung from the
        button's left edge reaches past the side of the window and opens over whatever lies behind it."""
        corner = anchor.mapToGlobal(QPoint(anchor.width() - self.width(), anchor.height()))
        left = min(max(corner.x(), frame.left() + PALETTE_MARGIN), frame.right() - self.width() - PALETTE_MARGIN)
        top = min(max(corner.y(), frame.top() + PALETTE_MARGIN), frame.bottom() - self.height() - PALETTE_MARGIN)
        return QPoint(left, top)

    def activate_current(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.activate_item(item)

    def activate_item(self, item: QListWidgetItem) -> None:
        table, column = item.data(Qt.ItemDataRole.UserRole)
        self.hide()
        self.jump_activated.emit(table, column)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (watched is self.edit and isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up)):
            row = self.list.currentRow() + (1 if event.key() == Qt.Key.Key_Down else -1)
            if 0 <= row < self.list.count():
                self.list.setCurrentRow(row)
            return True
        return super().eventFilter(watched, event)
