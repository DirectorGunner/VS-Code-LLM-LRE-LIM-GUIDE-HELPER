"""Provide Kaizen database connections, schema lifecycle, bounded retries, integrity checks, backups, and exports."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import TOOL_VERSION
from .db_retry import ATTEMPTS, is_retryable, retry_delay, with_retry
from .db_schema import (
    ADDITIVE_COLUMNS,
    ADDITIVE_INDEX_SQL,
    DDL,
    INDEXES,
    MIGRATION_ID,
    REFERENCES,
    SCHEMA_VERSION,
    TEST_COUNT_SQL,
    TEST_PURGE_SQL,
    schema_manifest,
)
from .code_audit_migration import (
    migrate_inventory_revision_schema,
    migrate_reranker_full_context_schema,
)
from .denials import KaizenDenied
from .hashing import file_sha256, utc_text_hash
from .paths import DB_PATH, DB_ROOT, MANIFEST_ROOT, ensure_runtime_dirs, repo_relative
from .vector_registry import seed_default_corpora

ensure_runtime_dirs()

_PROVIDER_IO_COLUMNS = (
    "id", "created_at", "session_id", "agent_run_id", "created_event_id", "projected_event_id",
    "ingress_event_id", "transport_id", "provider", "vendor_session_root_id", "vendor_thread_id",
    "vendor_turn_id", "source_event_id", "source_sequence", "source_timestamp", "capture_kind",
    "visibility", "display_text", "supersedes_provider_io_id", "payload_format", "payload",
    "payload_sha256", "payload_bytes",
)
_PROVIDER_IO_LEGACY_TABLE = "provider_io_entries_pre_neutral_hook"


def _public_value(name: str, default: Any) -> Any:
    public_module = sys.modules.get("kaizen_components.db")
    return getattr(public_module, name, default) if public_module is not None else default
