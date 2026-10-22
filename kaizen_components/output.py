"""Emit human or JSON CLI success output to stdout and error output to stderr, every character as itself."""

from __future__ import annotations

import sys
from typing import Any
from kaizen_components.json_text import json_text, print_json
from kaizen_components.payload_display import render_payload


def _label(key: str) -> str:
    from kaizen_components.savmi.catalogue import fallback_word

    return fallback_word("output." + key)


def _status(value: Any) -> Any:
    return _label("status." + value) if value in ("OK", "DENIED", "ERROR", "FAILED", "STARTED") else value


def _safe_print(value: Any, *, file: Any = None) -> None:
    """Print human text with backslash escapes for characters the destination cannot encode."""
    stream = sys.stdout if file is None else file
    encoding = getattr(stream, "encoding", None) or "utf-8"
    text = str(value).encode(encoding, errors="backslashreplace").decode(encoding)
    print(text, file=stream)


_UNLISTED_FIELDS = frozenset({"status", "message", "help", "exit_code"})


def _scalar(value: Any) -> str:
    """A scalar as it is: text as itself, a number as itself, and null, true and false as the JSON answer spells them."""
    if value is None or isinstance(value, bool):
        return json_text(value)
    return str(value)


def _compact(value: Any) -> str:
    """A nested value as compact JSON on its own line."""
    return json_text(value) if isinstance(value, (dict, list)) else _scalar(value)


def _field_lines(key: str, value: Any) -> list[str]:
    """The terminal lines of one answer field: a scalar on the field's line, an object's fields one level indented
    beneath it, a list's length on the field's line and then one line per item."""
    if isinstance(value, dict):
        return [f"{key}:", *(f"  {name}: {_compact(item)}" for name, item in value.items())]
    if isinstance(value, list):
        return [f"{key}: {len(value)}", *(f"  {_compact(item)}" for item in value)]
    return [f"{key}: {_scalar(value)}"]


def emit(payload: dict[str, Any], *, as_json: bool = False) -> int:
    """Render a success payload and return its optional completed-result exit code.

    In the terminal the answer prints its message first when it has one, then its status word, then every other
    field except help and exit_code, one per line as field: value, in answer order, and nothing is cut.
    """

    exit_code = payload.get("exit_code", 0)
    result_code = (
        exit_code
        if isinstance(exit_code, int) and not isinstance(exit_code, bool) and exit_code in {0, 1}
        else 0
    )
    if as_json:
        print_json(payload)
        return result_code
    payload = render_payload(payload)
    message = payload.get("message")
    if message:
        _safe_print(message)
    _safe_print(_status(payload.get("status", "OK")))
    for key, value in payload.items():
        if key not in _UNLISTED_FIELDS:
            for line in _field_lines(key, value):
                _safe_print(line)
    return result_code


def emit_error(payload: dict[str, Any], *, as_json: bool = False) -> int:
    """Renders an error payload to stderr: JSON verbatim, or "code: detail" + optional required_action; returns exit_code (default 1)."""
    if as_json:
        print_json(payload, file=sys.stderr)
    else:
        payload = render_payload(payload)
        code = payload.get("code", "ERROR")
        action = payload.get("required_action")
        detail = payload.get("message") or payload.get("reason") or payload.get("field")
        _safe_print(f"{code}: {detail}" if detail is not None else code, file=sys.stderr)
        if action:
            _safe_print(f"{_label('required_action')}: {action}", file=sys.stderr)
        example = payload.get("example")
        if example is not None:
            text = json_text(example) if isinstance(example, (dict, list)) else str(example)
            _safe_print(f"{_label('example')}: {text}", file=sys.stderr)
    exit_code = payload.get("exit_code", 1)
    return exit_code if isinstance(exit_code, int) and not isinstance(exit_code, bool) else 1


def warned(payload: Any) -> Any:
    """The answer with each language text that fell back while answering it, when any did."""
    from kaizen_components.savmi.catalogue import language_warnings

    warnings = language_warnings()
    if warnings and isinstance(payload, dict):
        payload["language_warnings"] = warnings
    return payload


def print_warnings() -> None:
    """The terminal form of the warnings, on stderr, for an answer that prints only its own lines."""
    from kaizen_components.savmi.catalogue import language_warnings

    warnings = language_warnings()
    if warnings:
        print(f"language_warnings: {len(warnings)}", file=sys.stderr)
        for warning in warnings:
            _safe_print(f"  {json_text(warning)}", file=sys.stderr)


def emit_warned(payload: dict[str, Any], *, as_json: bool = False) -> int:
    """emit with the answer's language warnings."""
    return emit(warned(payload), as_json=as_json)


def emit_error_warned(payload: dict[str, Any], *, as_json: bool = False) -> int:
    """emit_error with the answer's language warnings: inside the JSON document, or after the terminal lines."""
    if as_json:
        return emit_error(warned(payload), as_json=True)
    code = emit_error(payload, as_json=False)
    print_warnings()
    return code
