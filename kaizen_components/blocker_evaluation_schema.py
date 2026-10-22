"""Immutable blocker investigation observations and their resolution bindings."""

from .execution_records_schema import _CREATOR_CHECK, _HASH_CHECK
from .blocker_evaluation_text import STORAGE_MESSAGES


BLOCKER_EVALUATION_TABLES = ("blocker_evaluation", "blocker_resolution_evaluation")
_IMMUTABLE = STORAGE_MESSAGES["immutable"].replace("'", "''")
BLOCKER_EVALUATION_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS blocker_evaluation (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        blocker_id TEXT NOT NULL,
        blocker_event_id TEXT NOT NULL,
        task_revision_id TEXT NOT NULL,
        question TEXT NOT NULL,
        method TEXT NOT NULL,
        observations TEXT NOT NULL,
        findings TEXT NOT NULL,
        limitations TEXT NOT NULL,
        subjects_json TEXT NOT NULL,
        evidence_json TEXT NOT NULL,
        previous_evaluation_id TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        content_hash TEXT NOT NULL CHECK (length(content_hash) = 64)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS blocker_resolution_evaluation (
        resolution_event_id TEXT PRIMARY KEY,
        resolution_event_hash TEXT NOT NULL CHECK (length(resolution_event_hash) = 64),
        evaluation_id TEXT NOT NULL,
        evaluation_hash TEXT NOT NULL CHECK (length(evaluation_hash) = 64),
        content_hash TEXT NOT NULL CHECK (length(content_hash) = 64)
    )
    """,
]
for _table in BLOCKER_EVALUATION_TABLES:
    for _action in ("UPDATE", "DELETE"):
        BLOCKER_EVALUATION_DDL.append(f"""
        CREATE TRIGGER IF NOT EXISTS trg_{_table}_no_{_action.lower()}
        BEFORE {_action} ON {_table}
        BEGIN
            SELECT RAISE(ABORT, '{_IMMUTABLE}');
        END
        """)
BLOCKER_EVALUATION_DDL.append(
    "CREATE INDEX IF NOT EXISTS idx_blocker_evaluation_occurrence "
    "ON blocker_evaluation(blocker_id,blocker_event_id,created_at,id)"
)
BLOCKER_EVALUATION_REFERENCES = (
    ("blocker_evaluation", "blocker_id", "blocker", "id"),
    ("blocker_evaluation", "blocker_event_id", "blocker_event", "id"),
    ("blocker_evaluation", "task_revision_id", "task_revision", "id"),
    ("blocker_evaluation", "previous_evaluation_id", "blocker_evaluation", "id"),
    ("blocker_evaluation", "model_execution_id", "model_execution", "id"),
    ("blocker_resolution_evaluation", "resolution_event_id", "blocker_event", "id"),
    ("blocker_resolution_evaluation", "evaluation_id", "blocker_evaluation", "id"),
)
