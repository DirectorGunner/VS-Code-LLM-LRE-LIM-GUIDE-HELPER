"""Focused checks for the schema side pane, offscreen: however narrow the pane becomes, every section column keeps a
readable minimum width and the pane scrolls sideways to whatever does not fit, so the last column is reachable instead
of clipped off the right edge. A pane wide enough for its columns scrolls nowhere and fills its width."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.explorer_settings import DEFAULTS  # noqa: E402
from kaizen_components.database_explorer.schema_pane import SchemaPane  # noqa: E402
from tests.database_explorer.explorer_fixture import build_sqlite_fixture, scratch_directory  # noqa: E402

WIDE = (520, 700)
NARROW = (200, 700)
WIDE_SLACK = 80
SETTLE_PASSES = 8


class SchemaPaneReachChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        engine = SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db"))
        self.addCleanup(engine.close)
        self.pane = SchemaPane(DEFAULTS.tokens())
        self.addCleanup(self.pane.deleteLater)
        self.pane.show_schema(engine.table_schema("children"))
        self.pane.resize(*WIDE)
        self.pane.show()
        self.settle()

    def settle(self) -> None:
        """Process events until no widget under the pane changes size. Watching only the tables calls the layout
        settled while the scroll area is still resolving, including its vertical scrollbar taking width and starting
        another fit, so the measurement lands mid-layout on a width nothing ends up holding."""
        previous = None
        for _ in range(SETTLE_PASSES):
            self.application.processEvents()
            current = [self.pane.size(), *(child.size() for child in self.pane.findChildren(QWidget))]
            if current == previous:
                return
            previous = current

    def widths(self, table) -> list[int]:
        return [table.columnWidth(column) for column in range(table.columnCount())]

    def roomy_width(self) -> int:
        """A pane width that leaves every section's columns above their minimums with room to spare, asked of the
        tables rather than written down, because what a heading needs follows the font and would make a fixed number
        a guess about font metrics rather than a statement about the pane."""
        margins = self.pane.body_layout.contentsMargins()
        widest = max(sum(table.column_minimums()) + 2 * table.frameWidth() for table in self.pane.tables)
        return widest + margins.left() + margins.right() + WIDE_SLACK

    def test_a_wide_pane_fills_its_width_and_scrolls_nowhere(self):
        self.pane.resize(self.roomy_width(), WIDE[1])
        self.settle()
        for table in self.pane.tables:
            with self.subTest(columns=table.columnCount()):
                widths = self.widths(table)
                self.assertTrue(all(width >= minimum
                                    for width, minimum in zip(widths, table.column_minimums())), widths)
                self.assertEqual(sum(widths), table.viewport().width())
        self.assertEqual(self.pane.scroll_area.horizontalScrollBar().maximum(), 0)

    def test_a_narrow_pane_keeps_every_column_readable_and_scrolls_to_the_last(self):
        self.pane.resize(*NARROW)
        self.settle()
        table = self.pane.tables[0]
        widths = self.widths(table)
        self.assertTrue(all(width >= table.min_column_width for width in widths), widths)
        self.assertGreater(sum(widths), self.pane.scroll_area.viewport().width())
        self.assertGreater(self.pane.scroll_area.horizontalScrollBar().maximum(), 0)
        self.assertLessEqual(sum(widths), table.viewport().width())

    def test_a_wrapped_row_is_tall_enough_for_the_text_the_cells_draw(self):
        """A cell draws its text inside the padding the style gives it, not across the whole column. The rows were
        measured across the whole column, so a trigger definition that wraps onto more lines in that narrower rect
        lost its last line off the bottom of its own row and read WHERE id = ... instead."""
        self.pane.resize(*NARROW)
        self.settle()
        for table in self.pane.tables:
            metrics = table.fontMetrics()
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    item = table.item(row, column)
                    drawn = max(1, table.columnWidth(column) - 2 * table.item_padding)
                    needed = metrics.boundingRect(QRect(0, 0, drawn, 0), Qt.TextFlag.TextWordWrap,
                                                  item.text()).height()
                    with self.subTest(columns=table.columnCount(), row=row, column=column):
                        self.assertGreaterEqual(table.rowHeight(row), needed, item.text())

    def test_every_section_keeps_its_columns_readable_when_the_pane_narrows(self):
        self.pane.resize(*NARROW)
        self.settle()
        self.assertTrue(self.pane.tables)
        for table in self.pane.tables:
            with self.subTest(columns=table.columnCount()):
                widths = self.widths(table)
                self.assertTrue(all(width >= table.min_column_width for width in widths), widths)
                self.assertLessEqual(sum(widths), table.viewport().width())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": [
        "kaizen_components.database_explorer.engine_sqlite",
        "kaizen_components.database_explorer.explorer_settings",
        "kaizen_components.database_explorer.schema_pane",
    ],
}


if __name__ == "__main__":
    unittest.main()
