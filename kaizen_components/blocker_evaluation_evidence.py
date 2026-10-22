"""Strict file subjects and cited evidence files for one blocker investigation.

A caller names subjects and evidence alike as {path, sha256}. Evidence is recorded as artifacts and stored as
{artifact_id, sha256}, the form blocker resolution checks again.
"""

from __future__ import annotations

import re

from .artifact_records import cited_file, record_file
from .delegation_review import artifact_findings
from .blocker_evaluation_text import deny
from .hashing import file_sha256
from .paths import resolve_user_path, shown_path, stored_path


_HASH = re.compile(r"[0-9a-f]{64}\Z")


def _references(value, field: str, key: str) -> list[dict[str, str]]:
    if not isinstance(value, list) or not 1 <= len(value) <= 64:
        deny("DENIED_BLOCKER_EVALUATION_REFERENCES", field=field)
    result, seen = [], set()
    for item in value:
        if (not isinstance(item, dict) or set(item) != {key, "sha256"}
                or not isinstance(item[key], str) or not item[key].strip() or item[key] != item[key].strip()
                or not isinstance(item["sha256"], str) or _HASH.fullmatch(item["sha256"]) is None):
            deny("DENIED_BLOCKER_EVALUATION_REFERENCES", field=field)
        if item[key] in seen:
            deny("DENIED_BLOCKER_EVALUATION_REFERENCES", field=field)
        seen.add(item[key])
        result.append(dict(item))
    return result


def checked_subjects(value) -> list[dict[str, str]]:
    result, seen = [], set()
    for item in _references(value, "subjects", "path"):
        path = resolve_user_path(item["path"])
        if path in seen:
            deny("DENIED_BLOCKER_EVALUATION_REFERENCES", field="subjects")
        seen.add(path)
        try:
            actual = file_sha256(path)
        except OSError:
            deny("DENIED_BLOCKER_EVALUATION_SUBJECT", path=shown_path(path))
        if actual != item["sha256"]:
            deny("DENIED_BLOCKER_EVALUATION_SUBJECT", path=shown_path(path))
        result.append({"path": stored_path(path), "sha256": actual})
    return result


def cited_evidence(conn, value) -> list[dict[str, str]]:
    """Read and record each evidence file named by path, refusing a missing file, a changed sha256 and one file twice."""
    result = []
    for item in _references(value, "evidence", "path"):
        cited = cited_file(item["path"], field="evidence", expected=item["sha256"])
        result.append({"artifact_id": record_file(conn, cited, kind="evidence"), "sha256": cited.sha256})
    if len({item["artifact_id"] for item in result}) != len(result):
        deny("DENIED_BLOCKER_EVALUATION_REFERENCES", field="evidence")
    return result


def checked_evidence(conn, value) -> list[dict[str, str]]:
    references = _references(value, "evidence", "artifact_id")
    problems = artifact_findings(conn, references)
    if problems:
        deny("DENIED_BLOCKER_EVALUATION_EVIDENCE", artifact_ids=[item["artifact_id"] for item in problems])
    return references
