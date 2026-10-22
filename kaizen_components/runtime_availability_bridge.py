"""Bounded read-only runtime discovery for the extension's trusted CLI bridge."""

from __future__ import annotations

import argparse
import json
import re
import sys

from kaizen_components.language_text import word
from . import llama_cpp_availability as gate
from .model_availability import llama_cpp_models
from .orchestration.local_runtime_pointer import resolve_devroot
from .output import emit, emit_error
from .paths import shown_error

MAX_REQUEST_BYTES = 65536


def availability(request: dict) -> dict:
    """Observe only the active selected runtime; never activate, start, or write a record."""

    result = {"status": "OK", "state": "unknown", "selection_id": request["selection_id"]}
    root = resolve_devroot()
    if root is None:
        return {**result, "reason": word('runtime.core.answer.devroot_unavailable')}
    try:
        selected = gate.selection(root)
        if (selected.profile["selection_id"] != request["selection_id"]
                or selected.base_url != request["base_url"].rstrip("/")
                or selected.profile.get("sha256") != request["executable_sha256"]):
            return {**result, "reason": word('runtime.core.answer.selected_runtime_changed_refresh')}
        _base, models = llama_cpp_models(root)
        if gate.selection(root).fingerprint != selected.fingerprint:
            return {**result, "reason": word('runtime.core.answer.selected_runtime_changed_during')}
        model = request.get("model_id")
        if not models or (model is not None and model not in models):
            return {**result, "state": "model_missing", "reason": word('runtime.core.answer.selected_runtime_advertise_requested')}
        return {**result, "state": "ready"}
    except gate.RuntimeUnavailable as error:
        return {**result, "state": error.state, "reason": shown_error(error)}
    except RuntimeError as error:
        return {**result, "state": "not_ready", "reason": shown_error(error)}


def runtime_availability_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kaizen.py runtime-availability", allow_abbrev=False)
    parser.add_argument("--output_json", dest="json", action="store_true")
    args = parser.parse_args(argv)
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    try:
        request = json.loads(raw) if len(raw) <= MAX_REQUEST_BYTES else None
    except (ValueError, UnicodeError):
        request = None
    required = {"selection_id", "base_url", "executable_sha256"}
    if not (isinstance(request, dict) and required <= request.keys()
            and not request.keys() - required - {"model_id"}
            and all(isinstance(value, str) and 0 < len(value) <= 1024 for value in request.values())
            and re.fullmatch("[a-f0-9]{64}", request["executable_sha256"])):
        return emit_error({"status": "DENIED", "code": "DENIED_RUNTIME_AVAILABILITY_REQUEST", "exit_code": 2,
                           "required_action": word('runtime.core.required_action.send_bounded_stdin_json')}, as_json=args.json)
    try:
        result = availability(request)
    except Exception as error:
        # Observation failures are unknown, never evidence that a process is stopped.
        result = {"status": "OK", "state": "unknown", "reason": type(error).__name__,
                  "selection_id": request["selection_id"]}
    return emit(result, as_json=args.json)
