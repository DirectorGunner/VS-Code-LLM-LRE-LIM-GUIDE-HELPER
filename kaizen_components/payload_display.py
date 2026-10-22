"""Carry explicit human wording outside canonical mapping entries and serialized evidence."""
from __future__ import annotations

from kaizen_components.message_display import Capture, Message, capture, render

_FIELDS = frozenset({'message', 'reason', 'required_action'})


class _OwnedPayload(dict):
    """A canonical dictionary whose immutable display recipes are never serialized as entries."""

    _messages: tuple[tuple[str, Message], ...]

    def copy(self):
        duplicate = _OwnedPayload(self)
        duplicate._messages = self._messages
        return duplicate


def owned_payload(payload, **sources):
    """Attach only explicit source-owned recipes matching this snapshot's human field values."""
    result = _OwnedPayload(payload)
    owned = []
    for name, source in sources.items():
        if name not in _FIELDS:
            raise ValueError(('display.payload_field', name))
        if isinstance(source, BaseException):
            source = getattr(source, '_kaizen_message', None)
        if isinstance(source, Message):
            source = Capture(source.canonical, source)
        if isinstance(source, Capture) and isinstance(source.message, Message) \
                and result.get(name) == source.canonical:
            owned.append((name, source.message))
    result._messages = tuple(owned)
    return result


def capture_field(payload, name, default: object = '') -> Capture:
    """Capture one explicitly selected field before a caller flattens its ownership to text."""
    if name not in payload:
        return capture(default, conversion='s')
    canonical = str(payload[name])
    if isinstance(payload, _OwnedPayload):
        for field, message in payload._messages:
            if field == name and isinstance(message, Message) and message.canonical == canonical:
                return Capture(canonical, message)
    return Capture(canonical)


def render_payload(payload):
    """Return a shallow human projection, leaving unowned, edited and nested values unchanged."""
    result = dict(payload)
    if isinstance(payload, _OwnedPayload):
        for name, message in payload._messages:
            if name in _FIELDS and isinstance(message, Message) and result.get(name) == message.canonical:
                result[name] = render(message)
    return result
