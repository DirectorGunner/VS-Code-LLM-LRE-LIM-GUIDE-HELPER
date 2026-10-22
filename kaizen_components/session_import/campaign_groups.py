"""Typed campaign membership with atomic relocation of intact provider evidence."""

from __future__ import annotations

from kaizen_components.language_text import word

import ntpath
import posixpath
import re
from pathlib import Path
from typing import Any, NoReturn

from ..db import now, read_retry, write_tx
from ..denials import KaizenDenied
from ..paths import stored_path
from ..planning_support import reject_unknown
from .group_schema import ensure_groups, groups_present
from .campaign_schema import ensure_campaign_schema
from .campaign_migration import relocate_sources
from .storage import resolve_source
from .writer_support import insert_row

PROVIDERS = ("claude", "codex")
MAX_MEMBERS = 50000


def _deny(reason: str, **fields) -> NoReturn:
    raise KaizenDenied("DENIED_CAMPAIGN_GROUP", {
        "reason": reason, **fields,
        "required_action": word('runtime.manage.session.group_recovery'),
    }, exit_code=2)


def _text(payload, field, maximum):
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        _deny(word('runtime.manage.session.group_text_invalid'), field=field)
    return value.strip()


def _contract(payload):
    reject_unknown(payload, ("campaign_path", "title", "evidence_ref", "members", "apply"))
    group = {key: _text(payload, key, limit) for key, limit in (
        ("campaign_path", 2048), ("title", 512), ("evidence_ref", 16384))}
    path = group["campaign_path"].replace("\\", "/")
    if not (posixpath.isabs(path) or ntpath.isabs(path)):
        _deny(word('runtime.manage.session.group_path_absolute'))
    members = payload.get("members")
    if not isinstance(members, list) or not 1 <= len(members) <= MAX_MEMBERS:
        _deny(word('runtime.manage.session.group_members_bounded'), maximum=MAX_MEMBERS)
    seen = set()
    for member in members:
        if not isinstance(member, dict):
            _deny(word('runtime.manage.session.group_member_object'))
        reject_unknown(member, ("provider", "native_session_id", "verified_prefix_bytes", "verified_prefix_sha256"))
        provider = member.get("provider")
        identity = _text(member, "native_session_id", 2048)
        size, digest = member.get("verified_prefix_bytes"), member.get("verified_prefix_sha256")
        if provider not in PROVIDERS or type(size) is not int or size < 0 or not isinstance(digest, str) \
                or re.fullmatch("[0-9a-f]{64}", digest) is None:
            _deny(word('runtime.manage.session.group_prefix_invalid'), native_session_id=identity)
        key = provider, identity
        if key in seen:
            _deny(word('runtime.manage.session.group_member_duplicate'), native_session_id=identity)
        seen.add(key)
    if type(payload.get("apply", False)) is not bool:
        _deny(word('runtime.manage.session.group_apply_boolean'))
    # The row holds the stored form, the key a transcript's working folder is matched against, so a campaign under
    # no named folder is refused here, where it would be stored.
    group["campaign_path"] = stored_path(Path(path))
    return group, members


def _held_group(conn, group):
    if not groups_present(conn):
        return None
    row = conn.execute("SELECT id,title,evidence_ref FROM provider_session_group "
                       "WHERE campaign_path=?", (group["campaign_path"],)).fetchone()
    if row and (row[1], row[2]) != (group["title"], group["evidence_ref"]):
        _deny(word('runtime.manage.session.group_metadata_changed'), group_id=row[0])
    return row[0] if row else None


def _members(conn, members, group_id):
    existing = groups_present(conn)
    resolved = []
    for member in members:
        provider = member["provider"]
        location = resolve_source(conn, provider, member["native_session_id"])
        if location is None:
            _deny(word('runtime.manage.session.group_member_missing'), native_session_id=member["native_session_id"])
        row = location.row
        if (row["verified_prefix_bytes"], row["verified_prefix_sha256"]) != (
                member["verified_prefix_bytes"], member["verified_prefix_sha256"]):
            _deny(word('runtime.manage.session.group_prefix_changed'), native_session_id=member["native_session_id"])
        held = conn.execute(f"SELECT group_id FROM provider_session_member WHERE {provider}_session_id=?",
                            (row["id"],)).fetchone() if existing else None
        if held and held[0] != group_id:
            _deny(word('runtime.manage.session.group_member_assigned'), native_session_id=member["native_session_id"],
                  group_id=held[0])
        resolved.append((member, row["id"], held is not None))
    return resolved


def group_sessions(payload: dict[str, Any]) -> dict[str, Any]:
    """Preview or atomically group and relocate an explicit verified source set."""
    group, members = _contract(payload)
    apply = payload.get("apply", False)

    def operation(conn, _attempt=0):
        if apply:
            ensure_groups(conn)
        group_id = _held_group(conn, group)
        resolved = _members(conn, members, group_id)
        created = group_id is None
        new = sum(not held for _, _, held in resolved)
        if apply:
            stamp = now()
            if created:
                group_id = insert_row(conn, "provider_session_group", "psg", {**group, "created_at": stamp})
            for member, session_id, held in resolved:
                if not held:
                    insert_row(conn, "provider_session_member", "psm", {
                        "group_id": group_id, "provider": member["provider"],
                        f"{member['provider']}_session_id": session_id,
                        "verified_prefix_bytes": member["verified_prefix_bytes"],
                        "verified_prefix_sha256": member["verified_prefix_sha256"], "created_at": stamp})
            for provider in sorted({member["provider"] for member, _, _ in resolved}):
                ensure_campaign_schema(conn, provider)
                relocate_sources(conn, provider, [session_id for member, session_id, _ in resolved
                                                  if member["provider"] == provider])
        return {"status": "OK", "applied": apply, "group_id": group_id, "created": created and apply,
                "campaign_path": group["campaign_path"],
                "members": len(resolved), "added": new if apply else 0, "would_add": new,
                "already_grouped": len(resolved) - new}

    if not apply:
        return read_retry(operation)
    providers = tuple(sorted({member["provider"] for member in members}))
    return write_tx(operation, session_import_providers=providers)


def attach_session(conn, group_id, imported):
    """An explicitly assigned imported transcript inherits one existing campaign run."""
    if not isinstance(group_id, str) or not group_id.strip():
        _deny(word('runtime.manage.session.group_id_required'))
    ensure_groups(conn)
    if conn.execute("SELECT 1 FROM provider_session_group WHERE id=?", (group_id,)).fetchone() is None:
        _deny(word('runtime.manage.session.group_unknown'), group_id=group_id)
    provider, session_id = imported["provider"], imported["session_id"]
    location = resolve_source(conn, provider, imported["native_session_id"])
    if location is None or location.row["id"] != session_id:
        _deny(word('runtime.manage.session.group_source_identity'), native_session_id=imported["native_session_id"])
    size, digest = location.row["verified_prefix_bytes"], location.row["verified_prefix_sha256"]
    member = {"provider": provider, "native_session_id": imported["native_session_id"],
              "verified_prefix_bytes": size, "verified_prefix_sha256": digest}
    _, _, held = _members(conn, [member], group_id)[0]
    if not held:
        insert_row(conn, "provider_session_member", "psm", {
            "group_id": group_id, "provider": provider, f"{provider}_session_id": session_id,
            "verified_prefix_bytes": size, "verified_prefix_sha256": digest, "created_at": now()})
    ensure_campaign_schema(conn, provider)
    relocate_sources(conn, provider, [session_id])
    imported["logical_session_id"] = group_id
