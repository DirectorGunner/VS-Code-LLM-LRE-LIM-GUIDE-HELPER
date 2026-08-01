"""Bounded read-only Claude transcript scanning and observational Workflow projection."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .workflow_contract import (
    PINNED_CLAUDE_SDK_VERSION,
    _TASK_PATCH_STATES,
    WorkflowServiceError,
    _bounded_integer,
    _bounded_text,
    _identifier,
    _sha256,
)


MAX_EXTERNAL_FILES = 256
MAX_EXTERNAL_FILE_BYTES = 8 * 1024 * 1024
MAX_EXTERNAL_TOTAL_BYTES = 32 * 1024 * 1024
MAX_EXTERNAL_RESULT_BYTES = 768 * 1024
MAX_EXTERNAL_EVENTS = 512
MAX_EXTERNAL_DEPTH = 4
_SUBAGENT_TRANSCRIPT = re.compile(r"^agent-[A-Za-z0-9_-]{1,128}\.jsonl$")
_EXTERNAL_TERMINAL_STATES = frozenset({"completed", "failed", "killed"})
_BLOCKED_EXTERNAL_PARTS = frozenset({
    "auth", "authentication", "credentials", "credential", "oauth", "tokens", "token", "secrets", "secret",
    "settings", "config", "plugins", "skills",
})
_TRANSCRIPT_TYPES = frozenset({
    "assistant", "user", "result", "system", "stream_event", "rate_limit_event", "control_request",
    "control_response",
})


def _blocked_external_part(value: str) -> bool:
    """Return whether one exact normal or dot-prefixed path component names a vendor-private store."""

    return value.casefold().lstrip(".") in _BLOCKED_EXTERNAL_PARTS


def _is_reparse(info: os.stat_result) -> bool:
    """Return whether a stat result carries the Windows reparse-point bit."""

    return bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _uuid_name(value: str) -> bool:
    """Return whether a filename stem is one canonical UUID transcript identity."""

    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return str(parsed) == value.casefold()


def _pinned_transcript_path(relative: Path) -> bool:
    """Accept only pinned Claude session and nested subagent JSONL filename shapes."""

    if relative.suffix.casefold() != ".jsonl":
        return False
    parts = relative.parts
    if len(parts) in {1, 2} and _uuid_name(relative.stem):
        return True
    return (
        len(parts) in {3, 4}
        and parts[-2].casefold() == "subagents"
        and _uuid_name(parts[-3])
        and _SUBAGENT_TRANSCRIPT.fullmatch(parts[-1]) is not None
    )


def _scan_files(root: Path, *, max_files: int, max_depth: int) -> list[Path]:
    """Enumerate only pinned transcript-shaped regular files while pruning credential, link, and reparse paths."""

    found: list[Path] = []
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        directory, depth = stack.pop()
        with os.scandir(directory) as entries:
            ordered = sorted(entries, key=lambda item: item.name.casefold())
        for entry in ordered:
            if _blocked_external_part(entry.name):
                continue
            info = entry.stat(follow_symlinks=False)
            if entry.is_symlink() or _is_reparse(info):
                continue
            path = Path(entry.path)
            if entry.is_dir(follow_symlinks=False) and depth < max_depth:
                stack.append((path, depth + 1))
            elif entry.is_file(follow_symlinks=False) and _pinned_transcript_path(path.relative_to(root)):
                found.append(path)
                if len(found) > max_files:
                    raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "files")
    return sorted(found, key=lambda item: item.as_posix().casefold())


def _text_metadata(value: Any, field: str) -> dict[str, Any]:
    """Return SHA-256 and byte-count metadata for one exact private text value."""

    if not isinstance(value, str):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", field)
    payload = value.encode("utf-8")
    return {f"{field}_sha256": hashlib.sha256(payload).hexdigest(), f"{field}_bytes": len(payload)}


def _json_metadata(value: Any, field: str) -> dict[str, Any]:
    """Return canonical JSON digest metadata or deny non-serializable private content."""

    try:
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", field) from error
    return {f"{field}_sha256": hashlib.sha256(payload).hexdigest(), f"{field}_bytes": len(payload)}


def _project_external_task_event(value: Mapping[str, Any]) -> dict[str, Any] | None:
    """Project one allowlisted private task entry to bounded IDs, state, and content digests only."""

    if value.get("type") != "system" or value.get("subtype") not in {
        "task_started", "task_progress", "task_updated", "task_notification",
    }:
        return None
    subtype = str(value["subtype"])
    projected: dict[str, Any] = {
        "type": "system",
        "subtype": subtype,
        "task_id": _identifier(value.get("task_id"), "task_id"),
    }
    for field in ("session_id", "run_id"):
        if field in value:
            projected[field] = _identifier(value.get(field), field)
    if subtype == "task_started":
        if "description" in value:
            projected.update(_text_metadata(value.get("description"), "description"))
        for field in ("workflow_name", "task_type"):
            if field in value:
                projected.update(_text_metadata(value.get(field), field))
    elif subtype == "task_progress":
        for field in ("description", "summary"):
            if field in value:
                projected.update(_text_metadata(value.get(field), field))
        if "usage" in value:
            projected.update(_json_metadata(value.get("usage"), "usage"))
        if "last_tool_name" in value:
            projected.update(_text_metadata(value.get("last_tool_name"), "last_tool_name"))
    elif subtype == "task_updated":
        raw_patch = value.get("patch")
        allowed = {"status", "description", "end_time", "total_paused_ms", "error", "is_backgrounded"}
        if not isinstance(raw_patch, Mapping) or set(raw_patch) - allowed:
            raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "patch")
        patch: dict[str, Any] = {}
        if "status" in raw_patch:
            patch["status"] = _bounded_text(raw_patch.get("status"), "patch.status", 64)
        if "end_time" in raw_patch:
            patch.update(_text_metadata(raw_patch.get("end_time"), "end_time"))
        for field in ("description", "error"):
            if field in raw_patch:
                patch.update(_text_metadata(raw_patch.get(field), field))
        if "total_paused_ms" in raw_patch:
            patch["total_paused_ms"] = _bounded_integer(
                raw_patch.get("total_paused_ms"), "patch.total_paused_ms", 2**53 - 1,
            )
        if "is_backgrounded" in raw_patch:
            if not isinstance(raw_patch.get("is_backgrounded"), bool):
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "patch.is_backgrounded")
            patch["is_backgrounded"] = raw_patch["is_backgrounded"]
        projected["patch"] = patch
    else:
        status = value.get("status")
        if status not in {"completed", "failed", "stopped"}:
            raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "status")
        projected["status"] = status
        if "summary" in value:
            projected.update(_text_metadata(value.get("summary"), "summary"))
        if "usage" in value:
            projected.update(_json_metadata(value.get("usage"), "usage"))
    return projected


def _external_root_fingerprint(info: os.stat_result, sdk_version: str) -> str:
    """Return a pinned-version filesystem identity digest without retaining or hashing the selected path."""

    material = json.dumps(
        ["claude_external_workflow_root_v1", sdk_version, int(info.st_dev), int(info.st_ino)],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")
    return hashlib.sha256(material).hexdigest()


def _file_identity(info: os.stat_result) -> tuple[int, int, int, int]:
    """Return the immutable identity and concurrent-write fields used around one descriptor read."""

    return int(info.st_dev), int(info.st_ino), int(info.st_size), int(info.st_mtime_ns)


def _open_external_file(path: Path, expected: os.stat_result) -> int:
    """Open one descriptor without following links where supported and prove its identity before any read."""

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_CONCURRENT_WRITE", "file") from error
    try:
        opened = os.fstat(descriptor)
        current = path.stat(follow_symlinks=False)
        if (
            not stat.S_ISREG(opened.st_mode)
            or _is_reparse(opened)
            or _is_reparse(current)
            or _file_identity(expected) != _file_identity(opened)
            or _file_identity(expected) != _file_identity(current)
        ):
            raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_CONCURRENT_WRITE", "file")
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def _scan_external_file(
    path: Path,
    *,
    expected: os.stat_result,
    open_external_file: Callable[[Path, os.stat_result], int],
) -> tuple[str, int, list[dict[str, Any]], os.stat_result]:
    """Read exactly the preflight byte extent through one identity-proven descriptor and retain metadata only."""

    digest = hashlib.sha256()
    entries = 0
    events: list[dict[str, Any]] = []
    descriptor = open_external_file(path, expected)
    handle = os.fdopen(descriptor, "rb", closefd=True)
    consumed = 0
    failure: Exception | None = None
    try:
        try:
            while consumed < expected.st_size:
                raw_line = handle.readline(expected.st_size - consumed)
                if not raw_line:
                    break
                consumed += len(raw_line)
                digest.update(raw_line)
                if not raw_line.endswith(b"\n"):
                    raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_PARTIAL", "file")
                if not raw_line.strip():
                    continue
                value = json.loads(raw_line.decode("utf-8", errors="strict"))
                if not isinstance(value, Mapping) or value.get("type") not in _TRANSCRIPT_TYPES:
                    raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "file")
                entries += 1
                try:
                    projected = _project_external_task_event(value)
                except WorkflowServiceError as error:
                    raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", error.field) from error
                if projected is not None:
                    events.append(projected)
        except Exception as error:
            failure = error
        after_descriptor = os.fstat(handle.fileno())
    finally:
        handle.close()
    after_path = path.stat(follow_symlinks=False)
    if (
        consumed != expected.st_size
        or _is_reparse(after_descriptor)
        or _is_reparse(after_path)
        or _file_identity(expected) != _file_identity(after_descriptor)
        or _file_identity(expected) != _file_identity(after_path)
    ):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_CONCURRENT_WRITE", "file")
    if failure is not None:
        raise failure
    return digest.hexdigest(), entries, events, after_descriptor


def scan_external_claude_transcripts(
    root: str | Path,
    *,
    sdk_version: str,
    max_files: int = MAX_EXTERNAL_FILES,
    max_file_bytes: int = MAX_EXTERNAL_FILE_BYTES,
    max_total_bytes: int = MAX_EXTERNAL_TOTAL_BYTES,
    max_result_bytes: int = MAX_EXTERNAL_RESULT_BYTES,
    max_events: int = MAX_EXTERNAL_EVENTS,
    max_depth: int = MAX_EXTERNAL_DEPTH,
    open_external_file: Callable[[Path, os.stat_result], int] = _open_external_file,
) -> dict[str, Any]:
    """Scan a capped aggregate into a sub-1 MiB metadata page without retaining private transcript content."""

    if sdk_version != PINNED_CLAUDE_SDK_VERSION:
        raise WorkflowServiceError("DENIED_WORKFLOW_VERSION_UNSUPPORTED", "sdk_version")
    if isinstance(max_files, bool) or not isinstance(max_files, int) or not 1 <= max_files <= MAX_EXTERNAL_FILES:
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "max_files")
    if isinstance(max_file_bytes, bool) or not isinstance(max_file_bytes, int) \
            or not 1 <= max_file_bytes <= MAX_EXTERNAL_FILE_BYTES:
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "max_file_bytes")
    candidate = Path(root)
    if not candidate.is_absolute() or any(_blocked_external_part(part) for part in candidate.parts):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_ROOT", "root")
    lexical_root = Path(os.path.abspath(candidate))
    root_path = lexical_root.resolve(strict=True)
    if os.path.normcase(str(lexical_root)) != os.path.normcase(str(root_path)) \
            or any(_blocked_external_part(part) for part in root_path.parts):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_ROOT", "root")
    root_info = root_path.stat(follow_symlinks=False)
    if not root_path.is_dir() or root_path.is_symlink() or _is_reparse(root_info):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_ROOT", "root")
    root_fingerprint = _external_root_fingerprint(root_info, sdk_version)
    observations: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    total_bytes = 0
    total_events = 0
    projected_bytes = 0
    for path in _scan_files(root_path, max_files=max_files, max_depth=max_depth):
        relative = path.relative_to(root_path).as_posix()
        try:
            if len(relative.encode("utf-8")) > 1024:
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "relative_path")
            before = path.stat(follow_symlinks=False)
            if before.st_size > max_file_bytes:
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "file_bytes")
            if total_bytes + before.st_size > max_total_bytes:
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "aggregate_bytes")
            total_bytes += before.st_size
            payload_sha256, entry_count, events, after = _scan_external_file(
                path,
                expected=before,
                open_external_file=open_external_file,
            )
            if entry_count < 1:
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "file")
            if total_events + len(events) > max_events:
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "events")
            observation = {
                "source": "claude_private_read_only",
                "authority": "observational",
                "control_confidence": "none",
                "sdk_version": sdk_version,
                "relative_path": relative,
                "payload_sha256": payload_sha256,
                "payload_bytes": before.st_size,
                "freshness_mtime_ns": after.st_mtime_ns,
                "entry_count": entry_count,
                "events": events,
            }
            encoded_bytes = len(json.dumps(observation, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            if projected_bytes + encoded_bytes > max_result_bytes:
                raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "result_bytes")
            observations.append(observation)
            total_events += len(events)
            projected_bytes += encoded_bytes
        except (OSError, UnicodeError, json.JSONDecodeError, WorkflowServiceError) as error:
            code = error.code if isinstance(error, WorkflowServiceError) else "DENIED_EXTERNAL_SCAN_CORRUPT"
            errors.append({"relative_path": relative, "code": code})
            if isinstance(error, WorkflowServiceError) and error.field in {"aggregate_bytes", "events", "result_bytes"}:
                break
    result = {
        "source": "claude_private_read_only",
        "authority": "observational",
        "sdk_version": sdk_version,
        "root_fingerprint": root_fingerprint,
        "scanned_bytes": total_bytes,
        "event_count": total_events,
        "observations": observations,
        "errors": errors,
    }
    if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 1_048_576:
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_LIMIT", "result_bytes")
    final_root_info = root_path.stat(follow_symlinks=False)
    if (root_info.st_dev, root_info.st_ino, root_info.st_mtime_ns) != (
        final_root_info.st_dev, final_root_info.st_ino, final_root_info.st_mtime_ns,
    ):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_CONCURRENT_WRITE", "root")
    return result


def discover_external_workflow_events(scan: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Fold ordered metadata-only task events into one stable observational row per external task."""

    if scan.get("source") != "claude_private_read_only" or scan.get("authority") != "observational":
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "scan")
    if scan.get("sdk_version") != PINNED_CLAUDE_SDK_VERSION:
        raise WorkflowServiceError("DENIED_WORKFLOW_VERSION_UNSUPPORTED", "sdk_version")
    root_fingerprint = _sha256(scan.get("root_fingerprint"), "root_fingerprint")
    observations = scan.get("observations")
    if not isinstance(observations, list):
        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "observations")
    grouped: dict[str, dict[str, Any]] = {}
    seen: dict[str, set[str]] = {}
    for observation in observations:
        if not isinstance(observation, Mapping) or observation.get("authority") != "observational":
            raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "observation")
        relative_path = observation.get("relative_path")
        if not isinstance(relative_path, str) or not relative_path or len(relative_path.encode("utf-8")) > 1024:
            raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "relative_path")
        relative = Path(relative_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "relative_path")
        events = observation.get("events")
        if not isinstance(events, list):
            continue
        for event in events:
            if not isinstance(event, Mapping) or event.get("type") != "system":
                continue
            subtype = event.get("subtype")
            if subtype not in {"task_started", "task_progress", "task_updated", "task_notification"}:
                continue
            task_id = _identifier(event.get("task_id"), "task_id")
            if "run_id" in event:
                scope = f"run:{_identifier(event.get('run_id'), 'run_id')}"
            elif "session_id" in event:
                scope = f"session:{_identifier(event.get('session_id'), 'session_id')}"
            else:
                scope = f"file:{hashlib.sha256(relative_path.encode('utf-8')).hexdigest()}"
            key_material = json.dumps(
                [root_fingerprint, relative_path, scope, task_id],
                ensure_ascii=False,
                sort_keys=False,
                separators=(",", ":"),
            ).encode("utf-8")
            observation_key = hashlib.sha256(key_material).hexdigest()
            event_digest = hashlib.sha256(
                json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            duplicate_set = seen.setdefault(observation_key, set())
            if event_digest in duplicate_set:
                continue
            duplicate_set.add(event_digest)
            row = grouped.setdefault(observation_key, {
                "schema": "workflow_external_projection_v1",
                "source": "external",
                "authority": "observational",
                "control_confidence": "none",
                "controls": {},
                "observation_key": observation_key,
                "root_fingerprint": root_fingerprint,
                "relative_path": relative_path,
                "scope": scope,
                "provider_task_id": task_id,
                "state": "pending",
                "event_count": 0,
            })
            row["event_count"] += 1
            if row["state"] in _EXTERNAL_TERMINAL_STATES:
                continue
            if subtype == "task_started":
                row["state"] = "running"
                row.update({key: value for key, value in event.items() if key.endswith(("_sha256", "_bytes"))})
            elif subtype == "task_progress":
                if row["state"] == "pending":
                    row["state"] = "running"
                row.update({key: value for key, value in event.items() if key.endswith(("_sha256", "_bytes"))})
            elif subtype == "task_updated":
                patch = event.get("patch")
                if not isinstance(patch, Mapping):
                    raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "patch")
                status_value = patch.get("status")
                if status_value is not None:
                    if status_value not in _TASK_PATCH_STATES:
                        raise WorkflowServiceError("DENIED_EXTERNAL_SCAN_SHAPE", "patch.status")
                    row["state"] = status_value
                row.update({key: value for key, value in patch.items() if key.endswith(("_sha256", "_bytes")) or key in {"total_paused_ms", "is_backgrounded"}})
            else:
                row["state"] = {"completed": "completed", "failed": "failed", "stopped": "killed"}[str(event.get("status"))]
                row.update({key: value for key, value in event.items() if key.endswith(("_sha256", "_bytes"))})
            row["last_event_kind"] = subtype
    result: list[dict[str, Any]] = []
    for row in grouped.values():
        snapshot = dict(row)
        snapshot["snapshot_sha256"] = hashlib.sha256(
            json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        result.append(snapshot)
    return result
