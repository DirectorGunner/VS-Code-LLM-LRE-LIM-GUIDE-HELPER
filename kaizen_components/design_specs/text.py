"""Replaceable wording for managed design specification operations."""

from kaizen_components.language_text import command, word

from pathlib import Path
from typing import NoReturn

from ..denials import KaizenDenied
from ..paths import shown_path


TEXT = {
    "invalid": "correct the design specification manifest and its declared files, then retry",
    "source": "read the cited question and record its exact current identity; binding sources require an answered owner or joint answer",
    "missing": "establish the agreed design and bind its manifest with scope plan revise or scope research revise",
    "integrity": "inspect the registered design specification and restore its exact managed bytes; do not substitute a newer specification",
    "recovery": "run manage database reconcile and inspect the design specification import receipt; retain files whose ownership is unproven",
    "referenced": "retain the specification artifact while a plan revision or delegation references it",
    "index": "# Design specification\n\n",
    "core": "## Immediate specification\n\n",
    "sections": "\n## Conditional sections\n\n",
    "section": "- [{key}]({path}): {covers}; load when {load_when}.\n",
    "artifact": "Managed design specification manifest.",
}


_RECOVERY_KEYS = {
    "invalid": "core.scope.specification.invalid",
    "source": "core.scope.specification.source",
    "missing": "core.scope.specification.missing",
    "integrity": "core.scope.specification.integrity",
    "recovery": "core.scope.specification.recovery",
    "referenced": "core.scope.specification.referenced",
}
_DEFAULT_RECOVERY = {kind: TEXT[kind] for kind in _RECOVERY_KEYS}


def _recovery(kind: str) -> str:
    value = TEXT[kind]
    if kind not in _DEFAULT_RECOVERY or value != _DEFAULT_RECOVERY[kind]:
        return value
    if kind == "missing":
        return word("core.scope.specification.missing", command_plan=command("scope", "plan", "revise"),
                    command_research=command("scope", "research", "revise"))
    if kind == "recovery":
        return word("core.scope.specification.recovery", command_reconcile=command("manage", "database", "reconcile"))
    return word(_RECOVERY_KEYS[kind])


def deny(kind: str, **facts) -> NoReturn:
    """Raise the typed denial with wording resolved from this module's replaceable map."""
    shown = {key: shown_path(value) if isinstance(value, Path) else value for key, value in facts.items()}
    raise KaizenDenied(f"DENIED_DESIGN_SPEC_{kind.upper()}",
                       {**shown, "required_action": _recovery(kind)}, exit_code=2)
