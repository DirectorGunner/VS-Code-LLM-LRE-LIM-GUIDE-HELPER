"""Append findings about exact blocker occurrences and bind explicit resolutions to that evidence."""
from __future__ import annotations

import json
from typing import Any
from kaizen_components.blocker_evaluation_evidence import checked_evidence, checked_subjects
from kaizen_components.blocker_support import _task_revision, _validate_active_task
from kaizen_components.blocker_evaluation_text import deny
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import required_id


_TEXT = ("question", "method", "observations", "findings", "limitations")
_COLUMNS = ("id", "created_at", "blocker_id", "blocker_event_id", "task_revision_id", *_TEXT,
            "subjects_json", "evidence_json", "previous_evaluation_id", "model_execution_id",
            "machine_id_hash", "creator_kind", "content_hash")
_LINK_COLUMNS = ("resolution_event_id", "resolution_event_hash", "evaluation_id", "evaluation_hash", "content_hash")


def _hash(record: dict) -> str:
    return utc_text_hash({"kind": "blocker_evaluation", **{k: v for k, v in record.items() if k != "content_hash"}})


def _occurrence(conn, head: dict, event_id: str, task_revision_id: str) -> None:
    event = conn.execute("SELECT blocker_id,event_kind FROM blocker_event WHERE id=?", (event_id,)).fetchone()
    if (head["state"] != "open" or head["current_event_id"] != event_id or head["task_revision_id"] != task_revision_id
            or event is None or event[0] != head["id"] or event[1] not in {"opened", "reopened"}):
        deny("DENIED_BLOCKER_EVALUATION_BINDING", blocker_id=head["id"])
    _validate_active_task(conn, _task_revision(conn, task_revision_id))


def _read(conn, evaluation_id: str) -> dict:
    row = conn.execute(f"SELECT {','.join(_COLUMNS)} FROM blocker_evaluation WHERE id=?", (evaluation_id,)).fetchone()
    if row is None:
        deny("DENIED_RECORD_NOT_FOUND", id=evaluation_id, table="blocker_evaluation")
    record: dict[str, Any] = dict(zip(_COLUMNS, row, strict=True))
    try:
        record["subjects"] = json.loads(record.pop("subjects_json"))
        record["evidence"] = json.loads(record.pop("evidence_json"))
    except (TypeError, ValueError):
        deny("DENIED_BLOCKER_EVALUATION_INTEGRITY", id=evaluation_id)
    if _hash(record) != record["content_hash"]:
        deny("DENIED_BLOCKER_EVALUATION_INTEGRITY", id=evaluation_id)
    return record


def resolution_evaluation(conn, head: dict, payload: dict) -> dict | None:
    """Check a selected investigation; only a terminal failure requires one to resolve."""
    if "evaluation_id" not in payload:
        if head["category"] == "terminal_failure":
            deny("DENIED_BLOCKER_EVALUATION_REQUIRED")
        return None
    expected = required_id(payload, "expected_event_id")
    record = _read(conn, required_id(payload, "evaluation_id"))
    if (expected != head["current_event_id"] or record["blocker_id"] != head["id"]
            or record["blocker_event_id"] != head["current_event_id"] or record["task_revision_id"] != head["task_revision_id"]):
        deny("DENIED_BLOCKER_EVALUATION_BINDING")
    _occurrence(conn, head, record["blocker_event_id"], record["task_revision_id"])
    checked_subjects(record["subjects"])
    checked_evidence(conn, record["evidence"])
    return record


def bind_resolution_evaluation(conn, event_id: str, event_hash: str, evaluation: dict) -> None:
    link = {"resolution_event_id": event_id, "resolution_event_hash": event_hash,
            "evaluation_id": evaluation["id"], "evaluation_hash": evaluation["content_hash"]}
    link["content_hash"] = utc_text_hash({"kind": "blocker_resolution_evaluation", **link})
    conn.execute(f"INSERT INTO blocker_resolution_evaluation ({','.join(_LINK_COLUMNS)}) VALUES (?,?,?,?,?)",
                 tuple(link[key] for key in _LINK_COLUMNS))


def resolution_evaluations(conn, blocker_id: str) -> list[dict]:
    rows = conn.execute("SELECT r.resolution_event_id,r.resolution_event_hash,r.evaluation_id,r.evaluation_hash,r.content_hash "
                        "FROM blocker_resolution_evaluation r JOIN blocker_event e ON e.id=r.resolution_event_id "
                        "WHERE e.blocker_id=? ORDER BY e.event_number", (blocker_id,)).fetchall()
    links = [dict(zip(_LINK_COLUMNS, row, strict=True)) for row in rows]
    for link in links:
        expected = utc_text_hash({"kind": "blocker_resolution_evaluation", **{k: v for k, v in link.items() if k != "content_hash"}})
        evaluation = _read(conn, link["evaluation_id"])
        event = conn.execute("SELECT content_hash,previous_hash,event_kind FROM blocker_event WHERE id=?",
                             (link["resolution_event_id"],)).fetchone()
        observed = conn.execute("SELECT content_hash FROM blocker_event WHERE id=?", (evaluation["blocker_event_id"],)).fetchone()
        if (expected != link["content_hash"] or evaluation["content_hash"] != link["evaluation_hash"]
                or evaluation["blocker_id"] != blocker_id or event is None or observed is None
                or event[0] != link["resolution_event_hash"] or event[1] != observed[0] or event[2] != "resolved"):
            deny("DENIED_BLOCKER_EVALUATION_INTEGRITY")
    return links

