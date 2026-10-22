"""Bounded skill_context implementation functions."""

from __future__ import annotations

from typing import Any
from pathlib import Path

from kaizen_components.skill_management.core import path_text, skill_denial
from kaizen_components.message_display import capture, exception, text

from ..skill_context_support import (
    DB_PATH,
    KaizenDenied,
    _HEX64,
    _HOSTS,
    _PUBLICATION_STATUSES,
    _SAFE_REASON,
    json,
    plan_sha256,
    read_retry,
    schema_status,
    utc_text_hash,
)
from .inventory import (
    _discover_snapshot,
    _hosts,
    _inventory_material,
    _store_root,
)
def _plan(args: Any) -> tuple[dict[str, Any], Path]:
    root = _store_root(args)
    hosts = _hosts(args)
    records, orphan_surfaces, surface_conflicts, inventory_hash = _discover_snapshot(root, hosts)
    if surface_conflicts:
        raise skill_denial(
            "DENIED_SKILL_CONTEXT_ORPHAN_SURFACE"
            if all(conflict["orphan"] for conflict in surface_conflicts)
            else "DENIED_SKILL_CONTEXT_SURFACE_CONFLICT",
            {
                "orphan_surfaces": orphan_surfaces,
                "surface_conflicts": surface_conflicts,
                "required_action": text('core.manage.skills.planning.surfaces'),
            },
            exit_code=2,
        )
    portable_snapshot = [{key: value for key, value in record.items() if key != "content_hash"} for record in records]
    core = {
        "operation": "skill-context-sync",
        "store_root": path_text(root),
        "hosts": list(hosts),
        "inventory_hash": inventory_hash,
        "skill_count": len(records),
        "surface_count": sum(len(record["surfaces"]) for record in records),
        "skills": portable_snapshot,
    }
    return {**core, "plan_sha256": plan_sha256(core), "records": records}, root


def _require_context_tables() -> None:
    if not DB_PATH.is_file():
        raise skill_denial(
            "DENIED_SKILL_CONTEXT_SCHEMA_REQUIRED",
            {"required_action": text('core.manage.skills.planning.database', manage=capture(text('family.manage')), database=capture(text('area.database')), reconcile=capture(text('verb.reconcile')))},
            exit_code=1,
        )
    status = schema_status()
    if not status.get("schema_ok"):
        raise skill_denial(
            "DENIED_SKILL_CONTEXT_SCHEMA_REQUIRED",
            {"required_action": text('core.manage.skills.planning.schema', verify=capture(text('family.verify')), database=capture(text('area.database')), check=capture(text('verb.check')), manage=capture(text('family.manage')), reconcile=capture(text('verb.reconcile')))},
            exit_code=2,
        )
    required_columns = {
        "skill_context_syncs": {
            "id",
            "created_at",
            "completed_at",
            "status",
            "plan_hash",
            "inventory_hash",
            "skill_count",
            "surface_count",
            "hosts_json",
            "is_current",
            "summary",
            "content_hash",
        },
        "skill_contexts": {
            "id",
            "sync_id",
            "skill_name",
            "description",
            "skill_md_relpath",
            "skill_sha256",
            "package_sha256",
            "validation_status",
            "validation_errors_json",
            "publication_status",
            "publication_reason",
            "content_hash",
        },
        "skill_context_surfaces": {
            "id",
            "context_id",
            "host",
            "surface_relpath",
            "path_kind",
            "validation_status",
            "content_hash",
        },
        "skill_context_events": {
            "id",
            "sync_id",
            "created_at",
            "event_type",
            "skill_name",
            "summary",
            "payload_json",
            "content_hash",
        },
    }
    observed_columns = read_retry(
        lambda conn: {
            table: {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for table in required_columns
        }
    )
    missing_columns = sorted(
        f"{table}.{column}"
        for table, columns in required_columns.items()
        for column in columns - observed_columns[table]
    )
    if missing_columns:
        raise skill_denial(
            "DENIED_SKILL_CONTEXT_SCHEMA_REQUIRED",
            {
                "missing_columns": missing_columns,
                "required_action": text('core.manage.skills.planning.columns', manage=capture(text('family.manage')), database=capture(text('area.database')), reconcile=capture(text('verb.reconcile'))),
            },
            exit_code=1,
        )


def _read_current_rows(
    conn: Any,
) -> tuple[tuple[Any, ...] | None, list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Read one production-current snapshot from an existing connection."""
    sync = conn.execute(
        "SELECT id, created_at, completed_at, status, plan_hash, inventory_hash, skill_count, "
        "surface_count, hosts_json, content_hash FROM skill_context_syncs "
        "WHERE is_current = 1"
    ).fetchone()
    if sync is None:
        return None, [], []
    contexts = list(
        conn.execute(
            "SELECT id, skill_name, description, skill_md_relpath, skill_sha256, "
            "package_sha256, validation_status, validation_errors_json, publication_status, "
            "publication_reason, content_hash FROM skill_contexts "
            "WHERE sync_id = ? AND EXISTS (SELECT 1 FROM skill_context_syncs root "
            "WHERE root.id = skill_contexts.sync_id) ORDER BY skill_name",
            (sync[0],),
        ).fetchall()
    )
    surfaces = list(
        conn.execute(
            "SELECT s.context_id, s.host, s.surface_relpath, s.path_kind, s.validation_status, "
            "s.content_hash "
            "FROM skill_context_surfaces s JOIN skill_contexts c ON c.id = s.context_id "
            "JOIN skill_context_syncs root ON root.id = c.sync_id "
            "WHERE c.sync_id = ? ORDER BY c.skill_name, s.host",
            (sync[0],),
        ).fetchall()
    )
    return sync, contexts, surfaces


def _current_rows() -> tuple[tuple[Any, ...] | None, list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    _require_context_tables()
    result = read_retry(_read_current_rows)
    _verify_current_integrity(*result)
    return result


def _verify_current_integrity(
    sync: tuple[Any, ...] | None,
    contexts: list[tuple[Any, ...]],
    surfaces: list[tuple[Any, ...]],
) -> None:
    """Fail closed when routing metadata no longer matches its stored hashes."""
    if sync is None:
        return
    try:
        if not _HEX64.fullmatch(str(sync[4] or "")) or not _HEX64.fullmatch(str(sync[5] or "")):
            raise exception(ValueError, 'core.manage.skills.integrity.plan_hash')
        hosts = json.loads(sync[8])
        if (
            not isinstance(hosts, list)
            or hosts != [host for host in _HOSTS if host in hosts]
            or any(host not in _HOSTS for host in hosts)
        ):
            raise exception(ValueError, 'core.manage.skills.integrity.hosts')
        if int(sync[6]) != len(contexts) or int(sync[7]) != len(surfaces):
            raise exception(ValueError, 'core.manage.skills.integrity.counts')
        sync_material = {
            "status": sync[3],
            "plan_hash": sync[4],
            "inventory_hash": sync[5],
            "skill_count": sync[6],
            "surface_count": sync[7],
            "hosts": hosts,
        }
        if utc_text_hash(sync_material) != sync[9]:
            raise exception(ValueError, 'core.manage.skills.integrity.snapshot')
        by_context: dict[str, list[dict[str, str]]] = {}
        for context_id, host, relpath, path_kind, validation_status, content_hash in surfaces:
            surface = {
                "host": host,
                "surface_relpath": relpath,
                "path_kind": path_kind,
                "validation_status": validation_status,
            }
            if utc_text_hash(surface) != content_hash:
                raise exception(ValueError, 'core.manage.skills.integrity.surface', context_id=capture(context_id), host=capture(host))
            surface["content_hash"] = content_hash
            by_context.setdefault(context_id, []).append(surface)
        verified_records: list[dict[str, Any]] = []
        for row in contexts:
            (
                context_id,
                name,
                description,
                relpath,
                skill_hash,
                package_hash,
                validation,
                errors_json,
                publication_status,
                publication_reason,
                content_hash,
            ) = row
            if publication_status not in _PUBLICATION_STATUSES or not _SAFE_REASON.fullmatch(
                str(publication_reason or "")
            ):
                raise exception(ValueError, 'core.manage.skills.integrity.publication', name=capture(name))
            record = {
                "name": name,
                "description": description,
                "skill_md_relpath": relpath,
                "skill_sha256": skill_hash,
                "package_sha256": package_hash,
                "validation_status": validation,
                "validation_errors": json.loads(errors_json),
                "publication_status": publication_status,
                "publication_reason": publication_reason,
                "surfaces": sorted(by_context.get(context_id, []), key=lambda item: _HOSTS.index(item["host"])),
            }
            if utc_text_hash(record) != content_hash:
                raise exception(ValueError, 'core.manage.skills.integrity.context', name=capture(name))
            record["content_hash"] = content_hash
            verified_records.append(record)
        _portable, observed_inventory_hash = _inventory_material(
            sorted(verified_records, key=lambda item: str(item["name"]).casefold())
        )
        if observed_inventory_hash != sync[5]:
            raise exception(ValueError, 'core.manage.skills.integrity.inventory')
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise skill_denial(
            "DENIED_SKILL_CONTEXT_INTEGRITY",
            {
                "reason": capture(error, conversion="s"),
                "required_action": text('core.manage.skills.planning.integrity', manage=capture(text('family.manage')), skills=capture(text('area.skills')), reconcile=capture(text('verb.reconcile'))),
            },
            exit_code=2,
        ) from error


