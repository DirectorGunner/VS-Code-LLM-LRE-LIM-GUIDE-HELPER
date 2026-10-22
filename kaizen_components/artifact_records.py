"""The one writer of the artifacts table: a file a record cites, named by its repository path.

A command that cites evidence names each file by its repository path. cited_file reads one path before the write
transaction. It refuses a value that is not a nonblank string without surrounding spaces, a path past its
configured limit before the path is resolved, a path outside the declared roots and anything that is not a
readable file, and, when the caller states the sha256 it expects, a file whose bytes hash to something else.
cited_files does the same for a list of paths. record_file then reuses the artifacts row that already holds the
same path, sha256 and kind, or writes one on the caller's transaction, so the same bytes cited twice resolve to one
id. The content hash covers the id, path, sha256 and body, the fields every reader of a cited artifact checks.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kaizen_components.configuration_settings import integer
from kaizen_components.db import new_id, now
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256, utc_text_hash, validate_character_limit, validate_text_fields
from kaizen_components.language_text import word
from kaizen_components.paths import resolve_user_path, shown_path, stored_path

# The kinds this writer records: a file a record cites as evidence, and a ComfyUI prompt graph.
KINDS = frozenset({"evidence", "workflow"})
# The summary a row is stored with when its caller gives none. Stored record text stays an English literal.
_SUMMARIES = {"evidence": "A file a record cites as evidence.", "workflow": "A ComfyUI prompt graph."}
_PATH_KEY = "record_text.evidence_path_character_limit"
_COUNT_KEY = "record_text.evidence_path_count_limit"


@dataclass(frozen=True)
class CitedFile:
    """One cited file as read before the write: its stored path, the sha256 of its bytes and their size."""

    path: str
    sha256: str
    size: int


def _not_a_path(field: str, expected: str) -> KaizenDenied:
    return KaizenDenied("DENIED_FIELD_VALUE", {"field": field, "expected": word(expected),
                                               "required_action": word("core.verify.evidence.cite")}, exit_code=2)


def _missing(field: str, path: Path) -> KaizenDenied:
    return KaizenDenied("DENIED_EVIDENCE_FILE_MISSING", {
        "field": field, "path": shown_path(path), "required_action": word("core.verify.evidence.file_missing"),
    }, exit_code=1)


def cited_file(value: Any, *, field: str, expected: str | None = None) -> CitedFile:
    """Read one cited path: its shape and length before it is resolved, then the file, its size and its sha256."""

    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise _not_a_path(field, "core.verify.evidence.expected_path")
    validate_character_limit(field, value, limit=integer(_PATH_KEY))
    path = resolve_user_path(value, require_file=False)
    if not path.is_file():
        raise _missing(field, path)
    try:
        size, digest = path.stat().st_size, file_sha256(path)
    except OSError as error:
        raise _missing(field, path) from error
    if expected is not None and expected != digest:
        raise KaizenDenied("DENIED_EVIDENCE_CHANGED", {
            "field": field, "path": shown_path(path), "expected": expected, "actual": digest,
            "required_action": word("core.verify.evidence.hash_changed"),
        }, exit_code=2)
    return CitedFile(stored_path(path), digest, size)


def cited_files(value: Any, *, field: str, required: bool) -> list[CitedFile]:
    """Read a list of cited paths in order, refusing an empty required list, too many paths and one file twice."""

    if value is None or value == []:
        if required:
            raise KaizenDenied("DENIED_EVIDENCE_REQUIRED", {"field": field, "required_action": word(
                "core.verify.evidence.cite_required", action=word("core.verify.evidence.cite"))}, exit_code=2)
        return []
    if not isinstance(value, list):
        raise _not_a_path(field, "core.verify.evidence.expected")
    maximum = integer(_COUNT_KEY)
    if len(value) > maximum:
        raise KaizenDenied("DENIED_EVIDENCE_TOO_MANY", {
            "field": field, "count": len(value), "maximum": maximum,
            "required_action": word("core.verify.evidence.count", maximum=f"{maximum}"),
        }, exit_code=2)
    files = [cited_file(item, field=field) for item in value]
    paths = [cited.path for cited in files]
    repeated = sorted({path for path in paths if paths.count(path) > 1})
    if repeated:
        raise KaizenDenied("DENIED_EVIDENCE_REPEATED", {
            "field": field, "paths": repeated, "required_action": word("core.verify.evidence.cite_once"),
        }, exit_code=2)
    return files


def record_file(conn: Any, cited: CitedFile, *, kind: str, summary: str | None = None, body: str = "",
                task_id: str | None = None) -> str:
    """The artifacts id of one cited file: the row already holding its path, sha256 and kind, or a new row."""

    if kind not in KINDS:
        raise ValueError(f"unknown artifact kind {kind!r}")
    summary = summary or _SUMMARIES[kind]
    validate_text_fields({"summary": summary, "body": body}, record_type="artifact")
    row = conn.execute(
        "SELECT id FROM artifacts WHERE path = ? AND sha256 = ? AND kind = ? ORDER BY created_at, id LIMIT 1",
        (cited.path, cited.sha256, kind),
    ).fetchone()
    if row is not None:
        return str(row[0])
    record_id = new_id("a")
    content_hash = utc_text_hash({"id": record_id, "path": cited.path, "sha256": cited.sha256, "body": body})
    conn.execute(
        "INSERT INTO artifacts (id, created_at, task_id, kind, path, sha256, bytes, summary, body, content_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (record_id, now(), task_id, kind, cited.path, cited.sha256, cited.size, summary, body, content_hash),
    )
    return record_id


__all__ = ["KINDS", "CitedFile", "cited_file", "cited_files", "record_file"]
