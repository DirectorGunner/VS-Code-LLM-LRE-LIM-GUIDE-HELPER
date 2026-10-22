"""Focused checks for the jump palette, offscreen: it opens wholly inside the window it belongs to and hangs from the
button that opens it. The palette is a window of its own rather than a widget of the explorer, so nothing clips it to
the frame, and hanging it from the left edge of a button that sits at the right of the header put most of it outside
the window and over whatever was behind."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.explorer_window import ExplorerWindow  # noqa: E402
from tests.database_explorer.explorer_fixture import build_sqlite_fixture, scratch_directory  # noqa: E402

WIDE_WINDOW = (1400, 900)
NARROW_WINDOW = (480, 420)


class JumpBoxPlacementChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        self.window = ExplorerWindow()
        self.addCleanup(self.window.close)
        self.window.attach(SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db")))

    def opened(self, size) -> tuple:
        """Open the palette over a window of one size and answer where it landed and where the window is."""
        self.window.resize(*size)
        self.window.show()
        self.application.processEvents()
        self.window.show_jump()
        self.application.processEvents()
        return self.window.jump_box.frameGeometry(), self.window.frameGeometry()

    def test_the_palette_opens_wholly_inside_the_window(self):
        for size in (WIDE_WINDOW, NARROW_WINDOW):
            with self.subTest(size=size):
                palette, frame = self.opened(size)
                self.assertTrue(frame.contains(palette), f"{palette} is not inside {frame}")

    def test_the_palette_hangs_under_the_button_that_opens_it(self):
        palette, _ = self.opened(WIDE_WINDOW)
        button = self.window.header.jump_button
        self.assertGreaterEqual(palette.top(), button.mapToGlobal(QPoint(0, button.height())).y())
        self.assertLessEqual(palette.right(), button.mapToGlobal(QPoint(button.width(), 0)).x())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": [
        "kaizen_components.database_explorer.engine_sqlite",
        "kaizen_components.database_explorer.explorer_window",
    ],
}


if __name__ == "__main__":
    unittest.main()
