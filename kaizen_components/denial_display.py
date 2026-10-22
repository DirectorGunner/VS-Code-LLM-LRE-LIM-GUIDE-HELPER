"""Preserve canonical typed denials while projecting explicitly owned fields for people."""
from __future__ import annotations

from kaizen_components.message_display import Capture, Message, render

_HUMAN_FIELDS = frozenset({'message', 'reason', 'required_action'})


def attach_denial(denied, **sources):
    """Snapshot matching owned recipes outside the wire payload; explicit field overrides win."""
    owned = []
    for name, source in sources.items():
        if name not in _HUMAN_FIELDS:
            raise ValueError(('display.denial_field', name))
        if isinstance(source, BaseException):
            source = getattr(source, '_kaizen_message', None)
        if isinstance(source, Message):
            source = Capture(source.canonical, source)
        if isinstance(source, Capture) and isinstance(source.message, Message) \
                and denied.fields.get(name) == source.canonical:
            owned.append((name, source.message))
    denied._kaizen_field_messages = tuple(owned)
    return denied


def render_denial(denied):
    """Return a human-only copy; changed fields and unknown metadata retain current bytes."""
    payload = denied.payload()
    owned = getattr(denied, '_kaizen_field_messages', ())
    if not isinstance(owned, tuple):
        return payload
    for pair in owned:
        if not isinstance(pair, tuple) or len(pair) != 2:
            continue
        name, message = pair
        if name in _HUMAN_FIELDS and isinstance(message, Message) and payload.get(name) == message.canonical:
            payload[name] = render(message)
    return payload
