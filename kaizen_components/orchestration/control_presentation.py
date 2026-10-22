"""Present explicitly requested human control responses without changing canonical clients."""
from __future__ import annotations

from contextlib import ExitStack
from contextvars import ContextVar
from threading import Thread, current_thread

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import capture, render
from kaizen_components.payload_display import render_payload
from kaizen_components.savmi.catalogue import using_language

PUBLIC_OPERATIONS = frozenset({
    'status', 'steer', 'cancel', 'approve', 'attach', 'dispatch/poll', 'orchestrate',
    'session/capabilities', 'session/start', 'session/turn', 'session/close', 'session/list',
    'session/events', 'session/steer', 'session/interrupt', 'session/kill',
})
_HUMAN: ContextVar[Thread | None] = ContextVar('control_human_presentation', default=None)


def denial_payload(denied):
    """Render only an opted-in response; never mutate the original denial or mask its result."""
    canonical = denied.payload()
    if _HUMAN.get() is not current_thread():
        return canonical
    try:
        return render_denial(denied)
    except Exception:
        return canonical


def present_control(request, route):
    """Validate presentation before effects, run once, and retain the result if rendering fails."""
    if request.get('op') not in PUBLIC_OPERATIONS or 'presentation' not in request:
        return route(request)
    presentation = request['presentation']
    if not isinstance(presentation, dict) or set(presentation) != {'language_pack'} \
            or not isinstance(presentation['language_pack'], str):
        return {'status': 'DENIED', 'code': 'DENIED_LOOPBACK_MALFORMED'}
    with ExitStack() as stack:
        try:
            stack.enter_context(using_language(presentation['language_pack'], thread_bound=True))
        except KaizenDenied as denied:
            return denied.payload()
        token = _HUMAN.set(current_thread())
        try:
            try:
                result = route(request)
            except Exception as error:
                captured = capture(error, conversion='s')
                canonical = captured.canonical
                try:
                    human = render(captured.message) if captured.message is not None else canonical
                except Exception:
                    human = canonical
                return {'status': 'ERROR', 'code': 'ERROR_LOOPBACK_HANDLER', 'message': human}
            try:
                return render_payload(result)
            except Exception:
                return result
        finally:
            _HUMAN.reset(token)
