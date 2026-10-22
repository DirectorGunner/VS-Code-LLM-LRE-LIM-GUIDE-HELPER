"""Lossless provider evidence relocation inside the caller's transaction."""

from __future__ import annotations

from kaizen_components.message_display import Message, text
from kaizen_components.denial_display import attach_denial

import hashlib
import json
from typing import NoReturn

from ..denials import KaizenDenied
from .campaign_schema import PROVIDER_REFERENCES, ensure_campaign_schema
from .storage import PROVIDER_TABLES, SESSION_TABLES, TABLE_MAP


def deny(reason, **fields) -> NoReturn:
    raise attach_denial(KaizenDenied("DENIED_CAMPAIGN_STORAGE", {
        "reason": reason.canonical if isinstance(reason, Message) else reason, **fields,
        "required_action": (text('runtime.manage.session_intake.move.action')).canonical,
    }, exit_code=2), reason=reason, required_action=text('runtime.manage.session_intake.move.action'))


def columns(conn, table):
    return tuple(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))


def selections(provider, source_ids=None):
    """Select a complete closure from declared containment edges, without temporary objects."""
    root = SESSION_TABLES[provider]
    field = f"{provider}_session_id"
    where = f"id IN (SELECT {field} FROM provider_session_member WHERE provider=?)"
    params = (provider,)
    if source_ids is not None:
        ids = tuple(sorted(set(source_ids)))
        where += " AND id IN (" + ",".join("?" for _ in ids) + ")" if ids else " AND 0"
        params += ids
    selected = {root: where}
    for table in PROVIDER_TABLES[provider][1:]:
        edge = next((field, parent, key) for child, field, parent, key in PROVIDER_REFERENCES[provider]
                    if child == table and parent in selected)
        field, parent, key = edge
        selected[table] = f"{field} IN (SELECT {key} FROM {parent} WHERE {selected[parent]})"
    return selected, params


def fingerprint(conn, table, where="1", params=(), projection="*"):
    digest, count = hashlib.sha256(), 0
    for row in conn.execute(f"SELECT {projection} FROM {table} WHERE {where} ORDER BY id", params):
        digest.update(json.dumps(tuple(row), ensure_ascii=True, separators=(",", ":"),
                                 allow_nan=False).encode("ascii") + b"\n")
        count += 1
    return {"rows": count, "sha256": digest.hexdigest()}


def validate_members(conn, provider, source_ids=None):
    root, target = SESSION_TABLES[provider], TABLE_MAP[SESSION_TABLES[provider]]
    field = f"{provider}_session_id"
    present = bool(columns(conn, target))
    joined = f"LEFT JOIN {target} c ON c.id=m.{field}" if present else ""
    missing = "s.id IS NULL AND c.id IS NULL" if present else "s.id IS NULL"
    conflict = " OR (s.id IS NOT NULL AND c.id IS NOT NULL)" if present else ""
    row = conn.execute(
        f"SELECT m.id FROM provider_session_member m LEFT JOIN {root} s ON s.id=m.{field} "
        f"{joined} LEFT JOIN provider_session_group g ON g.id=m.group_id "
        f"WHERE m.provider=? AND (g.id IS NULL OR ({missing}){conflict}) LIMIT 1", (provider,)).fetchone()
    if row:
        deny(text('runtime.manage.session_intake.move.membership'), member_id=row[0])
    if source_ids is not None:
        held = {row[0] for row in conn.execute(
            f"SELECT {field} FROM provider_session_member WHERE provider=?", (provider,))}
        if not set(source_ids) <= held:
            deny(text('runtime.manage.session_intake.move.registered'), provider=provider)
    if present:
        duplicate = conn.execute(f"SELECT s.id FROM {root} s JOIN {target} c "
                                 "ON c.id=s.id OR c.native_session_id=s.native_session_id LIMIT 1").fetchone()
        if duplicate:
            deny(text('runtime.manage.session_intake.move.identity'), source_id=duplicate[0])


def validate_references(conn, provider, selected, params, *, campaign=False):
    """Prove declared links of moved evidence stay within its closure or shared audit receipts."""
    for child, field, parent, key in PROVIDER_REFERENCES[provider]:
        child_table = TABLE_MAP[child] if campaign else child
        parent_table = TABLE_MAP[parent] if campaign and parent in TABLE_MAP else parent
        # The original closure remains readable until every target has been verified.
        scope = f"id IN (SELECT id FROM {child} WHERE {selected[child]})"
        parent_scope = f" AND p.{key} IN (SELECT {key} FROM {parent} WHERE {selected[parent]})" \
            if parent in selected else ""
        row = conn.execute(
            f"SELECT c.id FROM {child_table} c WHERE c.{field} IS NOT NULL AND c.{scope} "
            f"AND NOT EXISTS (SELECT 1 FROM {parent_table} p WHERE p.{key}=c.{field}{parent_scope}) LIMIT 1",
            params + (params if parent in selected else ()),
        ).fetchone()
        if row:
            deny(text('runtime.manage.session_intake.move.reference'), table=child, field=field, row_id=row[0])
        if not campaign and parent in selected:
            outside = conn.execute(
                f"SELECT id FROM {child} WHERE {field} IN (SELECT {key} FROM {parent} "
                f"WHERE {selected[parent]}) AND id NOT IN (SELECT id FROM {child} "
                f"WHERE {selected[child]}) LIMIT 1", params + params).fetchone()
            if outside:
                deny(text('runtime.manage.session_intake.move.outside'), table=child, field=field, row_id=outside[0])


def relocate_sources(conn, provider, source_ids=None):
    """Copy and verify every value before removing originals; never commit the caller's transaction."""
    validate_members(conn, provider, source_ids)
    selected, params = selections(provider, source_ids)
    if not conn.execute(f"SELECT 1 FROM {SESSION_TABLES[provider]} "
                        f"WHERE {selected[SESSION_TABLES[provider]]} LIMIT 1", params).fetchone():
        return {}
    ensure_campaign_schema(conn, provider)
    validate_references(conn, provider, selected, params)
    from .campaign_links import capture_links, verify_links

    optional = capture_links(conn, selected, params) if provider == "codex" else []
    proofs = {}
    for table, where in selected.items():
        target = TABLE_MAP[table]
        if set(columns(conn, table)) != set(columns(conn, target)):
            deny(text('runtime.manage.session_intake.move.columns'), table=table)
        before = fingerprint(conn, table, where, params)
        names = ",".join('"' + column + '"' for column in columns(conn, table))
        conn.execute(f"INSERT INTO {target} ({names}) SELECT {names} FROM {table} WHERE {where}", params)
        after = fingerprint(conn, target, f"id IN (SELECT id FROM {table} WHERE {where})", params, names)
        if before != after:
            deny(text('runtime.manage.session_intake.move.copy'), table=table)
        proofs[table] = before
    validate_references(conn, provider, selected, params, campaign=True)
    for table, where in reversed(tuple(selected.items())):
        conn.execute(f"DELETE FROM {table} WHERE {where}", params)
    validate_members(conn, provider, source_ids)
    if optional:
        verify_links(conn, optional)
    return proofs
