"""Strict durable workflow-journal lineage, replay, fold, pagination, and historical-authority coverage."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests._fixture_isolation import inherited_test_root

from kaizen_components.agent_runs import agent_event_add
from kaizen_components.db_schema import DDL, INDEXES
from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration.model_io_store import ModelIOStore
from kaizen_components.orchestration.workflow_history import (
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    MAX_WORKFLOW_EVENT_BYTES,
    WorkflowJournal,
)
from kaizen_components.orchestration.workflow_service import (
    PINNED_CLAUDE_SDK_VERSION,
    build_workflow_relaunch_intent,
    discover_external_workflow_events,
    scan_external_claude_transcripts,
    workflow_input_sha256,
    workflow_relaunch_intent_sha256,
)

AI_WORK = inherited_test_root()

__all__ = tuple(name for name in globals() if not name.startswith('__'))
