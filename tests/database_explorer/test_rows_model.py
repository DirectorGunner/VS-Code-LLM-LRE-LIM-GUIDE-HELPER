"""Focused checks for the grid model over the scratch fixtures, offscreen: fetchMore reaches the last row with no
duplicate key, sort and filter changes reset and refetch through the engine, cells show one bounded line with the
whole value on the tooltip, the inferred kinds drive display, alignment, font, tone, and the header tooltip, the
delegate paints chips into a grid grab, a view pages by offset, and a refused read is reported through the signal."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QModelIndex, QRect, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QTableView  # noqa: E402

from kaizen_components.database_explorer import column_kinds, explorer_theme, rows_model  # noqa: E402
from kaizen_components.database_explorer.column_kinds import (  # noqa: E402
    KIND_BOOLEAN, KIND_ENUMERATION, KIND_HASH, KIND_IDENTIFIER, KIND_JSON, KIND_NUMBER, KIND_TEXT, KIND_TIMESTAMP,
    TONE_DANGER, TONE_NEUTRAL, TONE_SUCCESS,
)
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.grid_delegate import KindDelegate, chip_rect  # noqa: E402
from kaizen_components.database_explorer.read_contract import FilterTerm, ReadRefusal  # noqa: E402
from kaizen_components.database_explorer.read_queries import FILTER_CONTAINS, FILTER_EQUALS  # noqa: E402
from kaizen_components.database_explorer.rows_model import (  # noqa: E402
    KIND_ROLE, RAW_ROLE, TONE_ROLE, RowsModel, display_text, tooltip_text,
)
from tests.database_explorer.explorer_fixture import (  # noqa: E402
    CHILD_COLUMNS, NULL_LABEL_EVERY, RECORD_COUNT, RECORD_STATES, ROW_COUNT, build_records_fixture,
    build_sqlite_fixture, child_rows, record_digest, scratch_directory,
)

RECORDS_COLUMN = {"id": 0, "content_hash": 2, "created_at": 3, "state": 5, "creator_kind": 6, "completed": 7,
                  "is_current": 8, "payload_json": 9, "byte_count": 13}


def fetch_everything(model: RowsModel) -> int:
    pages = 0
    while model.canFetchMore(QModelIndex()):
        model.fetchMore(QModelIndex())
        pages += 1
    return pages


class RowsModelChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        self.engine = SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db"))
        self.addCleanup(self.engine.close)
        self.model = RowsModel(self.engine, "children", explorer_theme.DARK, page_size=700)
        self.loaded: list[tuple[int, int]] = []
        self.refused: list[ReadRefusal] = []
        self.model.page_loaded.connect(lambda loaded, total: self.loaded.append((loaded, total)))
        self.model.read_refused.connect(self.refused.append)

    def records_model(self) -> RowsModel:
        engine = SqliteEngine.open(build_records_fixture(self.directory / "records.db"))
        self.addCleanup(engine.close)
        return RowsModel(engine, "records", explorer_theme.DARK, page_size=RECORD_COUNT)

    def test_fetch_more_reaches_the_last_row_with_no_duplicate_key(self):
        self.assertEqual((self.model.rowCount(), self.model.columnCount(), self.model.total_count),
                         (700, len(CHILD_COLUMNS), ROW_COUNT))
        self.assertTrue(self.model.canFetchMore(QModelIndex()))
        pages = fetch_everything(self.model)
        self.assertEqual((pages, self.model.rowCount(), self.model.loaded_count()), (7, ROW_COUNT, ROW_COUNT))
        keys = [self.model.key_at(row) for row in range(self.model.rowCount())]
        self.assertEqual([key[0] for key in keys], list(range(1, ROW_COUNT + 1)))
        self.assertEqual(len(set(keys)), ROW_COUNT)
        self.assertFalse(self.model.canFetchMore(QModelIndex()))
        self.assertEqual(self.loaded[-1], (ROW_COUNT, ROW_COUNT))
        self.assertEqual(self.model.row_values(0)["label"], "label 00001")
        self.assertTrue(self.model.uses_keyset_paging())

    def test_sort_and_filter_changes_reset_and_refetch(self):
        fetch_everything(self.model)
        self.model.sort(2, Qt.SortOrder.DescendingOrder)
        self.assertEqual((self.model.rowCount(), self.model.sort_column, self.model.sort_descending),
                         (700, "label", True))
        self.assertEqual(self.model.index(0, 2).data(), "label 04999")
        fetch_everything(self.model)
        labels = [self.model.row_values(row)["label"] for row in range(self.model.rowCount())]
        null_count = ROW_COUNT // NULL_LABEL_EVERY
        self.assertEqual((len(labels), labels[-null_count:]), (ROW_COUNT, [None] * null_count))
        self.assertEqual(labels[: ROW_COUNT - null_count], sorted(labels[: ROW_COUNT - null_count], reverse=True))
        self.model.set_filters((FilterTerm("parent_id", FILTER_EQUALS, 3),))
        expected = sum(1 for row in child_rows() if row[1] == 3)
        self.assertEqual((self.model.rowCount(), self.model.total_count), (700, expected))
        fetch_everything(self.model)
        self.assertEqual(self.model.rowCount(), expected)
        self.assertTrue(all(self.model.row_values(row)["parent_id"] == 3 for row in range(self.model.rowCount())))
        self.model.add_filter(FilterTerm("label", FILTER_CONTAINS, "0049"))
        self.assertEqual(len(self.model.filters), 2)
        self.assertLess(self.model.total_count, expected)
        self.model.remove_filter(FilterTerm("parent_id", FILTER_EQUALS, 3))
        self.assertEqual(self.model.filters, (FilterTerm("label", FILTER_CONTAINS, "0049"),))
        self.model.set_sort(None)
        self.assertEqual(self.model.index(0, 0).data(), "49")

    def test_cells_show_one_bounded_line_with_the_whole_value_on_the_tooltip(self):
        self.assertEqual(self.model.index(0, 2).data(), "label 00001")
        self.assertEqual(self.model.index(2, 4).data(Qt.ItemDataRole.ToolTipRole), '{"index": 3, "even": false}')
        self.assertEqual(self.model.index(2, 4).data(), "{…} 2 keys")
        null_row = NULL_LABEL_EVERY - 1
        self.assertEqual(self.model.index(null_row, 2).data(), "NULL")
        self.assertEqual(self.model.index(null_row, 2).data(Qt.ItemDataRole.ForegroundRole).color().name(),
                         explorer_theme.DARK.text_muted)
        self.assertIsNone(self.model.index(0, 2).data(Qt.ItemDataRole.ForegroundRole))
        self.assertEqual(self.model.index(0, 4).data(RAW_ROLE), None)
        long_value = "first line " + "x" * 300 + "\nsecond line"
        self.assertEqual(len(display_text(long_value)), column_kinds.DISPLAY_LENGTH)
        self.assertTrue(display_text(long_value).endswith(column_kinds.ELLIPSIS))
        self.assertEqual(display_text("a\nb"), "a")
        self.assertEqual(tooltip_text(long_value), long_value)
        self.assertEqual(display_text(b"\x00\x01"), "binary, 2 bytes")
        self.assertEqual(self.model.headerData(2, Qt.Orientation.Horizontal), "label")
        self.assertEqual(self.model.headerData(4, Qt.Orientation.Vertical), "5")

    def test_kinds_align_numbers_right_and_give_identifiers_the_monospace_font(self):
        right = int(Qt.AlignmentFlag.AlignRight)
        left = int(Qt.AlignmentFlag.AlignLeft)
        self.assertEqual([kind.kind for kind in self.model.kinds],
                         [KIND_IDENTIFIER, KIND_IDENTIFIER, KIND_TEXT, KIND_NUMBER, KIND_JSON])
        self.assertEqual(self.model.index(0, 0).data(Qt.ItemDataRole.TextAlignmentRole) & right, right)
        self.assertEqual(self.model.index(0, 3).data(Qt.ItemDataRole.TextAlignmentRole) & right, right)
        self.assertEqual(self.model.index(0, 2).data(Qt.ItemDataRole.TextAlignmentRole) & left, left)
        self.assertEqual(self.model.index(0, 0).data(Qt.ItemDataRole.FontRole).family(), explorer_theme.DARK.monospace_family)
        self.assertEqual(self.model.index(0, 1).data(Qt.ItemDataRole.FontRole).family(), explorer_theme.DARK.monospace_family)
        self.assertIsNone(self.model.index(0, 2).data(Qt.ItemDataRole.FontRole))
        self.assertEqual(self.model.index(0, 3).data(), "0.125")
        self.assertEqual(self.model.kind_at(9).kind, KIND_TEXT)
        self.model.set_tokens(explorer_theme.LIGHT)
        self.assertEqual(self.model.index(NULL_LABEL_EVERY - 1, 2).data(Qt.ItemDataRole.ForegroundRole).color().name(),
                         explorer_theme.LIGHT.text_muted)

    def test_records_kinds_drive_display_tone_font_and_header_tooltip(self):
        model = self.records_model()
        column = RECORDS_COLUMN
        self.assertEqual(model.rowCount(), RECORD_COUNT)
        self.assertEqual([model.kind_at(column[name]).kind for name in ("id", "content_hash", "created_at", "state",
                                                                          "completed", "payload_json", "byte_count")],
                         [KIND_IDENTIFIER, KIND_HASH, KIND_TIMESTAMP, KIND_ENUMERATION, KIND_BOOLEAN, KIND_JSON,
                          KIND_NUMBER])
        self.assertEqual(model.kind_at(column["state"]).choices, RECORD_STATES)
        first, second, third = (model.index(row, column["state"]) for row in range(3))
        self.assertEqual([index.data() for index in (first, second, third)], ["active", "completed", "failed"])
        self.assertEqual([index.data(TONE_ROLE) for index in (first, second, third)], [TONE_SUCCESS, TONE_SUCCESS, TONE_DANGER])
        self.assertEqual(first.data(KIND_ROLE), KIND_ENUMERATION)
        completed = model.index(0, column["completed"])
        self.assertEqual((completed.data(), completed.data(TONE_ROLE)), ("no", TONE_NEUTRAL))
        self.assertEqual(model.index(1, column["completed"]).data(), "yes")
        self.assertEqual(completed.data(Qt.ItemDataRole.TextAlignmentRole) & int(Qt.AlignmentFlag.AlignHCenter),
                         int(Qt.AlignmentFlag.AlignHCenter))
        digest = record_digest(1)
        hash_cell = model.index(0, column["content_hash"])
        self.assertEqual((hash_cell.data(), hash_cell.data(Qt.ItemDataRole.ToolTipRole)), (digest[:12] + "…", digest))
        self.assertEqual(hash_cell.data(Qt.ItemDataRole.ForegroundRole).color().name(), explorer_theme.DARK.text_muted)
        stamp = model.index(0, column["created_at"])
        self.assertEqual(stamp.data(), "2026-09-02 01:07:13 UTC")
        self.assertEqual(stamp.data(Qt.ItemDataRole.FontRole).family(), explorer_theme.DARK.monospace_family)
        count = model.index(0, column["byte_count"])
        self.assertEqual(count.data(), "1,024")
        self.assertEqual(count.data(Qt.ItemDataRole.TextAlignmentRole) & int(Qt.AlignmentFlag.AlignRight),
                         int(Qt.AlignmentFlag.AlignRight))
        self.assertEqual(model.index(0, column["payload_json"]).data(), "NULL")
        self.assertEqual(model.index(1, column["payload_json"]).data(), "{…} 3 keys")
        self.assertEqual(model.index(1, column["payload_json"]).data(TONE_ROLE), TONE_NEUTRAL)
        self.assertEqual(model.headerData(column["content_hash"], Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole),
                         "hash · TEXT")
        self.assertEqual(model.headerData(column["id"], Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole),
                         "identifier · TEXT")
        self.assertIsNone(model.headerData(0, Qt.Orientation.Vertical, Qt.ItemDataRole.ToolTipRole))

    def test_the_delegate_paints_chips_into_a_grid_grab(self):
        model = self.records_model()
        view = QTableView()
        view.setModel(model)
        delegate = KindDelegate(explorer_theme.DARK, view)
        view.setItemDelegate(delegate)
        view.resize(1600, 320)
        self.assertFalse(view.grab().isNull())
        delegate.set_tokens(explorer_theme.LIGHT)
        self.assertEqual(delegate.tone_colour(TONE_SUCCESS).name(), explorer_theme.LIGHT.success)
        self.assertEqual(delegate.tone_colour(TONE_NEUTRAL).name(), explorer_theme.LIGHT.accent)
        self.assertFalse(view.grab().isNull())
        cell = QRect(10, 10, 100, 28)
        chip = chip_rect(cell, 40, False)
        self.assertTrue(cell.contains(chip))
        self.assertEqual((chip.width(), chip.height(), chip.left()), (56, 20, 16))
        centred = chip_rect(QRect(0, 0, 100, 28), 20, True)
        self.assertEqual((centred.left(), centred.width()), (32, 36))
        clipped = chip_rect(QRect(0, 0, 60, 16), 200, False)
        self.assertEqual((clipped.width(), clipped.height()), (48, 8))
        view.deleteLater()

    def test_a_view_pages_by_offset_to_its_end(self):
        model = RowsModel(self.engine, "child_labels", explorer_theme.DARK, page_size=999)
        self.assertFalse(model.uses_keyset_paging())
        pages = fetch_everything(model)
        self.assertEqual((pages, model.rowCount(), model.total_count), (5, ROW_COUNT, ROW_COUNT))
        self.assertEqual(model.index(ROW_COUNT - 1, 0).data(), str(ROW_COUNT))

    def test_a_refused_read_is_reported_through_the_signal(self):
        self.model.set_sort("nope")
        self.assertEqual((self.model.rowCount(), len(self.refused)), (0, 1))
        self.assertEqual(self.refused[0].key, "refusal.unknown_column")
        self.assertIs(self.model.last_refusal, self.refused[0])
        self.assertFalse(self.model.canFetchMore(QModelIndex()))
        self.assertEqual([kind.kind for kind in self.model.kinds][:2], [KIND_IDENTIFIER, KIND_IDENTIFIER])
        self.model.set_sort(None)
        self.assertEqual((self.model.rowCount(), self.model.last_refusal), (700, None))
        self.engine.close()
        self.model.reload()
        self.assertEqual(self.refused[-1].key, "refusal.session_closed")
        self.assertEqual(rows_model.RAW_ROLE, Qt.ItemDataRole.UserRole + 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.rows_model",
        "kaizen_components.database_explorer.grid_delegate",
        "kaizen_components.database_explorer.column_kinds",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
