"""External-source ingestion plane (Layer A).

Turns outside material into source-locked, validated, LLM-usable records:
`source_locks` (provenance + hash) -> `evidence_documents` -> `evidence_blocks`
-> `evidence_chunks`. Tier-1 readers (txt/md/html/csv) are pure stdlib and the
always-available default; PDF/DOCX/XLSX are optional capability-activated backends
(pypdf/python-docx/openpyxl) that degrade gracefully when absent. Chunks keep
neighbor links so any retrieved chunk can reopen its surrounding source.
"""

from __future__ import annotations

from .evidence_support import (
    Any,
    KAIZEN_ENUMS,
    KaizenDenied,
    MAX_PDF_BYTES,
    MAX_PDF_PAGES,
    MAX_TEXT_BYTES,
    Path,
    _CHUNK_COLS,
    _CHUNK_COLS_C,
    _MAX_CHUNK_CHARS_FOR_WORD_BOUND,
    _MEDIA,
    _RRF_K0,
    _text_arg,
    annotations,
    fetch_all,
    fetch_one,
    file_sha256,
    html,
    json,
    like_pattern,
    math,
    new_id,
    now,
    os,
    path_in_repo,
    re,
    repo_relative,
    resolve_user_path,
    utc_text_hash,
    validate_record,
    validate_text_fields,
    write_tx,
)
from .evidence_store.ingest import (
    _backend_unavailable,
    _cosine_distance,
    _estimate_tokens,
    _extract_docx,
    _extract_pdf,
    _extract_text,
    _extract_xlsx,
    _heading_before,
    _recursive_chunk,
    _semantic_chunk,
    _split_blocks,
    _split_segments,
    _strip_html,
    ingest_file,
)
from .evidence_store.chunk_and_query import (
    _chunk_record,
    _lexical_candidates,
    _rrf_fuse,
    _vector_candidates,
    chunk_document,
    query_evidence,
)
from .evidence_store.inspect import (
    inspect_evidence,
)

__all__ = [
    "Any",
    "KAIZEN_ENUMS",
    "KaizenDenied",
    "MAX_PDF_BYTES",
    "MAX_PDF_PAGES",
    "MAX_TEXT_BYTES",
    "Path",
    "annotations",
    "chunk_document",
    "fetch_all",
    "fetch_one",
    "file_sha256",
    "html",
    "ingest_file",
    "inspect_evidence",
    "json",
    "like_pattern",
    "math",
    "new_id",
    "now",
    "os",
    "path_in_repo",
    "query_evidence",
    "re",
    "repo_relative",
    "resolve_user_path",
    "utc_text_hash",
    "validate_record",
    "validate_text_fields",
    "write_tx",
]
