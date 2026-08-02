"""Daemon-owned durable approval broker.

The broker composes the C4 approval projection and its authoritative T6 approval event in one
``write_tx``. In-memory waiter callbacks are deliberately invoked only after that transaction commits.
No filesystem snapshot materialization happens here; D3 supplies the optional pre-release validator.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Collection, Mapping
from datetime import datetime, timedelta, timezone
from typing import Any

from .. import db
from ..agent_runs import _refresh_cache
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..redaction import assert_redacted
from ..schemas import validate_record
from ..session_records import insert_approval_conn, transition_approval_conn


DEFAULT_TIMEOUT_SECONDS = 300
MAX_FILE_CHANGES = 64
MAX_TEXT_SIDE_BYTES = 8 * 1024 * 1024
MAX_SNAPSHOT_SET_BYTES = 64 * 1024 * 1024

DENIED_BODY_INVALID = "DENIED_APPROVAL_BODY_INVALID"
DENIED_SNAPSHOT_INVALID = "DENIED_APPROVAL_SNAPSHOT_INVALID"
DENIED_TIMEOUT = "DENIED_APPROVAL_TIMEOUT"
DENIED_STALE = "DENIED_APPROVAL_STALE_RERUN_REQUIRED"
DENIED_APPROVAL_CONFLICT = "DENIED_APPROVAL_CONFLICT"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_OPEN_SOURCE_RE = re.compile(r"^approval:(?P<approval_id>[^:]+):open:(?P<revision>[1-9][0-9]*)$")
_BODY_KEYS = {"approval_revision", "expires_at", "snapshot_set_sha256", "file_changes"}
_CHANGE_KEYS = {
    "change_id", "path", "kind", "old_path", "preview_mode", "preview_reason", "before", "proposed",
}
_SIDE_KEYS = {"artifact_ref", "sha256", "bytes", "encoding", "media_type"}
_KINDS = {"create", "modify", "delete", "rename"}
_PREVIEW_REASONS = {"binary", "unsupported_encoding", "oversize"}

WaiterRelease = Callable[[str, str, str, Any], bool]
PreReleaseValidator = Callable[[dict[str, Any]], dict[str, Any] | None]


class ApprovalValidationError(ValueError):
    """An untrusted structured approval body cannot become a pending card."""

    def __init__(self, denial_code: str = DENIED_BODY_INVALID):
        super().__init__(denial_code)
        self.denial_code = denial_code


def _invalid(code: str = DENIED_BODY_INVALID) -> None:
    raise ApprovalValidationError(code)


def _exact_keys(value: Mapping[str, Any], expected: set[str]) -> None:
    if set(value) != expected:
        _invalid()


def _bounded_text(value: Any, *, maximum: int = 128) -> str:
    if not isinstance(value, str) or not (1 <= len(value) <= maximum) or any(ord(char) < 32 for char in value):
        _invalid()
    return value


def _relative_path(value: Any) -> str:
    path = _bounded_text(value, maximum=1024)
    parts = path.split("/")
    if (
        "\\" in path
        or ":" in path
        or path.startswith("/")
        or re.match(r"^[A-Za-z]:", path)
        or any(part in ("", ".", "..") for part in parts)
    ):
        _invalid(DENIED_SNAPSHOT_INVALID)
    return path


def _sha256(value: Any) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        _invalid(DENIED_SNAPSHOT_INVALID)
    return value


def _utc_z(value: Any) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _invalid()
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        _invalid()
    return parsed


def _snapshot_side(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        _invalid()
    _exact_keys(value, _SIDE_KEYS)
    digest = _sha256(value.get("sha256"))
    if value.get("artifact_ref") != f"sha256:{digest}":
        _invalid(DENIED_SNAPSHOT_INVALID)
    size = value.get("bytes")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        _invalid(DENIED_SNAPSHOT_INVALID)
    encoding = value.get("encoding")
    media_type = value.get("media_type")
    if (encoding is None and media_type is None) or (encoding is not None and media_type is not None):
        _invalid()
    if encoding is not None and encoding != "utf-8":
        _invalid()
    if media_type is not None:
        _bounded_text(media_type, maximum=128)
    return {
        "artifact_ref": value["artifact_ref"], "sha256": digest, "bytes": size,
        "encoding": encoding, "media_type": media_type,
    }


def _manifest_side(side: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if side is None:
        return None
    return {key: side.get(key) for key in ("sha256", "bytes", "encoding", "media_type")}


def canonical_snapshot_set_sha256(body: Mapping[str, Any]) -> str:
    """Hash the negotiated manifest (never artifact paths or bytes). Validation is separate."""
    changes = []
    for raw in body.get("file_changes", []):
        changes.append({
            "change_id": raw.get("change_id"), "path": raw.get("path"), "kind": raw.get("kind"),
            "old_path": raw.get("old_path"), "preview_mode": raw.get("preview_mode"),
            "preview_reason": raw.get("preview_reason"), "before": _manifest_side(raw.get("before")),
            "proposed": _manifest_side(raw.get("proposed")),
        })
    changes.sort(key=lambda item: (item["path"], item["old_path"] or "", item["kind"], item["change_id"]))
    manifest = {"approval_revision": body.get("approval_revision"), "file_changes": changes}
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_approval_open_body(body: Any) -> dict[str, Any]:
    """Validate and normalize the negotiated approval/open metadata-only body."""
    if not isinstance(body, Mapping):
        _invalid()
    _exact_keys(body, _BODY_KEYS)
    revision = body.get("approval_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        _invalid()
    expires_at = body.get("expires_at")
    _utc_z(expires_at)
    declared_set_hash = _sha256(body.get("snapshot_set_sha256"))
    raw_changes = body.get("file_changes")
    if not isinstance(raw_changes, list) or not (1 <= len(raw_changes) <= MAX_FILE_CHANGES):
        _invalid()

    changes: list[dict[str, Any]] = []
    change_ids: set[str] = set()
    total_bytes = 0
    for raw in raw_changes:
        if not isinstance(raw, Mapping):
            _invalid()
        _exact_keys(raw, _CHANGE_KEYS)
        change_id = _bounded_text(raw.get("change_id"))
        if change_id in change_ids:
            _invalid()
        change_ids.add(change_id)
        path = _relative_path(raw.get("path"))
        kind = raw.get("kind")
        if kind not in _KINDS:
            _invalid()
        old_path = raw.get("old_path")
        if old_path is not None:
            old_path = _relative_path(old_path)
        preview_mode = raw.get("preview_mode")
        preview_reason = raw.get("preview_reason")
        if preview_mode == "text":
            if preview_reason is not None:
                _invalid()
        elif preview_mode == "metadata":
            if preview_reason not in _PREVIEW_REASONS:
                _invalid()
        else:
            _invalid()
        before = _snapshot_side(raw.get("before"))
        proposed = _snapshot_side(raw.get("proposed"))
        if kind == "create" and (before is not None or proposed is None or old_path is not None):
            _invalid()
        if kind == "delete" and (before is None or proposed is not None or old_path is not None):
            _invalid()
        if kind == "modify" and (before is None or proposed is None or old_path is not None):
            _invalid()
        if kind == "rename" and (before is None or proposed is None or old_path is None or old_path == path):
            _invalid()
        sides = [side for side in (before, proposed) if side is not None]
        if preview_mode == "text":
            if any(side["encoding"] != "utf-8" or side["media_type"] is not None for side in sides):
                _invalid(DENIED_SNAPSHOT_INVALID)
            if any(side["bytes"] > MAX_TEXT_SIDE_BYTES for side in sides):
                _invalid(DENIED_SNAPSHOT_INVALID)
        total_bytes += sum(side["bytes"] for side in sides)
        changes.append({
            "change_id": change_id, "path": path, "kind": kind, "old_path": old_path,
            "preview_mode": preview_mode, "preview_reason": preview_reason,
            "before": before, "proposed": proposed,
        })
    if total_bytes > MAX_SNAPSHOT_SET_BYTES:
        _invalid(DENIED_SNAPSHOT_INVALID)
    normalized = {
        "approval_revision": revision, "expires_at": expires_at,
        "snapshot_set_sha256": declared_set_hash, "file_changes": changes,
    }
    if canonical_snapshot_set_sha256(normalized) != declared_set_hash:
        _invalid(DENIED_SNAPSHOT_INVALID)
    return normalized


def _json_body(value: Any) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as error:
        raise ApprovalValidationError() from error
    assert_redacted({"approval_body": encoded})
    return encoded


def _denial_response(
    code: str,
    required_action: str,
    *,
    current_revision: int | None,
    current_hash: str | None,
    metadata_required: bool,
) -> dict[str, Any]:
    return {
        "status": "DENIED", "code": code, "retryable": True,
        "required_action": required_action, "current_revision": current_revision,
        "current_snapshot_set_sha256": current_hash,
        "metadata_confirmation_required": metadata_required,
    }


def _terminal_fixture(denial_code: str) -> tuple[str, str]:
    if denial_code in (DENIED_BODY_INVALID, DENIED_SNAPSHOT_INVALID):
        summary = "approval preview unavailable; denied fail-closed"
        presentation = "unavailable"
    elif denial_code == DENIED_TIMEOUT:
        summary = "approval timed out; denied fail-closed"
        presentation = "timed_out"
    else:
        summary = "approval stale; denied fail-closed"
        presentation = "stale"
    return summary, _json_body({"decision": "denied", "denial_code": denial_code, "presentation": presentation})


def _load_body(raw: Any) -> dict[str, Any] | None:
    """Parse one stored JSON object, returning an empty object for no body and None when malformed."""

    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _assert_run_link(conn: Any, agent_run_id: str, session_id: str) -> None:
    row = conn.execute(
        "SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0",
        (agent_run_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_AGENT_RUN_NOT_FOUND",
            {"agent_run_id": agent_run_id, "required_action": "open the run with T5 first"},
            exit_code=1,
        )
    if row[0] != session_id:
        raise KaizenDenied(
            DENIED_BODY_INVALID,
            {"required_action": "the approval session and driven run must match"},
            exit_code=2,
        )


def _insert_event_conn(
    conn: Any,
    *,
    agent_run_id: str,
    correlation_id: str,
    marker: str,
    source_event_id: str,
    summary: str,
    body: str,
    code: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    existing = conn.execute(
        "SELECT id, sequence_no FROM agent_events WHERE agent_run_id = ? AND source_event_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
        (agent_run_id, source_event_id),
    ).fetchone()
    if existing is not None:
        return {"id": existing[0], "sequence_no": existing[1], "deduplicated": True}
    clean = {
        k: v
        for k, v in {
            "agent_run_id": agent_run_id, "source_event_id": source_event_id,
            "correlation_id": correlation_id, "event_kind": "approval", "marker": marker,
            "code": code, "name": name, "summary": summary, "body": body,
        }.items()
        if v not in (None, "")
    }
    validate_record("agent_event", clean)
    assert_redacted({
        "source_event_id": source_event_id, "correlation_id": correlation_id,
        "summary": summary, "body": body, "code": code or "", "name": name or "",
    })
    event_id = db.new_id("ae")
    created = db.now()
    sequence_no = db.allocate_agent_event_sequence(conn, agent_run_id)
    content_hash = utc_text_hash({"id": event_id, "agent_run_id": agent_run_id, **clean})
    conn.execute(
        "INSERT OR IGNORE INTO agent_events "
        "(id, created_at, agent_run_id, sequence_no, source_event_id, correlation_id, event_kind, "
        "marker, code, name, status_message, summary, body, content_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, 'approval', ?, ?, ?, NULL, ?, ?, ?)",
        (event_id, created, agent_run_id, sequence_no, source_event_id, correlation_id, marker,
         code, name, summary, body, content_hash),
    )
    landed = conn.execute(
        "SELECT id, sequence_no FROM agent_events WHERE agent_run_id = ? AND source_event_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
        (agent_run_id, source_event_id),
    ).fetchone()
    _refresh_cache(conn, agent_run_id)
    return {"id": landed[0], "sequence_no": landed[1], "deduplicated": landed[0] != event_id}


def _active_open_conn(conn: Any, approval_id: str, agent_run_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT source_event_id, body, name, sequence_no FROM agent_events "
        "WHERE agent_run_id = ? AND source_event_id LIKE ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
        "ORDER BY sequence_no DESC LIMIT 1",
        (agent_run_id, f"approval:{approval_id}:open:%"),
    ).fetchone()
    if row is None:
        return None
    match = _OPEN_SOURCE_RE.fullmatch(row[0] or "")
    if match is None or match.group("approval_id") != approval_id:
        return None
    body = _load_body(row[1])
    return {
        "source_event_id": row[0], "body": body, "negotiated": row[2] == "diff_snapshot",
        "revision": int(match.group("revision")), "sequence_no": row[3],
    }



__all__ = tuple(name for name in globals() if not name.startswith("__"))
