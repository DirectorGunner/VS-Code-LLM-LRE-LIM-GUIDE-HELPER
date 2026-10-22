"""Cross-store content operations over the unified operation receipt (4.6 + 4.12).

SQLite cannot commit independent database files atomically. An operation records its
prepared claim as an operation_receipt row, the caller commits the destination effect,
and finalization reads back the exact destination hash before binding. Retry reconciles
the same identities deterministically; it never invents success and never repeats a
proven effect. A trusted binding never points to missing or hash-mismatched content.
Cross-store was the first case of the unified receipt, not a separate mechanism.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, NoReturn

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components.manage.content_store_records import validate_portable_location
from .db import new_id, now, read_retry, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .paths import TOOL_ROOT, named_join
from .planning_support import (
    creator_provenance,
    insert_receipt,
    reject_unknown,
    replay_receipt,
    request_identity,
    required_id,
    required_text,
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_HEAD_COLUMNS = (
    "request_id", "action", "payload_hash", "state", "content_store_id", "object_key",
    "input_sha256", "expected_output_sha256", "output_sha256", "object_id",
    "created_at", "updated_at", "model_execution_id", "machine_id_hash", "creator_kind",
)


def _deny(code: str, *, exit_code: int = 2, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=exit_code)


def _sha256_field(payload: dict[str, Any], field: str, *, required: bool) -> str | None:
    value = payload.get(field)
    if value is None:
        if required:
            _deny("DENIED_REQUIRED_FIELDS", fields=[field],
                  required_action=word('runtime.core.required_action.supply_exact_hex', field=field))
        return None
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        _deny("DENIED_FIELD_VALUE", field=field, expected=word('runtime.core.answer.lowercase_hex_characters'))
    return value


def _head_row(conn: Any, request_id: str) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {','.join(_HEAD_COLUMNS)} FROM operation_receipt "
        "WHERE request_id=? AND operation='content_operation'",
        (request_id,),
    ).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=request_id,
              table="operation_receipt")
    return dict(zip(_HEAD_COLUMNS, row, strict=True))


def _active_store(conn: Any, store_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, location, state, current_generation, current_digest, content_hash "
        "FROM content_store WHERE id=?",
        (store_id,),
    ).fetchone()
    if row is None:
        _deny("DENIED_RECORD_NOT_FOUND", exit_code=1, id=store_id, table="content_store")
    record: dict[str, Any] = dict(zip(("id", "location", "state", "current_generation", "current_digest",
                                       "content_hash"), row, strict=True))
    if record["state"] != "active":
        _deny("DENIED_CONTENT_STORE_NOT_ACTIVE", id=store_id, state=record["state"])
    return record


def _destination_state(location: str) -> dict[str, Any]:
    """Resolve the portable location at runtime and read back the exact content hash."""

    resolved = named_join(location)[1].resolve()
    if not resolved.is_relative_to(TOOL_ROOT.resolve()):
        _deny("DENIED_CONTENT_STORE_LOCATION_NOT_PORTABLE", location=location,
              rule="a portable location never escapes the tool root")
    if not resolved.is_file():
        return {"exists": False, "sha256": None}
    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    return {"exists": True, "sha256": digest}


def prepare_content_operation(payload: dict[str, Any]) -> dict[str, Any]:
    """Record the prepared claim (one operation_receipt row) before any destination effect."""

    reject_unknown(
        payload,
        {"operation_contract", "content_store_id", "object_key", "input_sha256",
         "expected_output_sha256", "request_sha256", "request_id"},
    )
    operation_contract = required_text(payload, "operation_contract")
    store_id = required_id(payload, "content_store_id")
    object_key = validate_portable_location(payload.get("object_key"))
    _sha256_field(payload, "request_sha256", required=False)
    input_sha256 = _sha256_field(payload, "input_sha256", required=False)
    expected_output_sha256 = _sha256_field(payload, "expected_output_sha256", required=True)
    request_id, payload_hash = request_identity(
        payload, "content_operation", operation_contract, target=store_id)
    created_at = now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        existing = replay_receipt(conn, request_id, "content_operation", operation_contract, payload_hash)
        if existing is not None:
            return existing
        _active_store(conn, store_id)
        result = {"status": "OK", "id": request_id, "state": "prepared",
                  "content_store_id": store_id, "object_key": object_key,
                  "expected_output_sha256": expected_output_sha256,
                  "request_id": request_id, "replayed": False}
        conn.execute(
            "INSERT INTO operation_receipt (request_id, operation, action, payload_hash, "
            "state, content_store_id, object_key, input_sha256, expected_output_sha256, "
            "created_at, updated_at, model_execution_id, machine_id_hash, creator_kind, result_json) "
            "VALUES (?,?,?,?,'prepared',?,?,?,?,?,?,?,?,?,?)",
            (request_id, "content_operation", operation_contract, payload_hash,
             store_id, object_key, input_sha256, expected_output_sha256,
             created_at, created_at, provenance["model_execution_id"],
             provenance["machine_id_hash"], provenance["creator_kind"],
             json_text(result, sort_keys=True)),
        )
        return result

    return write_tx(operation)


def _bind_finalization_conn(
    conn: Any,
    head: dict[str, Any],
    store: dict[str, Any],
    readback_sha256: str,
    *,
    finalized_at: str,
    provenance: dict[str, Any],
) -> dict[str, Any]:
    """Bind the object and finalize the receipt after a matching readback."""

    generation = int(store["current_generation"]) + 1
    object_record = {
        "id": new_id("cso"),
        "content_store_id": store["id"],
        "object_key": head["object_key"],
        "generation": generation,
        "object_sha256": head["input_sha256"] or head["expected_output_sha256"],
        "store_digest_sha256": readback_sha256,
        "receipt_id": head["request_id"],
        "created_at": finalized_at,
        "model_execution_id": provenance["model_execution_id"],
        "machine_id_hash": provenance["machine_id_hash"],
        "creator_kind": provenance["creator_kind"],
    }
    object_record["content_hash"] = utc_text_hash(
        {"kind": "content_store_object",
         **{key: object_record[key] for key in object_record if key != "content_hash"}}
    )
    columns = ("id", "content_store_id", "object_key", "generation", "object_sha256",
               "store_digest_sha256", "receipt_id", "created_at", "content_hash",
               "model_execution_id", "machine_id_hash", "creator_kind")
    conn.execute(
        f"INSERT INTO content_store_object ({','.join(columns)}) "
        f"VALUES ({','.join('?' for _ in columns)})",
        tuple(object_record[column] for column in columns),
    )
    updated = conn.execute(
        "UPDATE operation_receipt SET output_sha256=?, object_id=?, state='finalized', "
        "updated_at=?, model_execution_id=?, machine_id_hash=?, creator_kind=? "
        "WHERE request_id=? AND state='prepared'",
        (readback_sha256, object_record["id"], finalized_at,
         provenance["model_execution_id"], provenance["machine_id_hash"],
         provenance["creator_kind"], head["request_id"]),
    )
    if getattr(updated, "rowcount", 1) != 1:
        _deny("DENIED_CONTENT_RECEIPT_TERMINAL", id=head["request_id"])
    store_update_hash = utc_text_hash(
        {"kind": "content_store_head", "id": store["id"],
         "current_generation": generation, "current_digest": readback_sha256,
         "updated_at": finalized_at, **provenance}
    )
    updated = conn.execute(
        "UPDATE content_store SET current_generation=?, current_digest=?, updated_at=?, "
        "content_hash=?, model_execution_id=?, machine_id_hash=?, creator_kind=? "
        "WHERE id=? AND state='active' AND current_generation=?",
        (generation, readback_sha256, finalized_at, store_update_hash,
         provenance["model_execution_id"], provenance["machine_id_hash"],
         provenance["creator_kind"], store["id"], store["current_generation"]),
    )
    if getattr(updated, "rowcount", 1) != 1:
        _deny("DENIED_CONTENT_STORE_GENERATION_CONFLICT", id=store["id"],
              expected_generation=store["current_generation"])
    return {"object_id": object_record["id"], "generation": generation}


def finalize_content_operation(receipt_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Read back the destination and bind only an exact hash match."""

    reject_unknown(payload, {"request_id"})
    request_id, payload_hash = request_identity(
        {**payload, "_receipt_id": receipt_id}, "content_operation", "finalize"
    )
    finalized_at = now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        replay = replay_receipt(conn, request_id, "content_operation", "finalize", payload_hash)
        if replay is not None:
            return replay
        head = _head_row(conn, receipt_id)
        if head["state"] != "prepared":
            _deny("DENIED_CONTENT_RECEIPT_TERMINAL", id=receipt_id, state=head["state"])
        store = _active_store(conn, head["content_store_id"])
        destination = _destination_state(store["location"])
        if not destination["exists"]:
            _deny(
                "DENIED_CONTENT_DESTINATION_MISSING",
                id=receipt_id,
                location=store["location"],
                required_action=word('runtime.core.required_action.commit_destination_effect_reconcile'),
            )
        if destination["sha256"] != head["expected_output_sha256"]:
            _deny(
                "DENIED_CONTENT_READBACK_MISMATCH",
                id=receipt_id,
                expected_output_sha256=head["expected_output_sha256"],
                observed_sha256=destination["sha256"],
                required_action=word('runtime.core.required_action.trusted_binding_never_points'),
            )
        bound = _bind_finalization_conn(
            conn, head, store, destination["sha256"],
            finalized_at=finalized_at, provenance=provenance,
        )
        receipt_result = {"status": "OK", "id": receipt_id, "state": "finalized",
                "object_id": bound["object_id"], "generation": bound["generation"],
                "output_sha256": destination["sha256"],
                "request_id": request_id, "replayed": False}
        insert_receipt(
            conn, request_id=request_id, operation="content_operation", action="finalize",
            payload_hash=payload_hash, result_id=receipt_id, result_revision_id=None,
            result_hash=destination["sha256"], created_at=finalized_at,
            provenance=provenance,
            result=receipt_result,
        )
        return receipt_result

    return write_tx(operation)


def _append_reconciliation_conn(
    conn: Any,
    receipt_id: str,
    *,
    observed: str,
    outcome: str,
    observed_sha256: str | None,
    created_at: str,
    provenance: dict[str, Any],
) -> int:
    number = int(conn.execute(
        "SELECT COALESCE(MAX(reconciliation_number),0)+1 "
        "FROM content_operation_reconciliation WHERE receipt_id=?",
        (receipt_id,),
    ).fetchone()[0])
    record = {
        "id": new_id("crr"), "receipt_id": receipt_id, "reconciliation_number": number,
        "observed": observed, "outcome": outcome, "observed_sha256": observed_sha256,
        "created_at": created_at,
        "model_execution_id": provenance["model_execution_id"],
        "machine_id_hash": provenance["machine_id_hash"],
        "creator_kind": provenance["creator_kind"],
    }
    record["content_hash"] = utc_text_hash(
        {"kind": "content_operation_reconciliation",
         **{key: record[key] for key in record}}
    )
    columns = ("id", "receipt_id", "reconciliation_number", "observed", "outcome",
               "observed_sha256", "created_at", "content_hash", "model_execution_id",
               "machine_id_hash", "creator_kind")
    conn.execute(
        f"INSERT INTO content_operation_reconciliation ({','.join(columns)}) "
        f"VALUES ({','.join('?' for _ in columns)})",
        tuple(record[column] for column in columns),
    )
    return number


def reconcile_content_operation(receipt_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Deterministically settle an interrupted operation from durable identities alone.

    Matching destination content completes the proven effect; absent or mismatched
    content marks the receipt failed. No outcome ever claims an atomicity the storage
    could not provide, and a terminal receipt is only ever re-observed, never re-run.
    """

    reject_unknown(payload, {"request_id"})
    request_id, payload_hash = request_identity(
        {**payload, "_receipt_id": receipt_id}, "content_operation", "reconcile"
    )
    reconciled_at = now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        replay = replay_receipt(conn, request_id, "content_operation", "reconcile", payload_hash)
        if replay is not None:
            return replay
        head = _head_row(conn, receipt_id)
        if head["state"] != "prepared":
            number = _append_reconciliation_conn(
                conn, receipt_id, observed="already_terminal", outcome="none",
                observed_sha256=head["output_sha256"], created_at=reconciled_at,
                provenance=provenance,
            )
            result = {"status": "OK", "id": receipt_id, "state": head["state"],
                      "observed": "already_terminal", "outcome": "none",
                      "reconciliation_number": number,
                      "request_id": request_id, "replayed": False}
        else:
            store = _active_store(conn, head["content_store_id"])
            destination = _destination_state(store["location"])
            if destination["exists"] and destination["sha256"] == head["expected_output_sha256"]:
                bound = _bind_finalization_conn(
                    conn, head, store, destination["sha256"],
                    finalized_at=reconciled_at, provenance=provenance,
                )
                number = _append_reconciliation_conn(
                    conn, receipt_id, observed="destination_matching", outcome="finalized",
                    observed_sha256=destination["sha256"], created_at=reconciled_at,
                    provenance=provenance,
                )
                result = {"status": "OK", "id": receipt_id, "state": "finalized",
                          "observed": "destination_matching", "outcome": "finalized",
                          "object_id": bound["object_id"], "generation": bound["generation"],
                          "reconciliation_number": number,
                          "request_id": request_id, "replayed": False}
            else:
                observed = ("destination_mismatched" if destination["exists"]
                            else "destination_absent")
                updated = conn.execute(
                    "UPDATE operation_receipt SET state='failed', updated_at=?, "
                    "model_execution_id=?, machine_id_hash=?, creator_kind=? "
                    "WHERE request_id=? AND state='prepared'",
                    (reconciled_at, provenance["model_execution_id"],
                     provenance["machine_id_hash"], provenance["creator_kind"], receipt_id),
                )
                if getattr(updated, "rowcount", 1) != 1:
                    _deny("DENIED_CONTENT_RECEIPT_TERMINAL", id=receipt_id)
                number = _append_reconciliation_conn(
                    conn, receipt_id, observed=observed, outcome="marked_failed",
                    observed_sha256=destination["sha256"], created_at=reconciled_at,
                    provenance=provenance,
                )
                result = {"status": "OK", "id": receipt_id, "state": "failed",
                          "observed": observed, "outcome": "marked_failed",
                          "cleanup_eligible": destination["exists"],
                          "reconciliation_number": number,
                          "request_id": request_id, "replayed": False}
        receipt_result = result
        insert_receipt(
            conn, request_id=request_id, operation="content_operation", action="reconcile",
            payload_hash=payload_hash, result_id=receipt_id, result_revision_id=None,
            result_hash=utc_text_hash({"kind": "reconcile_result", **result}),
            created_at=reconciled_at, provenance=provenance,
            result=receipt_result,
        )
        return receipt_result

    return write_tx(operation)


def read_content_operation(receipt_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        head = _head_row(conn, receipt_id)
        reconciliations = [
            dict(zip(("reconciliation_number", "observed", "outcome", "observed_sha256",
                      "created_at"), row, strict=True))
            for row in conn.execute(
                "SELECT reconciliation_number, observed, outcome, observed_sha256, "
                "created_at FROM content_operation_reconciliation WHERE receipt_id=? "
                "ORDER BY reconciliation_number",
                (receipt_id,),
            ).fetchall()
        ]
        return {"status": "OK", "record": head, "reconciliations": reconciliations}

    return read_retry(reader)


__all__ = [
    "finalize_content_operation",
    "prepare_content_operation",
    "read_content_operation",
    "reconcile_content_operation",
]
