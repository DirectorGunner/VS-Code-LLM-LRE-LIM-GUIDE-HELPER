"""The grid delegate: the row under the cursor and the current row are tinted across every cell under the styles
the cells draw, an enumeration or boolean cell paints as a rounded chip tinted from the value's tone and capped in
height by the font size, and every other cell paints through the base delegate."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from .column_kinds import CHIP_KINDS, KIND_BOOLEAN, TONE_DANGER, TONE_NEUTRAL, TONE_SUCCESS, TONE_WARNING
from .explorer_theme import ThemeTokens
from .rows_model import KIND_ROLE, RAW_ROLE, TONE_ROLE

CHIP_MARGIN = 6
CHIP_PADDING = 8
CHIP_HEIGHT_MAX = 22
CHIP_INSET = 4
CHIP_RADIUS = 10.0
FILL_ALPHA = 0.18
BORDER_ALPHA = 0.55
ROW_TINT_ALPHA = 0.45
NO_ROW = -1


def chip_rect(cell: QRect, text_width: int, centred: bool, height_cap: int = CHIP_HEIGHT_MAX) -> QRect:
    """The chip rectangle inside one cell: the text plus padding wide, never wider than the cell, at most height_cap
    tall, centred for a boolean and left-aligned otherwise."""
    width = min(text_width + 2 * CHIP_PADDING, max(cell.width() - 2 * CHIP_MARGIN, 0))
    height = min(height_cap, max(cell.height() - 2 * CHIP_INSET, 0))
    left = cell.left() + (cell.width() - width) // 2 if centred else cell.left() + CHIP_MARGIN
    top = cell.top() + (cell.height() - height) // 2
    return QRect(left, top, width, height)


class KindDelegate(QStyledItemDelegate):
    def __init__(self, tokens: ThemeTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tokens = tokens
        self.hovered_row = NO_ROW
        self.current_row = NO_ROW

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.tokens = tokens

    def set_hovered_row(self, row: int) -> None:
        self.hovered_row = row

    def set_current_row(self, row: int) -> None:
        self.current_row = row

    def chip_height_cap(self) -> int:
        """The tallest chip at the current font size."""
        return self.tokens.scaled(CHIP_HEIGHT_MAX)

    def tone_colour(self, tone: str) -> QColor:
        """The token colour of one tone; a neutral tone takes the accent."""
        colours = {TONE_SUCCESS: self.tokens.success, TONE_WARNING: self.tokens.warning, TONE_DANGER: self.tokens.danger}
        return QColor(colours.get(tone, self.tokens.accent))

    def row_tint(self, row: int, selected: bool) -> QColor | None:
        """The tint under one row's cells: the selection colour softened for the current row, the hover colour for
        the row under the cursor, nothing for a selected cell, which the style tints itself."""
        if selected:
            return None
        if row == self.current_row:
            colour = QColor(self.tokens.selection)
            colour.setAlphaF(ROW_TINT_ALPHA)
            return colour
        if row == self.hovered_row:
            return QColor(self.tokens.hover)
        return None

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        tint = self.row_tint(index.row(), bool(option.state & QStyle.StateFlag.State_Selected))
        if tint is not None:
            painter.fillRect(option.rect, tint)
        kind = index.data(KIND_ROLE)
        if kind not in CHIP_KINDS or index.data(RAW_ROLE) is None:
            super().paint(painter, option, index)
            return
        shown = QStyleOptionViewItem(option)
        self.initStyleOption(shown, index)
        caption = shown.text
        shown.text = ""
        widget = shown.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, shown, painter, widget)
        tone = str(index.data(TONE_ROLE) or TONE_NEUTRAL)
        colour = self.tone_colour(tone)
        text_colour = colour if tone != TONE_NEUTRAL else QColor(self.tokens.text)
        if tone == TONE_NEUTRAL and kind == KIND_BOOLEAN:
            colour = QColor(self.tokens.text_muted)
            text_colour = QColor(self.tokens.text_muted)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setFont(shown.font)
        metrics = painter.fontMetrics()
        rect = chip_rect(shown.rect, metrics.horizontalAdvance(caption), kind == KIND_BOOLEAN, self.chip_height_cap())
        fill = QColor(colour)
        fill.setAlphaF(FILL_ALPHA)
        border = QColor(colour)
        border.setAlphaF(BORDER_ALPHA)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, CHIP_RADIUS, CHIP_RADIUS)
        painter.setPen(text_colour)
        elided = metrics.elidedText(caption, Qt.TextElideMode.ElideRight, max(rect.width() - CHIP_PADDING, 0))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), elided)
        painter.restore()
