"""The filter rows above a grid: an editor line that adds one filter on one column, and a chip line, shown only
while filters are active, with one removable chip per filter, the matching count against the unfiltered total,
and a clear action."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QLabel, QLineEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from .explorer_text import text
from .explorer_theme import ThemeTokens
from .flow_layout import FlowLayout
from .read_contract import FilterTerm
from .read_queries import FILTER_CONTAINS, FILTER_EQUALS

OPERATOR_KEYS = ((FILTER_EQUALS, "filter.equals"), (FILTER_CONTAINS, "filter.contains"))
VALUE_MIN_WIDTH = 160


def chip_text(term: FilterTerm) -> str:
    """The wording of one chip; an equals filter without a value reads as a NULL test."""
    if term.operator == FILTER_EQUALS and term.value is None:
        return text("filter.chip.null", column=term.column)
    key = "filter.chip.equals" if term.operator == FILTER_EQUALS else "filter.chip.contains"
    return text(key, column=term.column, value=term.value)


class FilterChipRow(QFrame):
    filter_added = Signal(object)
    filter_removed = Signal(object)
    filters_cleared = Signal()

    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        """The editor and the chip line each wrap onto further lines rather than squeezing a caption, so the rows
        grow taller as the font grows instead of setting a width the tab must honour."""
        super().__init__(parent)
        self.setProperty("role", "panel")
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.chips: list[QFrame] = []
        self.chip_labels: list[QLabel] = []
        self.remove_buttons: list[QToolButton] = []
        self.column_box = QComboBox()
        self.column_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.column_box.setPlaceholderText(text("filter.column_placeholder"))
        self.operator_box = QComboBox()
        for operator, key in OPERATOR_KEYS:
            self.operator_box.addItem(text(key), operator)
        self.value_edit = QLineEdit()
        self.value_edit.setPlaceholderText(text("filter.placeholder"))
        self.value_edit.setMinimumWidth(tokens.scaled(VALUE_MIN_WIDTH))
        self.apply_button = QPushButton(text("filter.apply"))
        self.count_label = QLabel("")
        self.count_label.setProperty("role", "muted")
        self.clear_button = QToolButton()
        self.clear_button.setText(text("filter.clear"))
        self.clear_button.setProperty("role", "flat")
        self.editor_row = QWidget()
        editor = FlowLayout(self.editor_row, spacing=8)
        editor.setContentsMargins(0, 0, 0, 0)
        editor.addWidget(self.column_box)
        editor.addWidget(self.operator_box)
        editor.addWidget(self.value_edit)
        editor.addWidget(self.apply_button)
        self.chip_row = QWidget()
        self.chip_layout = FlowLayout(self.chip_row, spacing=6)
        self.chip_layout.setContentsMargins(0, 0, 0, 0)
        self.chip_layout.addWidget(self.count_label)
        self.chip_layout.add_stretch()
        self.chip_layout.addWidget(self.clear_button)
        self.chip_row.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)
        layout.addWidget(self.editor_row)
        layout.addWidget(self.chip_row)
        self.value_edit.returnPressed.connect(self.apply)
        self.apply_button.clicked.connect(self.apply)
        self.clear_button.clicked.connect(self.filters_cleared)

    def set_tokens(self, tokens: ThemeTokens) -> None:
        """The value editor's minimum width at the current font size."""
        self.value_edit.setMinimumWidth(tokens.scaled(VALUE_MIN_WIDTH))

    def set_columns(self, columns: Sequence[str]) -> None:
        chosen = self.column_box.currentText()
        self.column_box.clear()
        self.column_box.addItems(list(columns))
        if chosen in columns:
            self.column_box.setCurrentText(chosen)

    def set_current_column(self, name: str) -> None:
        if name in [self.column_box.itemText(position) for position in range(self.column_box.count())]:
            self.column_box.setCurrentText(name)

    def apply(self) -> None:
        """Turn the editor into one filter term; an empty equals value tests for NULL."""
        column = self.column_box.currentText()
        operator = self.operator_box.currentData()
        raw = self.value_edit.text()
        if not column or (operator == FILTER_CONTAINS and not raw):
            return
        value = None if operator == FILTER_EQUALS and raw == "" else raw
        self.value_edit.clear()
        self.filter_added.emit(FilterTerm(column, operator, value))

    def show_filters(self, filters: Sequence[FilterTerm], matching: int, total: int) -> None:
        for chip in self.chips:
            self.chip_layout.removeWidget(chip)
            chip.deleteLater()
        self.chips, self.chip_labels, self.remove_buttons = [], [], []
        for position, term in enumerate(filters):
            chip = self._chip(term)
            self.chip_layout.insert_widget(position, chip)
            self.chips.append(chip)
        self.count_label.setText(
            text("filter.result_count", shown=f"{matching:,}", total=f"{total:,}") if filters else "")
        self.chip_row.setVisible(bool(filters))

    def _chip(self, term: FilterTerm) -> QFrame:
        chip = QFrame()
        chip.setProperty("role", "chip")
        layout = FlowLayout(chip, spacing=4)
        layout.setContentsMargins(0, 2, 0, 2)
        label = QLabel(chip_text(term))
        remove = QToolButton()
        remove.setText(text("filter.remove"))
        remove.setToolTip(text("filter.remove_tooltip"))
        remove.clicked.connect(lambda _checked=False, term=term: self.filter_removed.emit(term))
        layout.addWidget(label)
        layout.addWidget(remove)
        self.chip_labels.append(label)
        self.remove_buttons.append(remove)
        return chip
