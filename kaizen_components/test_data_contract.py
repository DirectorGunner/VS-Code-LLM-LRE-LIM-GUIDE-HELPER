"""Shared validation and errors for retained test data and tracked work allocations."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Mapping


_RUN_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{12}Z$")
_SUBJECT_RE = re.compile(r"^[a-z]+(?:_[a-z]+){0,3}$")
_WINDOWS_DEVICE_RE = re.compile(
    r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$",
    re.IGNORECASE,
)


class TestDataError(ValueError):
    """A typed retained-data request violates the storage contract."""


class AllocationReconciliationRequired(TestDataError):
    """An ordinary allocation has a specifically identified filesystem/database mismatch."""

    def __init__(self, state: str, details: Mapping[str, Any]) -> None:
        super().__init__(f"ordinary work allocation requires reconciliation: {state}")
        self.state = state
        self.details = dict(details)


def validate_run_id(run_id: str) -> str:
    """Return one exact UTC run id after strict Gregorian parse and round-trip validation."""

    if not isinstance(run_id, str) or _RUN_ID_RE.fullmatch(run_id) is None:
        raise TestDataError("run_id must match yyyyMMddTHHmmssffffffZ exactly")
    try:
        parsed = datetime.strptime(run_id, "%Y%m%dT%H%M%S%fZ")
    except ValueError as error:
        raise TestDataError("run_id is not a valid Gregorian UTC timestamp") from error
    if parsed.strftime("%Y%m%dT%H%M%S%fZ") != run_id:
        raise TestDataError("run_id failed exact timestamp round-trip validation")
    return run_id


def validate_subject(subject: str) -> str:
    """Return one already-valid deterministic ordinary-work subject."""

    if not isinstance(subject, str) or len(subject) > 32:
        raise TestDataError("subject must be an ASCII lowercase name of at most 32 characters")
    if _SUBJECT_RE.fullmatch(subject) is None:
        raise TestDataError("subject must contain one to four lowercase ASCII words")
    if _WINDOWS_DEVICE_RE.fullmatch(subject):
        raise TestDataError("subject must not be a Windows device name")
    return subject


def bounded_text(name: str, value: str, maximum: int) -> str:
    """Return a required bounded string or fail with one contract error."""

    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise TestDataError(f"{name} must be non-empty and at most {maximum} characters")
    return value


def normalize_created_at(value: str | None) -> str:
    """Return a supplied timestamp or one canonical current UTC timestamp."""

    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    if not isinstance(value, str) or not value.strip():
        raise TestDataError("created_at must be a non-empty timestamp")
    return value
