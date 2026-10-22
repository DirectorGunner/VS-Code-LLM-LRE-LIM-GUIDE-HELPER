"""Focused checks for the standard-library read engine over a scratch SQLite file: a missing or empty path refuses and no
file appears, session facts name the engine, the catalog groups every object with row counts, a table schema carries
columns, keys, indexes, and references, keyset paging walks every row once with sort and nulls, filters bind values as
data, unknown names refuse, and a write through the connection is refused with the file unchanged."""

from __future__ import annotations

import sqlite3
import unittest

from kaizen_components.database_explorer import read_contract
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine
from kaizen_components.database_explorer.read_contract import FilterTerm, PageRequest, ReadRefusal, ReferenceInfo
from kaizen_components.database_explorer.read_queries import FILTER_CONTAINS, FILTER_EQUALS
from tests.database_explorer.explorer_fixture import (
    CHILD_COLUMNS, NULL_LABEL_EVERY, PAIR_ROWS, ROW_COUNT, build_sqlite_fixture, child_rows, file_hash, scratch_directory,
)

CHILD_IDS = list(range(1, ROW_COUNT + 1))
NULL_LABEL_IDS = [index for index in CHILD_IDS if index % NULL_LABEL_EVERY == 0]
LABELLED_IDS = [index for index in CHILD_IDS if index % NULL_LABEL_EVERY]


def walk(engine, table: str, page_size: int, **options):
    """Every key over every page in order, the page count, and the last page."""
    keys, pages = [], 0
    request = PageRequest(table, page_size=page_size, **options)
    while True:
        page = engine.read_page(request)
        pages += 1
        keys.extend(page.keys)
        if page.exhausted or page.next_key is None:
            return keys, pages, page
        request = PageRequest(table, page_size=page_size, after_key=page.next_key, **options)


class SqliteEngineChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = build_sqlite_fixture(self.directory / "fixture.db")
        self.engine = SqliteEngine.open(self.path)
        self.addCleanup(self.engine.close)

    def test_missing_and_empty_paths_refuse_and_create_nothing(self):
        missing = self.directory / "absent.db"
        with self.assertRaises(ReadRefusal) as refused:
            SqliteEngine.open(missing)
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_MISSING_FILE)
        self.assertFalse(missing.exists())
        empty = self.directory / "empty.db"
        empty.touch()
        with self.assertRaises(ReadRefusal) as refused:
            SqliteEngine.open(empty)
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_EMPTY_FILE)
        self.assertEqual(sorted(candidate.name for candidate in self.directory.iterdir()), ["empty.db", "fixture.db"])

    def test_session_reports_engine_and_file_facts(self):
        session = self.engine.session()
        self.assertEqual((session.engine, session.engine_version, session.selected_by),
                         ("sqlite", sqlite3.sqlite_version, "default"))
        self.assertEqual(session.file_size, self.path.stat().st_size)
        self.assertEqual(session.page_size * session.page_count, session.file_size)
        self.assertEqual((session.journal_mode, session.read_only, session.path), ("delete", True, self.path))

    def test_catalog_groups_every_object_with_row_counts(self):
        catalog = self.engine.catalog()
        self.assertEqual([(table.name, table.row_count, table.without_rowid) for table in catalog.tables],
                         [("children", ROW_COUNT, False), ("pairs", len(PAIR_ROWS), True), ("parents", 3, False)])
        self.assertEqual([(view.name, view.row_count, view.kind) for view in catalog.views],
                         [("child_labels", ROW_COUNT, "view")])
        self.assertEqual([(index.name, index.table_name) for index in catalog.indexes],
                         [("children_parent", "children")])
        self.assertEqual([(trigger.name, trigger.table_name) for trigger in catalog.triggers],
                         [("children_touch", "children")])
        self.assertTrue(catalog.tables[0].sql.startswith("CREATE TABLE children"))

    def test_table_schema_lists_columns_keys_indexes_and_references(self):
        schema = self.engine.table_schema("children")
        self.assertEqual(tuple(column.name for column in schema.columns), CHILD_COLUMNS)
        self.assertEqual(schema.key_columns, ("rowid",))
        self.assertEqual([(column.declared_type, column.not_null, column.primary_key_position)
                          for column in schema.columns[:2]], [("INTEGER", False, 1), ("INTEGER", True, 0)])
        self.assertEqual([(index.name, index.columns, index.unique, index.origin) for index in schema.indexes],
                         [("children_parent", ("parent_id",), False, "c")])
        self.assertEqual(schema.references, (ReferenceInfo("children", "parent_id", "parents", "id"),))
        self.assertEqual([trigger.name for trigger in schema.triggers], ["children_touch"])
        self.assertEqual(schema.table.row_count, ROW_COUNT)
        pairs = self.engine.table_schema("pairs")
        self.assertTrue(pairs.table.without_rowid)
        self.assertEqual(pairs.key_columns, ("left_key", "right_key"))
        self.assertEqual([(index.name, index.origin, index.columns) for index in pairs.indexes],
                         [("sqlite_autoindex_pairs_1", "pk", ("left_key", "right_key"))])
        view = self.engine.table_schema("child_labels")
        self.assertEqual((view.table.kind, view.key_columns, tuple(column.name for column in view.columns)),
                         ("view", (), ("id", "label")))

    def test_pages_walk_every_row_once(self):
        keys, pages, last = walk(self.engine, "children", 700)
        self.assertEqual([key[0] for key in keys], CHILD_IDS)
        self.assertEqual((pages, last.exhausted, last.total_count), (8, True, ROW_COUNT))
        first = self.engine.read_page(PageRequest("children", page_size=3))
        self.assertEqual(first.columns, CHILD_COLUMNS)
        self.assertEqual(first.rows[0][:3], (1, 2, "label 00001"))
        self.assertEqual((first.keys, first.next_key, first.exhausted), (((1,), (2,), (3,)), (3,), False))

    def test_sorted_pages_place_nulls_first_ascending_and_last_descending(self):
        ascending, _, _ = walk(self.engine, "children", 500, sort_column="label")
        self.assertEqual([key[0] for key in ascending], NULL_LABEL_IDS + LABELLED_IDS)
        descending, _, _ = walk(self.engine, "children", 999, sort_column="label", sort_descending=True)
        self.assertEqual([key[0] for key in descending], LABELLED_IDS[::-1] + NULL_LABEL_IDS)
        tied, _, _ = walk(self.engine, "children", 700, sort_column="parent_id")
        self.assertEqual([key[0] for key in tied],
                         sorted(CHILD_IDS, key=lambda index: ((index % 3) + 1, index)))

    def test_composite_key_pages_walk_the_without_rowid_table(self):
        keys, pages, _ = walk(self.engine, "pairs", 4)
        self.assertEqual((keys, pages), ([(left, right) for left, right, _ in PAIR_ROWS], 2))
        page = self.engine.read_page(PageRequest("pairs", page_size=2, sort_column="weight", sort_descending=True))
        self.assertEqual((page.rows, page.next_key), ((("c", "2", 6), ("c", "1", 5)), (5, "c", "1")))
        following = self.engine.read_page(PageRequest("pairs", page_size=2, sort_column="weight",
                                                      sort_descending=True, after_key=page.next_key))
        self.assertEqual(following.rows, (("b", "2", 4), ("b", "1", 3)))

    def test_filters_bind_values_as_data(self):
        equals = self.engine.read_page(PageRequest("children", page_size=10,
                                                   filters=(FilterTerm("parent_id", FILTER_EQUALS, 2),)))
        self.assertEqual(equals.total_count, sum(1 for row in child_rows() if row[1] == 2))
        self.assertTrue(all(row[1] == 2 for row in equals.rows))
        term = "LABEL 0499"
        contains = self.engine.read_page(PageRequest("children", page_size=10,
                                                     filters=(FilterTerm("label", FILTER_CONTAINS, term),)))
        expected = [row[0] for row in child_rows() if row[2] and term.lower() in row[2]]
        self.assertEqual(([row[0] for row in contains.rows], contains.total_count), (expected, len(expected)))
        for operator, value in ((FILTER_EQUALS, "x' OR 1=1 --"), (FILTER_CONTAINS, "' OR '1'='1")):
            page = self.engine.read_page(PageRequest("children", filters=(FilterTerm("label", operator, value),)))
            self.assertEqual((page.total_count, page.rows), (0, ()))
        nulls = self.engine.read_page(PageRequest("children", filters=(FilterTerm("label", FILTER_EQUALS, None),)))
        self.assertEqual(nulls.total_count, len(NULL_LABEL_IDS))
        self.assertEqual(self.engine.count_rows("children", (FilterTerm("payload", FILTER_CONTAINS, '"even": true'),)),
                         sum(1 for row in child_rows() if row[4] and '"even": true' in row[4]))

    def test_unknown_names_and_bad_cursors_refuse(self):
        cases = (
            (lambda: self.engine.table_schema("nope"), read_contract.REFUSAL_UNKNOWN_TABLE),
            (lambda: self.engine.read_page(PageRequest("children; DROP TABLE parents")),
             read_contract.REFUSAL_UNKNOWN_TABLE),
            (lambda: self.engine.read_page(PageRequest("children", sort_column="nope")),
             read_contract.REFUSAL_UNKNOWN_COLUMN),
            (lambda: self.engine.read_page(PageRequest("children", filters=(FilterTerm("nope", FILTER_EQUALS, 1),))),
             read_contract.REFUSAL_UNKNOWN_COLUMN),
            (lambda: self.engine.count_rows("children", (FilterTerm("label", "between", 1),)),
             read_contract.REFUSAL_UNKNOWN_COLUMN),
            (lambda: self.engine.read_page(PageRequest("children", after_key=(1, 2))),
             read_contract.REFUSAL_INVALID_PAGE),
            (lambda: self.engine.read_page(PageRequest("child_labels", after_key=(1,))),
             read_contract.REFUSAL_INVALID_PAGE),
        )
        for call, key in cases:
            with self.assertRaises(ReadRefusal) as refused:
                call()
            self.assertEqual(refused.exception.key, key)
        self.assertEqual(self.engine.count_rows("parents"), 3)

    def test_write_through_the_connection_is_refused_and_the_file_is_unchanged(self):
        before = file_hash(self.path)
        with self.engine.connection() as connection:
            for statement in ("INSERT INTO parents(name) VALUES ('written')", "CREATE TABLE written(a)",
                              "DELETE FROM children"):
                with self.assertRaises(sqlite3.OperationalError):
                    connection.execute(statement)
        self.assertEqual(file_hash(self.path), before)
        self.assertEqual(self.engine.count_rows("parents"), 3)

    def test_page_size_is_bounded(self):
        widest = self.engine.read_page(PageRequest("children", page_size=100000))
        self.assertEqual(len(widest.rows), read_contract.PAGE_SIZE_LIMIT)
        self.assertEqual(len(self.engine.read_page(PageRequest("children", page_size=0)).rows), 1)

    def test_views_page_by_offset(self):
        first = self.engine.read_page(PageRequest("child_labels", page_size=3, sort_column="id"))
        self.assertEqual(([row[0] for row in first.rows], first.keys, first.next_key, first.next_offset),
                         ([1, 2, 3], ((), (), ()), None, 3))
        second = self.engine.read_page(PageRequest("child_labels", page_size=3, sort_column="id",
                                                   offset=first.next_offset))
        self.assertEqual(([row[0] for row in second.rows], second.total_count), ([4, 5, 6], ROW_COUNT))

    def test_close_unregisters_the_session_and_refuses_later_reads(self):
        self.assertIn(self.engine, read_contract.open_sessions())
        self.engine.close()
        self.assertNotIn(self.engine, read_contract.open_sessions())
        with self.assertRaises(ReadRefusal) as refused:
            self.engine.catalog()
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_SESSION_CLOSED)
        self.engine.close()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.engine_sqlite",
        "kaizen_components.database_explorer.read_queries",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
