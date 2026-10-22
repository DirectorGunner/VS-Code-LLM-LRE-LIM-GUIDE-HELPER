"""SAVMI execution front end: parse, help, and lazy service dispatch.

Parsing and help never import a service module. Every sentence this front end says comes from the
word catalogue; when the catalogue itself cannot resolve, the English pack answers so the denial
that explains the failure still reaches the caller. Every answer, refusal and help page carries
language_warnings when a text it showed fell back, naming the key, its pack file and the repair.
"""

from __future__ import annotations

import json

from ..denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from ..output import emit_error_warned, emit_warned, print_warnings
from ..message_display import render_error
from ..paths import shown_error
from .catalogue import fallback_word, json_requested
from .help_text import plain, render, terminal_painter
from .parser import HelpRequest, Invocation, parse

_SERVICES = {
    "scope": ('kaizen_components.scope.service', "execute"),
    "adapt": ('kaizen_components.adapt.service', "execute"),
    "verify": ("kaizen_components.verify.service", "execute"),
    "manage": ('kaizen_components.manage.service', "execute"),
    "improve": ("kaizen_components.improve.service", "execute"),
}
# The one command the project check does not gate, because it repairs what the check refuses.
_UNCHECKED = ("manage", "projects", "initialize")


def _resolve_service(name: str):
    module_name, attr = _SERVICES[name]
    module = __import__(module_name, fromlist=[attr])
    return getattr(module, attr)


def savmi_main(argv: list[str]) -> int:
    as_json = json_requested(argv)
    try:
        parsed = parse(argv)
        if isinstance(parsed, HelpRequest):
            # Color is a terminal decoration: never in JSON, a pipe, a file, or under NO_COLOR.
            paint = plain if as_json else terminal_painter()
            message = render(parsed.family, parsed.area, parsed.verb, paint)
            if as_json:
                return emit_warned({"status": "OK", "message": message}, as_json=True)
            print(message)
            print_warnings()
            return 0
        return _execute(parsed)
    except KaizenDenied as denied:
        payload = denied.payload() if as_json else render_denial(denied)
        payload["exit_code"] = denied.exit_code
        return emit_error_warned(payload, as_json=as_json)
    except json.JSONDecodeError as error:
        return emit_error_warned(
            {
                "status": "DENIED",
                "code": "DENIED_JSON_INVALID",
                "message": shown_error(error),
                "required_action": fallback_word(
                    "deny.json_invalid", flag_input_json=fallback_word("flag.input_json")),
                "exit_code": 2,
            },
            as_json=as_json,
        )
    except Exception as error:  # noqa: BLE001 - one typed envelope for the CLI boundary
        return emit_error_warned(
            {
                "status": "ERROR",
                "code": "ERROR_UNEXPECTED",
                "message": _error_text(error, as_json=as_json),
                "required_action": fallback_word("deny.unexpected_error"),
                "exit_code": 1,
            },
            as_json=as_json,
        )


def _error_text(error, *, as_json):
    return str(error) if as_json else render_error(error)


def _execute(invocation: Invocation) -> int:
    """Run one command once the project check passes; the check, imported here, selects the project, so help needs
    none."""
    leaf = invocation.leaf
    if (leaf.family, leaf.area, leaf.verb) != _UNCHECKED:
        from kaizen_components.project_check import check

        check()
    handler = _resolve_service(leaf.service)
    result = handler(leaf, invocation.options)
    return emit_warned(result, as_json=bool(invocation.options.get("--output_json")))
