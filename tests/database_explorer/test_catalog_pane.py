"""Focused checks for the catalog pane, offscreen.

The context menu: a right click on a table, view, index, or trigger answers a menu whose one entry copies that object's
own name to the clipboard and says which name went there, while a right click on a group heading, on a family heading,
or on empty space answers no menu at all. The menu is asked for and read rather than shown, so no window opens and the
check never waits on a popup.

The layout: every catalog count stays inside the pane, whose fitted width shows every name whole and whose narrowed
width elides names with the whole name on the tooltip, and a family's chevron turns when the family opens in both
themes. Those two need a window, because the splitter is what narrows the pane and the window is what carries a theme."""

from __future__ import annotations

import os
import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kaizen_components.database_explorer import explorer_theme  # noqa: E402
from kaizen_components.database_explorer.catalog_model import KIND_FAMILY, entry_at  # noqa: E402
from kaizen_components.database_explorer.catalog_pane import CatalogPane  # noqa: E402
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.explorer_settings import DEFAULTS  # noqa: E402
from kaizen_components.database_explorer.explorer_window import ExplorerWindow  # noqa: E402
from kaizen_components.database_explorer.read_contract import Catalog, TableSummary  # noqa: E402
from tests.database_explorer.explorer_fixture import (  # noqa: E402
    PAIR_ROWS, PARENT_COUNT, ROW_COUNT, assert_counts_in_view, build_sqlite_fixture, counted_rows, scratch_directory,
)

PANE_SIZE = (360, 700)
SHORT_WINDOW = (900, 320)
BELOW_LAST_ROW = 40
FAMILY_TABLES = (("plan_revision", 30), ("plan_task", 40), ("plan_checkpoint", 0), ("solo", 3))
FIXTURE_OBJECTS = ((0, "children"), (1, "child_labels"), (2, "children_parent"), (3, "children_touch"))
FAMILY_NAMES = ("plan_revision", "plan_task", "plan_checkpoint")


def family_catalog() -> Catalog:
    """Three tables sharing the plan prefix, so the catalog nests them under one family heading, beside one that is
    not in a family."""
    return Catalog(tuple(TableSummary(name, "table", count, False, None) for name, count in FAMILY_TABLES), (), (), ())


def build_family_tables(path: Path) -> Path:
    """A new file holding three tables that share the plan prefix, so the catalog nests them under one family."""
    connection = sqlite3.connect(str(path))
    try:
        with connection:
            for name in FAMILY_NAMES:
                connection.execute(f"CREATE TABLE {name}(id INTEGER PRIMARY KEY)")
    finally:
        connection.close()
    return path


def elided(tree, index) -> bool:
    """Whether the tree gives a name cell less width than its text needs."""
    return tree.visualRect(index).width() < tree.sizeHintForIndex(index).width()


def branch_image(tree, index) -> QImage:
    """The innermost indentation cell of one row, where the tree draws the row's chevron, grabbed from the viewport."""
    item = tree.visualRect(index)
    return tree.viewport().grab(QRect(item.left() - tree.indentation(), item.top(), tree.indentation(),
                                      item.height())).toImage()


def colour_distance(first: QColor, second: QColor) -> int:
    return abs(first.red() - second.red()) + abs(first.green() - second.green()) + abs(first.blue() - second.blue())


def muted_pixels(image: QImage, tokens: explorer_theme.ThemeTokens) -> int:
    """The pixels of an image nearer the muted text colour than the panel colour."""
    muted, panel = QColor(tokens.text_muted), QColor(tokens.panel)
    pixels = (QColor(image.pixel(x, y)) for y in range(image.height()) for x in range(image.width()))
    return sum(1 for pixel in pixels if colour_distance(pixel, muted) < colour_distance(pixel, panel))


class CatalogPaneMenuChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        engine = SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db"))
        self.addCleanup(engine.close)
        self.pane = CatalogPane(DEFAULTS.tokens())
        self.addCleanup(self.pane.deleteLater)
        self.pane.load(engine.catalog())
        self.pane.resize(*PANE_SIZE)
        self.pane.show()
        self.application.processEvents()
        self.messages: list[str] = []
        self.pane.status_changed.connect(self.messages.append)

    def centre_of(self, index) -> QPoint:
        return self.pane.tree.visualRect(index).center()

    def first_child_of_group(self, group_row: int) -> QPoint:
        """The centre of the first entry under one open group, in the tree's viewport."""
        proxy = self.pane.proxy
        return self.centre_of(proxy.index(0, 0, proxy.index(group_row, 0)))

    def copied_by_menu(self, position: QPoint) -> str:
        """Open the menu at one point, trigger its one entry, and answer what reached the clipboard."""
        menu = self.pane.context_menu_at(position)
        self.assertIsNotNone(menu)
        self.assertEqual([action.text() for action in menu.actions()], ["Copy name"])
        menu.actions()[0].trigger()
        menu.deleteLater()
        return QApplication.clipboard().text()

    def test_every_object_copies_its_own_name_and_says_so(self):
        for group_row, name in FIXTURE_OBJECTS:
            with self.subTest(name=name):
                self.assertEqual(self.copied_by_menu(self.first_child_of_group(group_row)), name)
                self.assertEqual(self.messages[-1], f"Copied {name}")
        self.assertEqual(len(self.messages), len(FIXTURE_OBJECTS))

    def test_a_group_heading_or_empty_space_answers_no_menu(self):
        proxy = self.pane.proxy
        self.assertIsNone(self.pane.context_menu_at(self.centre_of(proxy.index(0, 0))))
        below = self.centre_of(proxy.index(proxy.rowCount() - 1, 0)) + QPoint(0, BELOW_LAST_ROW)
        self.assertFalse(self.pane.tree.indexAt(below).isValid())
        self.assertIsNone(self.pane.context_menu_at(below))
        self.assertEqual(self.messages, [])

    def test_a_family_heading_answers_no_menu_while_its_members_do(self):
        self.pane.load(family_catalog())
        self.application.processEvents()
        proxy = self.pane.proxy
        family = proxy.index(0, 0, proxy.index(0, 0))
        self.assertEqual(family.data(), "plan_ (3 tables)")
        self.assertIsNone(self.pane.context_menu_at(self.centre_of(family)))
        self.pane.tree.expand(family)
        self.application.processEvents()
        self.assertEqual(self.copied_by_menu(self.centre_of(proxy.index(0, 0, family))), "plan_revision")
        self.assertEqual(self.messages, ["Copied plan_revision"])


class CatalogPaneLayoutChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        self.window = ExplorerWindow()
        self.window.attach(SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db")))
        self.addCleanup(self.window.close)

    def test_catalog_counts_stay_in_the_pane_and_names_show_whole_until_it_narrows(self):
        window, pane = self.window, self.window.catalog_pane
        tree, proxy = pane.tree, pane.proxy
        window.show()
        self.application.processEvents()
        names = counted_rows(proxy)
        self.assertEqual([index.data() for index in names], ["children", "pairs", "parents", "child_labels"])
        self.assertEqual([index.siblingAtColumn(1).data() for index in names],
                         [f"{ROW_COUNT:,}", str(len(PAIR_ROWS)), str(PARENT_COUNT), f"{ROW_COUNT:,}"])
        self.assertEqual(pane.width(), pane.preferred_width())
        self.assertEqual([index.data() for index in names if elided(tree, index)], [])
        assert_counts_in_view(self, tree, names)
        sizes = window.splitter.sizes()
        window.splitter.setSizes([0, sizes[0] + sizes[1], sizes[2]])
        self.application.processEvents()
        self.assertEqual(pane.width(), pane.minimumWidth())
        self.assertLess(pane.width(), pane.preferred_width())
        self.assertTrue([index for index in names if elided(tree, index)])
        self.assertEqual([index.data(Qt.ItemDataRole.ToolTipRole).splitlines()[0] for index in names],
                         [index.data() for index in names])
        assert_counts_in_view(self, tree, names)

    def test_refresh_keeps_the_open_families_and_the_scroll_position(self):
        """A refresh rebuilds every row, so it used to recollapse each family and jump back to the top, losing the
        reader's place. The open nodes and the scroll position have to survive it."""
        window = ExplorerWindow()
        self.addCleanup(window.close)
        window.attach(SqliteEngine.open(build_family_tables(self.directory / "refresh.db")))
        window.resize(*SHORT_WINDOW)
        window.show()
        self.application.processEvents()
        pane = window.catalog_pane
        tree, proxy = pane.tree, pane.proxy
        tree.expand(proxy.index(0, 0, proxy.index(0, 0)))
        tree.collapse(proxy.index(1, 0))
        self.application.processEvents()
        opened = pane.opened_paths()
        scrollbar = tree.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
        position = scrollbar.value()
        window.refresh()
        self.application.processEvents()
        self.assertEqual(pane.opened_paths(), opened)
        self.assertEqual(tree.verticalScrollBar().value(), position)
        self.assertTrue(tree.isExpanded(proxy.index(0, 0, proxy.index(0, 0))))
        self.assertFalse(tree.isExpanded(proxy.index(1, 0)))

    def test_catalog_family_chevron_turns_when_the_family_opens_in_both_themes(self):
        window = ExplorerWindow()
        self.addCleanup(window.close)
        window.attach(SqliteEngine.open(build_family_tables(self.directory / "family.db")))
        window.show()
        tree, proxy = window.catalog_pane.tree, window.catalog_pane.proxy
        family = proxy.index(0, 0, proxy.index(0, 0))
        self.assertEqual((entry_at(proxy, family)[0], family.data()), (KIND_FAMILY, "plan_ (3 tables)"))
        for theme in explorer_theme.THEME_NAMES:
            window.apply_settings(replace(window.settings, theme=theme))
            tokens = explorer_theme.tokens_for(theme)
            tree.collapse(family)
            self.application.processEvents()
            collapsed = branch_image(tree, family)
            tree.expand(family)
            self.application.processEvents()
            expanded = branch_image(tree, family)
            self.assertGreater(muted_pixels(collapsed, tokens), 0, theme)
            self.assertGreater(muted_pixels(expanded, tokens), 0, theme)
            self.assertNotEqual(collapsed, expanded, theme)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": [
        "kaizen_components.database_explorer.catalog_model",
        "kaizen_components.database_explorer.catalog_pane",
        "kaizen_components.database_explorer.engine_sqlite",
        "kaizen_components.database_explorer.explorer_settings",
        "kaizen_components.database_explorer.explorer_theme",
        "kaizen_components.database_explorer.explorer_window",
        "kaizen_components.database_explorer.read_contract",
    ],
}


if __name__ == "__main__":
    unittest.main()
