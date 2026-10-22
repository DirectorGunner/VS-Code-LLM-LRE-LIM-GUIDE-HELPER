"""Resolve operation presentation from replaceable language packs."""

from kaizen_components.language_pack_data import read_topic

OWNER = "kaizen_components.reprose_engine"


def topic(language: str) -> str:
    """The module of the owner's language folder holding the conformance texts, read on its own, never through PARTS."""
    return f"{language}_conformance"


def text(key: str, *, language: str | None = None, **values: object) -> str:
    if language is None:
        from kaizen_components.savmi.catalogue import active_language
        language = active_language()
    english = read_topic(OWNER, "english", topic("english"))
    selected = english if language == "english" else read_topic(OWNER, language, topic(language))
    return selected.get(key, english.get(key, key)).format(**values)
