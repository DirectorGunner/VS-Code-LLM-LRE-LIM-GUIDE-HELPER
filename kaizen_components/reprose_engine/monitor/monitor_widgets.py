"""Small PySide6 widget helpers used only after the GUI entry point is invoked."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView
from PySide6.QtWidgets import QFrame
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QHeaderView
from PySide6.QtWidgets import QLabel
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtWidgets import QTreeWidget
from PySide6.QtWidgets import QTreeWidgetItem
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget

from .monitor_projection import DisplayRow


KEY_ROLE = int(Qt.ItemDataRole.UserRole)
DETAIL_ROLE = KEY_ROLE + 1
ATTENTION_ROLE = KEY_ROLE + 2


def label(text: str, name: str = "", *, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    widget.setWordWrap(wrap)
    return widget


def set_label(widget: QLabel, text: str) -> None:
    widget.setText(text)
    widget.setToolTip(text)


def card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(6)
    return frame, layout


def row(*widgets: QWidget) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for widget in widgets:
        layout.addWidget(widget)
    return holder


def tree(
    columns: Sequence[tuple[str, int, bool]], *, accessible_name: str
) -> QTreeWidget:
    widget = QTreeWidget()
    widget.setAccessibleName(accessible_name)
    widget.setHeaderLabels([heading for heading, _width, _stretch in columns])
    widget.setRootIsDecorated(False)
    widget.setUniformRowHeights(True)
    widget.setAlternatingRowColors(False)
    widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    widget.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    widget.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    header = widget.header()
    header.setStretchLastSection(False)
    for index, (_heading, width, stretch) in enumerate(columns):
        widget.setColumnWidth(index, width)
        mode = QHeaderView.ResizeMode.Stretch if stretch else QHeaderView.ResizeMode.Interactive
        header.setSectionResizeMode(index, mode)
    return widget


def _top_items(widget: QTreeWidget) -> list[QTreeWidgetItem]:
    """The widget's top-level items; every index below topLevelItemCount names one."""

    items = [widget.topLevelItem(index) for index in range(widget.topLevelItemCount())]
    return [item for item in items if item is not None]


def _current_rows(widget: QTreeWidget) -> tuple[tuple[Any, ...], ...]:
    rows = []
    for item in _top_items(widget):
        rows.append(
            (
                item.data(0, KEY_ROLE),
                tuple(item.text(column) for column in range(widget.columnCount())),
                item.data(0, DETAIL_ROLE),
                item.data(0, ATTENTION_ROLE),
            )
        )
    return tuple(rows)


def sync_rows(widget: QTreeWidget, rows: Sequence[DisplayRow]) -> bool:
    """Update changed rows while preserving selection and scroll context."""

    desired = tuple((row.key, row.cells, row.detail, row.attention) for row in rows)
    if _current_rows(widget) == desired:
        return False
    selected = {
        item.data(0, KEY_ROLE)
        for item in widget.selectedItems()
        if item.data(0, KEY_ROLE) is not None
    }
    vertical = widget.verticalScrollBar()
    horizontal = widget.horizontalScrollBar()
    followed_bottom = widget.topLevelItemCount() > 0 and vertical.value() >= vertical.maximum()
    anchor_item = widget.itemAt(0, 0)
    anchor_key = anchor_item.data(0, KEY_ROLE) if anchor_item is not None else None
    anchor_offset = widget.visualItemRect(anchor_item).top() if anchor_item is not None else 0
    old_vertical, old_horizontal = vertical.value(), horizontal.value()
    widget.setUpdatesEnabled(False)
    try:
        widget.clear()
        for row_value in rows:
            item = QTreeWidgetItem(list(row_value.cells))
            item.setData(0, KEY_ROLE, row_value.key)
            item.setData(0, DETAIL_ROLE, row_value.detail)
            item.setData(0, ATTENTION_ROLE, row_value.attention)
            if row_value.attention:
                item.setData(
                    0,
                    Qt.ItemDataRole.AccessibleDescriptionRole,
                    "Attention required",
                )
            for column, value in enumerate(row_value.cells):
                item.setToolTip(column, value)
                if row_value.attention:
                    emphasis = item.font(column)
                    emphasis.setBold(True)
                    item.setFont(column, emphasis)
            widget.addTopLevelItem(item)
            item.setSelected(row_value.key in selected)
    finally:
        widget.setUpdatesEnabled(True)
    if followed_bottom:
        vertical.setValue(vertical.maximum())
    elif anchor_key is not None:
        replacement = next(
            (
                item
                for item in _top_items(widget)
                if item.data(0, KEY_ROLE) == anchor_key
            ),
            None,
        )
        if replacement is not None:
            widget.scrollToItem(
                replacement,
                QAbstractItemView.ScrollHint.PositionAtTop,
            )
            vertical.setValue(
                vertical.value()
                + widget.visualItemRect(replacement).top()
                - anchor_offset
            )
        else:
            vertical.setValue(min(old_vertical, vertical.maximum()))
    else:
        vertical.setValue(min(old_vertical, vertical.maximum()))
    horizontal.setValue(min(old_horizontal, horizontal.maximum()))
    return True


def sync_plain_text(
    widget: QPlainTextEdit, text: str, *, follow_tail: bool = False
) -> bool:
    """Replace changed text without yanking a reader away from an older position."""

    if widget.toPlainText() == text:
        return False
    scrollbar = widget.verticalScrollBar()
    followed_bottom = (
        (follow_tail and not widget.toPlainText())
        or (bool(widget.toPlainText()) and scrollbar.value() >= scrollbar.maximum())
    )
    old_scroll = scrollbar.value()
    cursor = widget.textCursor()
    position, anchor = cursor.position(), cursor.anchor()
    widget.setPlainText(text)
    document_end = max(0, widget.document().characterCount() - 1)
    cursor.setPosition(min(anchor, document_end))
    cursor.setPosition(
        min(position, document_end),
        cursor.MoveMode.KeepAnchor,
    )
    widget.setTextCursor(cursor)
    scrollbar.setValue(scrollbar.maximum() if followed_bottom else min(old_scroll, scrollbar.maximum()))
    return True


def selected_detail(widget: QTreeWidget) -> str:
    items = widget.selectedItems()
    return str(items[0].data(0, DETAIL_ROLE) or "") if items else ""


__all__ = (
    "card",
    "label",
    "row",
    "selected_detail",
    "set_label",
    "sync_plain_text",
    "sync_rows",
    "tree",
)
