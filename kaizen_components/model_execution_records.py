"""Model invocation records: creation, validation and the shared fields and hashes of the record."""

from __future__ import annotations

from enum import Enum
from typing import Any

from kaizen_components.language_text import word
from .db import new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .planning_support import creator_provenance, reject_unknown, required_id


_DELIVERY_STATES = frozenset(("prepared", "accepted", "committed", "uncertain", "rejected"))
_TERMINAL_KINDS = frozenset(("completed", "failed", "canceled"))
_ACTIVE_EXECUTION_STATES = frozenset(("prepared", "running"))


def _internal_text(value: Any, field: str, *, maximum: int | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [field], "required_action": word('runtime.core.required_action.supply_nonblank', field=field)},
            exit_code=2,
        )
    normalized = value.strip()
    if maximum is not None and len(normalized) > maximum:
        raise KaizenDenied(
            "DENIED_FIELD_TOO_LARGE",
            {"field": field, "maximum_codepoints": maximum, "actual_codepoints": len(normalized)},
            exit_code=2,
        )
    return normalized


def _sha256(value: Any, field: str) -> str:
    normalized = _internal_text(value, field)
    if len(normalized) != 64 or any(character not in "0123456789abcdef" for character in normalized):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": field, "expected": word('runtime.core.answer.lowercase_hexadecimal_characters')},
            exit_code=2,
        )
    return normalized


def _optional_internal_id(value: Any, field: str) -> str | None:
    if value is None:
        return None
    return _internal_text(value, field, maximum=200)


class ModelExecutionOperation(Enum):
    """Trusted tool-operation bindings from which the stored execution role is derived.

    Public payloads never carry this classification. Call sites bind one enum member to the
    operation they implement instead of deserializing a caller-provided role string.
    """

    TASK_IMPLEMENTATION = "task-implementation"
    SESSION_OBSERVATION = "session-observation"
    SESSION_HELPER = "session-helper"
    SESSION_VECTORIZATION = "session-vectorization"


_ROLE_BY_OPERATION = {
    ModelExecutionOperation.TASK_IMPLEMENTATION: "implementation",
    ModelExecutionOperation.SESSION_OBSERVATION: "observation",
    ModelExecutionOperation.SESSION_HELPER: "helper",
    ModelExecutionOperation.SESSION_VECTORIZATION: "vectorization",
}


def _execution_role(operation: ModelExecutionOperation) -> str:
    if not isinstance(operation, ModelExecutionOperation):
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_OPERATION_CONTEXT_REQUIRED",
            {
                "required_action": (
                    word('runtime.core.required_action.bind_modelexecutionoperation_trusted_tool')
                )
            },
            exit_code=2,
        )
    return _ROLE_BY_OPERATION[operation]


_EXECUTION_FIELDS = (
    "id",
    "created_at",
    "completed_at",
    "session_id",
    "turn_id",
    "parent_model_execution_id",
    "model_id",
    "execution_role",
    "request_sha256",
    "request_delivery_state",
    "delivery_updated_at",
    "execution_state",
    "terminal_kind",
    "terminal_code",
    "terminal_summary",
    "terminal_message_id",
    "creator_model_execution_id",
    "machine_id_hash",
    "creator_kind",
    "content_hash",
)
_EXECUTION_SELECT = ",".join(_EXECUTION_FIELDS)


def _fetch_model_execution_conn(conn: Any, model_execution_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        f"SELECT {_EXECUTION_SELECT} FROM model_execution WHERE id=?",
        (model_execution_id,),
    ).fetchone()
    if row is None:
        return None
    record: dict[str, Any] = dict(zip(_EXECUTION_FIELDS, row, strict=True))
    if record["content_hash"] != _execution_hash(record):
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_HASH_MISMATCH",
            {"model_execution_id": model_execution_id, "required_action": word('runtime.core.required_action.repair_purge_row')},
            exit_code=2,
        )
    return record


def _execution_hash(fields: dict[str, Any]) -> str:
    return utc_text_hash(
        {
            "kind": "model_execution",
            **{field: fields[field] for field in _EXECUTION_FIELDS if field != "content_hash"},
        }
    )


def _execution_response(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "OK",
        **record,
    }


def create_model_execution_conn(
    conn: Any,
    *,
    session_id: str,
    turn_id: str,
    model_id: str,
    request_sha256: str,
    operation: ModelExecutionOperation,
    parent_model_execution_id: str | None = None,
) -> dict[str, Any]:
    """Create one prepared invocation on the caller's transaction.

    The operation binding supplies the role. Creator and machine provenance come from trusted
    process context; callers have no parameters through which to inject either fact.
    """

    session_id = _internal_text(session_id, "session_id", maximum=200)
    turn_id = _internal_text(turn_id, "turn_id", maximum=200)
    model_id = _internal_text(model_id, "model_id", maximum=200)
    request_sha256 = _sha256(request_sha256, "request_sha256")
    parent_model_execution_id = _optional_internal_id(
        parent_model_execution_id, "parent_model_execution_id"
    )
    execution_role = _execution_role(operation)

    if conn.execute(
        "SELECT 1 FROM kaizen_agent_sessions WHERE id=?", (session_id,)
    ).fetchone() is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": session_id, "table": "kaizen_agent_sessions"},
            exit_code=1,
        )
    turn = conn.execute(
        "SELECT session_id,turn_state FROM session_turn WHERE id=?",
        (turn_id,),
    ).fetchone()
    if turn is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": turn_id, "table": "session_turn"}, exit_code=1
        )
    if turn[0] != session_id or turn[1] != "running":
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_TURN_MISMATCH",
            {
                "turn_id": turn_id,
                "expected_session_id": session_id,
                "actual_session_id": turn[0],
                "turn_state": turn[1],
            },
            exit_code=2,
        )
    if conn.execute("SELECT 1 FROM model WHERE id=?", (model_id,)).fetchone() is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": model_id, "table": "model"}, exit_code=1
        )
    if parent_model_execution_id is not None:
        parent = _fetch_model_execution_conn(conn, parent_model_execution_id)
        if parent is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": parent_model_execution_id, "table": "model_execution"},
                exit_code=1,
            )
        if parent["session_id"] != session_id or parent["turn_id"] != turn_id:
            raise KaizenDenied(
                "DENIED_MODEL_EXECUTION_PARENT_MISMATCH",
                {
                    "parent_model_execution_id": parent_model_execution_id,
                    "session_id": session_id,
                    "turn_id": turn_id,
                },
                exit_code=2,
            )

    execution_id = new_id("me")
    created_at = now()
    provenance = creator_provenance().as_dict()
    record = {
        "id": execution_id,
        "created_at": created_at,
        "completed_at": None,
        "session_id": session_id,
        "turn_id": turn_id,
        "parent_model_execution_id": parent_model_execution_id,
        "model_id": model_id,
        "execution_role": execution_role,
        "request_sha256": request_sha256,
        "request_delivery_state": "prepared",
        "delivery_updated_at": created_at,
        "execution_state": "prepared",
        "terminal_kind": None,
        "terminal_code": None,
        "terminal_summary": None,
        "terminal_message_id": None,
        "creator_model_execution_id": provenance["model_execution_id"],
        "machine_id_hash": provenance["machine_id_hash"],
        "creator_kind": provenance["creator_kind"],
        "content_hash": "",
    }
    record["content_hash"] = _execution_hash(record)
    conn.execute(
        "INSERT INTO model_execution "
        "(id,created_at,completed_at,session_id,turn_id,parent_model_execution_id,model_id,"
        "execution_role,request_sha256,request_delivery_state,"
        "delivery_updated_at,execution_state,terminal_kind,terminal_code,terminal_summary,"
        "terminal_message_id,creator_model_execution_id,machine_id_hash,creator_kind,content_hash) "
        "VALUES (?,?,NULL,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,NULL,?,?,?,?)",
        (
            execution_id,
            created_at,
            session_id,
            turn_id,
            parent_model_execution_id,
            model_id,
            execution_role,
            request_sha256,
            "prepared",
            created_at,
            "prepared",
            provenance["model_execution_id"],
            provenance["machine_id_hash"],
            provenance["creator_kind"],
            record["content_hash"],
        ),
    )
    return record


def create_model_execution(
    payload: dict[str, Any],
    *,
    operation: ModelExecutionOperation,
) -> dict[str, Any]:
    """Controlled wrapper for callers that already derived exact turn/request facts."""

    reject_unknown(
        payload,
        (
            "session_id",
            "turn_id",
            "parent_model_execution_id",
            "model_id",
            "request_sha256",
        ),
    )
    session_id = required_id(payload, "session_id")
    turn_id = required_id(payload, "turn_id")
    model_id = required_id(payload, "model_id")
    request_sha256 = _sha256(payload.get("request_sha256"), "request_sha256")
    parent_model_execution_id = _optional_internal_id(
        payload.get("parent_model_execution_id"), "parent_model_execution_id"
    )
    action = f"create/{operation.value}"
    def transaction(conn: Any, _attempt: int) -> dict[str, Any]:
        record = create_model_execution_conn(
            conn,
            session_id=session_id,
            turn_id=turn_id,
            model_id=model_id,
            request_sha256=request_sha256,
            operation=operation,
            parent_model_execution_id=parent_model_execution_id,
        )
        provenance = {
            "model_execution_id": record["creator_model_execution_id"],
            "machine_id_hash": record["machine_id_hash"],
            "creator_kind": record["creator_kind"],
        }
        return _execution_response(record)

    return write_tx(transaction)


def validate_active_implementation_model_execution_conn(
    conn: Any,
    model_execution_id: str,
    *,
    session_id: str,
) -> dict[str, Any]:
    """Resolve the session's one active implementation invocation."""

    record = _fetch_model_execution_conn(conn, model_execution_id)
    if record is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": model_execution_id, "table": "model_execution"},
            exit_code=1,
        )
    if record["execution_state"] not in _ACTIVE_EXECUTION_STATES:
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_CONTEXT_CLOSED",
            {
                "id": model_execution_id,
                "completed_at": record["completed_at"],
                "execution_state": record["execution_state"],
                "required_action": word('runtime.core.required_action.create_bind_current_model'),
            },
            exit_code=2,
        )
    if record["session_id"] != session_id or record["execution_role"] != "implementation":
        raise KaizenDenied(
            "DENIED_GOVERNED_MODEL_EXECUTION_MISMATCH",
            {
                "model_execution_id": model_execution_id,
                "expected_session_id": session_id,
                "actual_session_id": record["session_id"],
                "execution_role": record["execution_role"],
                "required_action": word('runtime.core.required_action.bind_active_implementation_model'),
            },
            exit_code=2,
        )
    turn = conn.execute(
        "SELECT session_id,turn_state FROM session_turn WHERE id=?",
        (record["turn_id"],),
    ).fetchone()
    if turn is None or turn[0] != session_id or turn[1] != "running":
        raise KaizenDenied(
            "DENIED_GOVERNED_MODEL_EXECUTION_TURN_MISMATCH",
            {
                "model_execution_id": model_execution_id,
                "turn_id": record["turn_id"],
                "session_id": session_id,
            },
            exit_code=2,
        )
    active = conn.execute(
        "SELECT id FROM model_execution WHERE session_id=? AND execution_role='implementation' "
        "AND execution_state IN ('prepared','running') ORDER BY created_at,id",
        (session_id,),
    ).fetchall()
    if len(active) != 1 or str(active[0][0]) != model_execution_id:
        raise KaizenDenied(
            "DENIED_GOVERNED_MODEL_EXECUTION_AMBIGUOUS",
            {
                "session_id": session_id,
                "active_model_execution_ids": [str(item[0]) for item in active],
                "required_action": (
                    word('runtime.core.required_action.bind_exactly_active_implementation')
                ),
            },
            exit_code=2,
        )
    machine = str(record["machine_id_hash"])
    if len(machine) != 64 or machine != machine.lower():
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_PROVENANCE_INVALID",
            {
                "model_execution_id": model_execution_id,
                "required_action": word('runtime.core.required_action.repair_immutable_execution_machine'),
            },
            exit_code=2,
        )
    return {**record, "machine_id_hash": machine}


__all__ = ["ModelExecutionOperation", "create_model_execution", "create_model_execution_conn",
           "validate_active_implementation_model_execution_conn"]
