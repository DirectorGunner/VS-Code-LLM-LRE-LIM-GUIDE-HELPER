"""Command-line handling for the repository-bound DCO validator."""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from typing import Callable, Mapping, TextIO

from security.dco_validation import DcoError, _emit_error, _read_event, validate


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise DcoError("ARGUMENT_ERROR", message)

def main(
    argv: list[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    opener: Callable | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    _validate: Callable = validate,
) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    environment = os.environ if env is None else env
    parser = _ArgumentParser(description="Validate DCO sign-offs on every current pull-request commit.")
    parser.add_argument("--event-file", help="GitHub pull_request event JSON; defaults to GITHUB_EVENT_PATH")
    parser.add_argument("--repository", help="expected OWNER/REPO; defaults to GITHUB_REPOSITORY")
    parser.add_argument("--output_json", dest="json", action="store_true", help="write one machine-readable envelope to stdout")
    parser.add_argument("--debug", action="store_true", help="write an internal-error traceback to stderr")
    raw_argv = argv if argv is not None else sys.argv[1:]
    json_mode = "--output_json" in raw_argv
    debug_mode = "--debug" in raw_argv
    try:
        args = parser.parse_args(argv)
        json_mode = args.json
        event_file = args.event_file or environment.get("GITHUB_EVENT_PATH")
        repository = args.repository or environment.get("GITHUB_REPOSITORY")
        token = environment.get("GITHUB_TOKEN")
        if not event_file:
            raise DcoError("EVENT_PATH_MISSING", "--event-file or GITHUB_EVENT_PATH is required")
        if not repository:
            raise DcoError("REPOSITORY_MISSING", "--repository or GITHUB_REPOSITORY is required")
        if token is None:
            raise DcoError("TOKEN_MISSING", "GITHUB_TOKEN is required")
        envelope = _validate(_read_event(event_file), repository, token, opener)
    except DcoError as exc:
        return _emit_error(exc, json_mode=json_mode, stdout=stdout, stderr=stderr)
    except Exception as exc:  # fail closed without leaking untrusted data or credentials
        if debug_mode:
            traceback.print_exc(file=stderr)
        safe = DcoError("INTERNAL_ERROR", f"unexpected internal error ({type(exc).__name__})")
        return _emit_error(safe, json_mode=json_mode, stdout=stdout, stderr=stderr)

    if json_mode:
        print(json.dumps(envelope, sort_keys=True), file=stdout)
    print(
        f"validate-dco: {envelope['checked']} checked, {len(envelope['exempt'])} exempt, "
        f"{len(envelope['failed'])} unsigned; coverage={envelope['coverage']}",
        file=stderr,
    )
    for item in envelope["failed"]:
        print(f"  unsigned: {item['sha']} - {item['reason']}", file=stderr)
    return 0 if envelope["status"] == "OK" else 2
