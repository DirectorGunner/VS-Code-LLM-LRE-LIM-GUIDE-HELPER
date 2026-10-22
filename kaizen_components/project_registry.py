"""Kaizen's project registry: one pointer per project in Kaizen's own control database, and the export selection reads.

A pointer names a project by a random id, its code folder's name, its Kaizen folder's name in $DEVROOT/PROJECTS, and
the code folder's file-system identity, with created and updated times (specification section 2.5). Two pointers may
carry one code folder name: a folder renamed onto the name of a project whose code folder is gone keeps its own
project, while the older pointer keeps its records. The pointers live in $KAIZEN/db/kaizen.db whichever project a
command runs for; every project's control database carries the same table, empty, because every project runs Kaizen's
schema. Every write first deletes the pointers whose Kaizen folder no longer exists (ruling 3), then applies its
change, so a new pointer never meets a gone one of the same names; a new project's Kaizen folder is therefore made
after its pointer, and a rename moves the Kaizen folder inside the write that moves its pointer, so no other write sees
that folder missing and a write that does not commit moves it back. Each write last rewrites
$KAIZEN/runtime/projects.json, which selection reads on every command run from a project and the hosts read without
opening a database. Nothing here runs at import; the connection module is imported inside the writes, since the
schema module that declares this table is imported by the database layer.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from kaizen_components.json_text import json_text
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import boundary_word
from kaizen_components.paths import shown_error
from kaizen_components.project_selection import (
    DATABASE, EXPORT, POINTER_COLUMNS, POINTER_TABLE, PROJECTS, SELECTION, resolve_variable,
)

_DEFINITIONS = {
    "project_id": "TEXT PRIMARY KEY",
    "project": "TEXT NOT NULL",
    "data_root": "TEXT NOT NULL UNIQUE",
    "identity": "TEXT NOT NULL",
    "created_at": "TEXT NOT NULL",
    "updated_at": "TEXT NOT NULL",
}
POINTER_DDL = [
    f"CREATE TABLE IF NOT EXISTS {POINTER_TABLE} (\n"
    + ",\n".join(f"    {name} {_DEFINITIONS[name]}" for name in POINTER_COLUMNS) + "\n)",
    f"CREATE INDEX IF NOT EXISTS idx_{POINTER_TABLE}_identity ON {POINTER_TABLE}(identity)",
]
POINTER_TABLES: tuple[str, ...] = (POINTER_TABLE,)
_UPDATABLE = frozenset({"project", "data_root", "identity"})


def _unavailable(reason: str) -> KaizenDenied:
    return KaizenDenied("DENIED_PROJECT_REGISTRY_UNAVAILABLE", {
        "reason": reason, "required_action": boundary_word('runtime.savmi.boundary.registry_unavailable'),
    }, exit_code=2)


def _rows(conn: Any) -> list[dict[str, Any]]:
    import sqlite3

    try:
        rows = conn.execute(f"SELECT {', '.join(POINTER_COLUMNS)} FROM {POINTER_TABLE} ORDER BY project").fetchall()
    except sqlite3.OperationalError as error:
        raise _unavailable(shown_error(error)) from error
    return [dict(zip(POINTER_COLUMNS, row)) for row in rows]


def _export(tool_root: Path, rows: list[dict[str, Any]]) -> None:
    """Rewrite the export through a temporary file in the same folder."""

    path = tool_root / EXPORT
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    text = json_text({"projects": rows}, indent=2) + "\n"
    temporary.write_bytes(text.encode("utf-8"))
    os.replace(temporary, path)


def _write(change: Callable[[Any], Any], undo: Callable[[], None] | None = None) -> Any:
    """One transaction on Kaizen's control database: delete the pointers whose Kaizen folder is gone, apply change,
    then rewrite the export from the table. undo runs when the transaction does not commit."""

    from kaizen_components.database_lifecycle.schema_connections import _connect_write

    tool_root = SELECTION.tool_root
    projects = resolve_variable("DEVROOT") / PROJECTS
    conn = _connect_write(create=False, path=tool_root / DATABASE)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            # _rows refuses with the registry denial before any change when the table is missing.
            for row in _rows(conn):
                if not (projects / row["data_root"]).is_dir():
                    conn.execute(f"DELETE FROM {POINTER_TABLE} WHERE project_id=?", (row["project_id"],))
            result = change(conn)
            rows = _rows(conn)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            if undo is not None:
                undo()
            raise
    finally:
        conn.close()
    _export(tool_root, rows)
    return result


def insert(project: str, data_root: str, identity: str) -> dict[str, Any]:
    """Add the pointer of a new project: its code folder's name, its Kaizen folder's name, and the code folder's
    identity. Answers the pointer."""

    from kaizen_components.database_lifecycle.schema_connections import new_id, now

    stamp = now()
    pointer = {"project_id": new_id("prj"), "project": project, "data_root": data_root, "identity": identity,
               "created_at": stamp, "updated_at": stamp}

    def change(conn: Any) -> dict[str, Any]:
        conn.execute(f"INSERT INTO {POINTER_TABLE} ({', '.join(POINTER_COLUMNS)}) VALUES "
                     f"({', '.join('?' for _ in POINTER_COLUMNS)})", tuple(pointer[name] for name in POINTER_COLUMNS))
        return pointer

    return _write(change)


def update(project_id: str, *, move: Callable[[], None] | None = None, undo: Callable[[], None] | None = None,
           **fields: str) -> dict[str, Any] | None:
    """Set a pointer's project, data_root, or identity, and its updated time. Answers the pointer, or None when no
    pointer has the id. A rename passes move, which renames the Kaizen folder after the pointer changes and before the
    transaction commits, and undo, which renames it back when the transaction does not commit after move ran."""

    from kaizen_components.database_lifecycle.schema_connections import now

    unknown = set(fields) - _UPDATABLE
    if unknown or not fields:
        raise ValueError(f"update takes {sorted(_UPDATABLE)}, not {sorted(unknown)}")
    values = {**fields, "updated_at": now()}
    moved: list[bool] = []

    def change(conn: Any) -> dict[str, Any] | None:
        assignments = ", ".join(f"{name}=?" for name in values)
        conn.execute(f"UPDATE {POINTER_TABLE} SET {assignments} WHERE project_id=?", (*values.values(), project_id))
        if move is not None:
            move()
            moved.append(True)
        return next((row for row in _rows(conn) if row["project_id"] == project_id), None)

    def restore() -> None:
        if moved and undo is not None:
            undo()

    return _write(change, restore)


__all__ = ["POINTER_DDL", "POINTER_TABLES", "insert", "update"]
