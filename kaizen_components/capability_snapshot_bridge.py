"""The extension's daemon-less capability read, ``kaizen.py capability-snapshot``.

The extension host sends one bounded JSON request naming ``workspace_root`` on stdin and receives
the ``session/capabilities`` wire shape from the persisted ``capability_snapshots`` rows, with no
engine, daemon, or runtime started. Like ``profile-store``, this is an internal process subcommand
rather than a record verb, so it stays outside the SAVMI command map.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from kaizen_components.language_text import word
from .orchestration.session_reads import capability_snapshot_read
from .output import emit, emit_error

MAX_REQUEST_BYTES = 64 * 1024


def _request_denial(as_json: bool) -> int:
    return emit_error(
        {
            "status": "DENIED",
            "code": "DENIED_CAPABILITY_SNAPSHOT_REQUEST",
            "required_action": word('runtime.core.required_action.send_utf_json_object'),
            "exit_code": 2,
        },
        as_json=as_json,
    )


def capability_snapshot_main(argv: list[str] | None = None) -> int:
    """Internal stdin-only bridge used by the extension host."""
    parser = argparse.ArgumentParser(prog="kaizen.py capability-snapshot", allow_abbrev=False)
    parser.add_argument("--output_json", dest="json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        return emit_error(
            {
                "status": "DENIED",
                "code": "DENIED_CAPABILITY_SNAPSHOT_REQUEST_TOO_LARGE",
                "max_bytes": MAX_REQUEST_BYTES,
                "exit_code": 2,
            },
            as_json=args.json,
        )
    try:
        request: Any = json.loads(raw.decode("utf-8", errors="strict")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        request = None
    if not isinstance(request, dict):
        return _request_denial(args.json)
    try:
        result = capability_snapshot_read({"workspace_root": request.get("workspace_root")})
    except Exception as error:  # noqa: BLE001 (keep the process boundary structured, never a traceback)
        return emit_error(
            {
                "status": "ERROR",
                "code": "ERROR_CAPABILITY_SNAPSHOT",
                "message": type(error).__name__,
                "required_action": word('runtime.core.required_action.run_verify_database_check'),
                "exit_code": 1,
            },
            as_json=args.json,
        )
    if result.get("status") == "OK":
        return emit(result, as_json=args.json)
    return emit_error({**result, "exit_code": 2 if result.get("status") == "DENIED" else 1}, as_json=args.json)
