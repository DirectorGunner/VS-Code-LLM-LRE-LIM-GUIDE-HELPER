"""Controller helpers the monitor and the controller share: second-resolution stamps, canonical JSON, whether a
controller row's process still runs, and the runner command."""

from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

import os
from pathlib import Path
from typing import Any
from typing import Mapping
from typing import Sequence
from ... import process_identity
from .. import serialization
from .controller_bounds import ControllerError


def _now() -> str:
    """Return the current instant as a second-resolution UTC stamp."""
    return serialization.utc_now()


def _canonical_json(value: Any) -> bytes:
    """Return canonical JSON bytes: compact, key-sorted, ASCII."""
    return serialization.canonical_bytes(value)


def _controller_process_health(row: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Check whether a controller row's process still runs, without requesting termination rights.

    A row records its process's birth identity when it joins, so a process that exited, or a PID that now names
    another process, shows the controller gone before its heartbeat goes stale. A row without an identity is checked
    by its PID alone: an absent PID proves exit, and a present one proves nothing about ownership and never
    authorizes mutation through this check. The second value says why a check could not decide.
    """

    expected = row.get("process_identity")
    if expected is None:
        pid = row.get("pid")
        if type(pid) is not int or pid <= 0:
            return True, None
    else:
        if (
            isinstance(expected, Mapping)
            and expected.get("reason") == process_identity.REASON_NOT_WINDOWS
        ):
            return True, None
        if not isinstance(expected, Mapping) or expected.get("state") != "ok":
            return True, "active controller has unavailable process identity"
        pid = expected.get("pid")
        birth = expected.get("creation_time_100ns")
        image = expected.get("image_path")
        if (
            type(pid) is not int or pid <= 0
            or type(birth) is not int or birth <= 0
            or not isinstance(image, str) or not image.strip()
        ):
            return True, "active controller process identity is invalid"
    observed = process_identity.capture_identity(pid, query_only=True)
    if observed.get("state") == "ok":
        if expected is None or process_identity.same_identity(dict(expected), observed):
            return True, None
        return False, "active controller pid now names a different process"
    reason = str(observed.get("reason") or process_identity.REASON_CAPTURE_FAILED)
    if reason == process_identity.REASON_NOT_WINDOWS:
        return True, None
    if reason == process_identity.REASON_EXITED:
        return False, "active controller process has exited"
    return True, f"active controller process check is unavailable: {reason}"


def _normalise_runner_command(command: Sequence[str] | None) -> list[str] | None:
    if command is None:
        configured = os.environ.get("REPROSE_RUNNER")
        if not configured:
            return None
        command = [configured]
    if not command or not all(isinstance(item, str) and item for item in command):
        raise ControllerError("runner command must contain nonempty strings")
    executable = Path(command[0]).resolve(strict=True)
    if not executable.is_file():
        raise display_exception(
            ControllerError, 'runtime.reprose_engine.monitor.answer.runner_executable', path=owned_capture(executable),
        )
    return [str(executable), *command[1:]]
