"""Runtime text access without catalogue or configuration imports at module load."""

from contextvars import ContextVar
from kaizen_components.language_pack_data import read_topic

_BOUNDARY_ACTIVE = ContextVar("boundary_word_active", default=False)


def word(key: str, **values) -> str:
    """Resolve human wording while retaining the original denial if language loading fails."""
    from kaizen_components.savmi.catalogue import fallback_word

    return fallback_word(key, **values)


def flag(canonical: str) -> str:
    """Display an existing canonical flag through the configured language catalogue."""
    return word("flag." + canonical.lstrip("-"))


def command(family: str, area: str, verb: str | None = None) -> str:
    """Display existing canonical selectors without translating arbitrary input text."""
    parts = (("family", family), ("area", area))
    if verb is not None:
        parts += (("verb", verb),)
    return " ".join(word(kind + "." + name) for kind, name in parts)


def boundary_word(key: str, **values) -> str:
    """Keep import-time path denials usable while configured wording is unavailable."""
    PACK = read_topic('kaizen_components', 'english', 'english_help')

    if _BOUNDARY_ACTIVE.get():
        return PACK[key].format(**values) if values else PACK[key]
    token = _BOUNDARY_ACTIVE.set(True)
    try:
        try:
            from kaizen_components.savmi.catalogue import fallback_word

            return fallback_word(key, **values)
        except Exception:  # Catalogue import and resolution must not mask the original path denial.
            return PACK[key].format(**values) if values else PACK[key]
    finally:
        _BOUNDARY_ACTIVE.reset(token)
