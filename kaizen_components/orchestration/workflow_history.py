"""Public WorkflowJournal facade with ordinary static mixins."""

from __future__ import annotations

from .workflow_history_store.folding import WorkflowJournalFoldingPart
from .workflow_history_store.proofs import WorkflowJournalProofsPart
from .workflow_history_store.recording import WorkflowJournalRecordingPart
from .workflow_history_store.validation import WorkflowJournalValidationPart
from .workflow_history_support import (
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    MAX_WORKFLOW_EVENT_BYTES,
    MAX_WORKFLOW_HISTORY_EVENTS,
    MAX_WORKFLOW_HISTORY_ROWS,
    MAX_WORKFLOW_PAGE_BYTES,
    MAX_WORKFLOW_PAGE_ROWS,
    WORKFLOW_PROJECTION_SCHEMA,
)


class WorkflowJournal(
    WorkflowJournalRecordingPart,
    WorkflowJournalProofsPart,
    WorkflowJournalValidationPart,
    WorkflowJournalFoldingPart,
):
    """Durable metadata-only workflow projections over verification events."""


__all__ = [
    "EXTERNAL_WORKFLOW_PROJECTION_SCHEMA",
    "MAX_WORKFLOW_EVENT_BYTES",
    "MAX_WORKFLOW_HISTORY_EVENTS",
    "MAX_WORKFLOW_HISTORY_ROWS",
    "MAX_WORKFLOW_PAGE_BYTES",
    "MAX_WORKFLOW_PAGE_ROWS",
    "WORKFLOW_PROJECTION_SCHEMA",
    "WorkflowJournal",
]
