"""Durable request receipts for ``session/start`` and ``session/turn``.

One module owns every statement against ``session_request_receipts``. The point of the table is that a
client which loses the transport can discover whether its request took effect, and that a retry can
never produce a second effect, so the claim has to be *inside* the same control transaction as the
initial authoritative record effects, not beside it.

:func:`claim` is therefore written around an ``effect`` callable rather than around a payload. The
caller hands over the record work it wants bound to the claim; this module runs both on one connection
inside one ``write_tx``. Neither can survive the other's failure, which is the only construction that
makes "exactly one durable authoritative effect" true across replay, concurrency, restart, and
transport loss.

``client_request_id`` is the table's PRIMARY KEY, so SQLite's automatic unique index is the serializer
for a concurrent duplicate: under ``BEGIN IMMEDIATE`` the second writer reads the first writer's
committed row and returns ``DENIED_CLIENT_REQUEST_IN_PROGRESS`` with the durable identifiers instead of
starting a second effect.

State is ``claimed`` -> ``accepted`` | ``terminal``. ``claimed`` means the record effects are durable
and the request is still in flight; a crashed daemon leaves exactly that, and a replay of it returns
the identifiers rather than restarting anything, which is what an in-progress replay owes
its caller and is also the honest answer for a stale claim.

The claim is nevertheless TWO-PHASE, because one site cannot claim first and is honest about why: a
resumed conversation's authoritative record is a new linked run that does not exist until the
conversation has been rebuilt around an already-open Codex child. Phase one, :func:`open_intent`,
writes identity only, into ``session_request_intents``, before that child is opened; phase two is
:func:`claim` unchanged, which removes the intent in the same transaction it commits the receipt in.
An intent with no receipt therefore means exactly one thing: a child may be running for a request
that produced no record. :func:`orphaned_intents` and :func:`reconcile_intent` are what boot answers
that with, and the refusal they leave is a terminal receipt carrying no identifiers.

Deliberately NOT stored: prompt text, model reply, credential, absolute path, or any duplicate of the
request. ``request_sha256`` is a digest of the authority-relevant request; ``response_code`` is a
bounded status token. ``assert_redacted`` cannot be relied on for the absolute-path half, its
``user_home_path`` / ``posix_home_path`` patterns match HOME paths only, so a workspace root under
``D:\\dev`` passes its scanner cleanly, so the rule is enforced by storing no free text at all.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import Any, Callable, Mapping

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..db import fetch_all, fetch_one, now, write_tx
from ..denials import KaizenDenied

TABLE = "operation_receipt"
INTENT_TABLE = "session_request_intents"
OPERATIONS = ("session/start", "session/turn")
STATES = ("claimed", "accepted", "terminal")
TERMINAL_STATES = ("accepted", "terminal")

#: The response code a reconciled orphan settles as. Its receipt carries NO identifiers, because the
#: request produced no record at all; :func:`_replay_denial` refuses that shape rather than replaying
#: an outcome that does not exist.
ORPHANED_EFFECT_CODE = "ERROR_SESSION_ORPHANED_EFFECT"

# Session receipts live in the unified operation_receipt. The module keeps its
# own receipt vocabulary; the aliases map it onto the unified columns (request_id,
# payload_hash, created_model_execution_id).
_COLUMNS = (
    "request_id AS client_request_id, operation, payload_hash AS request_sha256, state, "
    "session_id, turn_id, created_model_execution_id AS model_execution_id, "
    "response_code, created_at, updated_at"
)

_INTENT_COLUMNS = (
    "intent_id, client_request_id, operation, request_sha256, daemon_nonce, vendor_runtime_key, "
    "child_pid"
)

#: The effect signature: given the claim's own write connection, perform the initial authoritative
#: record effects and return typed receipt identity. ``model_execution_id`` is nullable because a
#: turn may own multiple invocations and a receipt links one only when the request created that exact
#: invocation.
Effect = Callable[[Any], "tuple[str | None, str | None, str | None]"]


def _typed_identity(effect_result: tuple[Any, ...]) -> tuple[str | None, str | None, str | None]:
    """Validate the structural relationship among the three bounded receipt pointers."""

    try:
        session_id, turn_id, model_execution_id = effect_result
    except (TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_CLIENT_REQUEST_IDENTITY_INVALID",
            {"required_action": word('runtime.orchestration.required_action.return_session_turn_optional')},
            exit_code=2,
        ) from error
    if (turn_id is not None and session_id is None) or (
        model_execution_id is not None and turn_id is None
    ):
        raise KaizenDenied(
            "DENIED_CLIENT_REQUEST_IDENTITY_INVALID",
            {
                "required_action": (
                    word('runtime.orchestration.required_action.link_execution_through_owning')
                )
            },
            exit_code=2,
        )
    return session_id, turn_id, model_execution_id


def canonical_request_sha256(operation: str, fields: dict[str, Any]) -> str:
    """Digest the authority-relevant request so a changed request under a reused id is detectable.

    Sorted, ASCII-escaped JSON over the operation plus the caller's chosen fields. The digest is what
    gets stored; the fields never are.
    """

    material = json_text({"operation": operation, "fields": fields}, sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def turn_request_sha256(requested_session_id: str, prompt: str) -> str:
    """The ``session/turn`` digest, defined once so every site agrees.

    Keyed on the stable session id the client asked to continue.  Runtime processes and individual
    model invocations may change while the conversation remains the same, so neither belongs in the
    replay identity.
    """

    return canonical_request_sha256(
        "session/turn", {"session_id": requested_session_id, "prompt": prompt},
    )


def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "client_request_id": row[0], "operation": row[1], "request_sha256": row[2], "state": row[3],
        "session_id": row[4], "turn_id": row[5], "model_execution_id": row[6],
        "response_code": row[7], "created_at": row[8], "updated_at": row[9],
    }


def _read_conn(conn: Any, client_request_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM {TABLE} WHERE request_id = ?", (client_request_id,),
    ).fetchone()
    return _row_to_dict(row) if row else None


def _replay_denial(stored: dict[str, Any], request_sha256: str) -> KaizenDenied | None:
    """The named refusals, or None when the stored row is an exact replay.

    Three, not two: a request whose external effect was reconciled after a crash settles terminal
    with no ``session_id`` and no ``turn_id``, and replay's whole contract is to hand back the
    identifiers instead of restarting anything. With no identifiers there is nothing to hand back, so
    answering OK would claim an outcome that never happened. That shape is unique to reconciliation:
    every ordinary settle carries the stable session identity from the effect that produced it.
    """

    if stored["request_sha256"] != request_sha256:
        return KaizenDenied(
            "DENIED_CLIENT_REQUEST_REPLAY_MISMATCH",
            {
                "client_request_id": stored["client_request_id"],
                "operation": stored["operation"],
                "state": stored["state"],
                "required_action": (
                    word('runtime.orchestration.required_action.client_request_id_already')
                ),
            },
            exit_code=2,
        )
    if stored["state"] in TERMINAL_STATES and not stored["session_id"]:
        return KaizenDenied(
            "DENIED_CLIENT_REQUEST_UNRECOVERABLE",
            {
                "client_request_id": stored["client_request_id"],
                "operation": stored["operation"],
                "state": stored["state"],
                "response_code": stored["response_code"],
                "required_action": (
                    word('runtime.orchestration.required_action.request_opened_external_effect')
                ),
            },
            exit_code=2,
        )
    if stored["state"] == "claimed":
        return KaizenDenied(
            "DENIED_CLIENT_REQUEST_IN_PROGRESS",
            {
                "client_request_id": stored["client_request_id"],
                "operation": stored["operation"],
                "session_id": stored["session_id"],
                "turn_id": stored["turn_id"],
                "model_execution_id": stored["model_execution_id"],
                "required_action": (
                    word('runtime.orchestration.required_action.request_already_durable_progress')
                ),
            },
            exit_code=2,
        )
    return None


def claim(
    *,
    operation: str,
    client_request_id: str | None,
    request_sha256: str,
    effect: Effect,
    intent_id: str | None = None,
) -> dict[str, Any]:
    """Claim ``client_request_id`` and run ``effect`` on the SAME connection, in ONE transaction.

    Returns typed session/turn identity for a first request, or
    ``{"disposition": "replay", ...stored row}`` when an already-settled receipt matches exactly.
    Raises ``DENIED_CLIENT_REQUEST_REPLAY_MISMATCH`` for a changed request under the same id and
    ``DENIED_CLIENT_REQUEST_IN_PROGRESS`` (carrying the durable identifiers) for an in-flight one.

    ``client_request_id is None`` mints no receipt but still runs ``effect`` in one transaction: the
    single-effect guarantee is not conditional on the client sending a correlation id.

    ``intent_id`` closes phase two of the two-phase claim: the caller's :func:`open_intent` row is
    removed in this SAME transaction, so the receipt and the intent can never both be absent (the
    request would look untried while its child was running) and can never both be present. It is
    cleared only on the ``claimed`` disposition, a replay or a refusal did not supersede the intent,
    and the caller still owes its child a proven teardown before :func:`discard_intent`.
    """

    if operation not in OPERATIONS:
        raise KaizenDenied(
            "DENIED_CLIENT_REQUEST_OPERATION_INVALID",
            {"operation": operation, "allowed": list(OPERATIONS),
             "required_action": word('runtime.orchestration.required_action.receipts_cover_session_start')},
            exit_code=2,
        )

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        if client_request_id is None:
            session_id, turn_id, model_execution_id = _typed_identity(effect(conn))
            _clear_intent(conn, intent_id)
            return {
                "disposition": "claimed", "session_id": session_id, "turn_id": turn_id,
                "model_execution_id": model_execution_id,
            }
        stored = _read_conn(conn, client_request_id)
        if stored is not None:
            denial = _replay_denial(stored, request_sha256)
            if denial is not None:
                raise denial
            return {"disposition": "replay", **stored}
        stamped = now()
        conn.execute(
            f"INSERT INTO {TABLE} (request_id, operation, payload_hash, state, created_at, "
            "updated_at) VALUES (?, ?, ?, 'claimed', ?, ?)",
            (client_request_id, operation, request_sha256, stamped, stamped),
        )
        session_id, turn_id, model_execution_id = _typed_identity(effect(conn))
        conn.execute(
            f"UPDATE {TABLE} SET session_id = ?, turn_id = ?, created_model_execution_id = ?, "
            "updated_at = ? WHERE request_id = ?",
            (session_id, turn_id, model_execution_id, now(), client_request_id),
        )
        _clear_intent(conn, intent_id)
        return {
            "disposition": "claimed", "session_id": session_id, "turn_id": turn_id,
            "model_execution_id": model_execution_id,
        }

    return write_tx(op)


# --- phase one: the intent recorded before any external effect ----------------------------------


def _intent_row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "intent_id": row[0], "client_request_id": row[1], "operation": row[2],
        "request_sha256": row[3], "daemon_nonce": row[4], "vendor_runtime_key": row[5],
        "child_pid": row[6],
    }


def _clear_intent(conn: Any, intent_id: str | None) -> None:
    """Remove one intent on the caller's own connection, so it rides that caller's transaction."""

    if intent_id:
        conn.execute(f"DELETE FROM {INTENT_TABLE} WHERE intent_id = ?", (intent_id,))


def open_intent(
    *,
    operation: str,
    client_request_id: str | None,
    request_sha256: str,
    daemon_nonce: str,
) -> str:
    """Record that this exact request is about to produce an external effect. Returns the intent id.

    Written BEFORE ``adapter.open``, in its own short transaction, because the receipt cannot be:
    the receipt commits with the initial authoritative record effects, and the resume path has none
    to commit until the conversation is rebuilt around an already-open vendor child. The intent holds
    identity and nothing else, so the window between the spawn and the claim stops being invisible.

    A second request under a live intent's correlation id is refused with the same in-progress code
    the receipt uses, read then insert under ``BEGIN IMMEDIATE``, with the UNIQUE index behind it.
    """

    if operation not in OPERATIONS:
        raise KaizenDenied(
            "DENIED_CLIENT_REQUEST_OPERATION_INVALID",
            {"operation": operation, "allowed": list(OPERATIONS),
             "required_action": word('runtime.orchestration.required_action.receipts_cover_session_start')},
            exit_code=2,
        )

    def op(conn: Any, _attempt: int) -> str:
        if client_request_id is not None:
            row = conn.execute(
                f"SELECT intent_id FROM {INTENT_TABLE} WHERE client_request_id = ?",
                (client_request_id,),
            ).fetchone()
            if row is not None:
                raise KaizenDenied(
                    "DENIED_CLIENT_REQUEST_IN_PROGRESS",
                    {
                        "client_request_id": client_request_id,
                        "operation": operation,
                        "required_action": (
                            word('runtime.orchestration.required_action.request_already_opened_provider')
                        ),
                    },
                    exit_code=2,
                )
        intent_id = secrets.token_hex(16)
        stamped = now()
        conn.execute(
            f"INSERT INTO {INTENT_TABLE} (intent_id, client_request_id, operation, request_sha256, "
            "daemon_nonce, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (intent_id, client_request_id, operation, request_sha256, daemon_nonce, stamped,
             stamped),
        )
        return intent_id

    return str(write_tx(op))


def bind_intent_child(
    intent_id: str | None,
    *,
    vendor_runtime_key: str | None = None,
    child_pid: int | None = None,
) -> bool:
    """Attach the reachable identity of the child this intent's request opened.

    Deliberately a second write rather than a wider first one: neither value exists until the child
    does, and the intent has to be durable BEFORE that. Mirrors the writer lease's own
    ``begin_spawn`` / ``track_spawned_child`` split, and carries the same meaning, an intent with no
    ``child_pid`` is a spawn whose outcome is unknown, not a spawn that did not happen.
    """

    if not intent_id:
        return False

    def op(conn: Any, _attempt: int) -> bool:
        conn.execute(
            f"UPDATE {INTENT_TABLE} SET vendor_runtime_key = COALESCE(?, vendor_runtime_key), "
            "child_pid = COALESCE(?, child_pid), updated_at = ? WHERE intent_id = ?",
            (vendor_runtime_key, child_pid, now(), intent_id),
        )
        return True

    return bool(write_tx(op))


def discard_intent(intent_id: str | None) -> bool:
    """Drop one intent whose child the calling process has already PROVEN reaped.

    The proof is the caller's, not this module's: an unproven teardown must leave the row, because it
    is then the only durable evidence that a provider child may still be running for a request that
    produced no record.
    """

    if not intent_id:
        return False

    def op(conn: Any, _attempt: int) -> bool:
        conn.execute(f"DELETE FROM {INTENT_TABLE} WHERE intent_id = ?", (intent_id,))
        return True

    return bool(write_tx(op))


def orphaned_intents(daemon_nonce: str) -> list[dict[str, Any]]:
    """Every intent no live daemon owns, oldest first.

    Boot claims single-instance before this runs, so any nonce other than this process's belonged to
    a daemon that is gone, the same pid+nonce discipline the orphan sweep uses, minus the pid,
    because the nonce alone already settles ownership once the lifetime lock is held.
    """

    rows = fetch_all(
        f"SELECT {_INTENT_COLUMNS} FROM {INTENT_TABLE} WHERE daemon_nonce <> ? "
        "ORDER BY created_at, intent_id",
        (daemon_nonce,),
    )
    return [_intent_row_to_dict(row) for row in rows]


def reconcile_intent(intent: Mapping[str, Any]) -> bool:
    """Turn one orphaned intent into a durable refusal, in ONE transaction with its own removal.

    The request opened an external effect and never committed an authoritative record, so there is no
    outcome to replay: the honest terminal state is a receipt carrying no identifiers, which
    :func:`_replay_denial` refuses. A request that carried no correlation id has nothing that could
    replay it, so its intent is simply dropped. A receipt that already exists always wins, that is
    the claim's own commit, and overwriting it would replace a real outcome with a refusal.
    """

    intent_id = str(intent["intent_id"])
    client_request_id = intent.get("client_request_id")

    def op(conn: Any, _attempt: int) -> bool:
        if client_request_id and _read_conn(conn, str(client_request_id)) is None:
            stamped = now()
            conn.execute(
                f"INSERT INTO {TABLE} (request_id, operation, payload_hash, state, "
                "response_code, created_at, updated_at) "
                "VALUES (?, ?, ?, 'terminal', ?, ?, ?)",
                (client_request_id, intent["operation"], intent["request_sha256"],
                 ORPHANED_EFFECT_CODE, stamped, stamped),
            )
        _clear_intent(conn, intent_id)
        return True

    return bool(write_tx(op))


def settle(
    client_request_id: str | None,
    *,
    state: str,
    session_id: str | None = None,
    turn_id: str | None = None,
    model_execution_id: str | None = None,
    response_code: str | None = None,
) -> bool:
    """Move a claimed receipt to its terminal state in a second, short transaction.

    Deliberately separate from :func:`claim`: the outcome is only known after the vendor work the claim
    exists to protect. First-settlement-wins, an already-settled row is never rewritten, so a late
    compensation cannot overwrite the acceptance a client already read.
    """

    if not client_request_id:
        return False
    if state not in TERMINAL_STATES:
        raise KaizenDenied(
            "DENIED_CLIENT_REQUEST_STATE_INVALID",
            {"state": state, "allowed": list(TERMINAL_STATES),
             "required_action": word('runtime.orchestration.required_action.settle_receipt_accepted_terminal')},
            exit_code=2,
        )

    def op(conn: Any, _attempt: int) -> bool:
        conn.execute(
            f"UPDATE {TABLE} SET state = ?, updated_at = ?, "
            "session_id = COALESCE(?, session_id), turn_id = COALESCE(?, turn_id), "
            "created_model_execution_id = COALESCE(?, created_model_execution_id), "
            "response_code = COALESCE(?, response_code) "
            "WHERE request_id = ? AND state = 'claimed'",
            (
                state, now(), session_id, turn_id, model_execution_id, response_code,
                client_request_id,
            ),
        )
        row = conn.execute(
            f"SELECT state FROM {TABLE} WHERE request_id = ?", (client_request_id,),
        ).fetchone()
        return bool(row and row[0] == state)

    return bool(write_tx(op))


def read_through(reader: Callable[..., Any], client_request_id: str | None) -> dict[str, Any] | None:
    """One receipt row through a caller-supplied ``fetch_one``; the statement still lives only here.

    The session list read projects through an injected ``db`` seam so the CLI and the loopback handler
    read the same way. Passing that seam in keeps the injection honest without giving the receipt table
    a second SQL site.
    """

    if not client_request_id:
        return None
    row = reader(
        f"SELECT {_COLUMNS} FROM {TABLE} WHERE request_id = ?", (client_request_id,),
    )
    return _row_to_dict(row) if row else None


def read(client_request_id: str | None) -> dict[str, Any] | None:
    """One receipt row, or None. The zero-process session list read uses this."""

    return read_through(fetch_one, client_request_id)


def replay_outcome(client_request_id: str | None, request_sha256: str) -> dict[str, Any] | None:
    """Cheap pre-transaction check: the stored disposition for this id, or None when it is new.

    An optimisation, never the guarantee, a racer can pass this and still lose the claim inside
    :func:`claim`, which is where exactly-once is actually enforced. Returns a denial payload dict for
    a refused replay and a ``{"disposition": "replay", ...}`` dict for a settled one.
    """

    stored = read(client_request_id)
    if stored is None:
        return None
    denial = _replay_denial(stored, request_sha256)
    if denial is not None:
        return denial.payload()  # already carries status=DENIED and the exact code
    return {"disposition": "replay", **stored}


__all__ = [
    "Effect",
    "INTENT_TABLE",
    "OPERATIONS",
    "ORPHANED_EFFECT_CODE",
    "STATES",
    "TABLE",
    "TERMINAL_STATES",
    "bind_intent_child",
    "canonical_request_sha256",
    "claim",
    "discard_intent",
    "fetch_all",
    "fetch_one",
    "open_intent",
    "orphaned_intents",
    "read",
    "read_through",
    "reconcile_intent",
    "replay_outcome",
    "settle",
    "turn_request_sha256",
    "write_tx",
]
