"""Open the campaign database: its path, its connection settings, its schema and its transactions.

The database is ``db/reprose.db`` in the data root, the root whose ``generation/reprose/campaigns`` folder is
the campaigns anchor. The path is derived from that anchor at call time, so a test that points the anchor inside
its own folder gets its own database and never touches the real one, as the registry file beside the anchor did.
A caller holding another root passes it as ``tool_root``.

Every connection runs in WAL mode with a 30-second busy timeout, foreign keys on and ``synchronous=NORMAL``, and
the engine creates the schema on first use at user version 1. A write is one ``BEGIN IMMEDIATE`` transaction on
its own connection, lasting milliseconds: no transaction is held across a model call, a runner exchange or
verification, and each thread and process opens its own connections. A read runs in one snapshot and never
creates the database, so showing status writes nothing.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.paths import shown_error, shown_path

from .. import campaign_layout

DATABASE_NAME = "reprose.db"
SCHEMA_VERSION = 1
# The objects the schema script creates, by the statement that creates each; every statement is idempotent.
SCHEMA_OBJECT = re.compile(r"^CREATE (?:TABLE|INDEX) IF NOT EXISTS (\w+)", re.MULTILINE)
BUSY_TIMEOUT_SECONDS = 30.0
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class DatabaseError(RuntimeError):
    """The campaign database could not be opened, read or written, or refused an operation."""


def database_path(tool_root: str | os.PathLike[str] | None = None) -> Path:
    """The campaign database of one root: ``tool_root/db/reprose.db``, or the one beside the campaigns anchor."""

    if tool_root is not None:
        return Path(os.path.abspath(tool_root)) / "db" / DATABASE_NAME
    anchor = Path(os.path.abspath(campaign_layout.CAMPAIGNS_ROOT))
    return anchor.parents[2] / "db" / DATABASE_NAME


def now() -> float:
    """The current time in UTC seconds since the epoch, the unit of every time column."""

    return time.time()


def encode(value: Any) -> str | None:
    """Canonical JSON text for a JSON column: sorted keys, no spaces, characters as written. None stays NULL."""

    return None if value is None else json_text(value, sort_keys=True, separators=(",", ":"))


def decode(text: str | None) -> Any:
    """The value of a JSON column, or None for NULL."""

    return None if text is None else json.loads(text)


def _configure(connection: sqlite3.Connection) -> None:
    connection.row_factory = sqlite3.Row
    connection.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_SECONDS * 1000)}")
    connection.execute("PRAGMA foreign_keys = ON")


def _ensure_schema(connection: sqlite3.Connection, label: str) -> None:
    """Create the schema in one immediate transaction when the database is new, and refuse any other version.

    Two processes opening a new database at once both run the script: the second waits for the first's lock,
    and every statement in it is idempotent.
    """

    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        _ensure_additions(connection)
        return
    if version != 0:
        raise DatabaseError(f"campaign database {label} has schema version {version}, and this engine reads "
                            f"version {SCHEMA_VERSION}")
    script = SCHEMA_PATH.read_text(encoding="utf-8")
    try:
        connection.executescript(f"BEGIN IMMEDIATE;\n{script}\nCOMMIT;\n")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


def _statements(script: str) -> list[str]:
    """The script's statements, each complete, with the comment lines above it."""

    statements: list[str] = []
    held: list[str] = []
    for line in script.splitlines():
        held.append(line)
        if sqlite3.complete_statement("\n".join(held)):
            statements.append("\n".join(held).strip())
            held = []
    return statements


def _ensure_additions(connection: sqlite3.Connection) -> None:
    """Create the tables and indexes the schema script names that a database of this version lacks, in one
    immediate transaction, so a table added to the script reaches every database without a version change."""

    existing = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'index')").fetchall()}
    missing = []
    for statement in _statements(SCHEMA_PATH.read_text(encoding="utf-8")):
        named = SCHEMA_OBJECT.search(statement)
        if named is not None and named.group(1) not in existing:
            missing.append(statement)
    if not missing:
        return
    try:
        connection.executescript("BEGIN IMMEDIATE;\n" + "\n".join(missing) + "\nCOMMIT;\n")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


def connect(path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    """Open the database for writing, creating its folder and schema on first use. The caller closes it."""

    target = database_path() if path is None else Path(path)
    label = shown_path(target)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(target, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
    except (OSError, sqlite3.Error) as exc:
        raise DatabaseError(f"campaign database {label} cannot be opened: {shown_error(exc)}") from exc
    try:
        _configure(connection)
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        _ensure_schema(connection, label)
    except sqlite3.Error as exc:
        connection.close()
        raise DatabaseError(f"campaign database {label} cannot be prepared: {shown_error(exc)}") from exc
    except BaseException:
        connection.close()
        raise
    return connection


@contextmanager
def transaction(path: str | os.PathLike[str] | None = None) -> Iterator[sqlite3.Connection]:
    """One ``BEGIN IMMEDIATE`` transaction on its own connection: committed when the block ends, rolled back
    when it raises. The block runs statements and, at most, the atomic replace of a finishing task's output file.
    It never waits on a model call, a runner exchange or verification."""

    target = database_path() if path is None else Path(path)
    label = shown_path(target)
    connection = connect(target)
    try:
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            raise DatabaseError(f"campaign database {label} is busy: {shown_error(exc)}") from exc
        try:
            yield connection
            connection.execute("COMMIT")
        except BaseException as exc:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            if isinstance(exc, sqlite3.Error):
                raise DatabaseError(f"campaign database {label} refused a write: {shown_error(exc)}") from exc
            raise
    finally:
        connection.close()


@contextmanager
def reading(path: str | os.PathLike[str] | None = None) -> Iterator[sqlite3.Connection]:
    """One read snapshot. A database that does not exist yet reads as an empty one and is not created."""

    target = database_path() if path is None else Path(path)
    label = shown_path(target)
    try:
        if target.is_file():
            connection = connect(target)
        else:
            connection = sqlite3.connect(":memory:", isolation_level=None)
            _configure(connection)
            _ensure_schema(connection, label)
    except sqlite3.Error as exc:
        raise DatabaseError(f"campaign database {label} cannot be read: {shown_error(exc)}") from exc
    try:
        connection.execute("BEGIN")
        try:
            yield connection
        except sqlite3.Error as exc:
            raise DatabaseError(f"campaign database {label} cannot be read: {shown_error(exc)}") from exc
        finally:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
    finally:
        connection.close()


def exists(path: str | os.PathLike[str] | None = None) -> bool:
    """Whether the database file exists, without creating it."""

    return (database_path() if path is None else Path(path)).is_file()


__all__ = (
    "BUSY_TIMEOUT_SECONDS",
    "DATABASE_NAME",
    "DatabaseError",
    "SCHEMA_PATH",
    "SCHEMA_VERSION",
    "connect",
    "database_path",
    "decode",
    "encode",
    "exists",
    "now",
    "reading",
    "transaction",
)
