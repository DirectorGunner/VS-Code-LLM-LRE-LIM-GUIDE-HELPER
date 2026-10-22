"""Offscreen checks for the explorer window over the scratch fixture: the window builds with the header, catalog,
and dark stylesheet; opening a table creates one tab and a second open focuses it; selecting a row fills the
inspector; a reference entry opens a filtered tab; copies produce a raw cell, a JSON row, and a TSV block; the
right-click menu copies the value of the clicked cell; the empty and refused states show with a retry; the jump
palette lists tables, views, and columns; grid columns take their kind widths, fit their captions, and scroll per
pixel; the menu bar drives Open and Refresh from File and every setting from View, on the standard keys and with no
shortcut object of their own, while the header keeps only Jump to…; the View theme entry restyles every pane and
repaints; the largest font size doubles every scaled pixel size, narrows the catalog pane to leave the workspace the
width its controls need with every name on a tooltip and every count in view, and is written to the settings file
without the launch theme, while a failed save shows in the status bar; and closing the window closes every engine
session.

The catalog pane's own counts, widths, tooltips, chevrons, and context menu are checked in test_catalog_pane.py."""

from __future__ import annotations

import json
import os
import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QAction, QKeySequence, QPalette, QShortcut  # noqa: E402
from PySide6.QtWidgets import QAbstractItemView, QApplication, QPushButton  # noqa: E402

from kaizen_components import paths  # noqa: E402
from kaizen_components.database_explorer import explorer_theme  # noqa: E402
from kaizen_components.database_explorer.column_kinds import KIND_BOOLEAN  # noqa: E402
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.explorer_settings import DEFAULTS, ExplorerSettings, load  # noqa: E402
from kaizen_components.database_explorer.explorer_window import (  # noqa: E402
    ExplorerWindow, JUMP_SHORTCUT, WORKSPACE_FLOOR,
)
from kaizen_components.database_explorer.open_database_dialog import OpenDatabaseDialog  # noqa: E402
from kaizen_components.database_explorer.read_contract import ColumnInfo, FilterTerm, open_sessions  # noqa: E402
from kaizen_components.database_explorer.read_queries import FILTER_EQUALS  # noqa: E402
from kaizen_components.database_explorer.schema_pane import constraints_text  # noqa: E402
from kaizen_components.database_explorer.table_tab import COLUMN_WIDTH_MAX, COLUMN_WIDTH_MIN, KIND_WIDTHS  # noqa: E402
from tests.database_explorer.explorer_fixture import (  # noqa: E402
    assert_counts_in_view, build_records_fixture, build_sqlite_fixture, counted_rows, scratch_directory,
)

JUMP_ENTRIES = 3 + 1 + 5 + 3 + 3 + 2
CHILDREN_OF_PARENT_ONE = 1666
FLAG_COLUMN = "is_enabled_for_lanes"
KIND_SIZED_COLUMNS = {"id": "identifier", "plan_id": "identifier", "payload_json": "json", "summary": "long_text",
                      "body": "long_text"}
CAPTION_SIZED_COLUMNS = ("completed", "byte_count")


def build_flags_table(path: Path) -> None:
    """One table whose boolean column carries a caption far wider than the boolean width."""
    connection = sqlite3.connect(str(path))
    try:
        with connection:
            connection.execute(f"CREATE TABLE flags({FLAG_COLUMN} INTEGER, note TEXT)")
            connection.execute("INSERT INTO flags VALUES (1, 'set')")
    finally:
        connection.close()


def shortcut_owners(window, key: QKeySequence) -> tuple[int, int]:
    """How many enabled actions and how many shortcut objects of the window answer one key sequence."""
    actions = [action for action in window.findChildren(QAction) if action.isEnabled() and key in action.shortcuts()]
    return len(actions), len([held for held in window.findChildren(QShortcut) if held.key() == key])


def checked_values(menu) -> tuple:
    """The value the checked entry of each View submenu stands for, in the order the menu builds them."""
    return tuple(value for actions in menu.choices.values() for value, action in actions.items() if action.isChecked())


def scaled_sizes(window: ExplorerWindow, tab) -> dict[str, int]:
    """Every pixel size the font size scales, read from the window, its schema pane, its inspector showing a record
    with JSON and long text, and one open tab."""
    header, inspector, schema = tab.grid.horizontalHeader(), window.inspector, window.schema_pane
    long_text = [widget for entry, widget in inspector.fields if entry.kind == "long_text"]
    return {
        **{name: header.sectionSize(tab.model.columns.index(name)) for name in KIND_SIZED_COLUMNS},
        "row height": tab.grid.verticalHeader().defaultSectionSize(), "chip cap": tab.delegate.chip_height_cap(),
        "default column": header.defaultSectionSize(), "minimum column": header.minimumSectionSize(),
        "skeleton width": tab.skeleton_bars[0].maximumWidth(), "skeleton height": tab.skeleton_bars[0].maximumHeight(),
        "filter value": tab.chips.value_edit.minimumWidth(), "indentation": window.catalog_pane.tree.indentation(),
        "palette width": window.jump_box.width(), "palette height": window.jump_box.height(),
        "json box": inspector.json_fields[0].tree.maximumHeight(), "text box": long_text[0].maximumHeight(),
        "ddl": schema.ddl.minimumHeight(), "schema column": schema.tables[0].min_column_width,
    }


class ExplorerWindowChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = build_sqlite_fixture(self.directory / "fixture.db")
        self.engine = SqliteEngine.open(self.path)
        self.window = ExplorerWindow()
        self.window.attach(self.engine)
        self.addCleanup(self.window.close)

    def test_window_builds_with_header_catalog_and_dark_stylesheet(self):
        window, header = self.window, self.window.header
        self.assertEqual(window.windowTitle(), "fixture.db - Kaizen database explorer")
        self.assertEqual((header.name_label.text(), header.path_label.full_text, header.path_label.toolTip()),
                         ("fixture.db", paths.shown_path(self.path), paths.shown_path(self.path)))
        self.assertEqual((header.engine_badge.text(), header.engine_badge.isVisibleTo(window)), ("SQLite", True))
        self.assertEqual(header.facts["header.size"].property("role"), "mono")
        self.assertTrue(header.facts["header.engine"].text().startswith("SQLite "))
        self.assertEqual(header.facts["header.tables"].text(), "3")
        self.assertRegex(header.facts["header.size"].text(), r"^\d+\.\d (KB|MB)$")
        self.assertTrue(header.badge.isVisibleTo(window))
        self.assertEqual(window.catalog_pane.model.rowCount(), 4)
        self.assertEqual(window.workspace.count(), 0)
        self.assertEqual(len(window.jump_box.entries), JUMP_ENTRIES)
        self.assertIn(explorer_theme.DARK.window, window.styleSheet())
        self.assertEqual(QApplication.palette().color(QPalette.ColorRole.Window).name(), explorer_theme.DARK.window)
        self.assertEqual(window.statusBar().currentMessage(), "Opened fixture.db with SQLite")

    def test_opening_a_table_creates_one_tab_and_a_second_open_focuses_it(self):
        window = self.window
        first = window.open_table("children")
        window.open_table("parents")
        self.assertEqual(window.workspace.count(), 2)
        self.assertIs(window.workspace.currentWidget(), window.find_tab("parents"))
        self.assertIs(window.open_table("children"), first)
        self.assertEqual((window.workspace.count(), window.workspace.currentWidget()), (2, first))
        self.assertEqual(window.workspace.tabText(0), "children (5,000)")
        self.assertEqual(first.summary_label.text(), "200 of 5,000 rows loaded · keyset paging")
        self.assertIs(first.stack.currentWidget(), first.grid)
        proxy = window.catalog_pane.proxy
        window.catalog_pane.activate(proxy.index(0, 0, proxy.index(1, 0)))
        self.assertEqual([window.workspace.tabText(position) for position in range(3)],
                         ["children (5,000)", "parents (3)", "child_labels (5,000)"])
        self.assertTrue(window.find_tab("child_labels").summary_label.text().endswith(" · offset paging"))
        window.catalog_pane.activate(proxy.index(0, 0, proxy.index(2, 0)))
        self.assertEqual((window.workspace.count(), window.workspace.currentWidget()), (3, first))
        self.assertIs(window.side.currentWidget(), window.schema_pane)
        self.assertEqual(window.schema_pane.title_label.full_text, "children schema")
        self.assertEqual(len(window.schema_pane.tables), 3)
        window.close_tab(2)
        self.assertEqual(window.workspace.count(), 2)

    def test_schema_pane_fits_its_width_and_names_kinds_and_targets(self):
        window, pane = self.window, self.window.schema_pane
        window.open_table("children")
        window.side.setCurrentWidget(pane)
        window.show()
        self.application.processEvents()
        margins = pane.body_layout.contentsMargins()
        widest = max(table.width() for table in pane.tables) + margins.left() + margins.right()
        self.assertEqual(pane.body.width(), max(pane.scroll_area.viewport().width(), widest))
        columns = pane.tables[0]
        self.assertEqual(columns.columnCount(), 5)
        self.assertEqual([columns.horizontalHeaderItem(column).text() for column in range(5)],
                         ["Name", "Type", "Kind", "Target", "Constraints"])
        rows = [[columns.item(row, column).text() for column in range(5)] for row in range(columns.rowCount())]
        self.assertEqual(rows[0], ["id", "INTEGER", "identifier", "", "PK 1"])
        self.assertEqual(rows[1], ["parent_id", "INTEGER", "identifier", "parents.id", "not null"])
        self.assertEqual(rows[3], ["amount", "REAL", "number", "", ""])
        self.assertEqual(rows[4][2], "JSON")
        for table in pane.tables:
            self.assertFalse(table.horizontalScrollBar().isVisible())
            self.assertLessEqual(sum(table.columnWidth(column) for column in range(table.columnCount())),
                                 table.viewport().width())
            self.assertGreater(table.height(), 0)
            self.assertLessEqual(table.width(), pane.body.width())
        triggers = pane.tables[2]
        self.assertTrue(triggers.item(0, 1).text().startswith("CREATE TRIGGER"))
        self.assertEqual(triggers.item(0, 1).toolTip(), triggers.item(0, 1).text())
        self.assertGreaterEqual(triggers.rowHeight(0), 2 * columns.rowHeight(0))
        self.assertEqual(pane.title_label.toolTip(), "children schema")
        self.assertIsNotNone(pane.highlighter)
        self.assertEqual(constraints_text(ColumnInfo(6, "is_current", "INTEGER", True, "1", 0)), "not null · default 1")
        self.assertEqual(constraints_text(ColumnInfo(0, "left_key", "TEXT", True, None, 2)), "PK 2 · not null")

    def test_selecting_a_row_fills_the_inspector_and_references_open_filtered_tabs(self):
        window, inspector = self.window, self.window.inspector
        children = window.open_table("children")
        children.grid.setCurrentIndex(children.model.index(2, 0))
        self.assertEqual([entry.name for entry, _ in inspector.fields], ["id", "parent_id", "label", "payload", "amount"])
        self.assertEqual([entry.kind for entry, _ in inspector.fields],
                         ["identifier", "identifier", "text", "json", "number"])
        self.assertEqual(inspector.groups, ["identity", "content", "numbers"])
        self.assertEqual(inspector.fields[3][1].text_box.toPlainText(), '{\n  "index": 3,\n  "even": false\n}')
        self.assertEqual(inspector.key_label.text(), "3")
        self.assertEqual([button.text() for button in inspector.reference_buttons], ["→ parents.id"])
        self.assertEqual(inspector.reference_counts[0].text(), "1 rows")
        self.assertIsNotNone(window.schema_pane.highlighter)
        inspector.reference_buttons[0].click()
        parents = window.find_tab("parents")
        self.assertIs(window.workspace.currentWidget(), parents)
        self.assertEqual(parents.model.filters, (FilterTerm("id", FILTER_EQUALS, 1),))
        self.assertEqual((parents.model.rowCount(), parents.model.total_count), (1, 1))
        self.assertEqual([label.text() for label in parents.chips.chip_labels], ["id = 1"])
        self.assertEqual(parents.chips.count_label.text(), "1 of 3 rows match")
        parents.grid.setCurrentIndex(parents.model.index(0, 0))
        self.assertEqual([button.text() for button in inspector.reference_buttons], ["children.parent_id = 1"])
        self.assertEqual(inspector.reference_counts[0].text(), f"{CHILDREN_OF_PARENT_ONE:,} rows")
        inspector.reference_buttons[0].click()
        self.assertIs(window.workspace.currentWidget(), children)
        self.assertEqual((children.model.filters, children.model.total_count),
                         ((FilterTerm("parent_id", FILTER_EQUALS, 1),), CHILDREN_OF_PARENT_ONE))
        parents.chips.remove_buttons[0].click()
        self.assertEqual((parents.model.filters, parents.model.rowCount(), parents.chips.count_label.text()), ((), 3, ""))

    def test_copy_actions_produce_raw_cell_json_row_and_tsv_block(self):
        tab = self.window.open_table("children")
        clipboard = QApplication.clipboard()
        tab.grid.setCurrentIndex(tab.model.index(0, 2))
        tab.copy_cell()
        self.assertEqual((clipboard.text(), self.window.statusBar().currentMessage()), ("label 00001", "Copied value"))
        tab.copy_row()
        self.assertEqual(json.loads(clipboard.text()),
                         {"id": 1, "parent_id": 2, "label": "label 00001", "amount": 0.125, "payload": None})
        selection = tab.grid.selectionModel()
        selection.clear()
        selection.select(QItemSelection(tab.model.index(0, 0), tab.model.index(1, 1)),
                         QItemSelectionModel.SelectionFlag.Select)
        tab.copy_cells()
        self.assertEqual((clipboard.text(), self.window.statusBar().currentMessage()), ("1\t2\n2\t3", "Copied 4 cells as TSV"))
        tab.grid.setCurrentIndex(tab.model.index(9, 2))
        tab.copy_cells()
        self.assertEqual(clipboard.text(), "")

    def test_right_click_menu_copies_the_value_of_the_clicked_cell(self):
        tab = self.window.open_table("children")
        tab.grid.setCurrentIndex(tab.model.index(0, 0))
        clicked = tab.model.index(2, 2)
        position = tab.grid.visualRect(clicked).center()
        menu = tab.context_menu_at(position)
        self.assertEqual(tab.grid.currentIndex(), clicked)
        self.assertEqual([action.text() for action in menu.actions()],
                         ["Copy value", "Copy row as JSON", "Copy selection as TSV"])
        menu.actions()[0].trigger()
        self.assertEqual((QApplication.clipboard().text(), self.window.statusBar().currentMessage()),
                         ("label 00003", "Copied value"))
        menu.deleteLater()
        parents = self.window.open_table("parents")
        current = parents.model.index(1, 1)
        parents.grid.setCurrentIndex(current)
        below_last_row = parents.grid.visualRect(parents.model.index(2, 0)).bottomLeft() + QPoint(0, 20)
        self.assertFalse(parents.grid.indexAt(below_last_row).isValid())
        blank = parents.context_menu_at(below_last_row)
        self.assertEqual(parents.grid.currentIndex(), current)
        blank.deleteLater()

    def test_empty_and_refused_states_show_with_retry(self):
        tab = self.window.open_table("pairs", filters=(FilterTerm("weight", FILTER_EQUALS, 99),))
        self.assertIs(tab.stack.currentWidget(), tab.empty_page)
        self.assertEqual(tab.empty_label.text(), "No rows match the active filters")
        self.assertEqual(tab.chips.count_label.text(), "0 of 6 rows match")
        tab.clear_filters()
        self.assertIs(tab.stack.currentWidget(), tab.grid)
        self.assertEqual((tab.model.rowCount(), tab.summary_label.text().split(" · ")[0]), (6, "6 rows"))
        tab.model.set_sort("nope")
        self.assertIs(tab.stack.currentWidget(), tab.error_page)
        self.assertEqual(tab.error_label.text(), "No column named nope in pairs.")
        self.assertEqual(tab.retry_button.text(), "Retry")
        tab.retry_button.click()
        self.assertIs(tab.stack.currentWidget(), tab.error_page)
        tab.model.set_sort(None)
        self.assertIs(tab.stack.currentWidget(), tab.grid)
        self.assertEqual(tab.model.rowCount(), 6)

    def test_jump_palette_lists_tables_views_and_columns_and_opens_the_target(self):
        jump = self.window.jump_box
        jump.set_search("chil")
        labels = [jump.list.item(row).text() for row in range(jump.list.count())]
        self.assertEqual(labels[:2], ["children  ·  table  ·  5,000 rows", "child_labels  ·  view  ·  5,000 rows"])
        self.assertEqual(len(labels), 2 + 5 + 2)
        self.assertIn("children.amount  ·  column of children  ·  number", labels)
        self.assertIn("children.parent_id  ·  column of children  ·  identifier", labels)
        jump.set_search("cdlb")
        subsequence = [jump.list.item(row).text() for row in range(jump.list.count())]
        self.assertEqual(subsequence[0], "child_labels  ·  view  ·  5,000 rows")
        self.assertEqual(subsequence[-1], "children.label  ·  column of children  ·  text")
        self.assertEqual(len(subsequence), 4)
        jump.set_search("label")
        self.assertEqual(jump.list.item(0).text(), "child_labels  ·  view  ·  5,000 rows")
        jump.set_search("children.lab")
        self.assertEqual(jump.list.count(), 1)
        jump.activate_current()
        tab = self.window.find_tab("children")
        self.assertIsNotNone(tab)
        self.assertEqual(tab.grid.currentIndex().column(), 2)
        jump.set_search("zzz")
        self.assertEqual((jump.list.count(), jump.empty_label.isVisibleTo(jump)), (0, True))
        dialog = OpenDatabaseDialog(self.window, self.path)
        self.assertEqual(dialog.selection(), (self.path, "auto"))
        dialog.engine_box.setCurrentIndex(2)
        self.assertEqual(dialog.selection()[1], "turso")
        self.assertTrue(dialog.accept_button.isEnabled())

    def test_footer_density_columns_menu_sort_caption_and_row_tints(self):
        window = self.window
        tab = window.open_table("parents")
        self.assertEqual(tab.empty_columns(), [2])
        self.assertEqual([action.text() for action in tab.columns_menu.actions()[:2]], ["Hide empty columns", "Show all"])
        tab.hide_empty_action.trigger()
        self.assertEqual([tab.grid.isColumnHidden(position) for position in range(3)], [False, False, True])
        self.assertFalse(tab.columns_menu.actions()[5].isChecked())
        tab.show_all_action.trigger()
        self.assertEqual([tab.grid.isColumnHidden(position) for position in range(3)], [False, False, False])
        self.assertTrue(tab.columns_menu.actions()[5].isChecked())
        self.assertTrue(tab.density_buttons["cozy"].isChecked())
        self.assertEqual(tab.grid.verticalHeader().defaultSectionSize(), 28)
        tab.density_buttons["compact"].click()
        self.assertEqual((tab.density, tab.grid.verticalHeader().defaultSectionSize()), ("compact", 22))
        tab.density_buttons["comfortable"].click()
        self.assertEqual((tab.density, tab.grid.verticalHeader().defaultSectionSize()), ("comfortable", 34))
        self.assertEqual([tab.density_buttons[name].isChecked() for name in ("compact", "cozy", "comfortable")],
                         [False, False, True])
        self.assertFalse(tab.grid.horizontalHeader().isSortIndicatorShown())
        tab.grid.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        self.assertEqual([tab.model.headerData(position, Qt.Orientation.Horizontal) for position in range(3)],
                         ["id", "name ▼", "note"])
        self.assertEqual(tab.model.row_values(0)["name"], "parent 3")
        tab.grid.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        self.assertEqual(tab.model.headerData(1, Qt.Orientation.Horizontal), "name ▲")
        tab.grid.setCurrentIndex(tab.model.index(1, 0))
        self.assertEqual(tab.delegate.current_row, 1)
        tab.grid.entered.emit(tab.model.index(2, 1))
        self.assertEqual(tab.delegate.hovered_row, 2)
        self.assertIsNone(tab.delegate.row_tint(1, True))
        self.assertLess(tab.delegate.row_tint(1, False).alphaF(), 1.0)
        self.assertEqual(tab.delegate.row_tint(2, False).name(), explorer_theme.DARK.hover)
        self.assertIsNone(tab.delegate.row_tint(0, False))
        tab.grid.hover_left.emit()
        self.assertEqual(tab.delegate.hovered_row, -1)
        window.show()
        self.assertFalse(tab.grid.grab().isNull())

    def test_grid_columns_take_kind_widths_fit_their_captions_and_scroll_per_pixel(self):
        path = build_records_fixture(self.directory / "records.db")
        build_flags_table(path)
        window = ExplorerWindow()
        self.addCleanup(window.close)
        window.attach(SqliteEngine.open(path))
        tab = window.open_table("records")
        self.assertEqual(tab.grid.horizontalScrollMode(), QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = tab.grid.horizontalHeader()
        widths = {name: header.sectionSize(position) for position, name in enumerate(tab.model.columns)}
        hints = {name: header.sectionSizeHint(position) for position, name in enumerate(tab.model.columns)}
        kinds = {name: tab.model.kind_at(position).kind for position, name in enumerate(tab.model.columns)}
        self.assertEqual({name: widths[name] for name in KIND_SIZED_COLUMNS},
                         {name: KIND_WIDTHS[kind] for name, kind in KIND_SIZED_COLUMNS.items()})
        self.assertEqual({name: kinds[name] for name in KIND_SIZED_COLUMNS}, KIND_SIZED_COLUMNS)
        for name in CAPTION_SIZED_COLUMNS:
            self.assertGreater(hints[name], KIND_WIDTHS[kinds[name]])
            self.assertEqual(widths[name], hints[name])
        for name in tab.model.columns:
            if kinds[name] in KIND_WIDTHS:
                self.assertEqual(widths[name], min(max(KIND_WIDTHS[kinds[name]], hints[name]), COLUMN_WIDTH_MAX))
            self.assertGreaterEqual(widths[name], max(min(hints[name], COLUMN_WIDTH_MAX), COLUMN_WIDTH_MIN))
            self.assertLessEqual(widths[name], COLUMN_WIDTH_MAX)
        state = tab.model.columns.index("state")
        tab.grid.sortByColumn(state, Qt.SortOrder.DescendingOrder)
        self.assertEqual(tab.model.headerData(state, Qt.Orientation.Horizontal), "state ▼")
        self.assertGreaterEqual(header.sectionSize(state), header.sectionSizeHint(state))
        flags = window.open_table("flags")
        flags_header = flags.grid.horizontalHeader()
        self.assertEqual(flags.model.kind_at(0).kind, KIND_BOOLEAN)
        self.assertGreater(flags_header.sectionSizeHint(0), KIND_WIDTHS[KIND_BOOLEAN])
        self.assertLess(flags_header.sectionSizeHint(0), COLUMN_WIDTH_MAX)
        self.assertEqual(flags_header.sectionSize(0), flags_header.sectionSizeHint(0))

    def test_menu_bar_drives_open_refresh_and_every_setting(self):
        settings_path = self.directory / "menu" / "explorer_settings.json"
        window = ExplorerWindow(DEFAULTS, settings_path)
        self.addCleanup(window.close)
        window.attach(SqliteEngine.open(self.path))
        menu = window.menu_bar
        self.assertEqual([action.text() for action in menu.actions()], ["&File", "&View"])
        self.assertEqual([action.text() for action in menu.file_menu.actions()],
                         ["&Open database…", "Open &recent", "&Refresh"])
        self.assertEqual([action.text() for action in menu.view_menu.actions()],
                         ["&Theme", "Font &size", "Font &weight"])
        self.assertEqual(list(menu.submenus), ["theme", "font_size", "font_weight"])
        self.assertEqual([submenu.title() for submenu in menu.submenus.values()],
                         ["&Theme", "Font &size", "Font &weight"])
        self.assertEqual([action.text() for action in menu.theme_actions.values()], ["Dark", "Light"])
        self.assertEqual([action.text() for action in menu.size_actions.values()],
                         [f"{size} pt" for size in explorer_theme.FONT_SIZES])
        self.assertEqual([action.text() for action in menu.weight_actions.values()],
                         ["Light", "Semilight", "Regular", "Semibold", "Bold"])
        self.assertEqual(checked_values(menu), ("dark", 10, "regular"))
        menu.theme_actions[explorer_theme.THEME_LIGHT].trigger()
        menu.size_actions[14].trigger()
        menu.weight_actions[explorer_theme.WEIGHT_SEMIBOLD].trigger()
        chosen = ExplorerSettings(explorer_theme.THEME_LIGHT, 14, explorer_theme.WEIGHT_SEMIBOLD)
        self.assertEqual((window.settings, checked_values(menu)), (chosen, ("light", 14, "semibold")))
        self.assertEqual((window.tokens.font_size_points, window.tokens.font_weight), (14, 600))
        self.assertIn(explorer_theme.LIGHT.window, window.styleSheet())
        self.assertEqual(window.statusBar().currentMessage(), "Font weight Semibold")
        self.assertEqual(load(settings_path), (chosen, ""))
        self.assertEqual([button.text() for button in window.header.findChildren(QPushButton)], ["Jump to…"])
        for standard in (QKeySequence.StandardKey.Open, QKeySequence.StandardKey.Refresh):
            self.assertEqual(shortcut_owners(window, QKeySequence(standard)), (1, 0), standard)
        self.assertEqual(shortcut_owners(window, QKeySequence(JUMP_SHORTCUT)), (0, 1))
        menu.refresh_action.trigger()
        self.assertEqual(window.statusBar().currentMessage(), "Refreshed fixture.db")

    def test_theme_menu_restyles_every_pane_and_repaints(self):
        window = self.window
        tab = window.open_table("children")
        tab.grid.setCurrentIndex(tab.model.index(2, 0))
        window.menu_bar.theme_actions[explorer_theme.THEME_LIGHT].trigger()
        self.assertEqual(window.settings, replace(DEFAULTS, theme=explorer_theme.THEME_LIGHT))
        self.assertIn(explorer_theme.LIGHT.window, window.styleSheet())
        self.assertNotIn(explorer_theme.DARK.window, window.styleSheet())
        self.assertEqual(QApplication.palette().color(QPalette.ColorRole.Window).name(), explorer_theme.LIGHT.window)
        self.assertEqual(checked_values(window.menu_bar), ("light", 10, "regular"))
        self.assertEqual((tab.model.tokens, window.inspector.tokens), (explorer_theme.LIGHT, explorer_theme.LIGHT))
        tables = window.catalog_pane.model.index(0, 0)
        self.assertEqual(window.catalog_pane.model.index(0, 1, tables).data(Qt.ItemDataRole.ForegroundRole).color().name(),
                         explorer_theme.LIGHT.text_muted)
        self.assertEqual(window.statusBar().currentMessage(), "Light theme")
        window.show()
        self.assertFalse(window.grab().isNull())
        window.menu_bar.theme_actions[explorer_theme.THEME_DARK].trigger()
        self.assertEqual((window.settings.theme, checked_values(window.menu_bar)), ("dark", ("dark", 10, "regular")))
        self.assertFalse(window.grab().isNull())

    def test_the_largest_font_doubles_scaled_sizes_keeps_the_catalog_in_view_and_is_remembered(self):
        path = build_records_fixture(build_sqlite_fixture(self.directory / "scaled.db"))
        settings_path = self.directory / "settings" / "explorer_settings.json"
        window = ExplorerWindow(replace(DEFAULTS, theme=explorer_theme.THEME_LIGHT), settings_path, DEFAULTS)
        self.addCleanup(window.close)
        window.attach(SqliteEngine.open(path))
        window.show()
        tab = window.open_table("records")
        tab.grid.setCurrentIndex(tab.model.index(3, 0))
        self.application.processEvents()
        before = scaled_sizes(window, tab)
        self.assertEqual({name: before[name] for name in KIND_SIZED_COLUMNS},
                         {name: KIND_WIDTHS[kind] for name, kind in KIND_SIZED_COLUMNS.items()})
        self.assertEqual(before["row height"], explorer_theme.LIGHT.density_cozy)
        window.apply_settings(replace(window.settings, font_size=explorer_theme.FONT_SIZE_MAX))
        self.application.processEvents()
        self.assertEqual(scaled_sizes(window, tab), {name: 2 * size for name, size in before.items()})
        self.assertEqual((window.settings, window.statusBar().currentMessage()),
                         (ExplorerSettings(explorer_theme.THEME_LIGHT, 20, "regular"), "Font size 20 pt"))
        pane = window.catalog_pane
        names = counted_rows(pane.proxy)
        self.assertEqual(len(names), 5)
        catalog_width, workspace_width, _side_width = window.splitter.sizes()
        self.assertEqual(catalog_width, pane.width())
        self.assertLess(catalog_width, pane.preferred_width())
        self.assertGreaterEqual(workspace_width, window.tokens.scaled(WORKSPACE_FLOOR))
        self.assertEqual([index.data(Qt.ItemDataRole.ToolTipRole).splitlines()[0] for index in names],
                         [index.data() for index in names])
        assert_counts_in_view(self, pane.tree, names)
        self.assertEqual(load(settings_path), (replace(DEFAULTS, font_size=20), ""))
        blocked = self.directory / "blocked"
        blocked.mkdir()
        failing = ExplorerWindow(DEFAULTS, blocked)
        self.addCleanup(failing.close)
        failing.apply_settings(replace(DEFAULTS, font_weight=explorer_theme.WEIGHT_BOLD))
        message = failing.statusBar().currentMessage()
        self.assertTrue(message.startswith(f"Font weight Bold · Settings not saved to {paths.shown_path(blocked)}: "),
                        message)
        self.assertEqual((failing.tokens.font_weight, list(blocked.iterdir()), list(self.directory.glob("*.tmp"))),
                         (700, [], []))

    def test_closing_the_window_closes_every_engine_session(self):
        window = self.window
        window.open_table("children")
        window.open_table("parents")
        self.assertIn(self.engine, open_sessions())
        self.assertTrue(window.close())
        self.assertNotIn(self.engine, open_sessions())
        self.assertTrue(self.engine.closed)
        self.assertEqual(window.workspace.count(), 0)
        self.assertEqual(window.header.name_label.text(), "No database open")
        self.assertFalse(window.header.badge.isVisibleTo(window))
        self.assertEqual(window.windowTitle(), "Kaizen database explorer")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.explorer_window",
        "kaizen_components.database_explorer.explorer_settings",
        "kaizen_components.database_explorer.explorer_theme",
        "kaizen_components.database_explorer.open_database_dialog",
        "kaizen_components.database_explorer.schema_pane",
        "kaizen_components.database_explorer.table_tab",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
