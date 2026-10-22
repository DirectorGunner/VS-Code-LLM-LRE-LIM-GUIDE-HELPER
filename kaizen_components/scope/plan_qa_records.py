"""One-row-per-question plan-QA lifecycle anchored to the goal, program, plan or research record it is asked of.

One question is one row, updated in place: revising a question, replacing an answer, or
superseding either rewrites that row and chains its previous content hash. The supersession
reason occupies its own field and never the answer; a superseded question keeps the answer it
had. Every write names the record the question is asked of, validated to exist, and pins the
record's current revision.
"""

from __future__ import annotations

from kaizen_components.language_text import command, flag, word

from types import SimpleNamespace
from typing import Any

from kaizen_components.db import fetch_all, fetch_one, new_id, now, write_tx
from kaizen_components.configuration_settings import integer
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import validate_summary, validate_character_limit
from kaizen_components.plan_qa_schema import plan_qa_content_hash
from kaizen_components.planning_support import creator_provenance, required_id
from kaizen_components.savmi.catalogue import fallback_word
from kaizen_components.task_records import _text_arg


PLAN_QA_ACTIONS = frozenset(
    {"add", "answer", "revise-question", "replace-answer", "supersede", "list", "inspect"}
)

_ROW_SELECT = (
    "id, record_id, question_number, question, answer, supersede_reason, status, "
    "asked_at_revision_id, asked_at_revision_content_hash, answered_at_revision_id, "
    "answered_at_revision_content_hash, content_hash, previous_hash, created_at, "
    "source_command, model_execution_id, machine_id_hash, creator_kind, "
    "owner_explicit, evidence_ref, decision, answered_by, answered_turn_id"
)
_ROW_FIELDS = (
    "id", "record_id", "question_number", "question", "answer", "supersede_reason",
    "status", "asked_at_revision_id", "asked_at_revision_content_hash",
    "answered_at_revision_id", "answered_at_revision_content_hash", "content_hash",
    "previous_hash", "created_at", "source_command", "model_execution_id",
    "machine_id_hash", "creator_kind", "owner_explicit", "evidence_ref", "decision",
    "answered_by", "answered_turn_id",
)
# The head table each anchor prefix names, with its revision table and the column that names the head there.
_ANCHOR_REVISIONS = {
    "goals": ("goal_revision", "goal_id"),
    "programs": ("program_revision", "program_id"),
    "plans": ("plan_revision", "plan_id"),
}
_RECORD_TYPES = "goal, program, plan or research"


def _action(args: Any) -> str:
    value = getattr(args, "action", None)
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_PLAN_QA_ACTION_REQUIRED",
            {
                "allowed": sorted(PLAN_QA_ACTIONS),
                "required_action": word('runtime.scope.qa.action_surface', command_scope_question=command('scope', 'question'), command_scope_answer=command('scope', 'answer')),
            },
            exit_code=2,
        )
    action = value.strip().lower().replace("_", "-")
    if action not in PLAN_QA_ACTIONS:
        raise KaizenDenied(
            "DENIED_PLAN_QA_ACTION_INVALID",
            {
                "action": action,
                "allowed": sorted(PLAN_QA_ACTIONS),
                "required_action": word('runtime.scope.qa.action_unknown', command_scope_question=command('scope', 'question')),
            },
            exit_code=2,
        )
    return action


def _required_id(args: Any, *, kind: str) -> str:
    value = getattr(args, "id", None)
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_ID_REQUIRED",
            {"kind": kind, "required_action": word('runtime.scope.qa.record_required', kind=kind, flag_input_json=flag('--input_json'), flag_id=flag('--id'))},
            exit_code=2,
        )
    return value.strip()


def _limit(args: Any) -> int:
    value = getattr(args, "limit", None)
    if value is None:
        return 20
    if type(value) is not int or value <= 0:
        raise KaizenDenied(
            "DENIED_LIMIT_INVALID",
            {"limit": value, "required_action": word('runtime.scope.qa.limit_positive', flag_limit=flag('--limit'))},
            exit_code=2,
        )
    return value


def _anchor_table(anchor_id: str) -> str:
    """The table a question anchor lives in: goals under g_, programs under prg_, plan and research records otherwise."""
    if anchor_id.startswith("g_"):
        return "goals"
    return "programs" if anchor_id.startswith("prg_") else "plans"


def _record_anchor_conn(conn: Any, record_id: str) -> tuple[str, str]:
    """The anchored record's current revision id and content hash, read from its own head and revision rows."""
    table = _anchor_table(record_id)
    revision_table, parent = _ANCHOR_REVISIONS[table]
    row = conn.execute(
        "SELECT p.current_revision_id, p.content_hash, r.content_hash "
        f"FROM {table} p LEFT JOIN {revision_table} r "
        f"ON r.id = p.current_revision_id AND r.{parent} = p.id "
        "WHERE p.id = ?",
        (record_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": record_id, "table": table,
             "required_action": word('runtime.scope.qa.record_unknown', _RECORD_TYPES=_RECORD_TYPES)},
            exit_code=1,
        )
    if not row[0] or not row[2] or row[1] != row[2]:
        raise KaizenDenied(
            "DENIED_PLAN_QA_ANCHOR_INVALID",
            {
                "record_id": record_id,
                "current_revision_id": row[0],
                "required_action": word('runtime.scope.qa.revision_missing'),
            },
            exit_code=1,
        )
    return row[0], row[2]


def _content_hash(record: dict[str, Any]) -> str:
    return plan_qa_content_hash(record)


def _write_question(args: Any, action: str, target: str, text: str, operation) -> dict[str, Any]:
    payload = {key: getattr(args, key, None) for key in (
        "expected_content_hash", "expected_record_revision_id", "decision", "evidence_ref",
        "answered_by", "turn_id")}
    payload["text"] = text

    def write(conn: Any, attempt: int) -> dict[str, Any]:
        record = operation(conn, attempt)
        result = {"status": "OK", "action": action, "id": record["id"],
                  "record_id": record["record_id"], "question_number": record["question_number"],
                  "content_hash": record["content_hash"], "record": record,
                  }
        return result

    return write_tx(write)


def _expected_record(args: Any, revision_id: str) -> None:
    expected = required_id(vars(args), "expected_record_revision_id")
    if revision_id != expected:
        raise KaizenDenied(
            "DENIED_STALE_RECORD_REVISION",
            {"expected_record_revision_id": expected, "current_record_revision_id": revision_id,
             "required_action": word('runtime.scope.qa.revision_changed')}, exit_code=2)


def _row_record(row: Any) -> dict[str, Any]:
    return dict(zip(_ROW_FIELDS, row, strict=True))


def add_question(args: Any) -> dict[str, Any]:
    """Append one open question and allocate its record-local sequence number transactionally."""
    record_id = _required_id(args, kind="record")
    question = _text_arg(args, "body", "").strip()
    if not question:
        raise KaizenDenied(
            "DENIED_PLAN_QA_QUESTION_REQUIRED",
            {"required_action": word('runtime.scope.qa.question_required', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    validate_character_limit("body", question, limit=integer("record_text.question_text_character_limit"))
    question_id = new_id("pqa")
    created = now()
    provenance = creator_provenance().as_dict()

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        revision_id, revision_hash = _record_anchor_conn(conn, record_id)
        _expected_record(args, revision_id)
        number = int(
            conn.execute(
                "SELECT COALESCE(MAX(question_number), 0) + 1 FROM plan_qa WHERE record_id = ? "
                "AND EXISTS (SELECT 1 FROM question_anchor a "
                "WHERE a.id = plan_qa.record_id)",
                (record_id,),
            ).fetchone()[0]
        )
        record = {
            "id": question_id,
            "record_id": record_id,
            "question_number": number,
            "question": question,
            "answer": None,
            "supersede_reason": None,
            "status": "open",
            "asked_at_revision_id": revision_id,
            "asked_at_revision_content_hash": revision_hash,
            "answered_at_revision_id": None,
            "answered_at_revision_content_hash": None,
            "previous_hash": None,
            "created_at": created,
            "source_command": "scope question ask",
            **provenance,
            # An open question carries no answer, so it carries no answer provenance either. Both
            # are set by the answer path. _ROW_FIELDS drives the INSERT value order as well as the
            # SELECT, so every field named there must exist here.
            "owner_explicit": 0,
            "evidence_ref": None,
            "decision": None,
            "answered_by": None,
            "answered_turn_id": None,
        }
        record["content_hash"] = _content_hash(record)
        conn.execute(
            "INSERT INTO plan_qa "
            "(id, record_id, question_number, question, answer, supersede_reason, status, "
            "asked_at_revision_id, asked_at_revision_content_hash, answered_at_revision_id, "
            "answered_at_revision_content_hash, content_hash, previous_hash, created_at, "
            "source_command, model_execution_id, machine_id_hash, creator_kind, "
            "owner_explicit, evidence_ref, decision, answered_by, answered_turn_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            tuple(record[field] for field in _ROW_FIELDS),
        )
        return record

    return _write_question(args, "add", record_id, question, op)


_ANSWERED_BY = ("owner", "model", "joint")


def _answered_by(args: Any) -> str | None:
    """Retain supplied attribution; an omitted author remains unrecorded."""
    if not hasattr(args, "answered_by"):
        return None
    value = getattr(args, "answered_by", None)
    if value not in _ANSWERED_BY:
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "answered_by", "allowed": list(_ANSWERED_BY),
             "required_action": word('runtime.scope.qa.attribution')},
            exit_code=2,
        )
    return value


def _answer_evidence(evidence: Any) -> str | None:
    """Validate optional answer evidence and identify how to correct a refused citation."""
    if evidence is None:
        return None
    from kaizen_components.citation_grammar import validate_evidence_ref

    try:
        if not isinstance(evidence, str):
            required_id({"evidence_ref": evidence}, "evidence_ref")
        return validate_evidence_ref(evidence)
    except KaizenDenied as denied:
        example = fallback_word("deny.answer_evidence_example")
        raise KaizenDenied(
            denied.code,
            {**denied.fields, "field": "evidence_ref", "example": example,
             "required_action": fallback_word("deny.answer_evidence_action", example=example)},
            exit_code=denied.exit_code,
        ) from None


def _known_turn(conn: Any, turn_id: Any) -> str | None:
    """The session turn the answer was given in, when the caller names one."""
    if turn_id is None or (isinstance(turn_id, str) and not turn_id.strip()):
        return None
    if not isinstance(turn_id, str):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "turn_id", "required_action": word('runtime.scope.qa.turn_type')},
            exit_code=2,
        )
    turn_id = turn_id.strip()
    if conn.execute("SELECT 1 FROM session_turn WHERE id = ?", (turn_id,)).fetchone() is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": turn_id, "table": "session_turn",
             "required_action": word('runtime.scope.qa.turn_unknown')},
            exit_code=1,
        )
    return turn_id


_TRANSITIONS = {
    # action: the prior statuses it may be applied to
    "answer": ("open", "answered"),
    "replace-answer": ("answered",),
    "revise-question": ("open", "answered"),
    "supersede": ("open", "answered"),
}
# The leaf that performs each transition, recorded as the row's source command.
_SOURCE_LEAVES = {"answer": "scope answer create", "replace-answer": "scope answer revise", "revise-question": "scope question revise", "supersede": "scope question revise"}


def _transition(args: Any, *, action: str, text: str) -> dict[str, Any]:
    row_id = _required_id(args, kind="plan-qa-row")
    allowed_statuses = _TRANSITIONS[action]
    provenance = creator_provenance().as_dict()
    answering = action in ("answer", "replace-answer")
    # Automatic guards bind inside the first transaction and survive retries unchanged.
    guarded_args = SimpleNamespace(**vars(args)) if answering else args

    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        target = conn.execute(
            f"SELECT {_ROW_SELECT} FROM plan_qa q WHERE q.id = ? "
            "AND EXISTS (SELECT 1 FROM question_anchor a WHERE a.id = q.record_id)",
            (row_id,),
        ).fetchone()
        if target is None:
            raise KaizenDenied(
                "DENIED_PLAN_QA_NOT_FOUND",
                {"id": row_id, "required_action": word('runtime.scope.qa.question_unknown', command_scope_question_search=command('scope', 'question', 'search'))},
                exit_code=1,
            )
        prior = _row_record(target)
        if answering:
            if _content_hash(prior) != prior["content_hash"]:
                raise KaizenDenied(
                    "DENIED_PLAN_QA_INTEGRITY",
                    {"id": row_id, "required_action": fallback_word("deny.answer_question_integrity")},
                    exit_code=2,
                )
            if not hasattr(guarded_args, "expected_content_hash"):
                guarded_args.expected_content_hash = prior["content_hash"]
        expected = required_id(vars(guarded_args), "expected_content_hash")
        if expected != prior["content_hash"]:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"id": row_id, "current_content_hash": prior["content_hash"],
                 "required_action": word('runtime.scope.qa.question_changed')}, exit_code=2)
        if prior["status"] not in allowed_statuses:
            raise KaizenDenied(
                "DENIED_PLAN_QA_TRANSITION_INVALID",
                {"id": row_id, "action": action, "status": prior["status"],
                 "allowed_statuses": list(allowed_statuses)},
                exit_code=2,
            )
        revision_id, revision_hash = _record_anchor_conn(conn, prior["record_id"])
        if answering and not hasattr(guarded_args, "expected_record_revision_id"):
            guarded_args.expected_record_revision_id = revision_id
        _expected_record(guarded_args, revision_id)
        record = dict(prior)
        record["previous_hash"] = prior["content_hash"]
        record["source_command"] = _SOURCE_LEAVES[action]
        record.update(provenance)
        if answering:
            record["answer"] = text
            record["status"] = "answered"
            record["answered_at_revision_id"] = revision_id
            record["answered_at_revision_content_hash"] = revision_hash
            # The explicit decision is an attributed record, not authentication of its caller.
            record["owner_explicit"] = 0
            decision = getattr(args, "decision", None)
            if decision is not None and decision not in ("approved", "rejected"):
                raise KaizenDenied(
                    "DENIED_FIELD_VALUE", {"field": "decision", "allowed": ["approved", "rejected"]}, exit_code=2)
            record["decision"] = decision
            record["answered_by"] = _answered_by(args)
            record["answered_turn_id"] = _known_turn(conn, getattr(args, "turn_id", None))
            record["evidence_ref"] = _answer_evidence(getattr(args, "evidence_ref", None))
        elif action == "revise-question":
            record["question"] = text
            record.update(answer=None, status="open", decision=None, owner_explicit=0,
                          evidence_ref=None, answered_at_revision_id=None,
                          answered_at_revision_content_hash=None, answered_by=None,
                          answered_turn_id=None)
        else:  # supersede: the reason has its own field; the answer stays what it was
            record["supersede_reason"] = text
            record["status"] = "superseded"
        record["content_hash"] = _content_hash(record)
        updated = conn.execute(
            "UPDATE plan_qa SET question = ?, answer = ?, supersede_reason = ?, "
            "status = ?, answered_at_revision_id = ?, answered_at_revision_content_hash = ?, "
            "content_hash = ?, previous_hash = ?, source_command = ?, "
            "model_execution_id = ?, machine_id_hash = ?, creator_kind = ?, "
            "owner_explicit = ?, evidence_ref = ?, decision = ?, answered_by = ?, "
            "answered_turn_id = ? WHERE id = ? AND content_hash = ?",
            (
                record["question"], record["answer"], record["supersede_reason"],
                record["status"], record["answered_at_revision_id"],
                record["answered_at_revision_content_hash"], record["content_hash"],
                record["previous_hash"], record["source_command"],
                record["model_execution_id"], record["machine_id_hash"],
                record["creator_kind"], int(record.get("owner_explicit") or 0),
                record.get("evidence_ref"), record.get("decision"),
                record.get("answered_by"), record.get("answered_turn_id"),
                row_id, prior["content_hash"],
            ),
        )
        if updated.rowcount != 1:
            raise KaizenDenied(
                "DENIED_PLAN_QA_CONCURRENT_UPDATE",
                {"id": row_id, "required_action": word('runtime.scope.qa.question_retry')},
                exit_code=2,
            )
        return record

    return _write_question(args, action, row_id, text, op)


def _required_body(args: Any, *, denial: str, what: str, limit_key: str) -> str:
    text = _text_arg(args, "body", "").strip()
    if not text:
        raise KaizenDenied(
            denial,
            {"required_action": word('runtime.scope.qa.answer_text_required', what=what, flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    validate_character_limit("body", text, limit=integer(limit_key))
    return text


def answer_question(args: Any) -> dict[str, Any]:
    """Fill the open question row and anchor it to the record's current revision."""
    answer = _required_body(args, denial="DENIED_PLAN_QA_ANSWER_REQUIRED", what="answer",
                            limit_key="record_text.answer_text_character_limit")
    return _transition(args, action="answer", text=answer)


def replace_answer(args: Any) -> dict[str, Any]:
    """Replace an existing answer; the row chains the content hash the prior answer had."""
    answer = _required_body(args, denial="DENIED_PLAN_QA_ANSWER_REQUIRED", what="answer",
                            limit_key="record_text.answer_text_character_limit")
    return _transition(args, action="replace-answer", text=answer)


def revise_question(args: Any) -> dict[str, Any]:
    """Revise the question text; the row chains the content hash the prior wording had."""
    question = _required_body(
        args, denial="DENIED_PLAN_QA_QUESTION_REQUIRED", what="revised question",
        limit_key="record_text.question_text_character_limit"
    )
    return _transition(args, action="revise-question", text=question)


def supersede_question(args: Any) -> dict[str, Any]:
    """Supersede the question; the reason occupies its own field and never the answer."""
    reason = _text_arg(args, "summary", "").strip()
    if not reason:
        raise KaizenDenied(
            "DENIED_PLAN_QA_SUPERSEDE_REASON_REQUIRED",
            {"required_action": word('runtime.scope.qa.supersede_reason', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    validate_summary(reason)
    return _transition(args, action="supersede", text=reason)


def list_questions(args: Any) -> dict[str, Any]:
    """Return one physical row per question of the record, newest question first, plus the open count."""
    record_id = _required_id(args, kind="record")
    if fetch_one("SELECT id FROM question_anchor WHERE id = ?", (record_id,)) is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": record_id, "table": _anchor_table(record_id),
             "required_action": word('runtime.scope.qa.record_unknown', _RECORD_TYPES=_RECORD_TYPES)},
            exit_code=1,
        )
    rows = fetch_all(
        f"SELECT {_ROW_SELECT} FROM plan_qa WHERE record_id = ? "
        "AND EXISTS (SELECT 1 FROM question_anchor a "
        "WHERE a.id = plan_qa.record_id) "
        "ORDER BY question_number DESC",
        (record_id,),
    )
    records = [_row_record(row) for row in rows]
    return {
        "status": "OK",
        "action": "list",
        "record_id": record_id,
        "open_count": sum(record["status"] == "open" for record in records),
        "count": len(records),
        "records": records[:_limit(args)],
    }


def inspect_question(args: Any) -> dict[str, Any]:
    """Return the row and its verified content hash."""
    row_id = _required_id(args, kind="plan-qa-row")
    target = fetch_one(
        f"SELECT {_ROW_SELECT} FROM plan_qa q WHERE q.id = ? "
        "AND EXISTS (SELECT 1 FROM question_anchor a WHERE a.id = q.record_id)",
        (row_id,),
    )
    if target is None:
        raise KaizenDenied(
            "DENIED_PLAN_QA_NOT_FOUND",
            {"id": row_id, "required_action": word('runtime.scope.qa.question_unknown', command_scope_question_search=command('scope', 'question', 'search'))},
            exit_code=1,
        )
    record = _row_record(target)
    hash_record = {key: record[key] for key in _ROW_FIELDS if key != "content_hash"}
    return {
        "status": "OK",
        "action": "inspect",
        "record_id": record["record_id"],
        "question_number": record["question_number"],
        "current_id": record["id"],
        "record": record,
        "records": [record],
        "content_hash_ok": _content_hash(hash_record) == record["content_hash"],
    }


def plan_qa(args: Any) -> dict[str, Any]:
    """Dispatch the exact plan-QA action vocabulary."""
    action = _action(args)
    if action == "add":
        return add_question(args)
    if action == "answer":
        return answer_question(args)
    if action == "revise-question":
        return revise_question(args)
    if action == "replace-answer":
        return replace_answer(args)
    if action == "supersede":
        return supersede_question(args)
    if action == "list":
        return list_questions(args)
    return inspect_question(args)


__all__ = [
    "PLAN_QA_ACTIONS",
    "add_question",
    "answer_question",
    "inspect_question",
    "list_questions",
    "plan_qa",
    "replace_answer",
    "revise_question",
    "supersede_question",
]
