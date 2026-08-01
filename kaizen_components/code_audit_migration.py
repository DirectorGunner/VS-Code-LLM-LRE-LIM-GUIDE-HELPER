"""Idempotent warm-schema reconciliation for Q11 inventory and Q12 profile contracts."""

from __future__ import annotations

import re
from typing import Any

from .code_vectors.control_schema import CODE_VECTOR_DDL, CODE_VECTOR_INDEXES


_TABLE = "code_vector_reranker_profiles"
_LEGACY_TABLE = "code_vector_reranker_profiles_pre_full_context"
_COLUMNS = (
    "reranker_profile_key",
    "profile_id",
    "generator_id",
    "generator_revision",
    "context_policy",
    "generator_config_json",
    "profile_sha256",
    "default_candidate_count",
    "maximum_candidate_count",
    "default_result_count",
    "preceding_line_count",
    "following_line_count",
    "query_token_limit",
    "pair_token_limit",
    "state",
    "failure_code",
    "created_at",
    "updated_at",
    "validated_at",
    "activated_at",
    "retired_at",
)


def _table_sql(conn: Any, table: str) -> str | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return str(row[0]) if row and row[0] else None


def _has_full_context_defaults(sql: str | None) -> bool:
    if sql is None:
        return False
    normalized = " ".join(sql.split()).casefold()
    return (
        "query_token_limit integer not null default 32768" in normalized
        and "pair_token_limit integer not null default 32768" in normalized
        and "pair_token_limit <= 32768" in normalized
    )


def _profile_indexes() -> list[str]:
    return [
        statement
        for statement in CODE_VECTOR_INDEXES
        if _TABLE in statement
    ]


def _drop_profile_indexes(conn: Any) -> None:
    for statement in _profile_indexes():
        match = re.search(r"\bINDEX IF NOT EXISTS ([A-Za-z0-9_]+)", statement)
        if not match:
            raise RuntimeError(f"cannot parse Q12 reranker index declaration: {statement}")
        conn.execute(f"DROP INDEX IF EXISTS {match.group(1)}")


def migrate_reranker_full_context_schema(conn: Any) -> None:
    """Rebuild only the reranker registry when warm DB defaults predate the 32K contract."""

    current_sql = _table_sql(conn, _TABLE)
    legacy_sql = _table_sql(conn, _LEGACY_TABLE)
    if _has_full_context_defaults(current_sql) and legacy_sql is None:
        return
    if current_sql is not None and not _has_full_context_defaults(current_sql):
        if legacy_sql is not None:
            raise RuntimeError("ambiguous Q12 reranker profile migration state")
        _drop_profile_indexes(conn)
        conn.execute(f"ALTER TABLE {_TABLE} RENAME TO {_LEGACY_TABLE}")
        current_sql = None
        legacy_sql = _table_sql(conn, _LEGACY_TABLE)
    if current_sql is None:
        declaration = next(
            statement
            for statement in CODE_VECTOR_DDL
            if f"CREATE TABLE IF NOT EXISTS {_TABLE}" in statement
        )
        conn.execute(declaration)
    if legacy_sql is not None:
        columns = ",".join(_COLUMNS)
        placeholders = ",".join("?" for _ in _COLUMNS)
        legacy_rows = conn.execute(
            f"SELECT {columns} FROM {_LEGACY_TABLE} ORDER BY reranker_profile_key"
        ).fetchall()
        for row in legacy_rows:
            conn.execute(
                f"INSERT OR IGNORE INTO {_TABLE} ({columns}) VALUES ({placeholders})",
                tuple(row),
            )
            copied = conn.execute(
                f"SELECT {columns} FROM {_TABLE} WHERE reranker_profile_key=?",
                (row[0],),
            ).fetchone()
            if copied is None or tuple(copied) != tuple(row):
                raise RuntimeError("Q12 reranker profile migration did not preserve every column")
        conn.execute(f"DROP TABLE {_LEGACY_TABLE}")
    for statement in _profile_indexes():
        conn.execute(statement)


def migrate_inventory_revision_schema(conn: Any) -> None:
    """Rename the Q11 inventory fence without changing its value."""

    columns = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(verification_code_inventory_state)").fetchall()
    }
    if "inventory_revision" in columns:
        return
    if "vector_inventory_revision" not in columns:
        raise RuntimeError("verification_code_inventory_state has no inventory revision column")
    before = conn.execute(
        "SELECT state_id,vector_inventory_revision,updated_at "
        "FROM verification_code_inventory_state ORDER BY state_id"
    ).fetchall()
    conn.execute(
        "ALTER TABLE verification_code_inventory_state "
        "RENAME COLUMN vector_inventory_revision TO inventory_revision"
    )
    after = conn.execute(
        "SELECT state_id,inventory_revision,updated_at "
        "FROM verification_code_inventory_state ORDER BY state_id"
    ).fetchall()
    if before != after:
        raise RuntimeError("inventory revision migration did not preserve every row")
