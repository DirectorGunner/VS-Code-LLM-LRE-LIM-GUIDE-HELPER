"""The evidence a LEARNED cites: the files the research read, each named by its repository path.

A LEARNED asserts that research established the root cause of one LEARNING. That assertion is not
checkable by a deterministic tool, but the evidence behind it is. Each cited file is read and hashed
when the promotion is requested, and recorded as an artifact inside the promotion's transaction, so
the record names the exact bytes the research read. A path that does not resolve to a readable file
is refused, because the record would otherwise point at something no one can read back.
"""

from __future__ import annotations

from typing import Any

from .artifact_records import CitedFile, cited_files, record_file
from .hashing import utc_text_hash

_FIELD = "evidence_paths"


def citations(value: Any) -> list[CitedFile]:
    """The cited files in the order given, refusing an absent, empty, malformed, oversized or repeating list."""

    return cited_files(value, field=_FIELD, required=True)


def resolve_evidence(conn: Any, cited: list[CitedFile]) -> tuple[list[dict[str, str]], str]:
    """Record each cited file on the caller's transaction and hash the set.

    Returns the citations in the order cited, each an artifact id and the sha256 read, and one hash
    pinning that exact set, so a later reader can tell whether the record still stands on the evidence
    it was written from.
    """

    resolved = [{"artifact_id": record_file(conn, file, kind="evidence"), "sha256": file.sha256} for file in cited]
    return resolved, utc_text_hash({"kind": "learned_evidence", "citations": resolved})


__all__ = ["citations", "resolve_evidence"]
