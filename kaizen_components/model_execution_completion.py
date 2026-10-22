"""Model invocation delivery, terminal closure, trusted context binding and inspection."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from kaizen_components.language_text import word
from .db import now, read_retry, write_tx
from .denials import KaizenDenied
from .model_execution_records import (
    _ACTIVE_EXECUTION_STATES,
    _DELIVERY_STATES,
    _TERMINAL_KINDS,
    _execution_hash,
    _fetch_model_execution_conn,
    _internal_text,
    _optional_internal_id,
)
from .planning_support import CreatorProvenance, _trusted_model_execution_context
from .redaction import assert_redacted


def update_model_execution_delivery_conn(
    conn: Any,
    model_execution_id: str,
    *,
    delivery_state: str,
) -> dict[str, Any]:
    """Record one monotonic provider-delivery transition on the caller's transaction.

    ``uncertain`` is deliberately absorbing. A caller must terminalize that invocation and create a
    distinct child execution after explicit recovery; this helper cannot turn uncertainty into replay.
    """

    model_execution_id = _internal_text(model_execution_id, "model_execution_id", maximum=200)
    delivery_state = _internal_text(delivery_state, "delivery_state")
    if delivery_state not in _DELIVERY_STATES - {"prepared"}:
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_DELIVERY_STATE",
            {"delivery_state": delivery_state, "allowed": sorted(_DELIVERY_STATES - {"prepared"})},
            exit_code=2,
        )
    record = _fetch_model_execution_conn(conn, model_execution_id)
    if record is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": model_execution_id, "table": "model_execution"},
            exit_code=1,
        )
    current = str(record["request_delivery_state"])
    if current == delivery_state:
        return {"status": "OK", **record, "unchanged": True}
    if record["execution_state"] not in _ACTIVE_EXECUTION_STATES:
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_CONTEXT_CLOSED",
            {
                "id": model_execution_id,
                "execution_state": record["execution_state"],
                "completed_at": record["completed_at"],
            },
            exit_code=2,
        )
    transitions = {
        "prepared": frozenset(("accepted", "committed", "uncertain", "rejected")),
        "accepted": frozenset(("committed", "uncertain", "rejected")),
        "committed": frozenset(),
        "uncertain": frozenset(),
        "rejected": frozenset(),
    }
    if delivery_state not in transitions[current]:
        code = (
            "DENIED_MODEL_EXECUTION_DELIVERY_UNCERTAIN"
            if current == "uncertain"
            else "DENIED_MODEL_EXECUTION_DELIVERY_TRANSITION"
        )
        raise KaizenDenied(
            code,
            {
                "model_execution_id": model_execution_id,
                "current_delivery_state": current,
                "requested_delivery_state": delivery_state,
                "required_action": (
                    word('runtime.core.required_action.terminalize_invocation_create_distinct')
                ),
            },
            exit_code=2,
        )
    record["request_delivery_state"] = delivery_state
    record["delivery_updated_at"] = now()
    record["execution_state"] = "running"
    previous_hash = record["content_hash"]
    record["content_hash"] = _execution_hash(record)
    conn.execute(
        "UPDATE model_execution SET request_delivery_state=?,delivery_updated_at=?,"
        "execution_state=?,content_hash=? WHERE id=? AND content_hash=?",
        (
            delivery_state,
            record["delivery_updated_at"],
            record["execution_state"],
            record["content_hash"],
            model_execution_id,
            previous_hash,
        ),
    )
    landed = _fetch_model_execution_conn(conn, model_execution_id)
    if landed is None or landed["content_hash"] != record["content_hash"]:
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_UPDATE_CONFLICT",
            {"id": model_execution_id, "required_action": word('runtime.core.required_action.inspect_invocation_retry_safely')},
            exit_code=2,
        )
    return {"status": "OK", **landed, "unchanged": False}


def finalize_model_execution_conn(
    conn: Any,
    model_execution_id: str,
    *,
    terminal_kind: str,
    terminal_summary: str,
    terminal_code: str | None = None,
    terminal_message_id: str | None = None,
) -> dict[str, Any]:
    """Persist exact bounded terminal facts without a generic lifecycle event."""

    model_execution_id = _internal_text(model_execution_id, "model_execution_id", maximum=200)
    terminal_kind = _internal_text(terminal_kind, "terminal_kind")
    if terminal_kind not in _TERMINAL_KINDS:
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_TERMINAL_KIND",
            {"terminal_kind": terminal_kind, "allowed": sorted(_TERMINAL_KINDS)},
            exit_code=2,
        )
    terminal_summary = _internal_text(terminal_summary, "terminal_summary", maximum=1000)
    terminal_code = _optional_internal_id(terminal_code, "terminal_code")
    if terminal_code is not None and len(terminal_code) > 120:
        raise KaizenDenied(
            "DENIED_FIELD_TOO_LARGE",
            {"field": "terminal_code", "maximum_codepoints": 120},
            exit_code=2,
        )
    assert_redacted(
        {"terminal_code": terminal_code or "", "terminal_summary": terminal_summary}
    )
    terminal_message_id = _optional_internal_id(terminal_message_id, "terminal_message_id")
    record = _fetch_model_execution_conn(conn, model_execution_id)
    if record is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": model_execution_id, "table": "model_execution"},
            exit_code=1,
        )
    if record["execution_state"] in _TERMINAL_KINDS:
        expected = (terminal_kind, terminal_code, terminal_summary, terminal_message_id)
        stored = (
            record["terminal_kind"],
            record["terminal_code"],
            record["terminal_summary"],
            record["terminal_message_id"],
        )
        if stored != expected:
            raise KaizenDenied(
                "DENIED_MODEL_EXECUTION_TERMINAL_CONFLICT",
                {"model_execution_id": model_execution_id, "stored_terminal_kind": stored[0]},
                exit_code=2,
            )
        return {"status": "OK", **record, "unchanged": True}
    if terminal_kind == "completed" and record["request_delivery_state"] != "committed":
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_DELIVERY_NOT_COMMITTED",
            {
                "model_execution_id": model_execution_id,
                "request_delivery_state": record["request_delivery_state"],
                "required_action": word('runtime.core.required_action.record_exact_committed_delivery'),
            },
            exit_code=2,
        )
    if terminal_message_id is not None:
        message = conn.execute(
            "SELECT session_id,turn_id,model_execution_id,message_state "
            "FROM session_message WHERE id=?",
            (terminal_message_id,),
        ).fetchone()
        allowed_message_states = {"complete"} if terminal_kind == "completed" else {"complete", "failed"}
        if (
            message is None
            or message[0] != record["session_id"]
            or message[1] != record["turn_id"]
            or message[2] != model_execution_id
            or message[3] not in allowed_message_states
        ):
            raise KaizenDenied(
                "DENIED_MODEL_EXECUTION_TERMINAL_MESSAGE_MISMATCH",
                {
                    "model_execution_id": model_execution_id,
                    "terminal_message_id": terminal_message_id,
                    "allowed_message_states": sorted(allowed_message_states),
                },
                exit_code=2,
            )
    previous_hash = record["content_hash"]
    record.update(
        {
            "completed_at": now(),
            "execution_state": terminal_kind,
            "terminal_kind": terminal_kind,
            "terminal_code": terminal_code,
            "terminal_summary": terminal_summary,
            "terminal_message_id": terminal_message_id,
        }
    )
    record["content_hash"] = _execution_hash(record)
    conn.execute(
        "UPDATE model_execution SET completed_at=?,execution_state=?,terminal_kind=?,"
        "terminal_code=?,terminal_summary=?,terminal_message_id=?,content_hash=? "
        "WHERE id=? AND execution_state IN ('prepared','running') AND content_hash=?",
        (
            record["completed_at"],
            terminal_kind,
            terminal_kind,
            terminal_code,
            terminal_summary,
            terminal_message_id,
            record["content_hash"],
            model_execution_id,
            previous_hash,
        ),
    )
    landed = _fetch_model_execution_conn(conn, model_execution_id)
    if landed is None or landed["content_hash"] != record["content_hash"]:
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_CLOSE_CONFLICT",
            {"id": model_execution_id, "required_action": word('runtime.core.required_action.inspect_invocation_retry_safely')},
            exit_code=2,
        )
    return {"status": "OK", **landed, "unchanged": False}


def complete_model_execution_conn(
    conn: Any,
    model_execution_id: str,
) -> dict[str, Any]:
    """Compatibility wrapper over the typed terminal service."""

    return finalize_model_execution_conn(
        conn,
        model_execution_id,
        terminal_kind="completed",
        terminal_summary="model execution completed",
    )


def complete_model_execution(model_execution_id: str) -> dict[str, Any]:
    """Public transaction wrapper for terminal invocation closure."""

    return write_tx(
        lambda conn, _attempt: complete_model_execution_conn(conn, model_execution_id)
    )


@contextmanager
def model_execution_context(model_execution_id: str) -> Iterator[dict[str, Any]]:
    """Bind one existing, active invocation as trusted creator provenance.

    This is an internal harness boundary, not a CLI or payload field.
    """

    if not isinstance(model_execution_id, str) or not model_execution_id.strip():
        raise KaizenDenied(
            "DENIED_MODEL_EXECUTION_CONTEXT_REQUIRED",
            {"required_action": word('runtime.core.required_action.bind_existing_nonblank_model')},
            exit_code=2,
        )
    model_execution_id = model_execution_id.strip()

    def validate(conn: Any) -> dict[str, Any]:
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
                    "required_action": word('runtime.core.required_action.bind_currently_active_model'),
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

    context_record = read_retry(validate)
    provenance = CreatorProvenance(
        model_execution_id=model_execution_id,
        machine_id_hash=context_record["machine_id_hash"],
        creator_kind="model",
    )
    try:
        with _trusted_model_execution_context(provenance):
            yield context_record
    except Exception:
        write_tx(
            lambda conn, _attempt: finalize_model_execution_conn(
                conn,
                model_execution_id,
                terminal_kind="failed",
                terminal_code="ERROR_MODEL_EXECUTION_CONTEXT",
                terminal_summary="model execution context exited with an exception",
            )
        )
        raise
    else:
        complete_model_execution(model_execution_id)


def inspect_model_execution(model_execution_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        record = _fetch_model_execution_conn(conn, model_execution_id)
        if record is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": model_execution_id, "table": "model_execution"},
                exit_code=1,
            )
        return {"status": "OK", "record": record}

    return read_retry(reader)
