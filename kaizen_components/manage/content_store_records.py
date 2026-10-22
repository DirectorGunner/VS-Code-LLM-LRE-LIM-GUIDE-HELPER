"""Typed content-store catalog: the Control DB as sole catalog and governance authority.

A catalog row is a stable store identity: role, scope, portable relative location,
schema-contract identity, publication posture, current generation and digest, and
lineage. Absolute machine paths resolve at runtime and are never durable identities.
"""

from __future__ import annotations

import re
from typing import Any, NoReturn

from kaizen_components.language_text import word
from kaizen_components.db import new_id, now, read_retry, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import (
    creator_provenance,
    reject_unknown,
    required_id,
    required_text,
)

CONTENT_STORE_ROLES = frozenset({"ingest", "digest", "skill_digest", "vector"})
CONTENT_STORE_SCOPES = frozenset({"project", "corpus", "skill_root"})
PUBLICATION_POSTURES = frozenset({"published", "unpublished"})
_LOCATION_MAX = 500
_ABSOLUTE_PATTERNS = (
    re.compile(r"^[A-Za-z]:"),          # Windows drive letter
    re.compile(r"^[/\\]"),              # rooted POSIX path or UNC lead-in
    re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://"),  # URI scheme (file://, etc.)
)
_ROW_COLUMNS = (
    "id", "role", "scope_kind", "scope_name", "location", "schema_contract",
    "publication_posture", "current_generation", "current_digest", "lineage_store_id",
    "state", "retire_reason", "created_at", "updated_at", "content_hash",
    "model_execution_id", "machine_id_hash", "creator_kind",
)


def _deny(code: str, *, exit_code: int = 2, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=exit_code)


def validate_portable_location(location: Any) -> str:
    """Accept only a portable relative forward-slash location; refuse absolutes as identity."""

    if not isinstance(location, str) or not location.strip() or location != location.strip():
        _deny(
            "DENIED_CONTENT_STORE_LOCATION_NOT_PORTABLE",
            location=location,
            rule="a location is a nonblank relative path with no surrounding whitespace",
        )
    if len(location) > _LOCATION_MAX:
        _deny(
            "DENIED_CONTENT_STORE_LOCATION_NOT_PORTABLE",
            location=location[:120],
            rule=f"a location is at most {_LOCATION_MAX} characters",
        )
    for pattern in _ABSOLUTE_PATTERNS:
        if pattern.search(location):
            _deny(
                "DENIED_CONTENT_STORE_ABSOLUTE_PATH",
                location=location,
                rule="absolute machine paths resolve at runtime and are never durable "
                     "identities; register the portable relative location",
            )
    if "\\" in location:
        _deny(
            "DENIED_CONTENT_STORE_LOCATION_NOT_PORTABLE",
            location=location,
            rule="portable locations use forward slashes only",
        )
    segments = location.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        _deny(
            "DENIED_CONTENT_STORE_LOCATION_NOT_PORTABLE",
            location=location,
            rule="empty, current-directory, and parent-directory segments are refused",
        )
    return location


def _row(conn: Any, store_id: str) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {','.join(_ROW_COLUMNS)} FROM content_store WHERE id=?",
        (store_id,),
    ).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=store_id, table="content_store")
    return dict(zip(_ROW_COLUMNS, row, strict=True))


def _store_hash(record: dict[str, Any]) -> str:
    return utc_text_hash({"kind": "content_store", **{
        key: record[key] for key in _ROW_COLUMNS if key != "content_hash"
    }})


def register_content_store(payload: dict[str, Any]) -> dict[str, Any]:
    """Register one store identity in the catalog."""

    reject_unknown(
        payload,
        {"role", "scope_kind", "scope_name", "location", "schema_contract",
         "publication_posture", "lineage_store_id"},
    )
    role = payload.get("role")
    if role not in CONTENT_STORE_ROLES:
        _deny("DENIED_CONTENT_STORE_ROLE", role=role, allowed=sorted(CONTENT_STORE_ROLES))
    scope_kind = payload.get("scope_kind")
    if scope_kind not in CONTENT_STORE_SCOPES:
        _deny("DENIED_CONTENT_STORE_SCOPE", scope_kind=scope_kind,
              allowed=sorted(CONTENT_STORE_SCOPES))
    scope_name = required_text(payload, "scope_name")
    location = validate_portable_location(payload.get("location"))
    schema_contract = required_text(payload, "schema_contract")
    posture = payload.get("publication_posture", "unpublished")
    if posture not in PUBLICATION_POSTURES:
        _deny("DENIED_CONTENT_STORE_POSTURE", publication_posture=posture,
              allowed=sorted(PUBLICATION_POSTURES))
    if posture == "published" and role != "vector":
        _deny(
            "DENIED_CONTENT_STORE_POSTURE",
            role=role,
            publication_posture=posture,
            rule="only a vector store publishes; ingest, digest, and skill_digest stay "
                 "local, and publication happens through the vector sibling",
        )
    lineage_store_id = payload.get("lineage_store_id")
    if lineage_store_id is not None and (
        not isinstance(lineage_store_id, str) or not lineage_store_id.strip()
    ):
        _deny("DENIED_FIELD_VALUE", field="lineage_store_id",
              expected=word('runtime.manage.answer.nonblank_store_id_null'))
    store_id, created_at = new_id("cs"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        if lineage_store_id is not None:
            lineage = conn.execute(
                "SELECT id FROM content_store WHERE id=?",
                (lineage_store_id,),
            ).fetchone()
            if lineage is None:
                _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=lineage_store_id,
                      table="content_store")
        conflict = conn.execute(
            "SELECT id, role, scope_kind, scope_name FROM content_store "
            "WHERE state='active' AND (location=? "
            "OR (role=? AND scope_kind=? AND scope_name=?))",
            (location, role, scope_kind, scope_name),
        ).fetchone()
        if conflict is not None:
            _deny(
                "DENIED_CONTENT_STORE_CONFLICT",
                existing_store_id=conflict[0],
                rule="one active store per location and per (role, scope) identity",
            )
        record = {
            "id": store_id,
            "role": role,
            "scope_kind": scope_kind,
            "scope_name": scope_name,
            "location": location,
            "schema_contract": schema_contract,
            "publication_posture": posture,
            "current_generation": 0,
            "current_digest": None,
            "lineage_store_id": lineage_store_id,
            "state": "active",
            "retire_reason": None,
            "created_at": created_at,
            "updated_at": created_at,
            "model_execution_id": provenance["model_execution_id"],
            "machine_id_hash": provenance["machine_id_hash"],
            "creator_kind": provenance["creator_kind"],
        }
        record["content_hash"] = _store_hash(record)
        conn.execute(
            f"INSERT INTO content_store ({','.join(_ROW_COLUMNS)}) "
            f"VALUES ({','.join('?' for _ in _ROW_COLUMNS)})",
            tuple(record[column] for column in _ROW_COLUMNS),
        )
        result = {
            "status": "OK", "id": store_id, "role": role, "scope_kind": scope_kind,
            "scope_name": scope_name, "location": location,
            "schema_contract": schema_contract, "publication_posture": posture,
            "current_generation": 0, "lineage_store_id": lineage_store_id,
            "state": "active", "content_hash": record["content_hash"],

        }
        return result

    return write_tx(operation)


def retire_content_store(store_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Retire one active store identity; retirement is terminal."""

    reject_unknown(payload, {"reason"})
    reason = required_text(payload, "reason")
    retired_at = now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        head = _row(conn, store_id)
        if head["state"] != "active":
            _deny("DENIED_CONTENT_STORE_NOT_ACTIVE", id=store_id, state=head["state"])
        updated_record = {
            **head, "state": "retired", "retire_reason": reason, "updated_at": retired_at,
            "model_execution_id": provenance["model_execution_id"],
            "machine_id_hash": provenance["machine_id_hash"],
            "creator_kind": provenance["creator_kind"],
        }
        content_hash = _store_hash(updated_record)
        updated = conn.execute(
            "UPDATE content_store SET state='retired', retire_reason=?, updated_at=?, "
            "content_hash=?, model_execution_id=?, machine_id_hash=?, creator_kind=? "
            "WHERE id=? AND state='active'",
            (reason, retired_at, content_hash, provenance["model_execution_id"],
             provenance["machine_id_hash"], provenance["creator_kind"], store_id),
        )
        if getattr(updated, "rowcount", 1) != 1:
            _deny("DENIED_CONTENT_STORE_NOT_ACTIVE", id=store_id, state=head["state"])
        result = {"status": "OK", "id": store_id, "state": "retired",
                "retire_reason": reason, "content_hash": content_hash,
                }
        return result

    return write_tx(operation)


def read_content_store(store_id: str) -> dict[str, Any]:
    return read_retry(lambda conn: {"status": "OK", "record": _row(conn, store_id)})


def list_content_stores(payload: dict[str, Any]) -> dict[str, Any]:
    reject_unknown(payload, {"role", "scope_kind", "scope_name", "state"})
    clauses, parameters, filters = [], [], {}
    for field, allowed in (("role", CONTENT_STORE_ROLES), ("scope_kind", CONTENT_STORE_SCOPES),
                           ("state", frozenset({"active", "retired"}))):
        if field in payload:
            value = payload[field]
            if value not in allowed:
                _deny("DENIED_FIELD_VALUE", field=field, allowed=sorted(allowed))
            clauses.append(f"{field}=?")
            parameters.append(value)
            filters[field] = value
    if "scope_name" in payload:
        value = required_id(payload, "scope_name")
        clauses.append("scope_name=?")
        parameters.append(value)
        filters["scope_name"] = value

    def reader(conn: Any) -> dict[str, Any]:
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"SELECT {','.join(_ROW_COLUMNS)} FROM content_store"
            f"{where} ORDER BY created_at, id",
            tuple(parameters),
        ).fetchall()
        records = [dict(zip(_ROW_COLUMNS, row, strict=True)) for row in rows]
        return {"status": "OK", "records": records, "count": len(records),
                "filters": filters}

    return read_retry(reader)


__all__ = [
    "CONTENT_STORE_ROLES",
    "CONTENT_STORE_SCOPES",
    "PUBLICATION_POSTURES",
    "list_content_stores",
    "read_content_store",
    "register_content_store",
    "retire_content_store",
    "validate_portable_location",
]
