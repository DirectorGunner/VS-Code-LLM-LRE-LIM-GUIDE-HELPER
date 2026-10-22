"""Canonical packet bytes, returned-patch validation and prelint for one claimed file."""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from .. import serialization
from ..verification import prelint
from typing import Any
from typing import Mapping
from typing import Sequence
from ..campaign import configuration
from . import patch_validation
from .scheduler_settings import SchedulerError


def _canonical_bytes(value: Any, *, indent: int | None = None) -> bytes:
    """Return packet bytes as ASCII. Compact output sorts keys; indented output keeps
    the authored order a reader follows."""

    return serialization.canonical_bytes(value, indent=indent, sort_keys=indent is None)


def _validate_patches(
    patches: Any, packet: Mapping[str, Any]
) -> tuple[dict[str, str], ...]:
    return patch_validation.validate_patches(
        patches, packet.get("spans"), error=SchedulerError, label=word('runtime.reprose_engine.answer.runner_patch')
    )


def _prelint_evidence(
    prepared: Any, patches: Sequence[Mapping[str, str]]
) -> tuple[list[str], list[dict[str, Any]]]:
    try:
        structured = prelint.lint_submission(prepared, patches)["warnings"]
    except prelint.PrelintError as exc:
        raise SchedulerError(f"authenticated submission prelint failed: {shown_error(exc)}") from exc
    return configuration.render_findings(structured), structured
