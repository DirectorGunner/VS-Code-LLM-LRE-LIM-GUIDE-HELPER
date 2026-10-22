"""One-row-per-question plan-QA schema, anchored to a goal, program, plan or research record, and its content hash."""

from __future__ import annotations

from typing import Any

from .hashing import utc_text_hash


PLAN_QA_HASH_FIELDS: tuple[str, ...] = (
    "id",
    "record_id",
    "question_number",
    "question",
    "answer",
    "supersede_reason",
    "status",
    "asked_at_revision_id",
    "asked_at_revision_content_hash",
    "answered_at_revision_id",
    "answered_at_revision_content_hash",
    "previous_hash",
    "created_at",
    "source_command",
    "model_execution_id",
    "machine_id_hash",
    "creator_kind",
)

PLAN_QA_UNIQUE_INDEX_NAME = "uq_plan_qa_record_question"
PLAN_QA_UNIQUE_INDEX_SQL = (
    f"CREATE UNIQUE INDEX IF NOT EXISTS {PLAN_QA_UNIQUE_INDEX_NAME} "
    "ON plan_qa(record_id, question_number)"
)


PLAN_QA_DDL = [
    """
    CREATE TABLE IF NOT EXISTS plan_qa (
        id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
        record_id TEXT NOT NULL CHECK (length(trim(record_id)) > 0),
        question_number INTEGER NOT NULL CHECK (question_number > 0),
        question TEXT NOT NULL CHECK (length(trim(question)) > 0),
        answer TEXT,
        supersede_reason TEXT CHECK (supersede_reason IS NULL OR status = 'superseded'),
        status TEXT NOT NULL CHECK (status IN ('open','answered','superseded')),
        asked_at_revision_id TEXT NOT NULL CHECK (length(trim(asked_at_revision_id)) > 0),
        asked_at_revision_content_hash TEXT NOT NULL CHECK (
            length(asked_at_revision_content_hash) = 64
            AND asked_at_revision_content_hash = lower(asked_at_revision_content_hash)
        ),
        answered_at_revision_id TEXT,
        answered_at_revision_content_hash TEXT,
        content_hash TEXT NOT NULL CHECK (
            length(content_hash) = 64 AND content_hash = lower(content_hash)
        ),
        previous_hash TEXT CHECK (
            previous_hash IS NULL
            OR (length(previous_hash) = 64 AND previous_hash = lower(previous_hash))
        ),
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        source_command TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL CHECK (
            length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)
        ),
        creator_kind TEXT NOT NULL CHECK (
            creator_kind IN ('human','model','deterministic_tool','service_import')
        ),
        -- Retained answer attribution is not caller authentication.
        owner_explicit INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1)),
        CHECK (
            (answered_at_revision_id IS NULL AND answered_at_revision_content_hash IS NULL)
            OR (
                length(trim(answered_at_revision_id)) > 0
                AND length(answered_at_revision_content_hash) = 64
                AND answered_at_revision_content_hash = lower(answered_at_revision_content_hash)
            )
        )
    )
    """,
    # A question anchors to a goal, a program, a plan or a research record by its id and to a revision of it. The
    # two views union the tables an anchor may name, so one declared reference covers every record type.
    """
    CREATE VIEW IF NOT EXISTS question_anchor AS
    SELECT id FROM goals UNION ALL SELECT id FROM programs UNION ALL SELECT id FROM plans
    """,
    """
    CREATE VIEW IF NOT EXISTS question_anchor_revision AS
    SELECT id FROM goal_revision UNION ALL SELECT id FROM program_revision UNION ALL SELECT id FROM plan_revision
    """,
]

PLAN_QA_TABLES: tuple[str, ...] = ("plan_qa",)

# The tables each anchor view unions, for a reader that follows a reference row by row.
QUESTION_ANCHOR_TABLES: dict[str, tuple[str, ...]] = {
    "question_anchor": ("goals", "programs", "plans"),
    "question_anchor_revision": ("goal_revision", "program_revision", "plan_revision"),
}

PLAN_QA_REFERENCES: list[tuple[str, str, str, str]] = [
    ("plan_qa", "record_id", "question_anchor", "id"),
    ("plan_qa", "asked_at_revision_id", "question_anchor_revision", "id"),
    ("plan_qa", "answered_at_revision_id", "question_anchor_revision", "id"),
    ("plan_qa", "answered_turn_id", "session_turn", "id"),
    ("plan_qa", "model_execution_id", "model_execution", "id"),
]


def plan_qa_content_hash(record: dict[str, Any]) -> str:
    """Hash the mutable state stored on one physical question-and-answer row.

    Optional attribution, evidence, and decision fields enter the hash when set.
    Adding a nullable field preserves the hashes of existing records.
    """

    payload = {key: record[key] for key in PLAN_QA_HASH_FIELDS}
    if int(record.get("owner_explicit") or 0):
        payload["owner_explicit"] = 1
    evidence = record.get("evidence_ref")
    if evidence:
        payload["evidence_ref"] = evidence
    if record.get("decision") is not None:
        payload["decision"] = record["decision"]
    return utc_text_hash(payload)
