"""Transaction-local publication journaling; no source, approval or head mutations."""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json
from typing import NoReturn

from ..denials import KaizenDenied
from .authored_hashes import canonical_bytes, envelope_sha256
from .publication_schema import PUBLICATION_TRANSITIONS

TEXT = {
    "request": "use a new request_id for different publication inputs",
    "missing": "select a recorded publication request",
    "transition": "resume from the recorded state with its expected event checksum",
    "integrity": "restore the intact publication journal before resuming",
    "shape": "provide selected_revisions, authorization, expected_heads and outputs in the publication request",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _action(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'request':
        return display.text('core.manage.publication_messages.journal.request')
    if name == 'missing':
        return display.text('core.manage.publication_messages.journal.missing')
    if name == 'transition':
        return display.text('core.manage.publication_messages.journal.transition')
    if name == 'integrity':
        return display.text('core.manage.publication_messages.journal.integrity')
    return value


def _deny(reason: str, **fields) -> NoReturn:
    action = _action(reason)
    raise attach_denial(KaizenDenied("DENIED_RULE_PUBLICATION_" + reason.upper(), {
        **fields, "required_action": action.canonical if isinstance(action, display.Message) else action}, exit_code=2),
        required_action=action)


def publication(conn, request_id: str) -> dict | None:
    row = conn.execute("SELECT namespace_id,request_json,request_sha256,created_at "
                       "FROM doctrine_publication WHERE request_id=?", (request_id,)).fetchone()
    if row is None:
        return None
    namespace, serialized, checksum, created = row
    request = json.loads(serialized)
    expected = envelope_sha256({"namespace_id": namespace, "request": request})
    if expected != checksum:
        _deny("integrity", request_id=request_id)
    result = {"request_id": request_id, "namespace_id": namespace, "request": request,
              "request_sha256": checksum, "created_at": created, "events": []}
    previous = None
    for sequence, state, details, event_hash, parent, stamp in conn.execute(
            "SELECT sequence,state,details_json,event_sha256,previous_sha256,created_at "
            "FROM doctrine_publication_event WHERE request_id=? ORDER BY sequence", (request_id,)):
        event = {"request_id": request_id, "sequence": sequence, "state": state,
                 "details": json.loads(details), "previous_sha256": parent, "created_at": stamp}
        if sequence != len(result["events"]) + 1 or parent != previous or envelope_sha256(event) != event_hash:
            _deny("integrity", request_id=request_id)
        allowed = ("prepared",) if not result["events"] else PUBLICATION_TRANSITIONS[result["events"][-1]["state"]]
        if state not in allowed:
            _deny("integrity", request_id=request_id)
        result["events"].append(event | {"event_sha256": event_hash})
        previous = event_hash
    if not result["events"]:
        _deny("integrity", request_id=request_id)
    result["state"] = result["events"][-1]["state"]
    result["event_sha256"] = previous
    return result


def recorded_publication(conn, request_id: str) -> dict:
    """The journal of a publication whose id the caller read or wrote in this transaction, so it exists."""
    record = publication(conn, request_id)
    assert record is not None
    return record


def _append(conn, request_id: str, sequence: int, state: str, details: dict,
            previous: str | None, created_at: str) -> None:
    event = {"request_id": request_id, "sequence": sequence, "state": state, "details": details,
             "previous_sha256": previous, "created_at": created_at}
    conn.execute("INSERT INTO doctrine_publication_event VALUES (?,?,?,?,?,?,?)",
                 (request_id, sequence, state, canonical_bytes(details).decode("utf-8"),
                  envelope_sha256(event), previous, created_at))


def begin_publication(conn, *, request_id: str, namespace_id: str, request: dict, created_at: str) -> dict:
    required = {"selected_revisions", "authorization", "expected_heads", "outputs"}
    if type(request) is not dict or not required <= request.keys():
        _deny("shape")
    checksum = envelope_sha256({"namespace_id": namespace_id, "request": request})
    existing = publication(conn, request_id)
    if existing:
        if existing["request_sha256"] != checksum:
            _deny("request", request_id=request_id)
        return existing
    conn.execute("INSERT INTO doctrine_publication VALUES (?,?,?,?,?)",
                 (request_id, namespace_id, canonical_bytes(request).decode("utf-8"), checksum, created_at))
    _append(conn, request_id, 1, "prepared", {}, None, created_at)
    return recorded_publication(conn, request_id)


def advance_publication(conn, *, request_id: str, expected_event_sha256: str,
                        state: str, details: dict, created_at: str) -> dict:
    current = publication(conn, request_id)
    if current is None:
        _deny("missing", request_id=request_id)
    if current["event_sha256"] != expected_event_sha256 or state not in PUBLICATION_TRANSITIONS[current["state"]]:
        _deny("transition", request_id=request_id, state=current["state"])
    _append(conn, request_id, len(current["events"]) + 1, state, details,
            current["event_sha256"], created_at)
    return recorded_publication(conn, request_id)
