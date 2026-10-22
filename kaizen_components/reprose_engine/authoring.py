"""Load the parameters an authoring runtime needs to produce an acceptable patch set.

Three parameter files sit beside this module. The contract states what a submission must
contain and what it must never change, and carries the verifier's numeric limits and the
critical token kinds so an author works against the same values the gates enforce. The code
catalogue names every finding the verifier can emit, grouped by family, with the repair each
family calls for. The exemplars carry accepted rewrites and the recurring moves that pass
and fail.

Each file is read once per process and returned read-only, so a caller cannot edit the
parameters another caller will read. A file that is missing, is not UTF-8, or does not hold
a JSON object is refused rather than defaulted, because an author working from a silently
empty contract produces submissions no gate can explain.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType
from typing import Any
from typing import Mapping
from kaizen_components.paths import shown_error


PARAMETERS_ROOT = Path(__file__).resolve().parent / "parameters"

CONTRACT_NAME = "author_contract.json"
FINDING_CODES_NAME = "finding_codes.json"
EXEMPLARS_NAME = "exemplars.json"

_CACHE: dict[str, Mapping[str, Any]] = {}


class ParameterError(RuntimeError):
    """A parameter file that cannot be read, so no authoring instruction may claim it."""


def _freeze(value: Any) -> Any:
    """Return the value with every mapping and sequence made read-only, recursively."""

    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _load(name: str) -> Mapping[str, Any]:
    """Return one parameter file's object, read once and shared read-only after that."""

    cached = _CACHE.get(name)
    if cached is not None:
        return cached
    path = PARAMETERS_ROOT / name
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ParameterError(f"authoring parameter file is unreadable: {name}: {shown_error(exc)}") from exc
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ParameterError(f"authoring parameter file is not UTF-8 JSON: {name}: {shown_error(exc)}") from exc
    if not isinstance(value, dict):
        raise ParameterError(f"authoring parameter file must hold a JSON object: {name}")
    frozen = _freeze(value)
    _CACHE[name] = frozen
    return frozen


def author_contract() -> Mapping[str, Any]:
    """Return what a submission must contain, must preserve, and must never change."""

    return _load(CONTRACT_NAME)


def finding_codes() -> Mapping[str, Any]:
    """Return every finding code the verifier can emit, grouped by family with its repair."""

    return _load(FINDING_CODES_NAME)


def exemplars() -> Mapping[str, Any]:
    """Return accepted rewrites and the moves that recur across acceptances and rejections."""

    return _load(EXEMPLARS_NAME)


def _thaw(value: Any) -> Any:
    """Return the value as plain mappings and lists, so a caller may serialise or copy it."""

    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def authoring_payload() -> dict[str, Any]:
    """Return every authoring parameter as one plain JSON-serialisable object."""

    return {
        "contract": _thaw(author_contract()),
        "finding_codes": _thaw(finding_codes()),
        "exemplars": _thaw(exemplars()),
    }
