"""Resolve provider source identity and route its closed evidence-table family."""

from __future__ import annotations

from kaizen_components.message_display import Message, text
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass
import re
from typing import Any, NoReturn

from ..denials import KaizenDenied
from .claude_code.schema import CLAUDE_SESSION_TABLES
from .codex.schema import CODEX_SESSION_TABLES

PROVIDER_TABLES = {"claude": CLAUDE_SESSION_TABLES, "codex": CODEX_SESSION_TABLES}
SESSION_TABLES = {provider: tables[0] for provider, tables in PROVIDER_TABLES.items()}
TABLE_MAP = {
    table: f"reprose_{provider}_source" if table == SESSION_TABLES[provider]
    else table.replace(f"{provider}_session_", f"reprose_{provider}_", 1)
    for provider, tables in PROVIDER_TABLES.items() for table in tables
}
_SQL_TOKEN = re.compile(
    r"--[^\n]*|/\*[\s\S]*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|"
    r"`(?:``|[^`])*`|\[[^\]]*\]|[:@$][A-Za-z_]\w*|[A-Za-z_]\w*|\s+|.", re.DOTALL)
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*\Z")


def campaign_table(table: str) -> str:
    """Map only a declared ordinary provider table to its campaign peer."""
    if table not in TABLE_MAP:
        raise ValueError("not a declared provider evidence table")
    return TABLE_MAP[table]


def _columns(conn: Any, table: str) -> tuple[str, ...]:
    return tuple(str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})"))


def source_sql(conn: Any, table: str) -> str:
    """Read both storage areas through one explicit, column-identical source expression."""
    target = campaign_table(table)
    campaign_columns = _columns(conn, target)
    if not campaign_columns:
        return table
    columns = _columns(conn, table)
    if not columns or set(columns) != set(campaign_columns):
        raise attach_denial(KaizenDenied("DENIED_SCHEMA_DRIFT", {
            "table": table, "campaign_table": target, "reason": (text('runtime.manage.session_intake.storage.columns')).canonical,
            "required_action": (text('runtime.manage.session_intake.storage.repair')).canonical,
        }, exit_code=2), reason=text('runtime.manage.session_intake.storage.columns'), required_action=text('runtime.manage.session_intake.storage.repair'))
    projection = ", ".join('"' + column.replace('"', '""') + '"' for column in columns)
    return f"(SELECT {projection} FROM {table} UNION ALL SELECT {projection} FROM {target})"


@dataclass(frozen=True, slots=True)
class SourceLocation:
    table: str
    row: dict[str, Any]
    campaign: bool


def _conflict(provider: str, native_id: str, reason: str | Message) -> NoReturn:
    raise attach_denial(KaizenDenied("DENIED_PROVIDER_SOURCE_CONFLICT", {
        "provider": provider, "native_session_id": native_id, "reason": reason.canonical if isinstance(reason, Message) else reason,
        "required_action": (text('runtime.manage.session_intake.storage.action')).canonical,
    }, exit_code=2), reason=reason, required_action=text('runtime.manage.session_intake.storage.action'))


def resolve_source(conn: Any, provider: str, native_id: str) -> SourceLocation | None:
    """Find exactly one native source, refusing cross-storage native or row-ID collisions."""
    ordinary = SESSION_TABLES[provider]
    campaign = campaign_table(ordinary)
    tables = (ordinary, campaign) if _columns(conn, campaign) else (ordinary,)
    matches = []
    for table in tables:
        cursor = conn.execute(f"SELECT * FROM {table} WHERE native_session_id = ?", (native_id,))
        columns = tuple(column[0] for column in cursor.description)
        matches.extend(SourceLocation(table, dict(zip(columns, row)), table == campaign)
                       for row in cursor.fetchall())
    if len(matches) > 1:
        _conflict(provider, native_id, text('runtime.manage.session_intake.storage.native'))
    if not matches:
        return None
    source = matches[0]
    for table in tables:
        if table != source.table and conn.execute(
                f"SELECT 1 FROM {table} WHERE id = ?", (source.row["id"],)).fetchone():
            _conflict(provider, native_id, text('runtime.manage.session_intake.storage.row_id'))
    return source


class _CampaignConnection:
    """Route existing writer table positions without rewriting data, parameters, or columns."""
    def __init__(self, conn: Any, provider: str):
        self._conn = conn
        self._mapping = {table: TABLE_MAP[table] for table in PROVIDER_TABLES[provider]}

    def execute(self, sql: str, parameters=()):
        parts, table_position, statement = [], False, None
        for match in _SQL_TOKEN.finditer(sql):
            token = match[0]
            if token.isspace() or token.startswith(("--", "/*")):
                parts.append(token)
                continue
            if statement is None:
                statement = token.upper()
                if statement not in {"SELECT", "INSERT", "UPDATE", "DELETE"}:
                    raise ValueError("campaign writer supports only evidence read/write statements")
            if table_position:
                table_position = False
                if token == "(":
                    parts.append(token)
                    continue
                target = self._mapping.get(token.lower()) if _IDENTIFIER.fullmatch(token) else None
                if target is None:
                    raise ValueError("campaign writer requires an unquoted declared provider table")
                parts.append(target)
                continue
            parts.append(token)
            if token.upper() in {"FROM", "JOIN", "UPDATE", "INTO"}:
                table_position = True
        if table_position:
            raise ValueError("campaign writer SQL ends before its table")
        return self._conn.execute("".join(parts), parameters)


def campaign_connection(conn: Any, provider: str) -> Any:
    """Bind a writer to campaign tables inside the caller's existing transaction."""
    return _CampaignConnection(conn, provider)


__all__ = ["PROVIDER_TABLES", "SESSION_TABLES", "TABLE_MAP", "SourceLocation", "campaign_connection",
           "campaign_table", "resolve_source", "source_sql"]
