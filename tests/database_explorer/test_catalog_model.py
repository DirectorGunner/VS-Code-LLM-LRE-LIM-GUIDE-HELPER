"""Focused checks for the catalog tree model and its search proxy, offscreen: four groups carry their member counts,
every object sits under its group with a right-aligned muted row count and its whole name ahead of any detail on its
tooltip, entries answer their kind, name, and owning table, tables sharing a name prefix nest under a family node with
the member count and the summed rows while empty tables are muted, the search proxy keeps every ancestor of a match,
and a theme change recolours the muted cells."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kaizen_components.database_explorer import catalog_model, explorer_theme  # noqa: E402
from kaizen_components.database_explorer.catalog_model import (  # noqa: E402
    KIND_FAMILY, KIND_GROUP, CatalogFilterProxy, CatalogModel, entry_at, families, family_prefix,
)
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine  # noqa: E402
from kaizen_components.database_explorer.read_contract import Catalog, TableSummary  # noqa: E402
from tests.database_explorer.explorer_fixture import PAIR_ROWS, ROW_COUNT, build_sqlite_fixture, scratch_directory  # noqa: E402

FAMILY_TABLES = (
    ("plan", 12), ("plan_revision", 30), ("gotcha", 0), ("plan_task", 40), ("task_outcome", 7),
    ("task_revision", None), ("plan_checkpoint", 0), ("task_note", 1), ("solo", 3),
)


def names_under(model, index) -> list[str]:
    return [model.index(row, 0, index).data() for row in range(model.rowCount(index))]


def family_catalog() -> Catalog:
    return Catalog(tuple(TableSummary(name, "table", count, False, None) for name, count in FAMILY_TABLES), (), (), ())


class CatalogModelChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = scratch_directory(self)
        engine = SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db"))
        self.addCleanup(engine.close)
        self.catalog = engine.catalog()
        self.model = CatalogModel(explorer_theme.DARK)
        self.model.load(self.catalog)

    def test_groups_carry_their_members_and_counts(self):
        self.assertEqual([self.model.index(row, 0).data() for row in range(self.model.rowCount())],
                         ["Tables (3)", "Views (1)", "Indexes (1)", "Triggers (1)"])
        self.assertEqual(names_under(self.model, self.model.index(0, 0)), ["children", "pairs", "parents"])
        self.assertEqual(names_under(self.model, self.model.index(1, 0)), ["child_labels"])
        self.assertEqual(names_under(self.model, self.model.index(2, 0)), ["children_parent"])
        self.assertEqual(names_under(self.model, self.model.index(3, 0)), ["children_touch"])
        tables = self.model.index(0, 0)
        counts = [self.model.index(row, 1, tables).data() for row in range(3)]
        self.assertEqual(counts, [f"{ROW_COUNT:,}", str(len(PAIR_ROWS)), "3"])
        count_index = self.model.index(0, 1, tables)
        self.assertEqual(count_index.data(Qt.ItemDataRole.UserRole), ROW_COUNT)
        self.assertEqual(count_index.data(Qt.ItemDataRole.TextAlignmentRole) & int(Qt.AlignmentFlag.AlignRight),
                         int(Qt.AlignmentFlag.AlignRight))
        self.assertEqual(count_index.data(Qt.ItemDataRole.ForegroundRole).color().name(), explorer_theme.DARK.text_muted)
        self.assertIsNone(self.model.index(0, 0, tables).data(Qt.ItemDataRole.ForegroundRole))
        self.assertEqual(self.model.index(0, 1, self.model.index(2, 0)).data(), "")
        tooltips = [self.model.index(row, 0, tables).data(Qt.ItemDataRole.ToolTipRole) for row in range(3)]
        self.assertEqual(tooltips, ["children", "pairs\nWITHOUT ROWID table", "parents"])
        self.assertEqual([self.model.index(0, 0, self.model.index(group, 0)).data(Qt.ItemDataRole.ToolTipRole)
                          for group in (1, 2, 3)],
                         ["child_labels", "children_parent\nindex of children", "children_touch\ntrigger of children"])

    def test_entries_answer_kind_name_and_owning_table(self):
        tables, indexes = self.model.index(0, 0), self.model.index(2, 0)
        self.assertEqual(entry_at(self.model, self.model.index(0, 0, tables)), ("table", "children", "children"))
        self.assertEqual(entry_at(self.model, self.model.index(0, 1, tables)), ("table", "children", "children"))
        self.assertEqual(entry_at(self.model, self.model.index(0, 0, indexes)), ("index", "children_parent", "children"))
        self.assertEqual(entry_at(self.model, self.model.index(0, 0, self.model.index(1, 0))),
                         ("view", "child_labels", "child_labels"))
        self.assertEqual(entry_at(self.model, tables), (KIND_GROUP, "", ""))
        self.assertEqual(entry_at(self.model, self.model.index(9, 0)), (KIND_GROUP, "", ""))

    def test_tables_sharing_a_prefix_nest_under_a_family_with_sums_and_muted_empties(self):
        self.assertEqual((family_prefix("plan_task"), family_prefix("plan"), family_prefix("a_b_c")), ("plan", "", "a"))
        found = families(family_catalog().tables)
        self.assertEqual({prefix: [table.name for table in members] for prefix, members in found.items()},
                         {"plan": ["plan_revision", "plan_task", "plan_checkpoint"],
                          "task": ["task_outcome", "task_revision", "task_note"]})
        model = CatalogModel(explorer_theme.DARK)
        model.load(family_catalog())
        tables = model.index(0, 0)
        self.assertEqual(tables.data(), "Tables (9)")
        self.assertEqual(names_under(model, tables), ["plan", "plan_ (3 tables)", "gotcha", "task_ (3 tables)", "solo"])
        plan_family = model.index(1, 0, tables)
        self.assertEqual(names_under(model, plan_family), ["plan_revision", "plan_task", "plan_checkpoint"])
        self.assertEqual(model.index(1, 1, tables).data(), "70")
        self.assertEqual(model.index(3, 1, tables).data(), "8")
        self.assertEqual(entry_at(model, plan_family), (KIND_FAMILY, "plan", ""))
        self.assertEqual(plan_family.data(Qt.ItemDataRole.ToolTipRole), "3 tables whose names start with plan_")
        self.assertNotIn("…", plan_family.data() + plan_family.data(Qt.ItemDataRole.ToolTipRole))
        self.assertEqual(plan_family.data(Qt.ItemDataRole.ForegroundRole).color().name(), explorer_theme.DARK.text_muted)
        muted = model.index(2, 0, tables)
        self.assertEqual((muted.data(), muted.data(Qt.ItemDataRole.ForegroundRole).color().name()),
                         ("gotcha", explorer_theme.DARK.text_muted))
        self.assertIsNone(model.index(0, 0, tables).data(Qt.ItemDataRole.ForegroundRole))
        self.assertEqual(model.index(2, 0, plan_family).data(Qt.ItemDataRole.ForegroundRole).color().name(),
                         explorer_theme.DARK.text_muted)
        self.assertEqual(model.index(1, 1, model.index(3, 0, tables)).data(), "?")
        self.assertEqual(entry_at(model, model.index(0, 0, plan_family)), ("table", "plan_revision", "plan_revision"))
        self.assertEqual(names_under(model, plan_family),
                         [model.index(row, 0, plan_family).data(Qt.ItemDataRole.ToolTipRole) for row in range(3)])
        proxy = CatalogFilterProxy(model)
        proxy.set_search("checkpoint")
        self.assertEqual(proxy.rowCount(), 1)
        family = proxy.index(0, 0, proxy.index(0, 0))
        self.assertEqual((family.data(), names_under(proxy, family)), ("plan_ (3 tables)", ["plan_checkpoint"]))
        model.set_tokens(explorer_theme.LIGHT)
        self.assertEqual(model.index(2, 0, plan_family).data(Qt.ItemDataRole.ForegroundRole).color().name(),
                         explorer_theme.LIGHT.text_muted)
        self.assertEqual(plan_family.data(Qt.ItemDataRole.ForegroundRole).color().name(), explorer_theme.LIGHT.text_muted)
        self.assertIsNone(model.index(0, 0, tables).data(Qt.ItemDataRole.ForegroundRole))

    def test_search_keeps_groups_holding_a_match_at_any_level(self):
        proxy = CatalogFilterProxy(self.model)
        proxy.set_search("CHIL")
        visible = {proxy.index(row, 0).data(): names_under(proxy, proxy.index(row, 0)) for row in range(proxy.rowCount())}
        self.assertEqual(visible, {"Tables (3)": ["children"], "Views (1)": ["child_labels"],
                                   "Indexes (1)": ["children_parent"], "Triggers (1)": ["children_touch"]})
        proxy.set_search("pairs")
        self.assertEqual({proxy.index(row, 0).data(): names_under(proxy, proxy.index(row, 0))
                          for row in range(proxy.rowCount())}, {"Tables (3)": ["pairs"]})
        self.assertEqual(entry_at(proxy, proxy.index(0, 0, proxy.index(0, 0))), ("table", "pairs", "pairs"))
        proxy.set_search("")
        self.assertEqual(proxy.rowCount(), 4)
        proxy.set_search("nothing matches")
        self.assertEqual(proxy.rowCount(), 0)

    def test_reload_and_theme_change_recolour_without_duplicating(self):
        self.model.load(self.catalog)
        self.assertEqual(self.model.rowCount(), 4)
        self.model.set_tokens(explorer_theme.LIGHT)
        tables = self.model.index(0, 0)
        self.assertEqual(self.model.index(0, 1, tables).data(Qt.ItemDataRole.ForegroundRole).color().name(),
                         explorer_theme.LIGHT.text_muted)
        self.assertEqual(tables.data(Qt.ItemDataRole.ForegroundRole).color().name(), explorer_theme.LIGHT.text_muted)
        self.assertEqual(catalog_model.FAMILY_MIN_MEMBERS, 3)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.catalog_model",
        "kaizen_components.database_explorer.explorer_theme",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
