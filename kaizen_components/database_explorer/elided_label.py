"""A label that elides its caption to the width it is given instead of forcing its pane wider, with the whole
caption on the tooltip."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLabel, QWidget

from .explorer_theme import scale

MIN_WIDTH = 48


class ElidedLabel(QLabel):
    def __init__(self, caption: str = "", mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mode = mode
        self.full_text = caption
        self.set_full_text(caption)

    def set_full_text(self, caption: str) -> None:
        self.full_text = caption
        self.setToolTip(caption)
        self._refresh()

    def minimumSizeHint(self) -> QSize:
        """The narrowest width grows with the label's font size."""
        return QSize(scale(MIN_WIDTH, self.font().pointSize()), super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.full_text) + 2, super().sizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        self.setText(self.fontMetrics().elidedText(self.full_text, self.mode, max(self.width() - 2, 0)))
