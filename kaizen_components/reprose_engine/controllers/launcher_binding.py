"""Bind a detached launch root to its actual controller across Windows redirectors."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.message_display import capture as owned_capture, exception as display_exception

import json
import os
from pathlib import Path
import re
import sys
import time
from copy import deepcopy
from typing import Any, Mapping
from uuid import uuid4

from ... import process_identity
from ..monitor.controller_bounds import ControllerError


ENVIRONMENT_KEY = "REPROSE_CONTROLLER_LAUNCH"
_IDENTIFIER = r"[0-9]{8}T[0-9]{6}-[0-9a-f]{32}"
_TOKEN = re.compile(r"[0-9a-f]{32}")
_ENVELOPE = re.compile(rf"({_IDENTIFIER}):([1-9][0-9]?):([0-9a-f]{{32}})")
MAX_JOURNAL_BYTES = 128 * 1024
_CAPTURED: tuple[Path, dict[str, Any]] | None = None


def prepare(environment: dict[str, str], journal: Any, index: int) -> None:
    """Publish a per-child token before acquisition and pass only bounded routing data."""
    environment.pop(ENVIRONMENT_KEY, None)
    if journal is None:
        return
    token = journal._controller(index).get("launch_token") or uuid4().hex
    envelope = f"{journal.payload['launch_id']}:{index}:{token}"
    if _ENVELOPE.fullmatch(envelope) is None or not 1 <= index <= 64:
        raise display_exception(ControllerError, 'launcher.binding.malformed')
    journal.record_process(index, {"launch_token": token})
    environment[ENVIRONMENT_KEY] = envelope


def matches(binding: Any, launch_id: str, row: Mapping[str, Any], identity: Any) -> bool:
    """Check the exact journal root and actual controller identities, never PID proximity."""
    from .launcher_process import _identity_valid, _same_identity

    if not isinstance(binding, dict) or not isinstance(identity, dict):
        return False
    token = row.get("launch_token")
    root = row.get("birth_identity")
    actual_pid = identity.get("pid")
    root_pid = row.get("pid")
    if (not isinstance(token, str) or _TOKEN.fullmatch(token) is None
            or binding.get("launch_id") != launch_id or binding.get("index") != row.get("index")
            or type(binding.get("index")) is not int or binding.get("token") != token
            or not _identity_valid(root, root_pid, windows=True)
            or not _identity_valid(identity, actual_pid, windows=True)
            or not _identity_valid(binding.get("root_identity"), root_pid, windows=True)
            or not _identity_valid(binding.get("controller_identity"), actual_pid, windows=True)):
        return False
    return (
        _same_identity(root, binding["root_identity"], windows=True)
        and _same_identity(identity, binding["controller_identity"], windows=True)
        and binding.get("relationship") == ("self" if actual_pid == root_pid else "parent")
    )


def capture(root: Path, identity: Any, *, windows: bool | None = None) -> dict[str, Any] | None:
    """Consume launch routing once, then attest self or the exact immediate parent."""
    global _CAPTURED
    from .launcher_process import _identity_valid, _same_identity, capture_posix_identity

    windows = os.name == "nt" if windows is None else windows
    if not windows and not _identity_valid(identity, os.getpid(), windows=False):
        identity = capture_posix_identity(os.getpid())
    envelope = os.environ.pop(ENVIRONMENT_KEY, None)
    if envelope is None:
        if (_CAPTURED is not None and Path(root).resolve(strict=False) == _CAPTURED[0]
                and _identity_valid(identity, os.getpid(), windows=windows)
                and _same_identity(_CAPTURED[1]["controller_identity"], identity, windows=windows)):
            return deepcopy(_CAPTURED[1])
        return None
    parsed = _ENVELOPE.fullmatch(envelope) if len(envelope) <= 128 else None
    if parsed is None or not 1 <= int(parsed[2]) <= 64:
        raise display_exception(ControllerError, 'launcher.binding.malformed')
    identifier, index, token = parsed[1], int(parsed[2]), parsed[3]
    if not _identity_valid(identity, os.getpid(), windows=windows):
        raise display_exception(ControllerError, 'launcher.binding.birth')
    expected = Path(root).resolve(strict=True) / "process" / "controllers"
    path = expected / f"launcher-recovery-{identifier}.json"
    try:
        if expected.resolve(strict=True) != expected or path.is_symlink():
            raise display_exception(OSError, 'launcher.binding.redirected')
        row = _read_row(path, identifier, index, token, windows=windows)
        origin = row.get("birth_identity")
        if not _identity_valid(origin, row.get("pid"), windows=windows) or row.get("activated") is not True:
            raise display_exception(ValueError, 'launcher.binding.root_identity')
        direct = _same_identity(origin, identity, windows=windows)
        parent = process_identity.capture_identity(os.getppid()) if windows and not direct else None
        if not direct and (not windows or os.getppid() != row["pid"]
                           or not _identity_valid(parent, row["pid"], windows=True)
                           or not _same_identity(origin, parent, windows=True)):
            raise display_exception(ValueError, 'launcher.binding.descent')
        result = {
            "launch_id": identifier, "index": index, "token": token,
            "root_identity": dict(origin), "controller_identity": dict(identity),
            "relationship": "self" if direct else "parent",
        }
        from .launcher_transaction import wait_for_commit

        wait_for_commit(path, identifier, index, token)
        _CAPTURED = (Path(root).resolve(strict=True), deepcopy(result))
        return result
    except (OSError, ValueError, TypeError) as exc:
        raise display_exception(ControllerError, 'launcher.binding.failed', error=owned_capture(exc)) from exc


def read_journal(path: Path) -> bytes:
    """The launch journal's bytes, read to one byte past its bound. The launcher replaces the journal while bound
    children poll it, and Windows refuses a reader for a moment during a replacement, so a sharing refusal is retried
    for as long as the journal's writer retries its own."""

    deadline = time.monotonic() + 3.0
    while True:
        try:
            with path.open("rb") as stream:
                return stream.read(MAX_JOURNAL_BYTES + 1)
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in {5, 32, 33} or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def _read_row(path: Path, identifier: str, index: int, token: str, *, windows: bool) -> dict[str, Any]:
    # POSIX starts immediately; the child can reach admission before the parent publishes its PID.
    deadline = time.monotonic() + 10.0
    while True:
        raw = read_journal(path)
        if len(raw) > MAX_JOURNAL_BYTES:
            raise display_exception(ValueError, 'launcher.binding.journal_bound')
        payload = json.loads(raw)
        rows = payload.get("controllers") if isinstance(payload, dict) else None
        if (not isinstance(rows, list) or len(rows) > 64
                or payload.get("schema") != "reprose-launcher-recovery/v4"
                or payload.get("kind") != "reprose-launcher-recovery"
                or payload.get("platform") != ("windows" if windows else "posix")
                or payload.get("launch_id") != identifier):
            raise display_exception(ValueError, 'launcher.binding.journal_malformed')
        selected = [row for row in rows if isinstance(row, dict) and type(row.get("index")) is int
                    and row["index"] == index]
        if len(selected) != 1 or selected[0].get("launch_token") != token:
            raise display_exception(ValueError, 'launcher.binding.token')
        row = selected[0]
        if (windows or row.get("pid") is not None or row.get("birth_identity") != {"state": "pending"}
                or time.monotonic() >= deadline):
            return row
        time.sleep(0.05)


def record_refusal(binding: dict[str, Any], error: BaseException) -> None:
    """Retain a bound startup outcome before any controller or runner loop was entered."""
    print(json_text({
        "event": "controller-startup-refused", "launcher_binding": binding,
        "before_cooperative_join": True, "error_type": type(error).__name__,
        "message": str(error)[:4096],
    }, sort_keys=True), file=sys.stderr, flush=True)
