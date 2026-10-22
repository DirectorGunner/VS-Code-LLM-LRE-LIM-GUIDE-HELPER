"""Choose the read engine for one file: the SQLite header first, the standard library by default, Turso by choice or fallback.

Measured on a Turso-written file: the standard library reads it while another process holds it through pyturso and
does not refuse a later pyturso opener, while a second pyturso opener is refused with a locking error. So the standard
library serves every file unless the caller chooses Turso or the standard library cannot read the schema, and a lock
answers a typed refusal naming the engine that met it instead of a fallback that would meet the same lock.
"""

from __future__ import annotations

from pathlib import Path

from ..paths import shown_path
from . import read_queries
from .engine_sqlite import SqliteEngine
from .engine_turso import TursoEngine
from .read_contract import (
    ENGINE_SQLITE, ENGINE_TURSO, REFUSAL_NOT_SQLITE, REFUSAL_UNKNOWN_ENGINE, REFUSAL_UNREADABLE_SCHEMA,
    SELECTED_BY_CHOICE, SELECTED_BY_DEFAULT, SELECTED_BY_FALLBACK, ReadEngine, ReadRefusal, require_existing_file,
)

ENGINE_AUTO = "auto"
ENGINE_CHOICES = (ENGINE_AUTO, ENGINE_SQLITE, ENGINE_TURSO)


def require_sqlite_file(path: Path) -> None:
    """Refuse a missing, empty, or non-SQLite file before any engine opens it."""
    require_existing_file(path)
    with open(path, "rb") as handle:
        head = handle.read(read_queries.SQLITE_HEADER_LENGTH)
    if not read_queries.has_sqlite_header(head):
        raise ReadRefusal(REFUSAL_NOT_SQLITE, path=shown_path(path))


def open_database(path: Path | str, preference: str = ENGINE_AUTO) -> ReadEngine:
    """Open one file read-only with the engine the preference and the file admit; the engine reports how it was chosen."""
    if preference not in ENGINE_CHOICES:
        raise ReadRefusal(REFUSAL_UNKNOWN_ENGINE, engine=str(preference), choices=", ".join(ENGINE_CHOICES))
    target = Path(path)
    require_sqlite_file(target)
    if preference == ENGINE_TURSO:
        return TursoEngine.open(target, SELECTED_BY_CHOICE)
    selected_by = SELECTED_BY_DEFAULT if preference == ENGINE_AUTO else SELECTED_BY_CHOICE
    try:
        return SqliteEngine.open(target, selected_by)
    except ReadRefusal as refusal:
        if preference != ENGINE_AUTO or refusal.key != REFUSAL_UNREADABLE_SCHEMA:
            raise
        return TursoEngine.open(target, SELECTED_BY_FALLBACK)
