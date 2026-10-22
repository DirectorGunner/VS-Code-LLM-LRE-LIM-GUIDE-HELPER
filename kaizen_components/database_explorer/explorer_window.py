"""The explorer main window: a menu bar whose File entries open and reread a database and whose View entries choose the
settings, a header strip naming the open database, a catalog pane that takes the width of its widest name and every
count after each catalog load, a tabbed table workspace, a side pane with the record inspector and the schema, a status
bar, keyboard shortcuts, and the settings, theme, font size, and font weight, that restyle the whole window and are
written to the settings file when the window has one. One engine session is open at a time and it closes with the
window."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QSplitter, QTabWidget, QVBoxLayout, QWidget

from .catalog_model import KIND_INDEX, KIND_TRIGGER
from .catalog_pane import CatalogPane
from .engine_selection import ENGINE_AUTO, open_database
from .explorer_recent import load_recent, recent_path, remember, save_recent
from .explorer_settings import DEFAULTS, SETTING_NAMES, ExplorerSettings, save
from .explorer_styles import stylesheet
from .explorer_text import refusal_text, text
from .explorer_theme import DENSITY_COZY, ThemeTokens
from .header_strip import HeaderStrip
from .inspector_pane import InspectorPane
from .jump_box import JumpBox
from .menu_bar import ExplorerMenuBar
from .open_database_dialog import OpenDatabaseDialog
from .read_contract import Catalog, FilterTerm, ReadEngine, ReadRefusal, TableSchema
from .read_queries import FILTER_EQUALS
from .record_projection import ReferenceIndex, control_database_pairs, project_row, references_for
from .rows_model import raw_text
from .schema_pane import SchemaPane
from .table_tab import TableTab

WINDOW_SIZE = (1440, 880)
SPLITTER_SIZES = (280, 800, 360)
WORKSPACE_FLOOR = 340
JUMP_SHORTCUT = "Ctrl+K"
EMPTY_CATALOG = Catalog((), (), (), ())


def palette_for(tokens: ThemeTokens) -> QPalette:
    """A palette from the tokens so native primitives such as the header sort arrow match the stylesheet."""
    role = QPalette.ColorRole
    palette = QPalette()
    for colour_role, colour in (
        (role.Window, tokens.window), (role.WindowText, tokens.text), (role.Base, tokens.input),
        (role.AlternateBase, tokens.panel), (role.Text, tokens.text), (role.Button, tokens.panel_raised),
        (role.ButtonText, tokens.text), (role.Highlight, tokens.selection), (role.HighlightedText, tokens.text),
        (role.ToolTipBase, tokens.panel_raised), (role.ToolTipText, tokens.text),
        (role.PlaceholderText, tokens.text_muted), (role.Link, tokens.accent), (role.Light, tokens.panel_raised),
        (role.Midlight, tokens.border_subtle), (role.Mid, tokens.border), (role.Dark, tokens.border),
        (role.Shadow, tokens.window),
    ):
        palette.setColor(colour_role, QColor(colour))
    for colour_role in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, colour_role, QColor(tokens.text_muted))
    return palette


def tab_caption(tab: TableTab) -> str:
    """The workspace tab caption: the table name with its unfiltered row count."""
    return text("tab.caption", table=tab.table, count=f"{tab.unfiltered_count:,}")


class ExplorerWindow(QMainWindow):
    def __init__(self, settings: ExplorerSettings = DEFAULTS, settings_path: Path | None = None,
                 saved_settings: ExplorerSettings | None = None, parent: QWidget | None = None) -> None:
        """The window shows settings; a change is merged into saved_settings, the file's values when a launch option
        replaced one of them, and written to settings_path when there is one."""
        super().__init__(parent)
        self.settings = settings
        self.settings_path = settings_path
        self.saved_settings = settings if saved_settings is None else saved_settings
        self.recent_path = None if settings_path is None else recent_path(settings_path)
        self.recent: tuple[Path, ...] = () if self.recent_path is None else load_recent(self.recent_path)
        self.tokens = settings.tokens()
        self.density = DENSITY_COZY
        self.engine: ReadEngine | None = None
        self.catalog: Catalog = EMPTY_CATALOG
        self.schemas: dict[str, TableSchema] = {}
        self.reference_index = ReferenceIndex(())
        self.header = HeaderStrip()
        self.catalog_pane = CatalogPane(self.tokens)
        self.workspace = QTabWidget()
        self.workspace.setTabsClosable(True)
        self.workspace.setMovable(True)
        self.workspace.setDocumentMode(True)
        self.inspector = InspectorPane(self.tokens)
        self.schema_pane = SchemaPane(self.tokens)
        self.side = QTabWidget()
        self.side.setDocumentMode(True)
        self.side.addTab(self.inspector, text("inspector.title"))
        self.side.addTab(self.schema_pane, text("tab.schema_title"))
        self.jump_box = JumpBox(self.tokens, self)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        for pane in (self.catalog_pane, self.workspace, self.side):
            self.splitter.addWidget(pane)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes(list(SPLITTER_SIZES))
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.splitter, 1)
        self.setCentralWidget(central)
        self.menu_bar = ExplorerMenuBar(settings, self)
        self.menu_bar.show_recent(self.recent)
        self.setMenuBar(self.menu_bar)
        self.statusBar().showMessage(text("status.ready"))
        self._connect()
        self._shortcuts()
        self.resize(*WINDOW_SIZE)
        self.setWindowTitle(text("window.title"))
        self._restyle()

    def attach(self, engine: ReadEngine) -> None:
        """Show one open engine session, replacing and closing any session shown before."""
        self.detach()
        self.engine = engine
        self.reload_catalog()
        self._show_session()
        self._remember(engine.path)
        self.status(text("status.opened", name=engine.path.name, engine=text(f"engine.name.{engine.engine_name}")))

    def detach(self) -> None:
        while self.workspace.count():
            self.close_tab(0)
        self.inspector.clear()
        self.schema_pane.clear()
        if self.engine is not None:
            self.engine.close()
            self.engine = None
        self.catalog, self.schemas, self.reference_index = EMPTY_CATALOG, {}, ReferenceIndex(())
        self.catalog_pane.load(EMPTY_CATALOG)
        self.jump_box.load(EMPTY_CATALOG, {})
        self.header.show_nothing()
        self.setWindowTitle(text("window.title"))

    def open_path(self, path: Path | str, preference: str = ENGINE_AUTO) -> bool:
        try:
            engine = open_database(Path(path), preference)
        except ReadRefusal as refusal:
            self._show_refusal(refusal)
            return False
        self.attach(engine)
        return True

    def reload_catalog(self, keep_place: bool = False) -> None:
        """Read the catalog again. A refresh keeps the reader's scroll position and every open group and family; a
        database being opened starts at the top with the groups open, because none of what was showing belongs to it."""
        assert self.engine is not None
        self.catalog = self.engine.catalog()
        if keep_place:
            self.catalog_pane.reload(self.catalog)
        else:
            self.catalog_pane.load(self.catalog)
        self.fit_catalog()
        self.schemas = {summary.name: self.engine.table_schema(summary.name)
                        for summary in self.catalog.tables + self.catalog.views}
        self.reference_index = ReferenceIndex.from_schemas(
            [self.schemas[summary.name] for summary in self.catalog.tables], control_database_pairs(self.engine.path))
        self.jump_box.load(self.catalog, self.schemas)

    def fit_catalog(self) -> None:
        """The catalog pane takes the width that shows its widest name and every count, never leaving the workspace
        below the floor its own controls need at the current font size, and never narrower than the width that keeps
        the Rows column whole; the workspace gives or takes the difference and the side pane keeps its width."""
        shared, side = self._splitter_room()
        width = max(min(self.catalog_pane.preferred_width(), shared - self.tokens.scaled(WORKSPACE_FLOOR)),
                    self.catalog_pane.minimum_width())
        self.splitter.setSizes([width, max(shared - width, 0), side])

    def refresh(self) -> None:
        if self.engine is None:
            return
        self.reload_catalog(keep_place=True)
        for position, tab in enumerate(self.tabs()):
            tab.refresh()
            self.workspace.setTabText(position, tab_caption(tab))
        self._show_session()
        self.status(text("status.refreshed", name=self.engine.path.name))

    def tabs(self) -> list[TableTab]:
        return [tab for position in range(self.workspace.count())
                if isinstance(tab := self.workspace.widget(position), TableTab)]

    def find_tab(self, name: str) -> TableTab | None:
        return next((tab for tab in self.tabs() if tab.table == name), None)

    def open_table(self, name: str, filters: Sequence[FilterTerm] = (), show_schema: bool = False) -> TableTab | None:
        """One tab per table: a second open focuses the tab, and filters given here replace its filters."""
        if self.engine is None:
            return None
        tab = self.find_tab(name)
        if tab is None:
            tab = TableTab(self.engine, name, self.tokens, self.density, tuple(filters))
            tab.row_selected.connect(self._tab_row_selected)
            tab.status_changed.connect(self.status)
            self.workspace.addTab(tab, tab_caption(tab))
            tab.size_columns()
        elif filters:
            tab.set_filters(tuple(filters))
        self.workspace.setCurrentWidget(tab)
        if show_schema:
            self.side.setCurrentWidget(self.schema_pane)
        return tab

    def close_tab(self, position: int) -> None:
        tab = self.workspace.widget(position)
        self.workspace.removeTab(position)
        if tab is not None:
            tab.deleteLater()

    def open_reference(self, table: str, column: str, value: object) -> None:
        self.open_table(table, filters=(FilterTerm(column, FILTER_EQUALS, value),))

    def apply_settings(self, settings: ExplorerSettings) -> None:
        """Restyle every pane for new settings and refit the catalog pane; with a settings path the changed values are
        merged into the saved settings and written. The status bar names each change and any save failure."""
        changed = [name for name in SETTING_NAMES if getattr(settings, name) != getattr(self.settings, name)]
        if not changed:
            return
        self.settings = settings
        self._restyle()
        self.fit_catalog()
        messages = [self._change_text(name) for name in changed]
        if self.settings_path is not None:
            self.saved_settings = replace(self.saved_settings, **{name: getattr(settings, name) for name in changed})
            reason = save(self.settings_path, self.saved_settings)
            if reason:
                messages.append(reason)
        self.status(text("status.join").join(messages))

    def _remember(self, path: Path) -> None:
        """Put one database at the head of the recent list and show it on the File menu, writing the list beside the
        settings file when the window has one. A list that cannot be written costs the reader nothing they can see, so
        it never reaches the status bar the way a refused setting does."""
        self.recent = remember(self.recent, path)
        self.menu_bar.show_recent(self.recent)
        if self.recent_path is not None:
            save_recent(self.recent_path, self.recent)

    def show_open_dialog(self) -> None:
        dialog = OpenDatabaseDialog(self, None if self.engine is None else self.engine.path, self.settings.font_size)
        if dialog.exec():
            path, preference = dialog.selection()
            self.open_path(path, preference)

    def show_jump(self) -> None:
        self.jump_box.open_at(self.header.jump_button)

    def focus_filter(self) -> None:
        tab = self.workspace.currentWidget()
        if isinstance(tab, TableTab):
            tab.focus_filter()

    def status(self, message: str) -> None:
        self.statusBar().showMessage(message)

    def closeEvent(self, event) -> None:
        self.detach()
        super().closeEvent(event)

    def _splitter_room(self) -> tuple[int, int]:
        """The width the catalog pane and the workspace share and the width of the side pane. A splitter not yet shown
        has no layout, so the starting sizes stand in for its current sizes, less the handles a laid-out splitter takes
        from them, so a setting given at startup lays the window out exactly as that setting switched into it."""
        if self.splitter.isVisible():
            sizes = self.splitter.sizes()
            return sizes[0] + sizes[1], sizes[2]
        self.splitter.ensurePolished()
        handles = (self.splitter.count() - 1) * self.splitter.handleWidth()
        return SPLITTER_SIZES[0] + SPLITTER_SIZES[1] - handles, SPLITTER_SIZES[2]

    def _restyle(self) -> None:
        """The palette first, so stylesheet-derived palettes take the new colours, then the stylesheet, then the tokens
        of every pane and tab."""
        self.tokens = self.settings.tokens()
        QApplication.setPalette(palette_for(self.tokens))
        self.setStyleSheet(stylesheet(self.tokens))
        self.catalog_pane.set_tokens(self.tokens)
        self.inspector.set_tokens(self.tokens)
        self.schema_pane.set_tokens(self.tokens)
        self.jump_box.set_tokens(self.tokens)
        for tab in self.tabs():
            tab.set_tokens(self.tokens)
        self.menu_bar.show_settings(self.settings)

    def _change_text(self, name: str) -> str:
        """The status wording for one changed setting."""
        if name == "theme":
            return text("status.theme", theme=text(f"action.theme_{self.settings.theme}"))
        if name == "font_size":
            return text("status.font_size", size=self.settings.font_size)
        return text("status.font_weight", weight=text(f"font.weight.{self.settings.font_weight}"))

    def _connect(self) -> None:
        self.menu_bar.open_requested.connect(self.show_open_dialog)
        self.menu_bar.recent_requested.connect(self.open_path)
        self.menu_bar.refresh_requested.connect(self.refresh)
        self.menu_bar.settings_requested.connect(self.apply_settings)
        self.header.jump_requested.connect(self.show_jump)
        self.catalog_pane.entry_activated.connect(self._open_entry)
        self.catalog_pane.status_changed.connect(self.status)
        self.workspace.tabCloseRequested.connect(self.close_tab)
        self.workspace.currentChanged.connect(self._tab_changed)
        self.inspector.reference_activated.connect(self.open_reference)
        self.inspector.status_changed.connect(self.status)
        self.jump_box.jump_activated.connect(self._jump)

    def _shortcuts(self) -> None:
        for sequence, slot in ((QKeySequence(JUMP_SHORTCUT), self.show_jump),
                               (QKeySequence(QKeySequence.StandardKey.Find), self.focus_filter)):
            shortcut = QShortcut(sequence, self)
            shortcut.activated.connect(slot)

    def _show_session(self) -> None:
        assert self.engine is not None
        session = self.engine.session()
        self.header.show_session(session, len(self.catalog.tables))
        self.setWindowTitle(text("window.title_with_database", name=session.path.name))

    def _show_refusal(self, refusal: ReadRefusal) -> None:
        message = refusal_text(refusal)
        self.status(message)
        QMessageBox.warning(self, text("state.error_title"), message)

    def _open_entry(self, kind: str, _name: str, table: str) -> None:
        self.open_table(table, show_schema=kind in (KIND_INDEX, KIND_TRIGGER))

    def _jump(self, table: str, column: str) -> None:
        tab = self.open_table(table)
        if tab is not None and column:
            tab.focus_column(column)

    def _tab_changed(self, position: int) -> None:
        tab = self.workspace.widget(position) if position >= 0 else None
        if not isinstance(tab, TableTab):
            self.inspector.clear()
            self.schema_pane.clear()
            return
        if tab.model.schema is not None:
            targets = {pair.from_column: text("schema.target", table=pair.to_table, column=pair.to_column)
                       for pair in self.reference_index.outgoing(tab.table)}
            self.schema_pane.show_schema(tab.model.schema, tab.model.kinds, targets)
        self._row_selected(tab, tab.current_row())

    def _tab_row_selected(self, row: int) -> None:
        """The emitting tab is read from the sender: a closure over the window held by its own tab's connection
        would keep the window alive until that tab's deferred deletion and destroy the window inside it."""
        tab = self.sender()
        if isinstance(tab, TableTab):
            self._row_selected(tab, row)

    def _row_selected(self, tab: TableTab, row: int) -> None:
        if tab is not self.workspace.currentWidget():
            return
        if self.engine is None or tab.model.schema is None or not 0 <= row < tab.model.rowCount():
            self.inspector.clear()
            return
        values = tab.model.row_values(row)
        entries = project_row(tab.model.columns, tab.model.rows[row], tab.model.kinds)
        references = references_for(self.engine, self.reference_index, tab.model.schema, values)
        self.inspector.show_row(tab.table, entries, references, self._key_text(tab, row, values))

    @staticmethod
    def _key_text(tab: TableTab, row: int, values: dict[str, object]) -> str:
        """The declared primary key values of the row, else the paging key the model holds for it."""
        assert tab.model.schema is not None
        primary = sorted((column for column in tab.model.schema.columns if column.primary_key_position),
                         key=lambda column: column.primary_key_position)
        key_values = [values[column.name] for column in primary] if primary else list(tab.model.key_at(row))
        return text("inspector.key_join").join(raw_text(value) for value in key_values)
