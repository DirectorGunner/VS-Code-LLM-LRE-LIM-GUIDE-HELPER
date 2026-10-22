"""The record inspector: one selected row read as grouped fields. The title row names the table and the key and
copies the record as JSON; identity fields show in the monospace font with a copy button and an Open link where the
reference index resolves a target; state fields show as tone chips; timestamps carry their relative age; JSON shows
as a bounded tree with a text view behind a toggle; long text wraps in a bounded box; the null fields collapse into
one muted line; and the rows that point at this one are link rows with counts. The bounded boxes grow with the font
size, and the pane scrolls sideways at a font size where a value that cannot narrow is wider than the pane, so nothing
is cut off."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Sequence, TypeVar

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFrame, QLabel, QLineEdit, QPlainTextEdit, QScrollArea, QSizePolicy,
    QStackedWidget, QToolButton, QTreeWidget, QVBoxLayout, QWidget,
)

from kaizen_components.json_text import json_text
from .column_kinds import (
    KIND_BLOB, KIND_BOOLEAN, KIND_ENUMERATION, KIND_HASH, KIND_IDENTIFIER, KIND_JSON, KIND_LONG_TEXT, KIND_PATH,
    KIND_TIMESTAMP, TONE_NEUTRAL, parse_json, relative_age,
)
from .explorer_text import text
from .explorer_theme import ThemeTokens
from .flow_layout import FlowLayout
from .json_tree import NODE_LIMIT, build_tree
from .record_projection import DIRECTION_IN, DIRECTION_OUT, FieldEntry, ReferenceEntry, group_entries, row_document
from .rows_model import raw_text
from .text_highlighters import JsonHighlighter

JSON_BOX_HEIGHT = 240
TEXT_BOX_HEIGHT = 160
Clock = Callable[[], datetime]
Box = TypeVar("Box", bound=QWidget)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JsonField(QWidget):
    """One JSON value as a tree or as highlighted text, switched by two toggle buttons the card head shows."""

    def __init__(self, entry: FieldEntry, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tree = _scrolls_its_own_width(QTreeWidget())
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setMaximumHeight(tokens.scaled(JSON_BOX_HEIGHT))
        self.tree.setAlternatingRowColors(False)
        self.node_count = build_tree(self.tree, parse_json(str(entry.value)), NODE_LIMIT)
        self.tree.header().setStretchLastSection(True)
        self.tree.resizeColumnToContents(0)
        self.text_box = _scrolls_its_own_width(QPlainTextEdit(entry.display))
        self.text_box.setReadOnly(True)
        self.text_box.setProperty("role", "mono")
        self.text_box.setMaximumHeight(tokens.scaled(JSON_BOX_HEIGHT))
        self.highlighter = JsonHighlighter(self.text_box.document(), tokens)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.text_box)
        self.tree_button = _toggle(text("inspector.view.tree"), text("inspector.view.tree_tooltip"), True)
        self.text_button = _toggle(text("inspector.view.text"), text("inspector.view.text_tooltip"), False)
        self.tree_button.clicked.connect(self.show_tree)
        self.text_button.clicked.connect(self.show_text)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

    def show_tree(self) -> None:
        self.tree_button.setChecked(True)
        self.stack.setCurrentWidget(self.tree)

    def show_text(self) -> None:
        self.text_button.setChecked(True)
        self.stack.setCurrentWidget(self.text_box)

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.highlighter.set_tokens(tokens)
        for box in (self.tree, self.text_box):
            box.setMaximumHeight(tokens.scaled(JSON_BOX_HEIGHT))


class InspectorPane(QFrame):
    reference_activated = Signal(str, str, object)
    status_changed = Signal(str)

    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None, clock: Clock = utc_now) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.tokens = tokens
        self.clock = clock
        self.entries: tuple[FieldEntry, ...] = ()
        self.fields: list[tuple[FieldEntry, QWidget]] = []
        self.groups: list[str] = []
        self.reference_buttons: list[QToolButton] = []
        self.reference_counts: list[QLabel] = []
        self.json_fields: list[JsonField] = []
        self.key_label: QLineEdit | None = None
        self.copy_json_button: QToolButton | None = None
        self.empty_line: QLabel | None = None
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 10, 12, 10)
        self.body_layout.setSpacing(6)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setWidget(self.body)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.scroll_area)
        self.clear()

    def clear(self) -> None:
        self._reset()
        self.body_layout.addWidget(_label(text("inspector.empty"), "muted"))
        self.body_layout.addStretch(1)

    def show_row(self, table: str, entries: Sequence[FieldEntry], references: Sequence[ReferenceEntry],
                 key_text: str = "") -> None:
        self._reset()
        self.entries = tuple(entries)
        self.body_layout.addWidget(self._title(table, key_text))
        outgoing = {entry.via: entry for entry in references if entry.direction == DIRECTION_OUT}
        for group, members in group_entries(self.entries):
            self.groups.append(group)
            self.body_layout.addWidget(_label(text(f"inspector.group.{group}"), "section"))
            if group == "empty":
                self.empty_line = _label(text("inspector.empty_fields", names=", ".join(m.name for m in members)), "muted")
                self.empty_line.setWordWrap(True)
                self.body_layout.addWidget(self.empty_line)
                continue
            for entry in members:
                self.body_layout.addWidget(self._field(entry, outgoing.get(entry.name)))
        incoming = [entry for entry in references if entry.direction == DIRECTION_IN]
        self._references(incoming)
        if not references:
            self.body_layout.addWidget(_label(text("inspector.no_references"), "muted"))
        self.body_layout.addStretch(1)

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.tokens = tokens
        for field in self.json_fields:
            field.set_tokens(tokens)
        for entry, widget in self.fields:
            if entry.kind == KIND_LONG_TEXT:
                widget.setMaximumHeight(tokens.scaled(TEXT_BOX_HEIGHT))

    def copy_record(self) -> None:
        QApplication.clipboard().setText(json_text(row_document(self.entries)))
        self.status_changed.emit(text("inspector.copied", what=text("copy.what.row")))

    def _title(self, table: str, key_text: str) -> QWidget:
        title = _Row()
        title.flow.addWidget(_label(text("inspector.title"), "title"))
        title.flow.addWidget(_label(table, "badge-muted"))
        if key_text:
            key_label = _line(key_text, "mono")
            key_label.setToolTip(text("inspector.key_tooltip"))
            title.flow.addWidget(key_label)
            self.key_label = key_label
        else:
            title.flow.add_stretch()
        self.copy_json_button = _flat(text("inspector.copy_json"), text("inspector.copy_json_tooltip"))
        self.copy_json_button.clicked.connect(self.copy_record)
        title.flow.addWidget(self.copy_json_button)
        return title

    def _field(self, entry: FieldEntry, target: ReferenceEntry | None) -> QWidget:
        card = QFrame()
        card.setProperty("role", "card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)
        head = _Row()
        head.flow.addWidget(_label(entry.name, "section"))
        badge = _badge_text(entry)
        if badge:
            head.flow.addWidget(_label(badge, "badge-muted"))
        head.flow.add_stretch()
        value_widget = self._value_widget(entry)
        if isinstance(value_widget, JsonField):
            head.flow.addWidget(value_widget.tree_button)
            head.flow.addWidget(value_widget.text_button)
        if target is not None:
            self._open_link(head, target)
        if entry.kind in (KIND_IDENTIFIER, KIND_HASH):
            copy = _flat(text("inspector.copy"), text("inspector.copy_tooltip"))
            copy.clicked.connect(lambda _checked=False, value=entry.value: self._copy(value))
            head.flow.addWidget(copy)
        layout.addWidget(head)
        layout.addWidget(value_widget)
        self.fields.append((entry, value_widget))
        return card

    def _value_widget(self, entry: FieldEntry) -> QWidget:
        if entry.kind == KIND_JSON:
            field = JsonField(entry, self.tokens)
            self.json_fields.append(field)
            return field
        if entry.kind == KIND_LONG_TEXT:
            box = _scrolls_its_own_width(QPlainTextEdit(entry.display))
            box.setReadOnly(True)
            box.setProperty("role", "prose")
            box.setMaximumHeight(self.tokens.scaled(TEXT_BOX_HEIGHT))
            return box
        if entry.kind in (KIND_ENUMERATION, KIND_BOOLEAN):
            role = "chip-muted" if entry.kind == KIND_BOOLEAN and entry.tone == TONE_NEUTRAL else f"chip-{entry.tone}"
            chip = _label(entry.display, role)
            holder = _Row()
            holder.flow.addWidget(chip)
            holder.flow.add_stretch()
            return holder
        if entry.kind == KIND_TIMESTAMP:
            holder = _Row()
            holder.flow.addWidget(_line(entry.display, "mono"))
            holder.flow.addWidget(_label(relative_age(entry.value, self.clock()), "muted"))
            return holder
        if entry.kind == KIND_BLOB:
            holder = _Row()
            holder.flow.addWidget(_label(text("inspector.kind.blob", size=len(entry.value)), "muted"))
            holder.flow.addWidget(_label(text("inspector.blob_prefix", value=entry.display), "mono-muted"))
            holder.flow.add_stretch()
            return holder
        if entry.kind == KIND_HASH:
            return _line(entry.display, "mono-muted")
        if entry.kind in (KIND_IDENTIFIER, KIND_PATH):
            return _line(entry.display, "mono")
        return _selectable(entry.display, "")

    def _open_link(self, head: _Row, target: ReferenceEntry) -> None:
        button = _link(target)
        button.setText(text("inspector.open_link", table=target.table, column=target.column))
        button.clicked.connect(lambda _checked=False, entry=target: self.reference_activated.emit(
            entry.table, entry.column, entry.value))
        count = _label(text("inspector.reference_count", count=f"{target.count:,}"), "count")
        head.flow.addWidget(button)
        head.flow.addWidget(count)
        self.reference_buttons.append(button)
        self.reference_counts.append(count)

    def _references(self, entries: Sequence[ReferenceEntry]) -> None:
        if not entries:
            return
        self.body_layout.addWidget(_label(text("inspector.references_in"), "section"))
        for entry in entries:
            row = _Row()
            button = _link(entry)
            button.setText(text("inspector.reference", table=entry.table, column=entry.column, value=entry.value))
            button.clicked.connect(lambda _checked=False, entry=entry: self.reference_activated.emit(
                entry.table, entry.column, entry.value))
            count = _label(text("inspector.reference_count", count=f"{entry.count:,}"), "count")
            row.flow.addWidget(button)
            row.flow.addWidget(count)
            row.flow.add_stretch()
            self.reference_buttons.append(button)
            self.reference_counts.append(count)
            self.body_layout.addWidget(row)

    def _copy(self, value: object) -> None:
        QApplication.clipboard().setText(raw_text(value))
        self.status_changed.emit(text("inspector.copied", what=text("copy.what.value")))

    def _reset(self) -> None:
        self.entries, self.fields, self.groups, self.json_fields = (), [], [], []
        self.reference_buttons, self.reference_counts = [], []
        self.key_label, self.copy_json_button, self.empty_line = None, None, None
        while (item := self.body_layout.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()


def _label(caption: str, role: str = "") -> QLabel:
    label = QLabel(caption)
    if role:
        label.setProperty("role", role)
    return label


def _selectable(caption: str, role: str) -> QLabel:
    label = _label(caption, role)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _line(caption: str, role: str) -> QLineEdit:
    """One unbreakable value on a borderless read-only line that never widens the pane: it scrolls and selects."""
    line = QLineEdit(caption)
    line.setReadOnly(True)
    line.setProperty("role", role)
    line.setToolTip(caption)
    line.setCursorPosition(0)
    return line


def _scrolls_its_own_width(widget: Box) -> Box:
    """A box that scrolls its own content never sets the pane's width: the layout ignores the width it asks for, so
    the pane's content stays inside the side pane instead of running past its edge."""
    policy = widget.sizePolicy()
    policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    widget.setSizePolicy(policy)
    return widget


class _Row(QWidget):
    """One line of a card that wraps onto further lines rather than squeezing a caption or running past the pane."""

    def __init__(self) -> None:
        super().__init__()
        self.flow = FlowLayout(self, spacing=8)
        self.flow.setContentsMargins(0, 0, 0, 0)


def _flat(caption: str, tooltip: str) -> QToolButton:
    button = QToolButton()
    button.setText(caption)
    button.setToolTip(tooltip)
    button.setProperty("role", "flat")
    return button


def _toggle(caption: str, tooltip: str, checked: bool) -> QToolButton:
    button = QToolButton()
    button.setText(caption)
    button.setToolTip(tooltip)
    button.setProperty("role", "toggle")
    button.setCheckable(True)
    button.setAutoExclusive(True)
    button.setChecked(checked)
    return button


def _link(entry: ReferenceEntry) -> QToolButton:
    button = QToolButton()
    button.setProperty("role", "link")
    button.setToolTip(text("inspector.reference_tooltip", table=entry.table, column=entry.column, value=entry.value))
    return button


def _badge_text(entry: FieldEntry) -> str:
    if entry.kind == KIND_JSON:
        return text("inspector.kind.json")
    if entry.kind == KIND_LONG_TEXT:
        return text("inspector.kind.long_text", length=len(entry.display))
    return ""
