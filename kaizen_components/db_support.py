"""Provide Kaizen database connections, schema lifecycle, bounded retries, integrity checks, and backups."""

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
    schema_manifest,
)
from .denials import KaizenDenied
from .hashing import file_sha256, utc_text_hash
from .paths import BACKUP_ROOT, DB_PATH, DB_ROOT
from .vector_registry import seed_default_corpora

def _public_value(name: str, default: Any) -> Any:
    public_module = sys.modules.get("kaizen_components.db")
    return getattr(public_module, name, default) if public_module is not None else default
