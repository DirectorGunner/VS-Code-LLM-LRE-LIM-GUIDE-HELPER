"""Purge plan constants, table metadata, and the row helpers that planning and applying a record purge share."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import command, word

import re
from dataclasses import dataclass
from typing import Any

from kaizen_components.code_vectors.control_schema import CODE_VECTOR_TABLES
from kaizen_components.db_schema import REFERENCES, schema_manifest
from kaizen_components.db_schema_additive import ROOT_RECORD_TABLES
from kaizen_components.denials import KaizenDenied


PLAN_VERSION = 1
PURGE_ACTIONS = frozenset({"plan", "apply"})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Apply reads its action and confirmation from the same file that carries the saved plan, so the
# confirmation reaches the hash as delivered and is removed before it is recomputed.
_APPLY_ONLY_KEYS = frozenset({"confirm_plan"})
_RETAINED_TABLES = frozenset({"tests"})
_VECTOR_TABLES = frozenset({"vector_corpora", *CODE_VECTOR_TABLES})
# Roots that bind to another record by a SOFT link, annotation_notes.target_id,
# irl_prediction.record_id, which the purge closure does NOT follow, as its own
# PURGE_SOFT_LINKS_NOT_EXPANDED advisory states. Each is therefore targetable in its own right:
# closure runs owner-to-child, so a soft-linked row whose owner is purged would otherwise be
# reachable by no sanctioned path. content_store is here for the same reason, a store registration
# being a root whose objects follow it through the declared references. blocker is a target in its
# own right because a blocker the owner deletes stops a task revision that stays: the closure walks
# from the blocker to its events, never up to the task.
_SOFT_LINKED_ROOT_TABLES = frozenset({
    "annotation_notes", "irl_prediction", "content_store", "blocker",
})
_ORDINARY_ROOT_TABLES = frozenset(ROOT_RECORD_TABLES) | _SOFT_LINKED_ROOT_TABLES


@dataclass(frozen=True, slots=True)
class TableMeta:
    columns: tuple[str, ...]
    primary_key: tuple[str, ...]


def _deny(code: str, *, exit_code: int = 2, **fields: Any) -> KaizenDenied:
    return KaizenDenied(code, fields, exit_code=exit_code)


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _jsonable(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"bytes_hex": value.hex()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


def _sort_key(value: Any) -> str:
    return json_text(_jsonable(value), sort_keys=True, separators=(",", ":"))


def _table_meta(conn: Any, table: str, cache: dict[str, TableMeta]) -> TableMeta:
    if table in cache:
        return cache[table]
    rows = conn.execute(f"PRAGMA table_info({_quote_identifier(table)})").fetchall()
    if not rows:
        raise _deny(
            "DENIED_PURGE_TABLE_MISSING",
            table=table,
            required_action=word('runtime.manage.purge.table_missing', command_manage_database_reconcile=command('manage', 'database', 'reconcile')),
        )
    columns = tuple(str(row[1]) for row in rows)
    primary_key = tuple(
        str(row[1]) for row in sorted((row for row in rows if int(row[5]) > 0), key=lambda row: int(row[5]))
    )
    if not primary_key:
        raise _deny(
            "DENIED_PURGE_TABLE_UNADDRESSABLE",
            table=table,
            required_action=word('runtime.manage.purge.primary_key'),
        )
    meta = TableMeta(columns=columns, primary_key=primary_key)
    cache[table] = meta
    return meta


def _soft_link_advisories(conn: Any) -> list[dict[str, str]]:
    """List schema columns deliberately excluded from the structural REFERENCES closure."""
    declared = {(child, column) for child, column, _parent, _parent_column in REFERENCES}
    special = {
        ("verification_events", "proof_id"): "proof annotation has no declared structural parent",
    }
    findings: list[dict[str, str]] = []
    for table in sorted(schema_manifest()["tables"]):
        rows = conn.execute(f"PRAGMA table_info({_quote_identifier(table)})").fetchall()
        for column in sorted(str(row[1]) for row in rows):
            key = (table, column)
            reason = special.get(key)
            if reason is None and column.endswith("task_id") and key not in declared:
                reason = "optional task annotation excluded from structural ownership"
            if reason is not None:
                findings.append({"table": table, "column": column, "reason": reason})
    return findings


def _row_dict(meta: TableMeta, row: Any) -> dict[str, Any]:
    return dict(zip(meta.columns, row))


def _row_key(meta: TableMeta, row: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(row[column] for column in meta.primary_key)


def _key_output(meta: TableMeta, key: tuple[Any, ...]) -> Any:
    if len(key) == 1:
        return _jsonable(key[0])
    return {column: _jsonable(value) for column, value in zip(meta.primary_key, key)}
