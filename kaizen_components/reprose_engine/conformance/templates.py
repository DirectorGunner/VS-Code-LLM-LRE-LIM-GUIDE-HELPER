"""Templates: the rules of conformance that hold for some languages, documents or profiles only, read from the engine's
content templates.

Conformance keeps its mechanism in Python and reads each such rule by name from the content template catalog in the
repository (``content_templates/``): a pattern, run with the catalog's bounded regular expressions, a list of words, a
table of strings or a whole number. It reads the repository catalog under the common profile, whose patterns and
definitions come from every pack, never a campaign's retained one, since conformance runs outside the authoring
snapshot; ``identity`` records that catalog's digest, so a template change is an identity change. A process loads the
catalog once, and a name the catalog lacks is refused by that name.
"""

import functools
from typing import Any

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

from ..classification.bounded_regex import ClassificationError, Pattern


@functools.lru_cache(maxsize=1)
def catalog():
    """The repository's content template catalog under the common profile."""

    from ..classification.catalog import load_catalog

    return load_catalog(profile="common")


@functools.lru_cache(maxsize=None)
def pattern(key) -> Any:
    """The catalog's pattern ``key``, compiled with its flags for bounded execution. Its matches read as ``re``
    matches do, which the bounded execution's inferred return type does not say."""

    definition = catalog().patterns.get(key)
    if definition is None:
        raise display_exception(ClassificationError, 'template.validation.catalog.pattern_missing',
                                pattern_id=owned_capture(key))
    return Pattern(definition["expression"], definition.get("flags", 0), key)


def _definition(kind, key):
    from ..classification.catalog import definition

    return definition(kind, key, catalog())


@functools.lru_cache(maxsize=None)
def words(key):
    """The catalog's word list ``key``, in its order."""

    return tuple(_definition("words", key))


@functools.lru_cache(maxsize=None)
def word_set(key):
    """The catalog's word list ``key`` as a set."""

    return frozenset(words(key))


@functools.lru_cache(maxsize=None)
def mapping(key):
    """The catalog's table of strings ``key``, read only."""

    return _definition("maps", key)


@functools.lru_cache(maxsize=None)
def number(key):
    """The catalog's whole number ``key``."""

    return _definition("numbers", key)
