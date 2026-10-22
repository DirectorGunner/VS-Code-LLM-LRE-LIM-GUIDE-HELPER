"""The window's menu bar: File opens a database, reopens a recent one, and rereads the open one, View chooses the
theme, the font size, and the font weight.

Each View submenu is one exclusive group of checkable entries, one per value, and the checked entry is the setting the
window holds. A chosen entry answers the whole settings record with that one value replaced, so a setting reaches the
window the same way whichever menu chose it. The File entries carry the standard Open and Refresh keys, and every menu
and submenu title carries a mnemonic.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Sequence

from PySide6.QtCore import Signal, SignalInstance
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QMenu, QMenuBar, QWidget

from ..paths import shown_path
from .explorer_settings import ExplorerSettings
from .explorer_text import text
from .explorer_theme import FONT_SIZES, FONT_WEIGHT_NAMES, THEME_NAMES

CHOICE_TITLES = {"theme": "menu.theme", "font_size": "menu.font_size", "font_weight": "menu.font_weight"}


def choice_captions() -> dict[str, dict[Any, str]]:
    """The caption of every value each setting can take, in the order the submenu lists them."""
    return {
        "theme": {name: text(f"action.theme_{name}") for name in THEME_NAMES},
        "font_size": {size: text("menu.font_size_entry", size=size) for size in FONT_SIZES},
        "font_weight": {name: text(f"font.weight.{name}") for name in FONT_WEIGHT_NAMES},
    }


class ExplorerMenuBar(QMenuBar):
    open_requested = Signal()
    recent_requested = Signal(object)
    refresh_requested = Signal()
    settings_requested = Signal(object)

    def __init__(self, settings: ExplorerSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.file_menu = self.addMenu(text("menu.file"))
        self.open_action = self._command("menu.open", QKeySequence.StandardKey.Open, self.open_requested)
        self.recent_menu = self.file_menu.addMenu(text("menu.open_recent"))
        self.recent_actions: list[QAction] = []
        self.show_recent(())
        self.refresh_action = self._command("menu.refresh", QKeySequence.StandardKey.Refresh, self.refresh_requested)
        self.view_menu = self.addMenu(text("menu.view"))
        self.submenus: dict[str, QMenu] = {}
        self.choices = {name: self._choices(name, captions) for name, captions in choice_captions().items()}
        self.theme_actions = self.choices["theme"]
        self.size_actions = self.choices["font_size"]
        self.weight_actions = self.choices["font_weight"]
        self.show_settings(settings)

    def show_recent(self, paths: Sequence[Path]) -> None:
        """Rebuild the Open recent entries, newest first, each carrying its path as data. With nothing remembered the
        submenu holds one disabled line saying so, because an empty submenu opens as a blank rectangle. The submenu is
        held here rather than asked of its action, because asking deletes the submenu and every entry in it."""
        self.recent_menu.clear()
        self.recent_actions = []
        if not paths:
            empty = self.recent_menu.addAction(text("menu.recent_empty"))
            empty.setEnabled(False)
            return
        for path in paths:
            # The entry shows the stored form; its data is the path itself, which the open needs whole and never shows.
            action = self.recent_menu.addAction(shown_path(path))
            action.setData(str(path))
            action.setToolTip(shown_path(path))
            action.triggered.connect(self._recent_chosen)
            self.recent_actions.append(action)

    def show_settings(self, settings: ExplorerSettings) -> None:
        """Check the entry each setting now holds; checking an entry raises no trigger, so showing never chooses."""
        self.settings = settings
        for name, actions in self.choices.items():
            actions[getattr(settings, name)].setChecked(True)

    def _command(self, caption_key: str, standard_key: QKeySequence.StandardKey, signal: SignalInstance) -> QAction:
        """One File entry on its standard key."""
        action = self.file_menu.addAction(text(caption_key))
        action.setShortcut(QKeySequence(standard_key))
        action.triggered.connect(signal)
        return action

    def _choices(self, name: str, captions: dict[Any, str]) -> dict[Any, QAction]:
        """One View submenu holding an exclusive group of checkable entries, each carrying the setting and the value it
        stands for. The submenu is held here because asking its action for it instead deletes the submenu and every
        entry in it, so this is the only way to reach one after it is built."""
        menu = self.view_menu.addMenu(text(CHOICE_TITLES[name]))
        self.submenus[name] = menu
        group = QActionGroup(menu)
        group.setExclusive(True)
        actions: dict[Any, QAction] = {}
        for value, caption in captions.items():
            action = menu.addAction(caption)
            action.setCheckable(True)
            action.setData((name, value))
            group.addAction(action)
            action.triggered.connect(self._chosen)
            actions[value] = action
        return actions

    def _chosen(self) -> None:
        """The chosen entry names its setting and value; the entry is read from the sender rather than captured in a
        closure, because a closure over this bar held by its own entry outlives the bar."""
        action = self.sender()
        assert isinstance(action, QAction)
        name, value = action.data()
        self.settings_requested.emit(replace(self.settings, **{name: value}))

    def _recent_chosen(self) -> None:
        """The chosen entry names the database it stands for; the path is read from the sender, never from a closure."""
        action = self.sender()
        assert isinstance(action, QAction)
        self.recent_requested.emit(Path(action.data()))
