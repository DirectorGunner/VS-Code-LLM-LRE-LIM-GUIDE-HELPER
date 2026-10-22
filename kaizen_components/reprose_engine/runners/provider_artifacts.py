"""Retain complete provider output when an authoring call cannot be consumed."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine import serialization
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_publication_guard import (
    GuardedPublication,
    held_directory_guard,
)


MAX_METADATA_TEXT_CHARS = 800
MAX_DISPLAY_TEXT_CHARS = 1200
SCHEMA_VERSION = 4


def _text_bytes(value: str) -> bytes:
    """Encode arbitrary Python text losslessly for hashing and binary retention."""

    return value.encode("utf-8", errors="surrogatepass")


def bounded_text(value: str, limit: int, *, label: str) -> str:
    """Bound text explicitly, identifying omitted content by its exact digest."""

    if not isinstance(value, str):
        value = str(value)
    if len(value) <= limit:
        return value
    digest = sha256(_text_bytes(value)).hexdigest()
    marker = f"... [truncated {label}; sha256={digest}]"
    if limit < len(marker):
        raise ValueError("bounded text limit is too small for its truncation marker")
    return value[: limit - len(marker)] + marker


def spoken_failure(stderr: bytes, stdout_text: str) -> str:
    """Extract a bounded human explanation while full streams remain in artifacts."""

    parts = [stderr.decode("utf-8", errors="replace").strip()]
    explained = ""
    try:
        parsed = json.loads(stdout_text)
    except ValueError:
        parsed = None
    rows = parsed if isinstance(parsed, list) else [parsed]
    for row in rows:
        if isinstance(row, dict):
            for key in ("result", "error", "message"):
                if isinstance(row.get(key), str) and row[key].strip():
                    explained = row[key].strip()
                    break
        if explained:
            break
    parts.append(explained or stdout_text.strip())
    return bounded_text(
        " | ".join(part for part in parts if part),
        MAX_METADATA_TEXT_CHARS,
        label="provider-output",
    )


def retain_provider_failure(
    scratch: Path,
    *,
    provider: str,
    task_id: str,
    tag: str,
    stdout: bytes,
    stderr: bytes,
    failure_kind: str,
    reason: str,
    return_code: int | None,
    answer: bytes | None = None,
    answer_state: str = "not-applicable",
    answer_problem: str = "",
    answer_observed_bytes: int | None = None,
    answer_size_basis: str = "unavailable",
) -> dict[str, Any]:
    """Write exact stream and available answer bytes with a bounded metadata record."""

    if type(stdout) is not bytes or type(stderr) is not bytes:
        raise TypeError("provider output must be exact bytes")
    if answer is not None and type(answer) is not bytes:
        raise TypeError("provider answer must be exact bytes or null")
    if not isinstance(failure_kind, str) or not failure_kind:
        raise TypeError("provider failure kind must be a non-empty string")
    if not isinstance(reason, str):
        raise TypeError("provider failure reason must be a string")
    if not isinstance(answer_state, str) or not answer_state:
        raise TypeError("provider answer state must be a non-empty string")
    if answer_state not in {
        "not-applicable",
        "retained",
        "absent",
        "unreadable",
        "oversized",
    }:
        raise ValueError("provider answer state is not recognised")
    if (answer is None) == (answer_state == "retained"):
        raise ValueError("retained provider answer state must match available bytes")
    if not isinstance(answer_problem, str):
        raise TypeError("provider answer problem must be a string")
    if answer_observed_bytes is not None and (
        type(answer_observed_bytes) is not int or answer_observed_bytes < 0
    ):
        raise TypeError("provider answer observed size must be a non-negative integer or null")
    if answer_size_basis not in {
        "unavailable",
        "retained",
        "stat-snapshot",
        "read-lower-bound",
    }:
        raise ValueError("provider answer size basis is not recognised")
    if answer is not None:
        if answer_observed_bytes is None:
            answer_observed_bytes = len(answer)
        if answer_observed_bytes != len(answer) or answer_size_basis not in {
            "unavailable",
            "retained",
        }:
            raise ValueError("retained provider answer size evidence is inconsistent")
        answer_size_basis = "retained"
    elif answer_size_basis == "retained":
        raise ValueError("retained provider answer size requires available bytes")
    if answer_observed_bytes is None and answer_size_basis != "unavailable":
        raise ValueError("provider answer size basis requires an observed size")
    if answer_state == "oversized" and answer_observed_bytes is None:
        raise ValueError("oversized provider answer requires an observed size")
    if answer_size_basis == "read-lower-bound" and answer_state != "oversized":
        raise ValueError("answer size lower bound requires an oversized answer")
    if return_code is not None and type(return_code) is not int:
        raise TypeError("provider return code must be an integer or null")
    root = Path(scratch).resolve(strict=True)
    root_evidence = root.lstat()
    token = sha256(
        f"{provider}\0{task_id}\0{tag}".encode("utf-8", errors="strict")
    ).hexdigest()[:24]
    occurrence = uuid4().hex
    artifact_name = f"{provider}-{token}-{occurrence}"
    directory = root / "provider-failures" / artifact_name
    stdout_path = directory / "stdout.bin"
    stderr_path = directory / "stderr.bin"
    reason_path = directory / "reason.bin"
    metadata_path = directory / "failure.json"
    reason_raw = _text_bytes(reason)
    answer_path: Path | None = None
    if answer is not None:
        answer_path = directory / "answer.bin"
    answer_problem_path: Path | None = None
    answer_problem_raw = _text_bytes(answer_problem)
    if answer_problem_raw:
        answer_problem_path = directory / "answer-problem.bin"
    metadata = {
        "schema_version": SCHEMA_VERSION,
        "kind": "reprose-provider-failure",
        "failure_kind": bounded_text(
            failure_kind, MAX_METADATA_TEXT_CHARS, label="failure-kind"
        ),
        "reason": bounded_text(reason, MAX_METADATA_TEXT_CHARS, label="reason"),
        "reason_bytes": len(reason_raw),
        "reason_sha256": sha256(reason_raw).hexdigest(),
        "reason_file": reason_path.name,
        "return_code": return_code,
        "provider": bounded_text(provider, MAX_METADATA_TEXT_CHARS, label="provider"),
        "task_id": bounded_text(task_id, MAX_METADATA_TEXT_CHARS, label="task-id"),
        "call": bounded_text(tag, MAX_METADATA_TEXT_CHARS, label="call"),
        "occurrence_id": occurrence,
        "stdout_file": stdout_path.name,
        "stdout_bytes": len(stdout),
        "stdout_sha256": sha256(stdout).hexdigest(),
        "stderr_file": stderr_path.name,
        "stderr_bytes": len(stderr),
        "stderr_sha256": sha256(stderr).hexdigest(),
        "answer_state": answer_state,
        "answer_file": answer_path.name if answer_path is not None else None,
        "answer_bytes": len(answer) if answer is not None else None,
        "answer_sha256": sha256(answer).hexdigest() if answer is not None else None,
        "answer_observed_size": {
            "bytes": answer_observed_bytes,
            "basis": answer_size_basis,
        },
        "answer_problem": (
            bounded_text(
                answer_problem, MAX_METADATA_TEXT_CHARS, label="answer-problem"
            )
            if answer_problem
            else ""
        ),
        "answer_problem_file": (
            answer_problem_path.name if answer_problem_path is not None else None
        ),
        "answer_problem_bytes": (
            len(answer_problem_raw) if answer_problem_raw else None
        ),
        "answer_problem_sha256": (
            sha256(answer_problem_raw).hexdigest() if answer_problem_raw else None
        ),
        "recorded_at": serialization.utc_now(),
    }
    metadata_raw = serialization.canonical_bytes(metadata, indent=2, newline=True)
    if json.loads(metadata_raw.decode("utf-8")) != metadata:
        raise ControllerError("provider failure metadata did not round-trip exactly")
    with held_directory_guard(root, ()) as scratch_guard:
        if not scratch_guard.matches_stat(root_evidence):
            raise ControllerError("provider failure scratch changed before publication")
        with scratch_guard.ensure_subdirectory("provider-failures") as failures_guard:
            with failures_guard.ensure_subdirectory(artifact_name) as artifact_guard:
                publisher = GuardedPublication(
                    artifact_guard.path,
                    artifact_guard.identities,
                    runs_fd=artifact_guard._directory_fd,
                    windows_handle=artifact_guard._windows_handle,
                )
                publisher.publish(stdout_path, stdout, serialization.atomic_bytes)
                publisher.publish(stderr_path, stderr, serialization.atomic_bytes)
                publisher.publish(reason_path, reason_raw, serialization.atomic_bytes)
                if answer_path is not None and answer is not None:
                    publisher.publish(answer_path, answer, serialization.atomic_bytes)
                if answer_problem_path is not None:
                    publisher.publish(
                        answer_problem_path,
                        answer_problem_raw,
                        serialization.atomic_bytes,
                    )
                scratch_guard.revalidated_identity()
                failures_guard.revalidated_identity()
                artifact_guard.revalidated_identity()
                # This final file is the artifact's publication marker. A directory
                # left by an interrupted earlier write is deliberately not valid.
                publisher.publish(metadata_path, metadata_raw, serialization.atomic_bytes)
    return {
        **metadata,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "reason_path": str(reason_path),
        "answer_path": str(answer_path) if answer_path is not None else None,
        "answer_problem_path": (
            str(answer_problem_path) if answer_problem_path is not None else None
        ),
        "metadata_path": str(metadata_path),
    }


def retained_failure_message(
    scratch: Path,
    *,
    provider: str,
    task_id: str,
    tag: str,
    stdout: bytes,
    stderr: bytes,
    failure_kind: str,
    reason: str,
    return_code: int | None,
    answer: bytes | None = None,
    answer_state: str = "not-applicable",
    answer_problem: str = "",
    answer_observed_bytes: int | None = None,
    answer_size_basis: str = "unavailable",
) -> str:
    """Return a bounded protocol message pointing to complete retained evidence."""

    try:
        record = retain_provider_failure(
            scratch,
            provider=provider,
            task_id=task_id,
            tag=tag,
            stdout=stdout,
            stderr=stderr,
            failure_kind=failure_kind,
            reason=reason,
            return_code=return_code,
            answer=answer,
            answer_state=answer_state,
            answer_problem=answer_problem,
            answer_observed_bytes=answer_observed_bytes,
            answer_size_basis=answer_size_basis,
        )
    except (OSError, RuntimeError, TypeError, UnicodeError, ValueError) as exc:
        bindings = (
            f"failure-kind={bounded_text(failure_kind, 128, label='failure-kind-binding')}; "
            f"return-code={return_code}; answer-state={answer_state}; "
            f"answer-observed-bytes={answer_observed_bytes}; "
            f"answer-size-basis={answer_size_basis}; "
            f"stdout-sha256={sha256(stdout).hexdigest()}; "
            f"stderr-sha256={sha256(stderr).hexdigest()}; "
            f"reason-sha256={sha256(_text_bytes(reason)).hexdigest()}; "
            f"answer-problem-sha256={sha256(_text_bytes(answer_problem)).hexdigest()}"
        )
        if answer is not None:
            bindings += f"; answer-sha256={sha256(answer).hexdigest()}"
        fallback = (
            f"provider failure artifact retention failed; {bindings}; "
            f"{bounded_text(shown_error(exc), 400, label='retention-error')}; "
            f"{bounded_text(reason, 400, label='reason')}"
        )
        return bounded_text(fallback, MAX_DISPLAY_TEXT_CHARS, label="failure-display")
    display = (
        f"provider failure artifacts: metadata={record['metadata_path']}; "
        f"reason={record['reason_path']}; "
        f"{record['reason']}"
    )
    return bounded_text(display, MAX_DISPLAY_TEXT_CHARS, label="failure-display")


__all__ = (
    "MAX_DISPLAY_TEXT_CHARS",
    "SCHEMA_VERSION",
    "bounded_text",
    "retain_provider_failure",
    "retained_failure_message",
    "spoken_failure",
)
