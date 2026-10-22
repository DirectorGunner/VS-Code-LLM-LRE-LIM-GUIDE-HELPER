"""A layout that fills each line with the items that fit and wraps the rest onto the next line, so a row of controls
keeps every caption whole at every font size instead of squeezing them.

An item takes the width it asks for, never below its own minimum, and the width a line has left over is shared by the
stretches and the expanding items on it. A widget whose height is fixed sits in the middle of its line; every other
item takes the line's height. The layout answers a height for the width it is given, so a widget holding one grows
taller as its lines wrap."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy, QSpacerItem, QWidget

SPACING = 6
GROW_FLAG = 1


def wanted_width(item: QLayoutItem) -> int:
    """The width one item asks for: its hint, never below its own minimum."""
    return max(item.sizeHint().width(), item.minimumSize().width())


def given_width(item: QLayoutItem, limit: int) -> int:
    """The width one item takes on a line that wide: what it asks for, cut to the line wherever it can shrink, so an
    item that wraps its own contents wraps instead of running past the edge."""
    return max(min(wanted_width(item), limit), item.minimumSize().width())


def item_height(item: QLayoutItem, width: int) -> int:
    """The height one item needs at a width, asking items that wrap their own contents."""
    return item.heightForWidth(width) if item.hasHeightForWidth() else item.sizeHint().height()


def item_grows(item: QLayoutItem) -> bool:
    """Whether an item takes a share of the width its line has left over."""
    return bool(item.expandingDirections() & Qt.Orientation.Horizontal)


def fills_height(item: QLayoutItem) -> bool:
    """Whether an item takes its line's height; a widget of fixed height keeps its own and is centred."""
    widget = item.widget()
    return widget is None or bool(widget.sizePolicy().verticalPolicy().value & GROW_FLAG)


class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, spacing: int = SPACING) -> None:
        """A parent widget is told its height follows its width, so its own layout gives it room for every line."""
        super().__init__(parent)
        self.items: list[QLayoutItem] = []
        self.setSpacing(spacing)
        if parent is not None:
            policy = parent.sizePolicy()
            policy.setHeightForWidth(True)
            parent.setSizePolicy(policy)

    def add_stretch(self) -> None:
        """Space that pushes the items after it to the end of their line."""
        self.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))

    def add_space(self, width: int) -> None:
        """A fixed gap between two items."""
        self.addItem(QSpacerItem(width, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum))

    def insert_widget(self, position: int, widget: QWidget) -> None:
        """One widget at a position, for a row built in place such as a chip line."""
        self.addWidget(widget)
        self.items.insert(position, self.items.pop())

    def addItem(self, item: QLayoutItem) -> None:
        self.items.append(item)

    def count(self) -> int:
        return len(self.items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self.items[index] if 0 <= index < len(self.items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self.items.pop(index) if 0 <= index < len(self.items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self) -> QSize:
        """One line holding every item."""
        gaps = self.spacing() * max(len(self.items) - 1, 0)
        width = sum(wanted_width(item) for item in self.items) + gaps
        height = max((item.sizeHint().height() for item in self.items), default=0)
        margins = self.contentsMargins()
        return QSize(width + margins.left() + margins.right(), height + margins.top() + margins.bottom())

    def minimumSize(self) -> QSize:
        """The widest single item and the tallest, since every line holds at least one. The height the lines take at a
        width is answered by heightForWidth, so a narrow container grows taller rather than demanding that height of
        the window."""
        margins = self.contentsMargins()
        widest = max((item.minimumSize().width() for item in self.items), default=0)
        tallest = max((item.minimumSize().height() for item in self.items), default=0)
        return QSize(widest + margins.left() + margins.right(), tallest + margins.top() + margins.bottom())

    def lines(self, width: int) -> list[tuple[list[QLayoutItem], int]]:
        """The items grouped into the lines that fit a width, each with the width its items take."""
        spacing, found, line, taken = self.spacing(), [], [], 0
        for item in self.items:
            needed = given_width(item, width)
            if line and needed and taken + spacing + needed > width:
                found.append((line, taken))
                line, taken = [], 0
            taken += needed + (spacing if line else 0)
            line.append(item)
        if line:
            found.append((line, taken))
        return found

    def _place(self, rect: QRect, apply: bool) -> int:
        """Lay the items out inside a rectangle and answer the height they take; with apply they take their
        geometry."""
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        spacing, top = self.spacing(), rect.top() + margins.top()
        for position, (line, taken) in enumerate(found := self.lines(area.width())):
            growing = [item for item in line if item_grows(item)]
            share = max(area.width() - taken, 0) // len(growing) if growing else 0
            widths = [given_width(item, area.width()) + (share if item_grows(item) else 0) for item in line]
            height = max(item_height(item, width) for item, width in zip(line, widths))
            if apply:
                self._apply(line, widths, area.left(), top, height)
            top += height + (spacing if position < len(found) - 1 else 0)
        return top - rect.top() + margins.bottom()

    def _apply(self, line: list[QLayoutItem], widths: list[int], left: int, top: int, height: int) -> None:
        """Give one line's items their geometry."""
        for item, width in zip(line, widths):
            taken = height if fills_height(item) else item_height(item, width)
            item.setGeometry(QRect(QPoint(left, top + (height - taken) // 2), QSize(width, taken)))
            left += width + self.spacing()
