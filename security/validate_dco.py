#!/usr/bin/env python3
"""Validate DCO sign-offs against repository-bound GitHub pull-request data.

The workflow must run this file from the trusted base revision, not from the pull-request checkout.
The GitHub token is accepted only through ``GITHUB_TOKEN`` and is never written to output.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Mapping, TextIO

if __package__ in {None, ""}:
    _SCRIPT_ROOT = str(Path(__file__).resolve().parents[1])
    if _SCRIPT_ROOT not in sys.path:
        sys.path.insert(0, _SCRIPT_ROOT)

from security import dco_cli as _cli
from security.dco_validation import (
    API_ROOT,
    API_VERSION,
    EXEMPT_BOT_LOGIN,
    MAX_API_PAGES,
    MAX_EVENT_BYTES,
    MAX_RESPONSE_BYTES,
    REQUEST_TIMEOUT_SECONDS,
    TOTAL_TIMEOUT_SECONDS,
    CommitData,
    DcoError,
    GitHubApi,
    PullRequestState,
    _append_unique,
    _collect_commits,
    _decode_json,
    _dependabot_pr_is_trusted,
    _emit_error,
    _is_valid_signoff_line,
    _open_request,
    _parse_api_pull,
    _parse_commit,
    _parse_event,
    _parse_link_next,
    _read_event,
    _reject_constant,
    _reject_duplicate_keys,
    _required_dict,
    _required_int,
    _required_sha,
    _required_string,
    _same_repository,
    _validate_api_url,
    evaluate,
    message_has_signoff,
    validate,
)

__all__ = [
    "API_ROOT",
    "API_VERSION",
    "EXEMPT_BOT_LOGIN",
    "MAX_API_PAGES",
    "MAX_EVENT_BYTES",
    "MAX_RESPONSE_BYTES",
    "REQUEST_TIMEOUT_SECONDS",
    "TOTAL_TIMEOUT_SECONDS",
    "CommitData",
    "DcoError",
    "GitHubApi",
    "PullRequestState",
    "evaluate",
    "main",
    "message_has_signoff",
    "validate",
]


def main(
    argv: list[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    opener: Callable | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run the DCO CLI while preserving the facade's patchable validation seam."""
    return _cli.main(
        argv,
        env=env,
        opener=opener,
        stdout=stdout,
        stderr=stderr,
        _validate=validate,
    )


if __name__ == "__main__":
    raise SystemExit(main())
