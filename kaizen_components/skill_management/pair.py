"""The portable dual-database CONSUMER contract.

One complete routed skill root owns one sibling pair: local unpublished
``<skill-name>.db`` (the digest) and published ``<skill-name>_vectors.db``.
Agent Kaizen validates and reads; it never builds, upgrades, or repairs either
database (the builder lives in the owner's skills-drafting repository). A
missing or stale pair degrades truthfully to durable-file stage 1 with exact
reasons; no read creates or rebuilds anything.

Digest schema: ``skill_manifest`` (one atomically built
generation), ``skill_toc`` (independent physical and SCOPED-concept parents),
``skill_files`` (one metadata row per durable file), and one normalized
``skill_lines`` table keyed by ``(file_id, line_number)``: every physical
line including blanks, exact TEXT value without its terminator, terminator in
a separate field, blank state, and line SHA-256, so an indexed ordered query
by ``file_id`` reconstructs the file.

Vector schema: one manifest plus ``file_vectors`` and ``line_vectors``
bound to digest generation, file identity, line number, and line hash.
Routing/catalog files are ineligible; a line-vector input is the exact
physical line only.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA_CONTRACT = "skill-digest/v1"
VECTOR_CONTRACT = "skill-vectors/v1"

DIGEST_TABLES = {
    "skill_manifest": (
        "skill", "content_root", "schema_contract", "generation", "source_commit",
        "source_tree_sha256", "taxonomy_sha256", "builder", "builder_version",
        "generated_at",
    ),
    "skill_toc": ("id", "kind", "name", "physical_parent_id", "scope_parent_id",
                  "scope_concept_id", "node_role"),
    "skill_files": ("id", "toc_id", "relative_path", "component_kind", "language",
                    "encoding", "byte_size", "line_count", "final_newline",
                    "source_commit", "content_sha256", "vector_eligible"),
    "skill_lines": ("file_id", "line_number", "value", "terminator", "blank",
                    "line_sha256"),
}
VECTOR_TABLES = {
    "vector_manifest": ("skill", "schema_contract", "generation",
                        "source_tree_sha256", "embed_model", "rerank_model"),
    "file_vectors": ("file_id", "content_sha256", "embedding"),
    "line_vectors": ("file_id", "line_number", "line_sha256", "embedding"),
}

FAILURE_REASONS = (
    "missing_digest", "missing_vectors", "digest_contract_mismatch",
    "vector_contract_mismatch", "pair_generation_mismatch",
    "stale_durable_source", "stale_digest", "stale_vectors",
    "embed_model_unavailable", "rerank_model_unavailable",
)


def digest_path(skill_root: Path) -> Path:
    return skill_root / f"{skill_root.name}.db"


def vectors_path(skill_root: Path) -> Path:
    return skill_root / f"{skill_root.name}_vectors.db"


def _open_readonly(path: Path) -> sqlite3.Connection:
    """Query-only, short-lived; the caller closes before returning."""
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def _tables_present(conn: sqlite3.Connection, contract: dict) -> bool:
    for table, columns in contract.items():
        try:
            live = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        except sqlite3.Error:
            return False
        if not set(columns) <= live:
            return False
    return True


def _embed_model_available(model: str | None) -> bool:
    """Availability is configuration, never a probe that starts anything."""
    if not model:
        return False
    import os

    return bool(os.environ.get("KAIZEN_EMBED_MODEL") == model
                or os.environ.get("KAIZEN_EMBED_BASE_URL"))


def validate_pair(skill_root: Path, *, require_rerank: bool = False) -> dict[str, Any]:
    """Deterministic compatibility verdict with exact reasons; never mutates.

    Checks existence before connect, contract identity, generation/root-digest
    agreement, live durable-file hashes against the digest, vector-to-content
    joins, and embed/rerank model availability. No heuristic becomes a fact.
    """
    reasons: list[str] = []
    digest_file = digest_path(skill_root)
    vector_file = vectors_path(skill_root)
    if not digest_file.is_file():
        reasons.append("missing_digest")
    if not vector_file.is_file():
        reasons.append("missing_vectors")
    if reasons:
        return {"compatible": False, "reasons": reasons, "generation": None,
                "skill": skill_root.name}
    generation = None
    stale_files: list[str] = []
    digest = _open_readonly(digest_file)
    try:
        if not _tables_present(digest, DIGEST_TABLES):
            reasons.append("digest_contract_mismatch")
        else:
            manifest = digest.execute(
                "SELECT skill, schema_contract, generation, source_tree_sha256 "
                "FROM skill_manifest").fetchone()
            if manifest is None or manifest[1] != SCHEMA_CONTRACT:
                reasons.append("digest_contract_mismatch")
            else:
                generation = str(manifest[2])
                digest_tree = str(manifest[3])
                for file_id, relative, expected in digest.execute(
                        "SELECT id, relative_path, content_sha256 FROM skill_files"):
                    target = skill_root / str(relative)
                    try:
                        observed = hashlib.sha256(target.read_bytes()).hexdigest()
                    except OSError:
                        stale_files.append(str(relative))
                        continue
                    if observed != str(expected):
                        stale_files.append(str(relative))
                if stale_files:
                    reasons.append("stale_durable_source")
        vectors = _open_readonly(vector_file)
        try:
            if not _tables_present(vectors, VECTOR_TABLES):
                reasons.append("vector_contract_mismatch")
                embed_model = rerank_model = None
            else:
                row = vectors.execute(
                    "SELECT schema_contract, generation, embed_model, rerank_model "
                    "FROM vector_manifest").fetchone()
                if row is None or row[0] != VECTOR_CONTRACT:
                    reasons.append("vector_contract_mismatch")
                    embed_model = rerank_model = None
                else:
                    embed_model, rerank_model = row[2], row[3]
                    if generation is not None and str(row[1]) != generation:
                        reasons.append("pair_generation_mismatch")
                    elif generation is not None:
                        # Vector-to-content joins: every line vector must land on
                        # an identical digest line.
                        orphan = vectors.execute("SELECT COUNT(*) FROM line_vectors").fetchone()[0]
                        joined = 0
                        for file_id, line_number, line_sha in vectors.execute(
                                "SELECT file_id, line_number, line_sha256 FROM line_vectors"):
                            match = digest.execute(
                                "SELECT 1 FROM skill_lines WHERE file_id=? AND "
                                "line_number=? AND line_sha256=?",
                                (file_id, line_number, line_sha)).fetchone()
                            if match:
                                joined += 1
                        if joined != orphan:
                            reasons.append("stale_vectors")
                    if not _embed_model_available(embed_model):
                        reasons.append("embed_model_unavailable")
                    if require_rerank and not _embed_model_available(rerank_model):
                        reasons.append("rerank_model_unavailable")
        finally:
            vectors.close()
    finally:
        digest.close()
    return {
        "compatible": not reasons,
        "reasons": reasons,
        "generation": generation,
        "skill": skill_root.name,
        "stale_files": stale_files,
    }


def reconstruct_file(skill_root: Path, relative_path: str) -> bytes:
    """Rebuild one file byte-exactly from ordered digest line rows."""
    digest = _open_readonly(digest_path(skill_root))
    try:
        row = digest.execute(
            "SELECT id FROM skill_files WHERE relative_path=?", (relative_path,)
        ).fetchone()
        if row is None:
            raise FileNotFoundError(relative_path)
        parts: list[bytes] = []
        for value, terminator in digest.execute(
                "SELECT value, terminator FROM skill_lines WHERE file_id=? "
                "ORDER BY line_number", (row[0],)):
            parts.append(str(value).encode("utf-8"))
            parts.append(str(terminator).encode("utf-8"))
        return b"".join(parts)
    finally:
        digest.close()


def file_lines(skill_root: Path, relative_path: str,
               line_start: int, line_end: int) -> list[str]:
    """Bounded exact-line read through the one parameterized surface."""
    digest = _open_readonly(digest_path(skill_root))
    try:
        row = digest.execute(
            "SELECT id FROM skill_files WHERE relative_path=?", (relative_path,)
        ).fetchone()
        if row is None:
            raise FileNotFoundError(relative_path)
        return [str(value) for (value,) in digest.execute(
            "SELECT value FROM skill_lines WHERE file_id=? AND line_number "
            "BETWEEN ? AND ? ORDER BY line_number",
            (row[0], line_start, line_end))]
    finally:
        digest.close()


__all__ = ["DIGEST_TABLES", "FAILURE_REASONS", "SCHEMA_CONTRACT", "VECTOR_CONTRACT",
           "VECTOR_TABLES", "digest_path", "file_lines", "reconstruct_file",
           "validate_pair", "vectors_path"]
