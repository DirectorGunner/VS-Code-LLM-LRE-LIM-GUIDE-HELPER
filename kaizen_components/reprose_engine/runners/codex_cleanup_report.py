"""Recover or report retained private Codex runtime cleanup ownership."""

from __future__ import annotations

from typing import TextIO
from hashlib import sha256

from codex_runtime import CodexRuntimeCleanupError
from provider_artifacts import bounded_text
from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text


_CONTROL_FLOW = (KeyboardInterrupt, SystemExit)


def _original_failure(owner: BaseException) -> str:
    """Retain bounded causal evidence even when the caller consumes the exception."""

    parts = []
    seen = set()
    current = owner
    while current is not None and id(current) not in seen and len(parts) < 8:
        seen.add(id(current))
        parts.append(f"{type(current).__name__}: {current}")
        parts.extend(getattr(current, "__notes__", ())[:8])
        current = current.__cause__ or current.__context__
    text = " | ".join(parts)
    digest = sha256(text.encode("utf-8", errors="backslashreplace")).hexdigest()
    return f"; original-failure-sha256={digest}; original-failure={json_text(bounded_text(text, 1600, label='original-failure'))}"


def _cleanup_message(owner: CodexRuntimeCleanupError, code: str) -> str:
    return (
        f"{code}: private runtime absence remains unproved at {owner.target}; "
        f"runtime-identity={owner.identity!r}; "
        f"scratch-identity={owner.scratch_identity!r}; "
        f"parent-identity={owner.parent_identity!r}; "
        f"home-identity={owner.home_identity!r}; "
        f"temp-identity={owner.temp_identity!r}; "
        f"absence-unproved={owner.absence_unproved!r}; stop this worker, "
        "preserve those paths, and run bounded cleanup recovery"
    )


def _write(stderr: TextIO, message: str) -> None:
    stderr.write(message + "\n")
    stderr.flush()


def _write_without_replacing(
    stderr: TextIO,
    message: str,
    primary: BaseException,
) -> None:
    try:
        _write(stderr, message)
    except BaseException as reporting:
        primary.add_note(f"runtime cleanup refusal reporting failed: {shown_error(reporting)}")


def report_cleanup_owner(
    owner: CodexRuntimeCleanupError,
    *,
    stderr: TextIO,
    cleanup_code: str,
    isolation_code: str,
) -> int:
    """Retry once, then emit one typed terminal cleanup result."""

    try:
        owner.retry_cleanup()
    except _CONTROL_FLOW as interruption:
        retained = getattr(interruption, "runtime_cleanup_owner", owner)
        if not isinstance(retained, CodexRuntimeCleanupError):
            retained = owner
        interruption.add_note(f"runtime cleanup recovery followed: {owner}")
        setattr(interruption, "runtime_cleanup_owner", retained)
        _write_without_replacing(
            stderr,
            _cleanup_message(retained, cleanup_code),
            interruption,
        )
        raise
    except CodexRuntimeCleanupError as retained:
        message = _cleanup_message(retained, cleanup_code)
    except BaseException as recovery:
        owner.add_note(f"runtime cleanup recovery failed unexpectedly: {shown_error(recovery)}")
        message = _cleanup_message(owner, cleanup_code)
    else:
        message = (
            f"{isolation_code}: private runtime cleanup recovered after runner "
            "startup or shutdown failed; restart this worker"
        )
    _write(stderr, message + _original_failure(owner))
    return 2


def recover_interrupted_cleanup(
    interruption: KeyboardInterrupt | SystemExit,
    *,
    stderr: TextIO,
    cleanup_code: str,
) -> None:
    """Retry an interruption's retained owner without replacing the interruption."""

    owner = getattr(interruption, "runtime_cleanup_owner", None)
    if not isinstance(owner, CodexRuntimeCleanupError):
        return
    retained_owner = owner
    try:
        owner.retry_cleanup()
    except _CONTROL_FLOW as recovery:
        recovered_owner = getattr(recovery, "runtime_cleanup_owner", owner)
        if isinstance(recovered_owner, CodexRuntimeCleanupError):
            retained_owner = recovered_owner
        interruption.add_note(f"runtime cleanup recovery was interrupted: {shown_error(recovery)}")
    except CodexRuntimeCleanupError as retained:
        retained_owner = retained
        interruption.add_note(f"runtime cleanup recovery did not complete: {shown_error(retained)}")
    except BaseException as recovery:
        interruption.add_note(f"runtime cleanup recovery failed unexpectedly: {shown_error(recovery)}")
    else:
        interruption.add_note("private runtime cleanup recovery completed")
        delattr(interruption, "runtime_cleanup_owner")
        return
    setattr(interruption, "runtime_cleanup_owner", retained_owner)
    _write_without_replacing(
        stderr,
        _cleanup_message(retained_owner, cleanup_code),
        interruption,
    )


__all__ = ("recover_interrupted_cleanup", "report_cleanup_owner")
