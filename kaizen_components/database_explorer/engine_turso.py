"""Read engine over pyturso: a fresh connection per operation with query_only set, and no connection held between them.

pyturso offers no read-only open and turso.connect creates a missing file, so the file must exist before every connect,
and PRAGMA query_only=1 is the guard the driver enforces against any write statement. Measured: a second process cannot
open a file through pyturso while this process holds it, which is why the connection is released after each operation.
"""

from __future__ import annotations

import importlib.metadata
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from . import read_queries
from .read_contract import ENGINE_TURSO, SELECTED_BY_DEFAULT, ReadEngine, open_refusal, require_existing_file

DRIVER_DISTRIBUTION = "pyturso"


def _driver():
    import turso

    return turso


class TursoEngine(ReadEngine):
    engine_name = ENGINE_TURSO

    def __init__(self, path: Path, selected_by: str) -> None:
        self._turso = _driver()
        super().__init__(path, selected_by)

    @classmethod
    def open(cls, path: Path, selected_by: str = SELECTED_BY_DEFAULT) -> "TursoEngine":
        path = Path(path)
        require_existing_file(path)
        engine = cls(path, selected_by)
        try:
            with engine.connection() as connection:
                connection.execute(read_queries.SCHEMA_PROBE_SQL).fetchall()
        except engine.driver_errors as error:
            engine.close()
            raise open_refusal(ENGINE_TURSO, path, error) from error
        return engine

    @property
    def driver_errors(self) -> tuple[type[BaseException], ...]:
        return (self._turso.Error,)

    def engine_version(self) -> str:
        return importlib.metadata.version(DRIVER_DISTRIBUTION)

    @contextmanager
    def connection(self) -> Iterator[Any]:
        require_existing_file(self.path)
        connection = self._turso.connect(str(self.path), isolation_level=None)
        try:
            connection.execute("PRAGMA query_only=1")
            yield connection
        finally:
            connection.close()
