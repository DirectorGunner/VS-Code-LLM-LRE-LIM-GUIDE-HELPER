"""Read engine over the standard library SQLite binding: one read-only connection held for the session.

The file opens through a mode=ro URI with query_only set, in autocommit so no read transaction outlives its statement.
Measured on a Turso-written file: this open succeeds while another process holds the file through pyturso, and holding
it does not refuse a later pyturso opener, so it is the default engine for every file.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import read_queries
from .read_contract import ENGINE_SQLITE, SELECTED_BY_DEFAULT, ReadEngine, open_refusal, require_existing_file

BUSY_SECONDS = 5.0


class SqliteEngine(ReadEngine):
    engine_name = ENGINE_SQLITE

    def __init__(self, path: Path, selected_by: str, connection: sqlite3.Connection) -> None:
        super().__init__(path, selected_by)
        self._connection = connection

    @classmethod
    def open(cls, path: Path, selected_by: str = SELECTED_BY_DEFAULT) -> "SqliteEngine":
        path = Path(path)
        require_existing_file(path)
        uri = f"{path.resolve(strict=False).as_uri()}?mode=ro"
        try:
            connection = sqlite3.connect(uri, timeout=BUSY_SECONDS, isolation_level=None, uri=True)
        except sqlite3.Error as error:
            raise open_refusal(ENGINE_SQLITE, path, error) from error
        try:
            connection.execute(f"PRAGMA busy_timeout={int(BUSY_SECONDS * 1000)}")
            connection.execute("PRAGMA query_only=ON")
            connection.execute(read_queries.SCHEMA_PROBE_SQL).fetchall()
        except sqlite3.Error as error:
            connection.close()
            raise open_refusal(ENGINE_SQLITE, path, error) from error
        return cls(path, selected_by, connection)

    @property
    def driver_errors(self) -> tuple[type[BaseException], ...]:
        return (sqlite3.Error,)

    def engine_version(self) -> str:
        return sqlite3.sqlite_version

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        yield self._connection

    def close(self) -> None:
        if not self.closed:
            self._connection.close()
        super().close()
