"""Focused checks for engine selection: a text file, a missing path, and an empty file refuse before any engine opens,
the standard library is the default and the explicit choice, Turso answers an explicit choice and the fallback when the
standard library cannot read the schema, a lock passes through as a typed refusal with no fallback, an unknown
preference refuses, and driver messages classify into the typed refusal keys."""

from __future__ import annotations

import sqlite3
import unittest
from unittest import mock

from kaizen_components.database_explorer import read_contract
from kaizen_components.database_explorer.engine_selection import open_database
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine
from kaizen_components.database_explorer.engine_turso import TursoEngine
from kaizen_components.database_explorer.read_contract import ReadRefusal
from tests.database_explorer.explorer_fixture import build_sqlite_fixture, scratch_directory


class EngineSelectionChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = build_sqlite_fixture(self.directory / "fixture.db")
        self.addCleanup(self._close_every_session)

    @staticmethod
    def _close_every_session():
        for engine in read_contract.open_sessions():
            engine.close()

    def test_text_file_refuses_the_header_check_before_any_engine_opens(self):
        text = self.directory / "notes.txt"
        text.write_text("SQLite format 3 is the header this file only resembles", encoding="utf-8", newline="\n")
        with mock.patch.object(SqliteEngine, "open", side_effect=AssertionError("engine opened")), \
                mock.patch.object(TursoEngine, "open", side_effect=AssertionError("engine opened")):
            with self.assertRaises(ReadRefusal) as refused:
                open_database(text)
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_NOT_SQLITE)
        self.assertEqual(read_contract.open_sessions(), ())

    def test_missing_and_empty_paths_refuse_and_create_nothing(self):
        missing = self.directory / "absent.db"
        with self.assertRaises(ReadRefusal) as refused:
            open_database(missing, "turso")
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_MISSING_FILE)
        self.assertFalse(missing.exists())
        empty = self.directory / "empty.db"
        empty.touch()
        with self.assertRaises(ReadRefusal) as refused:
            open_database(empty)
        self.assertEqual((refused.exception.key, empty.stat().st_size), (read_contract.REFUSAL_EMPTY_FILE, 0))

    def test_standard_library_is_the_default_and_the_explicit_choice(self):
        default = open_database(self.path)
        self.assertIsInstance(default, SqliteEngine)
        self.assertEqual((default.session().engine, default.selected_by), ("sqlite", "default"))
        chosen = open_database(str(self.path), "sqlite")
        self.assertEqual((type(chosen), chosen.selected_by), (SqliteEngine, "choice"))

    def test_turso_answers_the_explicit_choice(self):
        engine = open_database(self.path, "turso")
        self.assertIsInstance(engine, TursoEngine)
        self.assertEqual((engine.session().engine, engine.selected_by), ("turso", "choice"))
        self.assertEqual([table.name for table in engine.catalog().tables], ["children", "pairs", "parents"])

    def test_unreadable_schema_falls_back_to_turso_only_when_automatic(self):
        unreadable = ReadRefusal(read_contract.REFUSAL_UNREADABLE_SCHEMA, engine="sqlite", path=str(self.path),
                                 reason="file is not a database")
        with mock.patch.object(SqliteEngine, "open", side_effect=unreadable):
            engine = open_database(self.path)
            self.assertEqual((type(engine), engine.selected_by), (TursoEngine, "fallback"))
            with self.assertRaises(ReadRefusal) as refused:
                open_database(self.path, "sqlite")
        self.assertIs(refused.exception, unreadable)

    def test_lock_refusal_passes_through_without_a_fallback(self):
        locked = ReadRefusal(read_contract.REFUSAL_LOCKED, engine="sqlite", path=str(self.path),
                             reason="database is locked")
        with mock.patch.object(SqliteEngine, "open", side_effect=locked), \
                mock.patch.object(TursoEngine, "open", side_effect=AssertionError("fallback attempted")):
            with self.assertRaises(ReadRefusal) as refused:
                open_database(self.path)
        self.assertIs(refused.exception, locked)

    def test_unknown_preference_refuses(self):
        with self.assertRaises(ReadRefusal) as refused:
            open_database(self.path, "postgres")
        self.assertEqual(refused.exception.key, read_contract.REFUSAL_UNKNOWN_ENGINE)
        self.assertEqual(refused.exception.fields["choices"], "auto, sqlite, turso")

    def test_driver_messages_classify_into_typed_keys(self):
        cases = (
            ("Locking error: Failed locking file, The process cannot access the file (os error 33)",
             read_contract.REFUSAL_LOCKED),
            ("database is locked", read_contract.REFUSAL_LOCKED),
            ("file is not a database", read_contract.REFUSAL_UNREADABLE_SCHEMA),
            ("unsupported file format", read_contract.REFUSAL_UNREADABLE_SCHEMA),
            ("unable to open database file", read_contract.REFUSAL_OPEN_FAILED),
        )
        for message, key in cases:
            refusal = read_contract.open_refusal("sqlite", self.path, sqlite3.OperationalError(message))
            self.assertEqual((refusal.key, refusal.fields["engine"], refusal.fields["reason"]), (key, "sqlite", message))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.engine_selection",
        "kaizen_components.database_explorer.read_contract",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
