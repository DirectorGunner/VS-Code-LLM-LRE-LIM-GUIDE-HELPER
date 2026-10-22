"""Focused checks for the explorer's recent database list, with no toolkit.

A missing file, one that cannot be read, and a document that is not a list of strings each answer an empty list rather
than a fault, because losing this list costs the reader one trip through the open dialog while losing a setting would
restyle the whole window. One database reaches the head of the list with no second entry for the same file reached by
another spelling, the list never grows past its limit, and neither a save nor a failed save leaves a temporary file."""

from __future__ import annotations

import unittest
from pathlib import Path

from kaizen_components.database_explorer.explorer_recent import (
    RECENT_FILE_NAME, RECENT_LIMIT, load_recent, recent_path, remember, save_recent,
)
from tests.database_explorer.explorer_fixture import scratch_directory

MALFORMED = ('{"a": 1}', "[1, 2]", '["ok", 3]', "{", "null", '"text"', "[[]]")


class ExplorerRecentChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = self.directory / RECENT_FILE_NAME

    def test_the_recent_file_sits_beside_the_settings_file(self):
        settings = self.directory / "runtime" / "explorer_settings.json"
        self.assertEqual(recent_path(settings), settings.parent / RECENT_FILE_NAME)

    def test_a_missing_unreadable_or_malformed_file_answers_an_empty_list(self):
        self.assertEqual(load_recent(self.path), ())
        self.path.mkdir()
        self.assertEqual(load_recent(self.path), ())
        self.path.rmdir()
        for document in MALFORMED:
            self.path.write_text(document, encoding="utf-8", newline="\n")
            self.assertEqual(load_recent(self.path), (), document)
            self.assertEqual(self.path.read_text(encoding="utf-8"), document)

    def test_one_database_reaches_the_head_without_a_second_entry_for_itself(self):
        first, second = self.directory / "one.db", self.directory / "two.db"
        for path in (first, second):
            path.write_bytes(b"")
        self.assertEqual(remember((), first), (first,))
        self.assertEqual(remember((first,), second), (second, first))
        self.assertEqual(remember((second, first), first), (first, second))
        (self.directory / "sub").mkdir()
        spelled = self.directory / "sub" / ".." / "one.db"
        self.assertEqual(remember((first, second), spelled), (spelled, second))

    def test_the_list_never_grows_past_its_limit(self):
        paths = [self.directory / f"db{index}.db" for index in range(RECENT_LIMIT + 3)]
        kept: tuple[Path, ...] = ()
        for path in paths:
            kept = remember(kept, path)
        self.assertEqual(len(kept), RECENT_LIMIT)
        self.assertEqual(list(kept), list(reversed(paths))[:RECENT_LIMIT])

    def test_a_list_round_trips_through_a_save_that_creates_its_directory(self):
        path = self.directory / "runtime" / "database_explorer" / RECENT_FILE_NAME
        kept = (self.directory / "a.db", self.directory / "b.db")
        self.assertEqual(save_recent(path, kept), "")
        self.assertEqual(load_recent(path), kept)
        self.assertEqual([entry.name for entry in path.parent.iterdir()], [path.name])

    def test_a_failed_save_answers_the_reason_and_leaves_no_temporary_file(self):
        self.path.mkdir()
        self.assertTrue(save_recent(self.path, (self.directory / "a.db",)))
        self.assertEqual(list(self.path.iterdir()), [])
        self.assertEqual([entry.name for entry in self.directory.iterdir()], [self.path.name])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.database_explorer.explorer_recent"],
}


if __name__ == "__main__":
    unittest.main()
