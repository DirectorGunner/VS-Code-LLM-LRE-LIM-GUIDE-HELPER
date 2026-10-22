"""Address-only responsive skill bindings on plan and task records.

A binding is an ADDRESS (skill name, store-relative path, optional line span,
expected content sha256, one reason line), never content. Inlined skill prose
is rejected at the payload boundary. Bindings are revision-promoted: they ride
plan create, task create, and plan revise payloads and bind to the exact record revision that carried them.
Resolution happens at assembly time against the live store with hash
checks and stamps the current skill-context sync id; a mismatch reports stale, a missing
path reports missing, and nothing is ever silently inlined or substituted.
Inclusion is awareness, never a compliance claim.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components.skill_management.core import skill_denial
from kaizen_components.message_display import capture, text

import hashlib
from pathlib import Path
from typing import Any, NoReturn, TypeGuard

from .db import new_id, now, read_retry
from .hashing import utc_text_hash
from .planning_support import creator_provenance

_ALLOWED_KEYS = frozenset({
    "skill", "path", "line_start", "line_end", "content_sha256", "reason",
    "discovery_source",
})
_MAX_ENTRY_BYTES = 512
MAX_BINDINGS = 32


def _deny(code: str, **fields: Any) -> NoReturn:
    raise skill_denial(code, fields, exit_code=2)


def _text(value: object) -> TypeGuard[str]:
    """A binding field holding text beyond whitespace."""

    return isinstance(value, str) and bool(value.strip())


def validate_bindings(raw: Any) -> list[dict[str, Any]]:
    """Validate one payload's skill_bindings list; address-only, bounded."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        _deny("DENIED_SKILL_BINDING_INVALID",
              required_action=text('core.manage.skills.binding.list', field=capture(text('field.skill_bindings'))))
    if len(raw) > MAX_BINDINGS:
        _deny("DENIED_SKILL_BINDING_BOUND", maximum=MAX_BINDINGS, observed=len(raw),
              required_action=text('core.manage.skills.binding.maximum', maximum=capture(MAX_BINDINGS)))
    validated: list[dict[str, Any]] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            _deny("DENIED_SKILL_BINDING_INVALID", index=index,
                  required_action=text('core.manage.skills.binding.object'))
        unknown = set(entry) - _ALLOWED_KEYS
        if unknown:
            # Any content-bearing key (content, text, body, prose...) lands here:
            # a binding is an address, never inlined skill prose.
            _deny("DENIED_SKILL_BINDING_CONTENT_INLINE", index=index,
                  unknown_fields=sorted(unknown),
                  required_action=text('core.manage.skills.binding.address'))
        serialized = json_text(entry, sort_keys=True)
        if len(serialized.encode("utf-8")) > _MAX_ENTRY_BYTES:
            _deny("DENIED_SKILL_BINDING_BOUND", index=index,
                  maximum_entry_bytes=_MAX_ENTRY_BYTES,
                  required_action=text('core.manage.skills.binding.bytes', maximum=capture(_MAX_ENTRY_BYTES)))
        skill = entry.get("skill")
        path = entry.get("path")
        sha = entry.get("content_sha256")
        reason = entry.get("reason")
        if not (_text(skill) and _text(path) and _text(sha) and _text(reason)):
            _deny("DENIED_SKILL_BINDING_INVALID", index=index,
                  required_action=text('core.manage.skills.binding.required', skill=capture(text('field.skill')), path=capture(text('field.path')), content_sha256=capture(text('field.content_sha256')), reason=capture(text('field.reason'))))
        if len(sha) != 64 or sha != sha.lower():
            _deny("DENIED_SKILL_BINDING_INVALID", index=index,
                  required_action=text('core.manage.skills.binding.hash', field=capture(text('field.content_sha256'))))
        normalized_path = path.replace("\\", "/")
        if normalized_path.startswith("/") or ".." in normalized_path \
                or ":" in normalized_path:
            _deny("DENIED_SKILL_BINDING_INVALID", index=index,
                  required_action=text('core.manage.skills.binding.path', field=capture(text('field.path'))))
        line_start, line_end = entry.get("line_start"), entry.get("line_end")
        if (line_start is None) != (line_end is None):
            _deny("DENIED_SKILL_BINDING_INVALID", index=index,
                  required_action=text('core.manage.skills.binding.span_ends'))
        if line_start is not None and (
                not isinstance(line_start, int) or not isinstance(line_end, int)
                or line_start < 1 or line_end < line_start):
            _deny("DENIED_SKILL_BINDING_INVALID", index=index,
                  required_action=text('core.manage.skills.binding.span_order'))
        validated.append({
            "skill": skill.strip(), "path": normalized_path,
            "line_start": line_start, "line_end": line_end,
            "content_sha256": sha, "reason": reason.strip(),
            "discovery_source": entry.get("discovery_source"),
        })
    return validated


def store_bindings_conn(conn: Any, target_type: str, target_id: str,
                        target_revision_id: str,
                        bindings: list[dict[str, Any]]) -> list[str]:
    """Insert validated bindings for one exact record revision (revision promotion)."""
    provenance = creator_provenance().as_dict()
    stored: list[str] = []
    for binding in bindings:
        binding_id, created_at = new_id("skb"), now()
        content_hash = utc_text_hash({
            "id": binding_id, "target_type": target_type, "target_id": target_id,
            "target_revision_id": target_revision_id, **binding,
            "created_at": created_at, **provenance,
        })
        conn.execute(
            "INSERT INTO skill_binding (id,target_type,target_id,target_revision_id,"
            "skill,path,line_start,line_end,content_sha256,reason,discovery_source,"
            "created_at,content_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (binding_id, target_type, target_id, target_revision_id,
             binding["skill"], binding["path"], binding["line_start"],
             binding["line_end"], binding["content_sha256"], binding["reason"],
             binding["discovery_source"], created_at, content_hash,
             provenance["model_execution_id"], provenance["machine_id_hash"],
             provenance["creator_kind"]),
        )
        stored.append(binding_id)
    return stored


_BINDING_COLUMNS = ("id", "target_type", "target_id", "target_revision_id", "skill",
                    "path", "line_start", "line_end", "content_sha256", "reason",
                    "discovery_source", "created_at")


def bindings_for_conn(conn: Any, target_type: str, target_id: str,
                      target_revision_id: str | None = None) -> list[dict[str, Any]]:
    where = "target_type=? AND target_id=?"
    params: tuple = (target_type, target_id)
    if target_revision_id is not None:
        where += " AND target_revision_id=?"
        params += (target_revision_id,)
    rows = conn.execute(
        f"SELECT {', '.join(_BINDING_COLUMNS)} FROM skill_binding WHERE {where} "
        "ORDER BY created_at, id", params,
    ).fetchall()
    return [dict(zip(_BINDING_COLUMNS, row)) for row in rows]


def _current_sync_id(conn: Any) -> str | None:
    row = conn.execute(
        "SELECT inventory_hash FROM skill_context_syncs WHERE is_current=1 "
        "ORDER BY created_at DESC LIMIT 1").fetchone()
    return None if row is None else str(row[0])


def _span_hash(data: bytes, line_start: int | None, line_end: int | None) -> str:
    if line_start is None:
        return hashlib.sha256(data).hexdigest()
    lines = data.split(b"\n")
    window = b"\n".join(lines[line_start - 1:line_end])
    return hashlib.sha256(window).hexdigest()


def resolve_bindings(store_root: Path, target_type: str, target_id: str,
                     *, target_revision_id: str | None = None) -> dict[str, Any]:
    """Resolve one record's bindings against the live store at assembly time.

    Never inlines or substitutes: a resolved binding reports the matching hash
    pair; stale reports both hashes; missing reports the path. Every
    resolution stamps the current skill-context sync id."""

    def reader(conn: Any) -> dict[str, Any]:
        bindings = bindings_for_conn(conn, target_type, target_id, target_revision_id)
        sync_id = _current_sync_id(conn)
        resolutions = []
        for binding in bindings:
            target = store_root / binding["path"]
            entry = {**binding, "sync_id": sync_id}
            try:
                data = target.read_bytes()
            except OSError:
                entry.update(state="missing", observed_sha256=None)
                resolutions.append(entry)
                continue
            observed = _span_hash(data, binding["line_start"], binding["line_end"])
            entry.update(
                state="resolved" if observed == binding["content_sha256"] else "stale",
                observed_sha256=observed,
            )
            resolutions.append(entry)
        return {
            "status": "OK", "target_type": target_type, "target_id": target_id,
            "sync_id": sync_id, "resolutions": resolutions,
            "count": len(resolutions),
            "note": word('runtime.core.answer.binding_awareness_never_compliance'),
        }

    return read_retry(reader)


__all__ = ["MAX_BINDINGS", "bindings_for_conn", "resolve_bindings",
           "store_bindings_conn", "validate_bindings"]
