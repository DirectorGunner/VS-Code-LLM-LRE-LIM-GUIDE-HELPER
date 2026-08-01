"""Durable metadata-only workflow projections over verification/point events."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping
from types import SimpleNamespace
from typing import Any

from ..agent_runs import agent_event_add
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..schemas.validator import validate_model_io_event_body
from .model_io_protocol import MODEL_IO_ENTRY_METADATA_COLUMNS, event_source
from .workflow_contract import (
    PINNED_CLAUDE_SDK_VERSION,
    WorkflowServiceError,
    _bind_durable_revision_route_proof,
    validate_workflow_route_probe,
    validate_workflow_relaunch_intent,
    workflow_input_sha256,
    workflow_relaunch_intent_sha256,
)
from .workflow_projection import (
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    MAX_WORKFLOW_EVENT_BYTES,
    MAX_WORKFLOW_HISTORY_EVENTS,
    MAX_WORKFLOW_HISTORY_ROWS,
    MAX_WORKFLOW_PAGE_BYTES,
    MAX_WORKFLOW_PAGE_ROWS,
    WORKFLOW_PROJECTION_SCHEMA,
    _CONTROL_CONFIDENCE,
    _EVENT_PREFIX,
    _EVENT_SUMMARY,
    _EXTERNAL_EVENT_PREFIX,
    _EXTERNAL_EVENT_SUMMARY,
    _OPTIONAL_BODY_KEYS,
    _RELAUNCH_BODY_KEYS,
    _RELAUNCH_REQUIRED_BODY_KEYS,
    _RELAUNCH_ROUTES,
    _REVISION_BODY_KEYS,
    _REVISION_ROUTES,
    _SOURCE_BOUNDARIES,
    _SOURCE_KINDS,
    _STATES,
    _STOP_STATES,
    _TERMINAL_STATES,
    _TRANSITIONS,
    _canonical_json,
    _deny,
    _enum,
    _event_source_id,
    _external_identity_source,
    _external_snapshot_source,
    _identifier,
    _sha256,
    _validate_body,
    _validate_external_body,
    _validate_external_observation,
    _validate_landed_event,
    _validate_landed_external_event,
    _workflow_uuid,
    fold_external,
)



__all__ = tuple(name for name in globals() if not name.startswith("__"))
