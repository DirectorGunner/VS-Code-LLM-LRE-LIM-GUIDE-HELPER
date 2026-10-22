"""Synthetic transcript sources over isolated test-prefixed import tables."""

import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components.session_import import imports, session_reads, writer_support


def encode(*rows):
    return b"".join((json.dumps(row, ensure_ascii=True) + "\n").encode("utf-8") for row in rows)


class LogicalCursor:
    """Expose declared column labels while RecordsFixture isolates physical SQL names."""
    def __init__(self, cursor, names):
        self.cursor = cursor
        self.names = names

    @property
    def description(self):
        if self.cursor.description is None:
            return None
        return tuple(((item[0][5:] if item[0].startswith("test_") and item[0][5:] in self.names
                       else item[0]), *item[1:]) for item in self.cursor.description)

    def __getattr__(self, name):
        return getattr(self.cursor, name)

    def __iter__(self):
        return iter(self.cursor)


class SchemaCursor:
    """Restore logical column labels in schema metadata from the prefixed fixture."""
    def __init__(self, cursor, names, field):
        self.cursor, self.names, self.field = cursor, names, field

    def normalize(self, row):
        if row is None:
            return None
        values = list(row)
        value = values[self.field]
        if isinstance(value, str) and value.startswith("test_") and value[5:] in self.names:
            values[self.field] = value[5:]
        return tuple(values)

    def fetchall(self):
        return [self.normalize(row) for row in self.cursor.fetchall()]

    def fetchone(self):
        return self.normalize(self.cursor.fetchone())

    def __iter__(self):
        return (self.normalize(row) for row in self.cursor)

    def __getattr__(self, name):
        return getattr(self.cursor, name)


class ImportCase(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(imports, writer_support, session_reads)
        self.addCleanup(self.fixture.close)
        execute = self.fixture.execute
        def logical_execute(sql, parameters=()):
            cursor = LogicalCursor(execute(sql, parameters), self.fixture.names)
            pragma = re.match(r"\s*PRAGMA\s+(?:main\.)?(table_info|index_xinfo)\b", sql, re.I)
            if pragma:
                return SchemaCursor(cursor, self.fixture.names, 1 if pragma[1].lower() == "table_info" else 2)
            return cursor

        self.fixture.execute = logical_execute
        self.sources = {}
        self.root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        self.enterContext(patch.object(imports, "machine_id_hash", return_value="a" * 64))
        self.enterContext(patch.object(imports, "read_transcript", side_effect=self.sources.__getitem__))

    def path(self, name):
        return str(self.root / name)

    def replace(self, name, *rows):
        path = self.path(name)
        self.sources[path] = encode(*rows)
        return path

    def register(self, provider, name, *rows):
        path = self.replace(name, *rows)
        return imports.register_session({"provider": provider, "source_path": path})

    def count(self, table):
        assert table in self.fixture.names
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
