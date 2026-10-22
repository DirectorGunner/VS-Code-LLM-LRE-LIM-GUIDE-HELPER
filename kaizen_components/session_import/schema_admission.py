"""Admit provider import writes against their own schema dependencies without migration."""

from __future__ import annotations

from kaizen_components.message_display import Message, text
from kaizen_components.denial_display import attach_denial

import sqlite3
from functools import lru_cache
from typing import Any, NoReturn

from ..denials import KaizenDenied
from ..paths import shown_error
from .claude_code.schema import CLAUDE_SESSION_DDL, CLAUDE_SESSION_TABLES
from .codex.schema import CODEX_SESSION_DDL, CODEX_SESSION_TABLES
from .schema import SESSION_IMPORT_DDL

_PROVIDERS = {
    "claude": (CLAUDE_SESSION_DDL, CLAUDE_SESSION_TABLES),
    "codex": (CODEX_SESSION_DDL, CODEX_SESSION_TABLES),
}
_READ_COLUMNS = {
    "schema_version": {
        "id": ("TEXT", 0, None, 1),
        "schema_version": ("INTEGER", 1, None, 0),
        "migration_id": ("TEXT", 1, None, 0),
    },
    "kaizen_agent_sessions": {
        "controller": ("TEXT", 1, None, 0),
        "vendor_session_root_id": ("TEXT", 0, None, 0),
        "vendor_thread_id": ("TEXT", 0, None, 0),
    },
}


def _quoted(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _columns(conn: Any, table: str) -> dict[str, tuple[Any, ...]]:
    return {str(row[1]): (" ".join(str(row[2]).split()).upper(), int(row[3]), row[4], int(row[5]))
            for row in conn.execute(f"PRAGMA main.table_info({_quoted(table)})")}


def _unique_keys(conn: Any, table: str) -> set[tuple[Any, ...]]:
    keys = set()
    for index in conn.execute(f"PRAGMA main.index_list({_quoted(table)})").fetchall():
        if not index[2] or index[4]:
            continue
        columns = tuple((row[2], str(row[4]).upper(), int(row[3]))
                        for row in conn.execute(f"PRAGMA main.index_xinfo({_quoted(str(index[1]))})")
                        if row[5])
        keys.add(columns)
    return keys


@lru_cache(maxsize=2)
def _declared(provider: str) -> dict[str, tuple[Any, ...]]:
    """Materialize only the selected provider and its audit table, then close the scratch DB."""
    ddl, tables = _PROVIDERS[provider]
    conn = sqlite3.connect(":memory:")
    try:
        for statement in (SESSION_IMPORT_DDL[0], *ddl):
            conn.execute(statement)
        return {table: (_columns(conn, table), _unique_keys(conn, table))
                for table in ("import_attempt", *tables)}
    finally:
        conn.close()


def _deny(code: str, provider: str, **fields: Any) -> NoReturn:
    reason = fields.get('reason')
    if isinstance(reason, Message):
        fields = {**fields, 'reason': reason.canonical}
    raise attach_denial(KaizenDenied(code, {
        "provider": provider, **fields,
        "required_action": (text('runtime.manage.session_intake.schema.action')).canonical,
    }, exit_code=2), reason=reason, required_action=text('runtime.manage.session_intake.schema.action'))


def _check_columns(conn: Any, table: str, expected: dict[str, tuple[Any, ...]],
                   provider: str) -> None:
    shadow = conn.execute(
        "SELECT type FROM temp.sqlite_master WHERE name = ? COLLATE NOCASE AND type IN ('table', 'view')", (table,)
    ).fetchone()
    if shadow is not None:
        _deny("DENIED_SCHEMA_DRIFT", provider, table=table, temporary_shadow=shadow[0])
    kind = conn.execute("SELECT type FROM main.sqlite_master WHERE name = ?", (table,)).fetchone()
    if kind is None or kind[0] != "table":
        _deny("DENIED_SCHEMA_STATUS", provider, missing_tables=[table])
    observed = _columns(conn, table)
    missing = sorted(set(expected) - set(observed))
    if missing:
        _deny("DENIED_SCHEMA_STATUS", provider, missing_columns=[f"{table}.{column}" for column in missing])
    divergent = [{"table": table, "column": column, "declared": expected[column],
                  "observed": observed[column]}
                 for column in sorted(expected) if expected[column] != observed[column]]
    if divergent:
        _deny("DENIED_SCHEMA_DRIFT", provider, divergent=divergent)


def _check_write_table(conn: Any, table: str, expected: tuple[Any, ...], provider: str) -> None:
    columns, keys = expected
    _check_columns(conn, table, columns, provider)
    missing = keys - _unique_keys(conn, table)
    if missing:
        _deny("DENIED_SCHEMA_DRIFT", provider, table=table,
              missing_unique_keys=sorted(missing, key=repr))
    triggers = []
    for schema in ("main", "temp"):
        triggers.extend(f"{schema}.{row[0]}" for row in conn.execute(
            f"SELECT name FROM {schema}.sqlite_master "
            "WHERE type = 'trigger' AND tbl_name = ? COLLATE NOCASE ORDER BY name",
            (table,)))
    if triggers:
        _deny("DENIED_SCHEMA_DRIFT", provider, table=table, unexpected_triggers=triggers)
    if conn.execute(f"PRAGMA main.foreign_key_list({_quoted(table)})").fetchone() is not None:
        _deny("DENIED_SCHEMA_DRIFT", provider, table=table, unexpected_foreign_keys=True)


def admit_import(conn: Any, provider: str) -> None:
    """Check live dependencies on the transaction's connection; never change its schema or stamp."""
    if not isinstance(provider, str) or provider not in _PROVIDERS:
        _deny("DENIED_IMPORT_PROVIDER_UNKNOWN", str(provider), allowed=sorted(_PROVIDERS))
    try:
        for table, expected in _declared(provider).items():
            _check_write_table(conn, table, expected, provider)
        for table, columns in _READ_COLUMNS.items():
            _check_columns(conn, table, columns, provider)
        # Compatibility identity stays authoritative; unrelated manifest inputs do not gate imports.
        from ..db_schema import MIGRATION_ID, SCHEMA_VERSION

        stamp = conn.execute(
            "SELECT schema_version, migration_id FROM schema_version WHERE id = 'current'"
        ).fetchone()
        if stamp is None or tuple(stamp) != (SCHEMA_VERSION, MIGRATION_ID):
            _deny("DENIED_SCHEMA_STATUS", provider, reason=text('runtime.manage.session_intake.schema.version'))
    except KaizenDenied:
        raise
    except sqlite3.Error as error:
        _deny("DENIED_SCHEMA_CLASSIFICATION", provider, reason=shown_error(error))


__all__ = ["admit_import"]
