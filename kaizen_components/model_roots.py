"""Enumerate the declared model roots and resolve one asset against them.

Model assets outgrow a single drive, so the locations that hold them are declared by environment
variable rather than by configuration.toml: a path that must change when a disk fills belongs to
the machine, not to a file that travels with the repository. The declarations are ``DEVMODELS1``,
``DEVMODELS2``, and so on with ascending integers, however many the user wants.

Enumeration is deterministic and total. Ascending numeric order is search order, so the user
controls priority by numbering. Every way a declaration can be wrong is a typed refusal naming the
variable, because the alternative is a silently halved model library: a mistyped path or a skipped
number would otherwise remove roots without saying so, and the loss would surface much later as a
missing model rather than as a mistake in the environment.

There is no fallback to a built-in location. A fallback is how a root stops meaning what the user
set it to.
"""

from __future__ import annotations

from kaizen_components.language_text import boundary_word

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .denials import KaizenDenied

VARIABLE_PREFIX = "DEVMODELS"
# Canonical decimal from one upward. `DEVMODELS0` and `DEVMODELS01` are refused rather than
# ignored, because a variable the user clearly meant as a root must never be silently skipped.
VARIABLE_PATTERN = re.compile(rf"^{VARIABLE_PREFIX}(\d+)$")
FIRST_ROOT = f"{VARIABLE_PREFIX}1"


@dataclass(frozen=True)
class ModelRoot:
    """One declared model root: the variable that declares it and the directory it names."""

    variable: str
    order: int
    path: Path


@dataclass(frozen=True)
class ResolvedAsset:
    """One model asset: where it was found, and every other root that also holds a copy."""

    root: ModelRoot
    relative: str
    path: Path
    duplicates: tuple[ModelRoot, ...] = ()

    @property
    def duplicated(self) -> bool:
        """Whether a copy sits under a root other than the one that was chosen."""
        return bool(self.duplicates)


def _declarations(environment: Mapping[str, str] | None) -> dict[int, str]:
    """Collect every ``DEVMODELS<n>`` declaration, keyed by its number.

    The process environment is read on every call rather than cached, so a declaration changed
    inside a running process reaches the next call. A caller may pass a mapping instead, which is
    how a proposed set of declarations is checked against this same law before anything is written.
    """
    declared: dict[int, str] = {}
    for name, value in (os.environ if environment is None else environment).items():
        match = VARIABLE_PATTERN.match(name)
        if match is None:
            continue
        digits = match.group(1)
        number = int(digits)
        if digits != str(number) or number < 1:
            raise KaizenDenied(
                "DENIED_MODEL_ROOT_NUMBERING",
                {
                    "variable": name,
                    "required_action": (
                        boundary_word('runtime.savmi.model_roots.numbering', variable=name, prefix=VARIABLE_PREFIX)
                    ),
                },
                exit_code=2,
            )
        if value.strip():
            declared[number] = value
    return declared


def _ordered_numbers(declared: dict[int, str]) -> list[int]:
    """Return the declaration numbers in ascending order, refusing an unset first root or a gap."""
    if 1 not in declared:
        raise KaizenDenied(
            "DENIED_MODEL_ROOT_UNDECLARED",
            {
                "variable": FIRST_ROOT,
                "required_action": (
                    boundary_word('runtime.savmi.model_roots.undeclared', variable=FIRST_ROOT)
                ),
            },
            exit_code=2,
        )
    highest = max(declared)
    missing = [number for number in range(1, highest + 1) if number not in declared]
    if missing:
        raise KaizenDenied(
            "DENIED_MODEL_ROOT_GAP",
            {
                "variable": f"{VARIABLE_PREFIX}{missing[0]}",
                "declared": [f"{VARIABLE_PREFIX}{number}" for number in sorted(declared)],
                "required_action": (
                    boundary_word('runtime.savmi.model_roots.gap', variable=f"{VARIABLE_PREFIX}{missing[0]}")
                ),
            },
            exit_code=2,
        )
    return sorted(declared)


def _validated(variable: str, order: int, value: str) -> ModelRoot:
    """Build one root, refusing a path that does not exist or is not a directory. The refusal shows the path as every
    denial does and names the root by its variable; paths imports this module, so shown_path is reached at call time."""
    from .paths import shown_path

    path = Path(value).expanduser()
    if not path.exists():
        raise KaizenDenied(
            "DENIED_MODEL_ROOT_MISSING",
            {
                "variable": variable,
                "path": shown_path(path.resolve()),
                "required_action": boundary_word('runtime.savmi.model_roots.missing', variable=variable),
            },
            exit_code=2,
        )
    if not path.is_dir():
        raise KaizenDenied(
            "DENIED_MODEL_ROOT_NOT_DIRECTORY",
            {
                "variable": variable,
                "path": shown_path(path.resolve()),
                "required_action": boundary_word('runtime.savmi.model_roots.not_directory', variable=variable),
            },
            exit_code=2,
        )
    return ModelRoot(variable=variable, order=order, path=path.resolve())


def model_roots(environment: Mapping[str, str] | None = None) -> tuple[ModelRoot, ...]:
    """Return every declared model root, validated, in ascending declaration order."""
    declared = _declarations(environment)
    return tuple(
        _validated(f"{VARIABLE_PREFIX}{number}", number, declared[number])
        for number in _ordered_numbers(declared)
    )


def optional_model_roots(environment: Mapping[str, str] | None = None) -> tuple[ModelRoot, ...]:
    """Every declared model root, or none at all when no root is declared.

    A caller that only needs the roots that exist, such as the path-root gate, must not demand
    that a model root be declared: a machine without local models still reads payloads.
    """
    if not _declarations(environment):
        return ()
    return model_roots(environment)


def download_cache_environment(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """A child-process environment whose model downloads land in the first declared root.

    The Hugging Face libraries read ``HF_HOME`` to choose where a download goes, and the default is
    the user profile, which is the one place a multi-gigabyte model must not accumulate. Setting it
    from the first root puts a download where the user said models live.

    The overlay is bounded to the returned mapping. Nothing is persisted and the calling process's
    own environment is not touched, so a variable Kaizen sets cannot outlive the child that needed
    it.
    """

    environment = dict(os.environ if base is None else base)
    environment["HF_HOME"] = str(model_roots()[0].path)
    return environment


def _confined(relative: str) -> Path:
    """Return the asset's relative path, refusing an absolute one or one that climbs out of a root."""
    candidate = Path(relative.replace("\\", "/"))
    if candidate.is_absolute() or ".." in candidate.parts:
        raise KaizenDenied(
            "DENIED_MODEL_ASSET_PATH",
            {
                "asset": relative,
                "required_action": boundary_word('runtime.savmi.model_roots.asset_path'),
            },
            exit_code=2,
        )
    return candidate


def resolve_model_asset(relative: str) -> ResolvedAsset:
    """Return the lowest-numbered root holding ``relative``, naming every other root that has it.

    Every root is examined rather than stopping at the first match. The lowest number always wins,
    so the choice is deterministic either way, but a second copy is something the user needs told:
    it is disk the user is paying for twice, and a stale one is a model that silently stops being
    the one loaded the moment the numbering changes.
    """
    candidate = _confined(relative)
    roots = model_roots()
    holding = [root for root in roots if (root.path / candidate).exists()]
    if holding:
        chosen = holding[0]
        return ResolvedAsset(
            root=chosen,
            relative=candidate.as_posix(),
            path=chosen.path / candidate,
            duplicates=tuple(holding[1:]),
        )
    raise KaizenDenied(
        "DENIED_MODEL_ASSET_NOT_FOUND",
        {
            "asset": candidate.as_posix(),
            "searched": [root.variable for root in roots],
            "required_action": (
                boundary_word('runtime.savmi.model_roots.asset_missing')
            ),
        },
        exit_code=2,
    )
