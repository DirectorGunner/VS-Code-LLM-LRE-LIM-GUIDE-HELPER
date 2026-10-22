"""Model and model-host catalog records."""

from __future__ import annotations

from typing import Any

from .db import new_id, now, read_retry, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .planning_support import (
    creator_provenance, reject_unknown,
    required_id, required_text,
)


_HOST_KINDS = frozenset(("runtime", "service"))


_ACCESS_TYPES = frozenset(("local", "api", "external"))


def _choice(payload: dict[str, Any], field: str, allowed: frozenset[str]) -> str:
    value = required_text(payload, field)
    if value not in allowed:
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": field, "value": value, "allowed": sorted(allowed)},
            exit_code=2,
        )
    return value


def _optional_version(payload: dict[str, Any]) -> str | None:
    if "version" not in payload:
        return None
    value = payload["version"]
    if not isinstance(value, str):
        raise KaizenDenied(
            "DENIED_FIELD_TYPE",
            {"field": "version", "expected": "string"},
            exit_code=2,
        )
    return value.strip() or None


def _host_response(row: tuple[Any, ...], *, unchanged: bool = False) -> dict[str, Any]:
    result = {
        "status": "OK",
        "id": row[0],
        "host_kind": row[1],
        "access_type": row[2],
        "name": row[3],
        "version": row[4],
        "content_hash": row[5],
    }
    if unchanged:
        result["unchanged"] = True
    return result


def create_model_host(payload: dict[str, Any]) -> dict[str, Any]:
    """Create or idempotently resolve one runtime/service identity."""

    reject_unknown(payload, ("host_kind", "access_type", "name", "version"))
    host_kind = _choice(payload, "host_kind", _HOST_KINDS)
    access_type = _choice(payload, "access_type", _ACCESS_TYPES)
    name = required_text(payload, "name")
    version = _optional_version(payload)
    host_id, created_at = new_id("mh"), now()
    provenance = creator_provenance().as_dict()
    control_mode = "external" if access_type == "external" else "kaizen"

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute(
            "SELECT id,host_kind,access_type,name,version,content_hash FROM model_host "
            "WHERE host_kind=? AND access_type=? AND name=? AND COALESCE(version,'')=?",
            (host_kind, access_type, name, version or ""),
        ).fetchone()
        if row is not None:
            return _host_response(row, unchanged=True)
        content_hash = utc_text_hash(
            {
                "kind": "model_host",
                "id": host_id,
                "created_at": created_at,
                "host_kind": host_kind,
                "access_type": access_type,
                "name": name,
                "version": version,
                "control_mode": control_mode,
                **provenance,
            }
        )
        conn.execute(
            "INSERT INTO model_host "
            "(id,created_at,host_kind,control_mode,access_type,name,version,machine_id_hash,"
            "creator_kind,content_hash) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                host_id,
                created_at,
                host_kind,
                control_mode,
                access_type,
                name,
                version,
                provenance["machine_id_hash"],
                provenance["creator_kind"],
                content_hash,
            ),
        )
        result = _host_response((host_id, host_kind, access_type, name, version, content_hash))
        return result

    return write_tx(operation)


def _model_response(row: tuple[Any, ...], *, unchanged: bool = False) -> dict[str, Any]:
    result = {
        "status": "OK",
        "id": row[0],
        "model_host_id": row[1],
        "name": row[2],
        "version": row[3],
        "content_hash": row[4],
    }
    if unchanged:
        result["unchanged"] = True
    return result


def create_model(payload: dict[str, Any]) -> dict[str, Any]:
    """Create or idempotently resolve one exact model identity offered by a host."""

    reject_unknown(payload, ("model_host_id", "name", "version"))
    model_host_id = required_id(payload, "model_host_id")
    name = required_text(payload, "name")
    version = _optional_version(payload)
    model_id, created_at = new_id("model"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        if conn.execute("SELECT 1 FROM model_host WHERE id=?", (model_host_id,)).fetchone() is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": model_host_id, "table": "model_host"},
                exit_code=1,
            )
        row = conn.execute(
            "SELECT id,model_host_id,name,version,content_hash FROM model "
            "WHERE model_host_id=? AND name=? AND COALESCE(version,'')=?",
            (model_host_id, name, version or ""),
        ).fetchone()
        if row is not None:
            return _model_response(row, unchanged=True)
        content_hash = utc_text_hash(
            {
                "kind": "model",
                "id": model_id,
                "model_host_id": model_host_id,
                "created_at": created_at,
                "name": name,
                "version": version,
                **provenance,
            }
        )
        conn.execute(
            "INSERT INTO model "
            "(id,model_host_id,created_at,name,version,machine_id_hash,creator_kind,content_hash) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                model_id,
                model_host_id,
                created_at,
                name,
                version,
                provenance["machine_id_hash"],
                provenance["creator_kind"],
                content_hash,
            ),
        )
        return _model_response((model_id, model_host_id, name, version, content_hash))

    return write_tx(operation)


def inspect_model_host(model_host_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        row = conn.execute(
            "SELECT id,created_at,host_kind,control_mode,access_type,name,version,content_hash,"
            "machine_id_hash,creator_kind FROM model_host WHERE id=?",
            (model_host_id,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND", {"id": model_host_id, "table": "model_host"}, exit_code=1
            )
        return {
            "status": "OK",
            "record": dict(
                zip(
                    (
                        "id",
                        "created_at",
                        "host_kind",
                        "control_mode",
                        "access_type",
                        "name",
                        "version",
                        "content_hash",
                        "machine_id_hash",
                        "creator_kind",
                    ),
                    row,
                    strict=True,
                )
            ),
        }

    return read_retry(reader)


def inspect_model(model_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        row = conn.execute(
            "SELECT id,model_host_id,created_at,name,version,content_hash,machine_id_hash,creator_kind "
            "FROM model WHERE id=?",
            (model_id,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND", {"id": model_id, "table": "model"}, exit_code=1
            )
        return {
            "status": "OK",
            "record": dict(
                zip(
                    (
                        "id",
                        "model_host_id",
                        "created_at",
                        "name",
                        "version",
                        "content_hash",
                        "machine_id_hash",
                        "creator_kind",
                    ),
                    row,
                    strict=True,
                )
            ),
        }

    return read_retry(reader)
