"""External-source ingestion plane (Layer A).

Turns outside material into source-locked, validated, LLM-usable records:
`source_locks` (provenance + hash) -> `evidence_documents` -> `evidence_blocks`
-> `evidence_chunks`. Tier-1 readers (txt/md/html/csv) are pure stdlib and the
always-available default; PDF/DOCX/XLSX are optional capability-activated backends
(pypdf/python-docx/openpyxl) that degrade gracefully when absent. Chunks keep
neighbor links so any retrieved chunk can reopen its surrounding source.
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

from .db import fetch_all, fetch_one, new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import file_sha256, utc_text_hash, validate_text_fields
from .paths import path_in_repo, repo_relative, resolve_user_path
from .schemas import KAIZEN_ENUMS, validate_record
from .task_records import _text_arg
from .text_search import like_pattern

_MEDIA = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".csv": "text/csv",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

# Guards for hostile or degenerate PDFs. Env-overridable so operators can tune them and tests
# can shrink them without writing multi-MB fixtures; the defaults are the shipped policy.
MAX_PDF_BYTES = int(os.environ.get("KAIZEN_MAX_PDF_BYTES") or 25 * 1024 * 1024)
MAX_PDF_PAGES = int(os.environ.get("KAIZEN_MAX_PDF_PAGES") or 500)
MAX_TEXT_BYTES = int(os.environ.get("KAIZEN_MAX_TEXT_BYTES") or 25 * 1024 * 1024)
_MAX_CHUNK_CHARS_FOR_WORD_BOUND = 1999

_CHUNK_COLS = "id, document_id, source_lock_id, context, neighbor_prev_id, neighbor_next_id, text"
# Same columns aliased to `c` for the chunk_embeddings (`e`) JOIN in _vector_candidates.
_CHUNK_COLS_C = "c.id, c.document_id, c.source_lock_id, c.context, c.neighbor_prev_id, c.neighbor_next_id, c.text"
_RRF_K0 = 60  # Reciprocal Rank Fusion constant (standard default); fixed to keep --hybrid deterministic.


def _public_value(name: str, default: Any) -> Any:
    public_module = sys.modules.get("kaizen_components.evidence")
    return getattr(public_module, name, default) if public_module is not None else default
