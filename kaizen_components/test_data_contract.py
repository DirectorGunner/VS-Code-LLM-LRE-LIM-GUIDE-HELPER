"""Shared validation and errors for retained test data and tracked work allocations."""

from __future__ import annotations

from kaizen_components import message_display as display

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
        message = display.text('core.savmi.allocation_errors.allocation.reconciliation', state=display.capture(state))
        super().__init__(message.canonical)
        display.attach(self, message)
        self.state = state
        self.details = dict(details)


def validate_run_id(run_id: str) -> str:
    """Return one exact run id in either directory grammar, named or stamp."""

    from .workspace_allocation import parse_any_run_id

    if not isinstance(run_id, str):
        raise TestDataError("run_id must be a string")
    try:
        parse_any_run_id(run_id)
    except ValueError as error:
        raise TestDataError(
            "run_id must be a named work directory (<yyyyMMddHHmm>_<3-4 nouns>) "
            "or a stamp run id (yyyyMMddTHHmmssffffffZ)"
        ) from error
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
