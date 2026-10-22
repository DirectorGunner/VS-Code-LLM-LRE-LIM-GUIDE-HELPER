"""Improve blocker evaluations."""
from __future__ import annotations

from typing import Any
from kaizen_components.json_text import json_text
from kaizen_components.blocker_evaluation_evidence import checked_subjects, cited_evidence
from kaizen_components.blocker_support import _head_row
from kaizen_components.db import new_id, now, read_retry, write_tx
from kaizen_components.configuration_settings import integer
from kaizen_components.blocker_evaluation_text import deny
from kaizen_components.hashing import validate_character_limit
from kaizen_components.planning_support import creator_provenance, optional_text, page_limit, reject_unknown, required_id, required_text
from kaizen_components.blocker_evaluations import _COLUMNS
from kaizen_components.blocker_evaluations import _TEXT
from kaizen_components.blocker_evaluations import _hash
from kaizen_components.blocker_evaluations import _occurrence
from kaizen_components.blocker_evaluations import _read


def record_blocker_evaluation(payload: dict[str, Any]) -> dict[str, Any]:
    reject_unknown(payload, {"blocker_id", "expected_event_id", "task_revision_id", *_TEXT,
                             "subjects", "evidence", "previous_evaluation_id"})
    blocker_id = required_id(payload, "blocker_id")
    event_id = required_id(payload, "expected_event_id")
    task_revision_id = required_id(payload, "task_revision_id")
    text = {name: (optional_text(payload, name) if name == "limitations" else required_text(payload, name)) for name in _TEXT}
    for name, value in text.items():
        validate_character_limit(name, value, limit=integer(f"record_text.blocker_evaluation_{name}_character_limit"))
    previous_id = required_id(payload, "previous_evaluation_id") if "previous_evaluation_id" in payload else None
    provenance = creator_provenance().as_dict()

    def operation(conn, _attempt):
        head = _head_row(conn, blocker_id)
        _occurrence(conn, head, event_id, task_revision_id)
        if previous_id is not None and _read(conn, previous_id)["blocker_id"] != blocker_id:
            deny("DENIED_BLOCKER_EVALUATION_BINDING", blocker_id=blocker_id)
        record = {"id": new_id("bev"), "created_at": now(), "blocker_id": blocker_id,
                  "blocker_event_id": event_id, "task_revision_id": task_revision_id, **text,
                  "subjects": checked_subjects(payload.get("subjects")),
                  "evidence": cited_evidence(conn, payload.get("evidence")),
                  "previous_evaluation_id": previous_id, **provenance}
        record["content_hash"] = _hash(record)
        values = {**record, "subjects_json": json_text(record["subjects"]), "evidence_json": json_text(record["evidence"])}
        conn.execute(f"INSERT INTO blocker_evaluation ({','.join(_COLUMNS)}) VALUES ({','.join('?' for _ in _COLUMNS)})",
                     tuple(values[column] for column in _COLUMNS))
        return {"status": "OK", **{key: record[key] for key in
                                  ("id", "blocker_id", "blocker_event_id", "task_revision_id", "content_hash")}}

    return write_tx(operation)


def return_blocker_evaluation(evaluation_id: str) -> dict[str, Any]:
    evaluation_id = required_id({"id": evaluation_id}, "id")
    return read_retry(lambda conn: {"status": "OK", "record": _read(conn, evaluation_id)})


def search_blocker_evaluations(blocker_id: str, limit: int = 50) -> dict[str, Any]:
    blocker_id = required_id({"blocker_id": blocker_id}, "blocker_id")
    bounded = page_limit(limit, default=50)

    def reader(conn):
        _head_row(conn, blocker_id)
        rows = conn.execute("SELECT id FROM blocker_evaluation WHERE blocker_id=? ORDER BY created_at DESC,id DESC LIMIT ?",
                            (blocker_id, bounded)).fetchall()
        fields = ("id", "created_at", "blocker_event_id", "question", "findings", "content_hash")
        records = [{key: record[key] for key in fields} for record in (_read(conn, row[0]) for row in rows)]
        return {"status": "OK", "blocker_id": blocker_id, "records": records}

    return read_retry(reader)

