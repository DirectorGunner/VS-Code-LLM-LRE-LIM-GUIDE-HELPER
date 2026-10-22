"""The strip above the panes: which database is open, how it was opened, its size and journal, and the jump button.

The name sits with the read-only badge and the engine badge; the path takes its own line, elided in the middle with
the whole path on the tooltip; the facts row pairs a muted caption with a monospace value for the engine and version,
the file size, the journal mode, and the table count. Jump to… sits to the right and the palette opens over it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..paths import shown_path
from .elided_label import ElidedLabel
from .explorer_text import text
from .read_contract import DatabaseSession

KILOBYTE = 1024.0
SIZE_KEYS = ("size.kilobytes", "size.megabytes", "size.gigabytes")
FACT_KEYS = ("header.engine", "header.size", "header.journal", "header.tables")
FACT_SPACING = 18


def size_text(size: int) -> str:
    """A file size with one decimal in the largest unit that keeps the number at one or above."""
    if size < KILOBYTE:
        return text("size.bytes", count=size)
    value, key = size / KILOBYTE, SIZE_KEYS[0]
    for larger_key in SIZE_KEYS[1:]:
        if value < KILOBYTE:
            break
        value, key = value / KILOBYTE, larger_key
    return text(key, value=f"{value:.1f}")


class HeaderStrip(QFrame):
    jump_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "header")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.name_label = QLabel(text("header.no_database"))
        self.name_label.setProperty("role", "title")
        self.badge = QLabel(text("header.readonly_badge"))
        self.badge.setProperty("role", "badge")
        self.badge.setToolTip(text("header.readonly_tooltip"))
        self.badge.hide()
        self.engine_badge = QLabel("")
        self.engine_badge.setProperty("role", "badge-muted")
        self.engine_badge.hide()
        self.path_label = ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.path_label.setProperty("role", "muted")
        self.jump_button = _button("action.jump", "action.jump_tooltip")
        self.facts: dict[str, QLabel] = {}
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.name_label)
        top.addWidget(self.badge)
        top.addWidget(self.engine_badge)
        top.addStretch(1)
        top.addWidget(self.jump_button)
        facts = QHBoxLayout()
        facts.setSpacing(6)
        for key in FACT_KEYS:
            caption = QLabel(text(key))
            caption.setProperty("role", "section")
            value = QLabel("")
            value.setProperty("role", "mono")
            facts.addWidget(caption)
            facts.addWidget(value)
            facts.addSpacing(FACT_SPACING)
            self.facts[key] = value
        facts.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addWidget(self.path_label)
        layout.addLayout(facts)
        self.jump_button.clicked.connect(self.jump_requested)

    def show_session(self, session: DatabaseSession, table_count: int) -> None:
        self.name_label.setText(session.path.name)
        self.path_label.set_full_text(shown_path(session.path))
        self.engine_badge.setText(text(f"engine.name.{session.engine}"))
        self.engine_badge.setToolTip(text(f"header.selected_by.{session.selected_by}"))
        self.engine_badge.show()
        engine = self.facts["header.engine"]
        engine.setText(text(f"header.engine.{session.engine}", version=session.engine_version))
        engine.setToolTip(text(f"header.selected_by.{session.selected_by}"))
        self.facts["header.size"].setText(size_text(session.file_size))
        self.facts["header.journal"].setText(session.journal_mode)
        self.facts["header.tables"].setText(text("header.tables_value", count=table_count))
        self.badge.show()

    def show_nothing(self) -> None:
        self.name_label.setText(text("header.no_database"))
        self.path_label.set_full_text("")
        for value in self.facts.values():
            value.setText("")
            value.setToolTip("")
        self.badge.hide()
        self.engine_badge.hide()


def _button(caption_key: str, tooltip_key: str) -> QPushButton:
    button = QPushButton(text(caption_key))
    button.setToolTip(text(tooltip_key))
    return button
