"""Completion question aliases declared by installed Adapt language packages."""
from __future__ import annotations

import pkgutil

from kaizen_components.adapt import languages
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


def question_prefixes(canonical: str) -> tuple[str, ...]:
    """Recognize retained questions across language changes without rewriting their text."""
    values = [canonical]
    names = sorted(item.name for item in pkgutil.iter_modules(languages.__path__) if item.ispkg)
    for name in names:
        with catalogue.using_language(name):
            value = catalogue.word('runtime.adapt.planning.completion_prefix')
            if not value or value != value.strip():
                raise KaizenDenied('DENIED_COMPLETION_PREFIX_INVALID', {
                    'language': name,
                    'required_action': catalogue.word('runtime.adapt.planning.completion_prefix_invalid'),
                }, exit_code=2)
            values.append(value)
    return tuple(dict.fromkeys(values))


def question_patterns(canonical: str) -> tuple[str, ...]:
    """Escape SQL pattern operators so a translated phrase remains a literal prefix."""
    return tuple(value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
                 for value in question_prefixes(canonical))
