"""Carry opted-in vector denial ownership without changing canonical protocol fields."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from threading import Thread, current_thread

from kaizen_components import message_display as display
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial

_CLIENT: ContextVar[tuple[Thread, str] | None] = ContextVar('vector_client_presentation', default=None)
_SERVER: ContextVar[tuple[Thread, str] | None] = ContextVar('vector_server_presentation', default=None)
_SIDECAR = '_vector_presentation'
_VERSION = 1
_OPERATIONS = frozenset({
    'vector/build-state', 'vector/profile-read', 'vector/file-status-page', 'vector/id-page',
    'vector/chunk-read', 'vector/pragma', 'vector/status-projection', 'vector/integrity-facts',
    'vector/build-commit', 'vector/build-prepare', 'vector/build-transition',
    'vector/build-expectations', 'vector/file-status-write', 'vector/calibration-sample',
    'vector/profile-validate', 'vector/profile-counts', 'vector/profile-prune',
    'vector/chunk-register', 'vector/maintenance-apply', 'vector/converge',
})


def _words():
    messages = (
        display.text('core.manage.vector_funnel.prune_active'),
        display.text('core.manage.vector_funnel.read_schema'),
        display.text('core.manage.vector_funnel.mutation_schema'),
        display.text('core.manage.vector_funnel.precondition'),
    )
    return {message.key: message for message in messages}


def owned_denial(code, fields, *, exit_code):
    action = fields.get('required_action')
    canonical = {**fields, 'required_action': action.canonical} if isinstance(action, display.Message) else fields
    return attach_denial(KaizenDenied(code, canonical, exit_code=exit_code), required_action=action)


@contextmanager
def human_scope(enabled):
    from kaizen_components.savmi.catalogue import active_language

    selected = (current_thread(), active_language()) if enabled else None
    token = _CLIENT.set(selected)
    try:
        yield
    finally:
        _CLIENT.reset(token)


def request_for(request):
    selected = _CLIENT.get()
    if (selected is None or selected[0] is not current_thread()
            or not isinstance(request.get('op'), str) or request['op'] not in _OPERATIONS):
        return request
    return {**request, 'presentation': {'version': _VERSION, 'language_pack': selected[1]}}


def present_request(request, route):
    if ('presentation' not in request or not isinstance(request.get('op'), str)
            or request['op'] not in _OPERATIONS):
        return route(request)
    selected = request['presentation']
    if not isinstance(selected, dict) or set(selected) != {'version', 'language_pack'} \
            or type(selected['version']) is not int or selected['version'] != _VERSION \
            or not isinstance(selected['language_pack'], str):
        return {'status': 'DENIED', 'code': 'DENIED_LOOPBACK_MALFORMED'}
    from kaizen_components.savmi.catalogue import using_language

    try:
        context = using_language(selected['language_pack'], thread_bound=True)
        context.__enter__()
    except KaizenDenied as denied:
        return denied.payload()
    token = _SERVER.set((current_thread(), selected['language_pack']))
    try:
        return route(request)
    finally:
        _SERVER.reset(token)
        context.__exit__(None, None, None)


def denial_payload(denied):
    canonical = denied.payload()
    selected = _SERVER.get()
    if selected is None or selected[0] is not current_thread() or _SIDECAR in canonical:
        return canonical
    try:
        allowed = _words()
        for field, message in getattr(denied, '_kaizen_field_messages', ()):
            if field != 'required_action' or type(message) is not display.Message or message.captures:
                continue
            known = allowed.get(message.key)
            if known is not None and known.canonical == message.canonical == canonical.get(field):
                return {**canonical, _SIDECAR: {
                    'version': _VERSION, 'language_pack': selected[1],
                    'fields': [{'field': field, 'key': message.key, 'canonical': message.canonical}],
                }}
    except Exception:
        pass
    return canonical


class _PresentedResponse(dict):
    """A validated action recipe outside the dictionary's canonical wire entries."""

    _action: display.Message


def restore_response(request, response):
    if 'presentation' not in request or _SIDECAR not in response:
        return response
    canonical = {name: value for name, value in response.items() if name != _SIDECAR}
    try:
        selected, receipt = request['presentation'], response[_SIDECAR]
        if not isinstance(selected, dict) or set(selected) != {'version', 'language_pack'} \
                or type(selected['version']) is not int or selected['version'] != _VERSION \
                or not isinstance(selected['language_pack'], str) or request.get('op') not in _OPERATIONS \
                or canonical.get('status') != 'DENIED':
            return canonical
        if not isinstance(receipt, dict) or set(receipt) != {'version', 'language_pack', 'fields'} \
                or type(receipt['version']) is not int or receipt['version'] != _VERSION \
                or receipt['language_pack'] != selected['language_pack']:
            return canonical
        fields = receipt['fields']
        if not isinstance(fields, list) or len(fields) != 1 or not isinstance(fields[0], dict):
            return canonical
        entry = fields[0]
        if set(entry) != {'field', 'key', 'canonical'} or entry['field'] != 'required_action':
            return canonical
        known = _words().get(entry['key'])
        if known is None or known.canonical != entry['canonical'] or canonical.get('required_action') != known.canonical:
            return canonical
        result = _PresentedResponse(canonical)
        result._action = known
        return result
    except Exception:
        return canonical


def response_action(response):
    if isinstance(response, _PresentedResponse):
        action = response._action
        if response.get('required_action') == action.canonical:
            return action
    return None
