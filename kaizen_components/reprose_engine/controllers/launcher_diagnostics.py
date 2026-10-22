"""Opt-in display recipes for canonical launcher diagnostics."""
from __future__ import annotations

from kaizen_components.message_display import Capture, Message, attach, capture, text


def record(message: Message, display: list[Message] | None) -> str:
    """Retain one selected producer recipe while returning the original plain string."""

    if display is not None:
        display[:] = [message]
    return message.canonical


def selected(value, display: list[Message] | None) -> Capture:
    """Snapshot once; only this call's exact selected recipe can accompany the result."""

    result = capture(value)
    if display and display[-1].canonical == result.canonical:
        return Capture(result.canonical, display[-1])
    return result


def relay(display: list[Message] | None, producer, /, *args, **kwargs):
    """Call an explicitly owned validator with an isolated diagnostic collector."""

    local: list[Message] = []
    result = producer(*args, _display=local, **kwargs)
    value = result[-1] if type(result) is tuple and result else result
    if display is not None:
        display[:] = local if type(value) is str and local and local[-1].canonical == value else []
    return result


def failure(error_type, value: str, display: list[Message] | None) -> BaseException:
    """Construct the original exception without altering its canonical argument."""

    error = error_type(value)
    if display and display[-1].canonical == value:
        attach(error, display[-1])
    return error


def construct(error_type, message: Message) -> BaseException:
    """Preserve the original one-argument constructor and attach its owned wording."""

    return attach(error_type(message.canonical), message)


def joined(values: list[Capture]) -> Capture:
    """Join in order with logarithmic recipe depth and canonical semicolon spacing."""

    def combine(start: int, end: int) -> Capture:
        if start == end:
            return Capture("")
        if end - start == 1:
            return values[start]
        middle = (start + end) // 2
        return capture(text('recovery.join', left=combine(start, middle), right=combine(middle, end)))

    return combine(0, len(values))


def append(display: list[Capture] | None, value: Message | Capture) -> str:
    """Collect an ordered owned or opaque snapshot while returning its plain canonical text."""

    item = value if isinstance(value, Capture) else capture(value)
    if display is not None:
        display.append(item)
    return item.canonical


def at(value, display: list[Capture] | None, index: int = 0, *, conversion: str = "") -> Capture:
    """Snapshot at the original format boundary and retain only its matching local item."""

    item = capture(value, conversion=conversion)
    if display is not None and index < len(display) and display[index].canonical == item.canonical:
        return display[index]
    return item


def joined_values(values: list[str], display: list[Capture] | None) -> Capture:
    """Keep str.join's original type checks and exact bytes before adding display metadata."""

    canonical = "; ".join(values)
    items = [Capture(str.__str__(value)) for value in values]
    if display is not None and len(display) == len(items):
        items = [shown if isinstance(shown, Capture) and shown.canonical == raw.canonical else raw for raw, shown in zip(items, display)]
    result = joined(items)
    assert result.canonical == canonical
    return result


def captured_failure(error_type, value: Capture) -> BaseException:
    """Construct canonical exception args and attach only an explicit matching recipe."""

    error = error_type(value.canonical)
    if value.message is not None:
        attach(error, value.message)
    return error
