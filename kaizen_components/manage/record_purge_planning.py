"""Resolve purge targets, close them over the declared references, order the deletes, and assemble the plan."""

from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any

from kaizen_components.db_schema import REFERENCES, schema_manifest
from kaizen_components.hashing import utc_text_hash
from kaizen_components.plan_qa_schema import QUESTION_ANCHOR_TABLES

from .record_purge_tables import (
    PLAN_VERSION,
    TableMeta,
    _APPLY_ONLY_KEYS,
    _ORDINARY_ROOT_TABLES,
    _RETAINED_TABLES,
    _VECTOR_TABLES,
    _deny,
    _jsonable,
    _key_output,
    _quote_identifier,
    _row_dict,
    _row_key,
    _soft_link_advisories,
    _sort_key,
    _table_meta,
)


def _normalize_target_spec(payload: dict[str, Any]) -> list[dict[str, Any]]:
    targets = payload.get("targets")
    if not isinstance(targets, list) or not targets:
        raise _deny(
            "DENIED_PURGE_TARGETS_REQUIRED",
            required_action=(
                word('runtime.manage.purge.targets_example')
            ),
        )
    manifest_tables = set(schema_manifest()["tables"])
    merged: dict[str, dict[str, Any]] = {}
    for index, target in enumerate(targets):
        if not isinstance(target, dict):
            raise _deny(
                "DENIED_PURGE_TARGET_INVALID",
                target_index=index,
                required_action=word('runtime.manage.purge.target_shape'),
            )
        table = target.get("table")
        record_ids = target.get("record_ids")
        if not isinstance(table, str) or not table.strip():
            raise _deny("DENIED_PURGE_TABLE_REQUIRED", target_index=index)
        table = table.strip()
        if table not in manifest_tables:
            raise _deny(
                "DENIED_PURGE_TABLE_OUTSIDE_MANIFEST",
                table=table,
                required_action=word('runtime.manage.purge.target_table'),
            )
        if table in _RETAINED_TABLES:
            raise _deny(
                "DENIED_PURGE_RETAINED_TABLE",
                table=table,
                required_action=word('runtime.manage.purge.retained_rows'),
            )
        if table in _VECTOR_TABLES or table.startswith("verification_code_"):
            raise _deny(
                "DENIED_PURGE_VECTOR_OR_DERIVED_TABLE",
                table=table,
                required_action=word('runtime.manage.purge.derived_state'),
            )
        if table not in _ORDINARY_ROOT_TABLES:
            raise _deny(
                "DENIED_PURGE_TABLE_NOT_ORDINARY_ROOT",
                table=table,
                required_action=word('runtime.manage.purge.owning_root', command_manage_database_purge=command('manage', 'database', 'purge')),
            )
        if not isinstance(record_ids, list) or not record_ids:
            raise _deny(
                "DENIED_PURGE_RECORD_IDS_REQUIRED",
                table=table,
                required_action=word('runtime.manage.purge.record_ids_empty'),
            )
        bucket = merged.setdefault(table, {})
        for record_id in record_ids:
            if isinstance(record_id, bool) or not isinstance(record_id, (str, int)):
                raise _deny(
                    "DENIED_PURGE_RECORD_ID_INVALID",
                    table=table,
                    record_id=record_id,
                    required_action=word('runtime.manage.purge.record_id_type'),
                )
            if isinstance(record_id, str) and not record_id.strip():
                raise _deny("DENIED_PURGE_RECORD_ID_INVALID", table=table, record_id=record_id)
            bucket[_sort_key(record_id)] = record_id
    return [
        {"table": table, "record_ids": [bucket[key] for key in sorted(bucket)]}
        for table, bucket in sorted(merged.items())
    ]


def _target_rows(
    conn: Any,
    targets: list[dict[str, Any]],
    meta_cache: dict[str, TableMeta],
) -> tuple[dict[str, dict[tuple[Any, ...], dict[str, Any]]], list[dict[str, Any]]]:
    selected: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {}
    canonical_targets: list[dict[str, Any]] = []
    for target in targets:
        table = target["table"]
        meta = _table_meta(conn, table, meta_cache)
        if len(meta.primary_key) != 1:
            raise _deny(
                "DENIED_PURGE_COMPOSITE_TARGET",
                table=table,
                primary_key=list(meta.primary_key),
                required_action=word('runtime.manage.purge.stable_root'),
            )
        pk = meta.primary_key[0]
        table_rows = selected.setdefault(table, {})
        actual_ids: list[Any] = []
        for requested_id in target["record_ids"]:
            raw = conn.execute(
                f"SELECT * FROM {_quote_identifier(table)} WHERE {_quote_identifier(pk)} = ?",
                (requested_id,),
            ).fetchone()
            if raw is None:
                raise _deny(
                    "DENIED_PURGE_RECORD_NOT_FOUND",
                    exit_code=1,
                    table=table,
                    record_id=requested_id,
                    required_action=word('runtime.manage.purge.record_missing'),
                )
            row = _row_dict(meta, raw)
            key = _row_key(meta, row)
            table_rows[key] = row
            actual_ids.append(key[0])
        canonical_targets.append(
            {"table": table, "record_ids": sorted(actual_ids, key=_sort_key)}
        )
    return selected, canonical_targets


def _relationships() -> list[tuple[str, str, str, str]]:
    """Every declared reference, a parent that is a view opened onto each table it unions."""
    return sorted({
        (child, column, table, parent_column)
        for child, column, parent, parent_column in REFERENCES
        for table in QUESTION_ANCHOR_TABLES.get(parent, (parent,))
    })


def _expand_reference_closure(
    conn: Any,
    selected: dict[str, dict[tuple[Any, ...], dict[str, Any]]],
    meta_cache: dict[str, TableMeta],
) -> None:
    manifest_tables = set(schema_manifest()["tables"])
    relationships = _relationships()
    changed = True
    while changed:
        changed = False
        for child_table, child_column, parent_table, parent_column in relationships:
            if parent_table not in selected or not selected[parent_table]:
                continue
            if child_table not in manifest_tables:
                raise _deny(
                    "DENIED_PURGE_REFERENCE_OUTSIDE_MANIFEST",
                    table=child_table,
                    required_action=word('runtime.manage.purge.references_cycle'),
                )
            values = {
                row[parent_column]
                for row in selected[parent_table].values()
                if row.get(parent_column) is not None
            }
            if not values:
                continue
            child_meta = _table_meta(conn, child_table, meta_cache)
            ordered_values = sorted(values, key=_sort_key)
            child_rows = selected.setdefault(child_table, {})
            for start in range(0, len(ordered_values), 400):
                chunk = ordered_values[start:start + 400]
                placeholders = ",".join("?" for _value in chunk)
                rows = conn.execute(
                    f"SELECT * FROM {_quote_identifier(child_table)} "
                    f"WHERE {_quote_identifier(child_column)} IN ({placeholders})",
                    tuple(chunk),
                ).fetchall()
                for raw in rows:
                    row = _row_dict(child_meta, raw)
                    key = _row_key(child_meta, row)
                    if key not in child_rows:
                        child_rows[key] = row
                        changed = True
            if not child_rows:
                selected.pop(child_table, None)


def _delete_order(tables: set[str]) -> list[str]:
    edges = {
        (child, parent)
        for child, _child_column, parent, _parent_column in _relationships()
        if child in tables and parent in tables and child != parent
    }
    indegree = {table: 0 for table in tables}
    outgoing: dict[str, set[str]] = {table: set() for table in tables}
    for child, parent in edges:
        if parent not in outgoing[child]:
            outgoing[child].add(parent)
            indegree[parent] += 1
    ready = sorted(table for table, degree in indegree.items() if degree == 0)
    ordered: list[str] = []
    while ready:
        table = ready.pop(0)
        ordered.append(table)
        for parent in sorted(outgoing[table]):
            indegree[parent] -= 1
            if indegree[parent] == 0:
                ready.append(parent)
                ready.sort()
    ordered.extend(sorted(tables - set(ordered)))
    return ordered


def _table_plan(
    table: str,
    rows_by_key: dict[tuple[Any, ...], dict[str, Any]],
    meta: TableMeta,
) -> dict[str, Any]:
    ordered = sorted(rows_by_key.items(), key=lambda item: _sort_key(item[0]))
    rows = [
        {column: _jsonable(row[column]) for column in meta.columns}
        for _key, row in ordered
    ]
    return {
        "table": table,
        "primary_key": list(meta.primary_key),
        "record_ids": [_key_output(meta, key) for key, _row in ordered],
        "count": len(ordered),
        "rows_sha256": utc_text_hash({"columns": list(meta.columns), "rows": rows}),
    }


def _plan_sha256(plan: dict[str, Any]) -> str:
    return utc_text_hash(
        {key: value for key, value in plan.items() if key not in {"plan_sha256", "status"}}
    )


def _saved_plan_identity(payload: dict[str, Any]) -> dict[str, Any]:
    """The saved plan as `action plan` emitted it, before apply's own keys were added to the file.

    Apply names its action and confirmation in the one payload file, which also has to carry the
    plan whole. Hashing that file as delivered describes the apply request rather
    than the planned target state, so the plan's own identity is restored here and hashed instead.
    """

    body = {key: value for key, value in payload.items() if key not in _APPLY_ONLY_KEYS}
    body["action"] = "plan"
    return body


def _assemble_plan(
    conn: Any,
    payload: dict[str, Any],
    *,
    planned_at: str,
) -> tuple[
    dict[str, Any],
    dict[str, dict[tuple[Any, ...], dict[str, Any]]],
    dict[str, TableMeta],
]:
    targets = _normalize_target_spec(payload)
    meta_cache: dict[str, TableMeta] = {}
    selected, canonical_targets = _target_rows(conn, targets, meta_cache)
    _expand_reference_closure(conn, selected, meta_cache)
    from kaizen_components.delegation_conversion import protect_conversion_receipts

    protect_conversion_receipts(conn, selected)
    from kaizen_components.plan_revision_archive import protect_archive

    protect_archive(conn, selected)
    if selected.get("artifacts"):
        from kaizen_components.design_specs import assert_artifacts_unreferenced

        assert_artifacts_unreferenced(conn, [row["id"] for row in selected["artifacts"].values()])
    if selected.get("operation_receipt"):
        from kaizen_components.design_specs import assert_receipts_unreferenced

        assert_receipts_unreferenced(conn, [row["request_id"] for row in selected["operation_receipt"].values()])
    tables = [
        _table_plan(table, selected[table], _table_meta(conn, table, meta_cache))
        for table in sorted(selected)
        if selected[table]
    ]
    counts = {entry["table"]: entry["count"] for entry in tables}
    plan: dict[str, Any] = {
        "status": "OK",
        "operation": "record-purge",
        "action": "plan",
        "plan_version": PLAN_VERSION,
        "planned_at": planned_at,
        "targets": canonical_targets,
        "schema_manifest_sha256": utc_text_hash(schema_manifest()),
        "references_sha256": utc_text_hash({"references": [list(row) for row in sorted(set(REFERENCES))]}),
        "delete_order": _delete_order(set(counts)),
        "tables": tables,
        "counts": counts,
        "total_count": sum(counts.values()),
        "advisory_findings": [
            {
                "code": "PURGE_SOFT_LINKS_NOT_EXPANDED",
                "effect": "surviving rows may retain textual ids of purged records",
                "columns": _soft_link_advisories(conn),
            }
        ],
        "ids_reused": False,
        "id_reuse_contract": "purged record ids remain retired and are never allocated again",
        "required_action": (
            word('runtime.manage.required_action.save_complete_json_plan')
        ),
    }
    plan["plan_sha256"] = _plan_sha256(plan)
    return plan, selected, meta_cache
