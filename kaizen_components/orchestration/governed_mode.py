"""Engine-enforced governed SAVMI task mode (D-v7-04, loopback op ``session/govern``).

Opt-in per conversation: ``start`` writes the W1 scope record (title, scope, acceptance criteria)
through the deterministic record layer and atomically binds ``agent_sessions.task_id`` +
``agent_runs.task_id``; every governed turn appends one W2 ledger row carrying its turn id; ``close``
writes the Q2 verification (the SAVMI go/no-go) and transitions the task. An externally requested
``session/close`` on a governed conversation refuses ``DENIED_GOVERNED_VERIFICATION_REQUIRED`` until
a verification record exists — the deterministic Verify gate the method requires. Free chat is
untouched: an unbound session has no task_id and every gate here no-ops.

No new schema: tasks/task_revision, ledger_events, verification_events, and the existing
``agent_sessions.task_id`` / ``agent_runs.task_id`` columns carry all state (D-v7-09 authorizes only
the op + denial codes).
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Callable, Mapping

from .. import proof_artifacts, task_records
from ..db import fetch_one, write_tx

DENIED_GOVERNED_ALREADY = "DENIED_GOVERNED_ALREADY"
DENIED_GOVERNED_TURN_ACTIVE = "DENIED_GOVERNED_TURN_ACTIVE"
DENIED_GOVERNED_VERIFICATION_REQUIRED = "DENIED_GOVERNED_VERIFICATION_REQUIRED"
DENIED_GOVERNED_FIELDS = "DENIED_GOVERNED_FIELDS"
DENIED_GOVERNED_NOT_GOVERNED = "DENIED_GOVERNED_NOT_GOVERNED"

# Q2 conclusions that transition the governed task to done; every other valid conclusion blocks it.
_DONE_CONCLUSIONS = {"VERIFIED_ACCEPTABLE", "ACCEPTABLE_WITH_CONCERNS"}


def _deny(code: str, required_action: str, **fields: Any) -> dict[str, Any]:
    """Shape one structured governed-mode denial."""
    return {"status": "DENIED", "code": code, "required_action": required_action, **fields}


def governed_task_id(session_id: str | None) -> str | None:
    """Return the session's bound governing task id, or ``None`` for free chat."""
    if not session_id:
        return None
    row = fetch_one("SELECT task_id FROM agent_sessions WHERE id = ? AND is_test = 0", (session_id,))
    return str(row[0]) if row and row[0] else None


def task_verified(task_id: str) -> bool:
    """True once any Q2 verification row links the task — the go/no-go exists, pass or fail."""
    row = fetch_one(
        "SELECT 1 FROM verification_events WHERE task_id = ? AND is_test = 0 LIMIT 1",
        (task_id,),
    )
    return row is not None


def close_gate(session_id: str | None) -> dict[str, Any] | None:
    """Refuse an external close of a governed, still-unverified conversation (the Verify gate)."""
    task_id = governed_task_id(session_id)
    if task_id is None or task_verified(task_id):
        return None
    return _deny(
        DENIED_GOVERNED_VERIFICATION_REQUIRED,
        "record the go/no-go first: session/govern close writes the Q2 verification, then close",
        task_id=task_id,
    )


def govern_start(args: Mapping[str, Any], *, get_driven: Callable[[str], Any]) -> dict[str, Any]:
    """Bind a live driven conversation to a fresh engine-written W1 scope record."""
    allowed = {"action", "agent_run_id", "title", "scope", "acceptance_criteria"}
    if not isinstance(args, Mapping) or not set(args) <= allowed:
        return _deny(DENIED_GOVERNED_FIELDS, "provide action, agent_run_id, title, scope, acceptance_criteria")
    agent_run_id = str(args.get("agent_run_id") or "")
    title = str(args.get("title") or "").strip()
    scope = str(args.get("scope") or "").strip()
    acceptance = str(args.get("acceptance_criteria") or "").strip()
    if not agent_run_id or not title or not acceptance:
        return _deny(DENIED_GOVERNED_FIELDS, "agent_run_id, title, and acceptance_criteria are required")
    session = get_driven(agent_run_id)
    if session is None:
        return _deny(DENIED_GOVERNED_FIELDS, "govern a live driven conversation", agent_run_id=agent_run_id)
    session_id = str(session.session_id)
    if governed_task_id(session_id) is not None:
        return _deny(DENIED_GOVERNED_ALREADY, "this conversation already has a governing task",
                     agent_run_id=agent_run_id)
    body = f"Scope: {scope or '(conversation-defined)'}\nAcceptance criteria: {acceptance}"
    created = task_records.add_lifecycle_record("tasks", SimpleNamespace(
        title=title,
        summary="Governed conversation scope record written by the engine.",
        body=body,
        scope="project",
        status="active",
        writer_role="engine",
        operation="session/govern",
    ))
    task_id = str(created["id"])

    def bind(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE agent_sessions SET task_id = ? WHERE id = ? AND is_test = 0",
            (task_id, session_id),
        )
        conn.execute(
            "UPDATE agent_runs SET task_id = ? WHERE id = ? AND is_test = 0",
            (task_id, agent_run_id),
        )

    write_tx(bind)
    task_records.add_ledger_event(
        SimpleNamespace(task_id=task_id, operation="session/govern", writer_role="engine",
                        status="noted"),
        title="governed conversation opened",
        body=json.dumps({"session_id": session_id, "agent_run_id": agent_run_id}),
    )
    return {"status": "OK", "task_id": task_id, "session_id": session_id, "agent_run_id": agent_run_id}


def govern_status(args: Mapping[str, Any], *, get_driven: Callable[[str], Any]) -> dict[str, Any]:
    """Project the governed binding for one live conversation (free chat reports governed false)."""
    agent_run_id = str(args.get("agent_run_id") or "")
    if not agent_run_id:
        return _deny(DENIED_GOVERNED_FIELDS, "agent_run_id is required")
    session = get_driven(agent_run_id)
    if session is None:
        return _deny(DENIED_GOVERNED_FIELDS, "govern status needs a live conversation", agent_run_id=agent_run_id)
    task_id = governed_task_id(str(session.session_id))
    if task_id is None:
        return {"status": "OK", "governed": False, "agent_run_id": agent_run_id}
    task = fetch_one("SELECT status, title FROM tasks WHERE id = ? AND is_test = 0", (task_id,))
    ledger = fetch_one("SELECT COUNT(*) FROM ledger_events WHERE task_id = ? AND is_test = 0", (task_id,))
    return {
        "status": "OK", "governed": True, "agent_run_id": agent_run_id, "task_id": task_id,
        "task_status": str(task[0]) if task else None,
        "task_title": str(task[1]) if task else None,
        "ledger_count": int(ledger[0]) if ledger else 0,
        "verified": task_verified(task_id),
    }


def govern_close(args: Mapping[str, Any], *, get_driven: Callable[[str], Any]) -> dict[str, Any]:
    """Write the Q2 go/no-go for the governing task, then transition the task done or blocked."""
    allowed = {"action", "agent_run_id", "conclusion", "summary", "evidence"}
    if not isinstance(args, Mapping) or not set(args) <= allowed:
        return _deny(DENIED_GOVERNED_FIELDS, "provide action, agent_run_id, conclusion, summary, evidence")
    agent_run_id = str(args.get("agent_run_id") or "")
    conclusion = str(args.get("conclusion") or "")
    summary = str(args.get("summary") or "").strip()
    if not agent_run_id or not conclusion or not summary:
        return _deny(DENIED_GOVERNED_FIELDS, "agent_run_id, conclusion, and summary are required")
    session = get_driven(agent_run_id)
    if session is None:
        return _deny(DENIED_GOVERNED_FIELDS, "govern close needs a live conversation", agent_run_id=agent_run_id)
    if getattr(session, "turn_state", None) == "running":
        return _deny(DENIED_GOVERNED_TURN_ACTIVE, "stop or finish the running turn before closing the task",
                     agent_run_id=agent_run_id)
    task_id = governed_task_id(str(session.session_id))
    if task_id is None:
        return _deny(DENIED_GOVERNED_NOT_GOVERNED, "this conversation has no governing task",
                     agent_run_id=agent_run_id)
    evidence = args.get("evidence")
    verification = proof_artifacts.add_verification(SimpleNamespace(
        task_id=task_id,
        conclusion=conclusion,
        summary=summary,
        evidence=json.dumps(evidence) if isinstance(evidence, list) else None,
        operation="session/govern",
    ))
    task_status = "done" if conclusion in _DONE_CONCLUSIONS else "blocked"
    task_records.update_lifecycle_record("tasks", SimpleNamespace(
        id=task_id, status=task_status, operation="session/govern",
    ))
    return {"status": "OK", "task_id": task_id, "verification_id": verification["id"],
            "conclusion": conclusion, "task_status": task_status}


def record_turn_ledger(session_id: str | None, agent_run_id: str, turn_id: str | None,
                       result_status: str, log: Callable[[str], None]) -> None:
    """Append one W2 ledger row for a governed turn; never fail the turn on ledger errors."""
    try:
        task_id = governed_task_id(session_id)
        if task_id is None:
            return
        task_records.add_ledger_event(
            SimpleNamespace(task_id=task_id, operation="session/govern", writer_role="engine",
                            status="noted"),
            title=f"governed turn {result_status.lower()}",
            body=json.dumps({"agent_run_id": agent_run_id, "turn_id": turn_id,
                             "result_status": result_status}),
        )
    except Exception as error:  # noqa: BLE001 -- ledger bookkeeping must not affect the turn
        log(f"governed turn ledger failed ({agent_run_id}): {type(error).__name__}")


__all__ = [
    "DENIED_GOVERNED_ALREADY",
    "DENIED_GOVERNED_FIELDS",
    "DENIED_GOVERNED_NOT_GOVERNED",
    "DENIED_GOVERNED_TURN_ACTIVE",
    "DENIED_GOVERNED_VERIFICATION_REQUIRED",
    "close_gate",
    "govern_close",
    "govern_start",
    "govern_status",
    "governed_task_id",
    "record_turn_ledger",
    "task_verified",
]
