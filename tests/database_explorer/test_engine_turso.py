"""Focused checks for the Turso read engine over a scratch file built by pyturso: a missing path refuses before connect
and no file appears, session facts name the driver, the catalog and schema read, keyset paging walks every row once
with sort and nulls, filters bind values as data, a write through the connection is refused with the file unchanged,
no connection is held between operations, a standard-library WITHOUT ROWID table pages by its composite key, and the
column kinds inferred over the first page equal the SQLite engine's result."""

from __future__ import annotations

import importlib.metadata
import subprocess
import sys
import unittest
from pathlib import Path

import turso

from kaizen_components.database_explorer import read_contract
from kaizen_components.database_explorer.column_kinds import (
    KIND_IDENTIFIER, KIND_JSON, KIND_NUMBER, KIND_TEXT, infer_kinds,
)
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine
from kaizen_components.database_explorer.engine_turso import TursoEngine
from kaizen_components.database_explorer.read_contract import FilterTerm, PageRequest, ReadRefusal, ReferenceInfo
from kaizen_components.database_explorer.read_queries import FILTER_CONTAINS, FILTER_EQUALS
from tests.database_explorer.explorer_fixture import (
    CHILD_COLUMNS, NULL_LABEL_EVERY, PAIR_ROWS, ROW_COUNT, build_sqlite_fixture, build_turso_fixture, child_rows,
    scratch_directory, sidecar_sizes,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OTHER_PROCESS_READ = Path(__file__).with_name("other_process_read.py")
CHILD_IDS = list(range(1, ROW_COUNT + 1))
NULL_LABEL_IDS = [index for index in CHILD_IDS if index % NULL_LABEL_EVERY == 0]
LABELLED_IDS = [index for index in CHILD_IDS if index % NULL_LABEL_EVERY]


def walk(engine, table: str, page_size: int, **options):
    keys, pages = [], 0
    request = PageRequest(table, page_size=page_size, **options)
    while True:
        page = engine.read_page(request)
        pages += 1
        keys.extend(page.keys)
        if page.exhausted or page.next_key is None:
            return keys, pages, page
        request = PageRequest(table, page_size=page_size, after_key=page.next_key, **options)


class TursoEngineChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = build_turso_fixture(self.directory / "fixture.db")
        self.engine = TursoEngine.open(self.path)
        self.addCleanup(self.engine.close)

    def other_process_read(self) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OTHER_PROCESS_READ), str(self.path)], cwd=str(REPO_ROOT),
                              capture_output=True, text=True, timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def test_missing_path_refuses_before_connect_and_creates_nothing(self):
        missing = self.directory / "absent.db"
        with self.assertRaises(ReadRefusal) as refused:
            TursoEngine.open(missing)
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_MISSING_FILE)
        self.assertEqual(sorted(candidate.name for candidate in self.directory.glob("absent*")), [])

    def test_vanished_file_refuses_instead_of_being_recreated(self):
        vanishing = build_turso_fixture(self.directory / "vanishing.db")
        engine = TursoEngine.open(vanishing)
        self.addCleanup(engine.close)
        self.assertEqual(engine.count_rows("parents"), 3)
        for candidate in list(self.directory.glob("vanishing.db*")):
            candidate.unlink()
        with self.assertRaises(ReadRefusal) as refused:
            engine.catalog()
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_MISSING_FILE)
        self.assertEqual(sorted(candidate.name for candidate in self.directory.glob("vanishing*")), [])

    def test_session_reports_the_driver_and_file_facts(self):
        session = self.engine.session()
        self.assertEqual((session.engine, session.engine_version, session.selected_by),
                         ("turso", importlib.metadata.version("pyturso"), "default"))
        self.assertEqual((session.file_size, session.journal_mode, session.read_only),
                         (self.path.stat().st_size, "wal", True))
        self.assertGreater(session.page_size * session.page_count, 0)

    def test_catalog_and_schema_read_every_object(self):
        catalog = self.engine.catalog()
        self.assertEqual([(table.name, table.row_count) for table in catalog.tables],
                         [("children", ROW_COUNT), ("parents", 3)])
        self.assertEqual([(view.name, view.row_count) for view in catalog.views], [("child_labels", ROW_COUNT)])
        self.assertEqual([index.name for index in catalog.indexes], ["children_parent"])
        self.assertEqual([trigger.name for trigger in catalog.triggers], ["children_touch"])
        schema = self.engine.table_schema("children")
        self.assertEqual((tuple(column.name for column in schema.columns), schema.key_columns),
                         (CHILD_COLUMNS, ("rowid",)))
        self.assertEqual([(index.name, index.columns) for index in schema.indexes], [("children_parent", ("parent_id",))])
        self.assertEqual(schema.references, (ReferenceInfo("children", "parent_id", "parents", "id"),))
        self.assertEqual([trigger.name for trigger in schema.triggers], ["children_touch"])

    def test_pages_walk_every_row_once_with_sort_and_nulls(self):
        keys, pages, last = walk(self.engine, "children", 700)
        self.assertEqual(([key[0] for key in keys], pages, last.total_count), (CHILD_IDS, 8, ROW_COUNT))
        ascending, _, _ = walk(self.engine, "children", 500, sort_column="label")
        self.assertEqual([key[0] for key in ascending], NULL_LABEL_IDS + LABELLED_IDS)
        descending, _, _ = walk(self.engine, "children", 999, sort_column="label", sort_descending=True)
        self.assertEqual([key[0] for key in descending], LABELLED_IDS[::-1] + NULL_LABEL_IDS)
        first = self.engine.read_page(PageRequest("children", page_size=2))
        self.assertEqual((first.rows[0][:3], first.next_key), ((1, 2, "label 00001"), (2,)))

    def test_filters_bind_values_as_data(self):
        term = "LABEL 0499"
        contains = self.engine.read_page(PageRequest("children", page_size=20,
                                                     filters=(FilterTerm("label", FILTER_CONTAINS, term),)))
        expected = [row[0] for row in child_rows() if row[2] and term.lower() in row[2]]
        self.assertEqual(([row[0] for row in contains.rows], contains.total_count), (expected, len(expected)))
        equals = self.engine.count_rows("children", (FilterTerm("parent_id", FILTER_EQUALS, 3),))
        self.assertEqual(equals, sum(1 for row in child_rows() if row[1] == 3))
        for operator, value in ((FILTER_EQUALS, "x' OR 1=1 --"), (FILTER_CONTAINS, "' OR '1'='1")):
            page = self.engine.read_page(PageRequest("children", filters=(FilterTerm("label", operator, value),)))
            self.assertEqual((page.total_count, page.rows), (0, ()))
        with self.assertRaises(ReadRefusal) as refused:
            self.engine.read_page(PageRequest("children", sort_column="nope"))
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_UNKNOWN_COLUMN)

    def test_write_through_the_connection_is_refused_and_the_file_is_unchanged(self):
        before = sidecar_sizes(self.path)
        with self.engine.connection() as connection:
            for statement in ("INSERT INTO parents(name) VALUES ('written')", "CREATE TABLE written(a)",
                              "DELETE FROM children"):
                with self.assertRaises(turso.Error):
                    connection.execute(statement)
        self.assertEqual(sidecar_sizes(self.path), before)
        self.assertEqual(self.engine.count_rows("parents"), 3)
        self.assertEqual([table.name for table in self.engine.catalog().tables], ["children", "parents"])

    def test_no_connection_is_held_between_operations(self):
        self.engine.catalog()
        released = self.other_process_read()
        self.assertEqual((released.returncode, released.stdout.strip()), (0, "3"), released.stderr)
        with self.engine.connection():
            held = self.other_process_read()
        self.assertNotEqual(held.returncode, 0)
        self.assertIn("lock", held.stderr.lower())
        self.assertEqual(self.other_process_read().returncode, 0)

    def test_composite_key_pages_walk_a_standard_library_without_rowid_table(self):
        engine = TursoEngine.open(build_sqlite_fixture(self.directory / "stdlib.db"))
        self.addCleanup(engine.close)
        schema = engine.table_schema("pairs")
        self.assertEqual((schema.table.without_rowid, schema.key_columns), (True, ("left_key", "right_key")))
        keys, pages, _ = walk(engine, "pairs", 4)
        self.assertEqual((keys, pages), ([(left, right) for left, right, _ in PAIR_ROWS], 2))
        page = engine.read_page(PageRequest("pairs", page_size=2, sort_column="weight", sort_descending=True))
        following = engine.read_page(PageRequest("pairs", page_size=2, sort_column="weight",
                                                 sort_descending=True, after_key=page.next_key))
        self.assertEqual((page.rows, following.rows), ((("c", "2", 6), ("c", "1", 5)), (("b", "2", 4), ("b", "1", 3))))

    def test_kinds_inferred_over_the_first_page_equal_the_sqlite_result(self):
        """Tables agree in every field; the view agrees in kind, because pyturso's PRAGMA table_info reports a view
        column's declared type as TEXT where the standard library reports the underlying column's type."""
        sqlite_engine = SqliteEngine.open(build_sqlite_fixture(self.directory / "stdlib.db"))
        self.addCleanup(sqlite_engine.close)
        kinds, expected = {}, {}
        for name in ("children", "parents", "child_labels"):
            request = PageRequest(name)
            kinds[name] = infer_kinds(self.engine.table_schema(name), self.engine.read_page(request).rows)
            expected[name] = infer_kinds(sqlite_engine.table_schema(name), sqlite_engine.read_page(request).rows)
        self.assertEqual((kinds["children"], kinds["parents"]), (expected["children"], expected["parents"]))
        self.assertEqual([kind.kind for kind in kinds["children"]],
                         [KIND_IDENTIFIER, KIND_IDENTIFIER, KIND_TEXT, KIND_NUMBER, KIND_JSON])
        self.assertEqual([(kind.name, kind.kind) for kind in kinds["child_labels"]],
                         [(kind.name, kind.kind) for kind in expected["child_labels"]])
        self.assertEqual([kind.kind for kind in kinds["child_labels"]], [KIND_IDENTIFIER, KIND_TEXT])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform",
    "subjects": [
        "kaizen_components.database_explorer.engine_turso",
        "kaizen_components.database_explorer.engine_sqlite",
        "kaizen_components.database_explorer.column_kinds",
        "kaizen_components.database_explorer.read_queries",
    ],
    "effect": "subprocess",
}

if __name__ == "__main__":
    unittest.main()
