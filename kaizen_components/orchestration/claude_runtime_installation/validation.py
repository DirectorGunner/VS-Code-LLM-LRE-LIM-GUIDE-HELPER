"""Bounded Claude runtime implementation functions."""

from __future__ import annotations

from ..claude_runtime_support import (
    CURRENT_FILE,
    ClaudeRuntimeError,
    Path,
    RUNTIME_KIND,
    SDK_VERSION,
    WORKER_PROTOCOL,
    _TARGET_NAME_RE,
    os,
    secrets,
)
from .execution_cleanup import (
    _validate_target,
)
from .manifest_lock import (
    _runtime_root,
)
from .runtime_files import (
    _is_reparse,
    _read_json,
    _source_identity,
)
def _read_pointer(root: Path) -> dict[str, Any]:
    """Validate the exact pointer shape and target names without checking target existence."""
    pointer = _read_json(root / CURRENT_FILE, "runtime_pointer")
    allowed = {"schema", "active", "previous"}
    if set(pointer) != allowed or pointer.get("schema") != 1:
        raise ClaudeRuntimeError(field="runtime_pointer")
    for field in ("active", "previous"):
        value = pointer.get(field)
        if value is not None and (not isinstance(value, str) or _TARGET_NAME_RE.fullmatch(value) is None):
            raise ClaudeRuntimeError(field="runtime_pointer")
    if not isinstance(pointer.get("active"), str):
        raise ClaudeRuntimeError(field="runtime_pointer")
    return pointer


def validate_runtime(
    repo_root_or_runtime_root: str | os.PathLike[str],
    *,
    source_root: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    root = _runtime_root(repo_root_or_runtime_root)
    pointer = _read_pointer(root)
    target = (root / pointer["active"]).resolve()
    if target.parent != root.resolve():
        raise ClaudeRuntimeError(field="runtime_pointer")
    expected_source_identity = None if source_root is None else _source_identity(
        Path(source_root).expanduser().resolve(), field="runtime_source",
    )
    integrity = _validate_target(target, expected_source_identity=expected_source_identity)
    return {"root": root, "target": target, "pointer": pointer, "integrity": integrity}


def runtime_capability(repo_root_or_runtime_root: str | os.PathLike[str]) -> dict[str, object]:
    """Return a path-free capability descriptor suitable for loopback/UI responses."""

    try:
        validated = validate_runtime(repo_root_or_runtime_root)
    except ClaudeRuntimeError as error:
        return {
            "runtime_kind": RUNTIME_KIND,
            "runtime_version": SDK_VERSION,
            "runtime_status": "unavailable",
            "worker_protocol": WORKER_PROTOCOL,
            "code": error.code,
        }
    return {
        "runtime_kind": RUNTIME_KIND,
        "runtime_version": validated["integrity"]["sdk_version"],
        "runtime_status": "ready",
        "worker_protocol": validated["integrity"]["worker_protocol"],
    }


def resolve_worker_command(repo_root_or_runtime_root: str | os.PathLike[str]) -> list[str]:
    """Resolve only a fully validated active runtime into an owned-child argv."""

    validated = validate_runtime(repo_root_or_runtime_root)
    node = str(validated["integrity"]["node_executable"])
    worker = str(validated["target"] / "dist" / "worker.js")
    return [node, worker]


def _quarantine_corrupt_target(runtime_root: Path, target: Path) -> None:
    """Rename a validated in-root corrupt target to a partial quarantine, or no-op if absent."""
    try:
        target.lstat()
    except FileNotFoundError:
        return
    except OSError as error:
        raise ClaudeRuntimeError(field="runtime_target") from error
    if _is_reparse(target, field="runtime_target") or _TARGET_NAME_RE.fullmatch(target.name) is None:
        raise ClaudeRuntimeError(field="runtime_target")
    resolved = target.resolve()
    if resolved.parent != runtime_root.resolve():
        raise ClaudeRuntimeError(field="runtime_target")
    quarantine = runtime_root / f".partial-corrupt-{os.getpid()}-{secrets.token_hex(8)}"
    try:
        os.replace(target, quarantine)
    except OSError as error:
        raise ClaudeRuntimeError(field="runtime_target") from error


