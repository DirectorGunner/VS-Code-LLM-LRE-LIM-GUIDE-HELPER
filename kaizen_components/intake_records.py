"""Structured source intake, bounded retrieval and asset fidelity checks."""
from __future__ import annotations

from typing import Any, NoReturn
from kaizen_components.denials import KaizenDenied
from kaizen_components.intake_io import object_path
from kaizen_components import intake_store as storage
from kaizen_components.planning_support import required_id, required_text
from kaizen_components.savmi.catalogue import word

_OBJECT_COLUMNS = ("id", "content_store_id", "object_key", "generation", "object_sha256",
                   "store_digest_sha256", "receipt_id", "created_at")


def _deny(code: str, *, exit_code: int = 2, **fields: Any) -> NoReturn:
    fields.setdefault("required_action", word("intake.identity"))
    raise KaizenDenied(code, fields, exit_code=exit_code)


def _store(conn: Any, store_id: str, role: str | None = None) -> dict:
    columns = ("id", "role", "location", "state", "schema_contract")
    row = conn.execute("SELECT " + ",".join(columns) + " FROM content_store WHERE id=?", (store_id,)).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=store_id, table="content_store")
    record = dict(zip(columns, row, strict=True))
    if record["state"] != "active":
        _deny("DENIED_CONTENT_STORE_RETIRED", id=store_id, state=record["state"])
    if record["role"] not in {"ingest", "digest"} or (role and record["role"] != role):
        _deny("DENIED_CONTENT_STORE_ROLE", id=store_id, required_role=role,
              required_action=word("intake.store_role"))
    if record["schema_contract"] != f"youtube-{record['role']}/v1":
        _deny("DENIED_INTAKE_STORE_SCHEMA", id=store_id, schema_contract=record["schema_contract"],
              required_action=word("intake.store_schema"))
    if record["location"] != storage.STORE_FILES[record["role"]]:
        _deny("DENIED_INTAKE_STORE_LOCATION", id=store_id, required_action=word("intake.store_location"))
    object_path(record["location"])
    return record


def _resolve_staged(payload: dict) -> tuple[str, str, int]:
    store_id, key = required_id(payload, "store_id"), required_text(payload, "object_key")
    object_path(key)
    generation = payload.get("generation")
    if type(generation) is not int or generation < 1:
        _deny("DENIED_FIELD_VALUE", field="generation")
    return store_id, key, generation


def _binding(conn: Any, store_id: str, key: str, generation: int) -> dict:
    row = conn.execute(f"SELECT {','.join(_OBJECT_COLUMNS)} FROM content_store_object "
                       "WHERE content_store_id=? AND object_key=? AND generation=?", (store_id, key, generation)).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, store_id=store_id,
              object_key=key, generation=generation, table="content_store_object")
    return dict(zip(_OBJECT_COLUMNS, row, strict=True))


def _package(conn: Any, payload: dict, role: str | None = None) -> tuple[dict, dict, dict]:
    store_id, key, generation = _resolve_staged(payload)
    store = _store(conn, store_id, role)
    binding = _binding(conn, store_id, key, generation)
    package = storage.read_package(store["location"], store["role"], key, generation)
    if package["package_sha256"] != binding["object_sha256"]:
        _deny("DENIED_SOURCE_HASH_DRIFT", object_key=key, generation=generation)
    return store, binding, package

