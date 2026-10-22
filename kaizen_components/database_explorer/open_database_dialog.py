"""The Open database dialog: a path with a file picker and the engine choice, automatic, SQLite, or Turso."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .engine_selection import ENGINE_AUTO
from .explorer_text import text
from .explorer_theme import FONT_SIZE_DEFAULT, scale
from .read_contract import ENGINE_SQLITE, ENGINE_TURSO

ENGINE_KEYS = ((ENGINE_AUTO, "engine.auto"), (ENGINE_SQLITE, "engine.choice.sqlite"), (ENGINE_TURSO, "engine.choice.turso"))
DIALOG_WIDTH = 640


class OpenDatabaseDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, initial: Path | None = None,
                 font_size: int = FONT_SIZE_DEFAULT) -> None:
        super().__init__(parent)
        self.setWindowTitle(text("open.title"))
        self.setModal(True)
        self.path_edit = QLineEdit("" if initial is None else str(initial))
        self.path_edit.setPlaceholderText(text("open.path_placeholder"))
        self.browse_button = QPushButton(text("open.browse"))
        self.engine_box = QComboBox()
        for engine, key in ENGINE_KEYS:
            self.engine_box.addItem(text(key), engine)
        self.accept_button = QPushButton(text("open.accept"))
        self.accept_button.setProperty("accent", "true")
        self.accept_button.setDefault(True)
        self.cancel_button = QPushButton(text("open.cancel"))
        path_row = QWidget()
        path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_layout.addWidget(self.path_edit, 1)
        path_layout.addWidget(self.browse_button)
        form = QFormLayout()
        form.addRow(text("open.path"), path_row)
        form.addRow(text("open.engine"), self.engine_box)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.accept_button)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)
        self.setMinimumWidth(scale(DIALOG_WIDTH, font_size))
        self.browse_button.clicked.connect(self._browse)
        self.accept_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.path_edit.textChanged.connect(lambda value: self.accept_button.setEnabled(bool(value.strip())))
        self.accept_button.setEnabled(bool(self.path_edit.text().strip()))

    def selection(self) -> tuple[Path, str]:
        return Path(self.path_edit.text().strip()), self.engine_box.currentData()

    def _browse(self) -> None:
        start = str(Path(self.path_edit.text()).parent) if self.path_edit.text().strip() else ""
        chosen, _selected_filter = QFileDialog.getOpenFileName(self, text("open.title"), start, text("open.file_filter"))
        if chosen:
            self.path_edit.setText(chosen)
