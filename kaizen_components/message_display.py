"""Snapshot source-owned exception display without changing canonical error or evidence text."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar

E = TypeVar("E", bound=BaseException)


@dataclass(frozen=True)
class Capture:
    """The original formatted capture and, only for explicitly owned text, its display recipe."""

    canonical: str
    message: Message | None = None


@dataclass(frozen=True)
class Message:
    """Immutable canonical wording and the catalogue data needed for a human rendering."""

    key: str
    captures: tuple[tuple[str, Capture], ...]
    canonical: str


@dataclass(frozen=True)
class _ClippedMessage(Message):
    """An owned rendering with an explicit character bound applied after translation."""

    maximum: int


def clip(message: Message, maximum: int) -> Message:
    """Bound canonical and human projections without selecting a language during capture."""

    if not isinstance(message, Message):
        raise TypeError(("display.clip_message", type(message).__name__))
    if not isinstance(maximum, int) or isinstance(maximum, bool) or maximum < 0:
        raise ValueError(("display.clip_maximum", maximum))
    if isinstance(message, _ClippedMessage):
        maximum = min(maximum, message.maximum)
    return _ClippedMessage(message.key, message.captures, message.canonical[:maximum], maximum)


def capture(value, *, conversion: str = "", specification: str = "") -> Capture:
    """Format once, in caller evaluation order; opaque values never become translation keys. A path is captured in
    its shown form and an exception as its shown text, so every path an answer carries is written the one way."""

    # paths imports this module at load, so it is reached here, at call time.
    from pathlib import Path, PurePath

    from kaizen_components.paths import shown_error, shown_path

    if isinstance(value, Message):
        original, owned = value.canonical, value
    elif isinstance(value, PurePath):
        original, owned = shown_path(Path(value)), None
    else:
        original = value
        owned = getattr(value, "_kaizen_message", None) if isinstance(value, BaseException) else None
    if conversion == "r":
        original = repr(original)
    elif conversion == "a":
        original = ascii(original)
    elif conversion == "s":
        original = str(original)
    elif conversion:
        raise ValueError(("display.conversion", conversion))
    canonical = format(original, specification)
    if isinstance(value, BaseException) and conversion in {"", "s"}:
        # The exception was formatted exactly once above; its text now shows each path the one way.
        canonical = shown_error(value, canonical)
    if not isinstance(owned, Message) or owned.canonical != canonical or specification or conversion in {"r", "a"}:
        owned = None
    return Capture(canonical, owned)


def text(key: str, **captures: Capture | str) -> Message:
    """Build canonical wording without resolving the active language or configuration."""

    from kaizen_components.savmi.catalogue import ENGLISH_PACK

    values = []
    for name, value in captures.items():
        if isinstance(value, str):
            value = Capture(value)
        if not isinstance(value, Capture):
            raise TypeError(("display.capture", name, type(value).__name__))
        values.append((name, value))
    canonical = ENGLISH_PACK[key].format(**{name: value.canonical for name, value in values})
    return Message(key, tuple(values), canonical)


def attach(error: E, message: Message) -> E:
    """Attach only a recipe whose original text exactly matches the constructed exception."""

    if str(error) != message.canonical:
        raise ValueError(("display.canonical_mismatch", message.key))
    setattr(error, "_kaizen_message", message)
    return error


def exception(error_type: type[E], key: str, **captures: Capture | str) -> E:
    """Construct the original exception type with canonical args and deferred human wording."""

    message = text(key, **captures)
    return attach(error_type(message.canonical), message)


def render(message: Message, *, resolver=None) -> str:
    """Resolve only explicit source-owned recipes; nested opaque captures remain byte-exact."""

    from kaizen_components.language_text import word

    values = {name: render(value.message, resolver=resolver) if value.message is not None else value.canonical
              for name, value in message.captures}
    rendered = word(message.key, **values) if resolver is None else resolver(message.key, **values)
    return rendered[:message.maximum] if isinstance(message, _ClippedMessage) else rendered


def render_error(error: BaseException, *, resolver=None) -> str:
    """Preserve unknown or subsequently edited exceptions, localizing only verified ownership."""

    canonical = str(error)
    message = getattr(error, "_kaizen_message", None)
    return render(message, resolver=resolver) if isinstance(message, Message) and canonical == message.canonical else canonical
