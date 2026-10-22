"""Admit declared-root sources and provider-specific user transcript directories."""

from kaizen_components.language_text import word
from kaizen_components.message_display import Message, text
from kaizen_components.denial_display import attach_denial

import os
from pathlib import Path
from typing import NoReturn

from ..denials import KaizenDenied
from ..paths import resolve_declared_path, shown_path

_HOMES = {"claude": ("CLAUDE_CONFIG_DIR", ".claude", ("projects",)),
          "codex": ("CODEX_HOME", ".codex", ("sessions", "archived_sessions"))}


def _denied(provider: str, path: str, reason: str | Message) -> NoReturn:
    raise attach_denial(KaizenDenied("DENIED_PATH_OUTSIDE_ROOTS", {
        "field": "source_path", "provider": provider, "path": shown_path(Path(path)), "reason": reason.canonical if isinstance(reason, Message) else reason,
        "required_action": (text('runtime.manage.session_intake.path.action')).canonical,
    }, exit_code=2), reason=reason, required_action=text('runtime.manage.session_intake.path.action'))


def resolve_source_path(provider: str, raw_path: str) -> Path:
    """Return a canonical source path without opening or changing provider state."""
    if not isinstance(provider, str) or provider not in _HOMES:
        raise KaizenDenied("DENIED_IMPORT_PROVIDER_UNKNOWN", {
            "provider": provider, "allowed": list(_HOMES),
            "required_action": word('runtime.session_import.required_action.name_claude_codex_provider'),
        }, exit_code=2)
    if not isinstance(raw_path, str) or not raw_path.strip():
        _denied(provider, "", text('runtime.manage.session_intake.path.required'))
    source = Path(raw_path.strip())
    if not source.is_absolute():
        _denied(provider, str(source), text('runtime.manage.session_intake.path.relative'))
    try:
        resolved = source.resolve()
        homes = {}
        for name, (variable, default, _) in _HOMES.items():
            configured = os.environ.get(variable, "").strip()
            lexical = Path(configured).expanduser().absolute() if configured else Path.home() / default
            homes[name] = (lexical, lexical.resolve())
    except (OSError, RuntimeError, ValueError):
        _denied(provider, str(source), text('runtime.manage.session_intake.path.resolve'))
    home = homes[provider][1]
    roots = tuple(home / directory for directory in _HOMES[provider][2])
    if source.suffix.lower() == resolved.suffix.lower() == ".jsonl" and any(
            resolved.is_relative_to(root) for root in roots):
        return resolved
    if any(source.is_relative_to(lexical) or source.is_relative_to(canonical)
           or resolved.is_relative_to(canonical) for lexical, canonical in homes.values()):
        _denied(provider, str(resolved), text('runtime.manage.session_intake.path.provider_state'))
    return resolve_declared_path(str(resolved), field="source_path")
