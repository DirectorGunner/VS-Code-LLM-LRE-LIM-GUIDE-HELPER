#!/usr/bin/env python3
"""Launch one trusted vendor hook/helper after removing inherited credentials.

Vendor CLIs receive the selected API key when API-key authentication is active. Their
hook and MCP subprocesses must not inherit that credential. This small launcher is the
trust boundary between the vendor process and Kaizen-owned helper code: it removes
every credential class through the shared ``child_environment`` classifier before
spawning the real helper, preserves stdio, and returns the helper's exact exit code.

Codex launches this by absolute path (``turns.py`` builds ``[python, <this file>, --, ...]``),
so ``__package__`` is empty and the shared policy is reached through the same repository-root
bootstrap ``codex_hook_shim.py`` already uses.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration.child_environment import (  # noqa: E402
    VENDOR_CREDENTIAL_ENV,
    build_child_env,
)

SENSITIVE_ENV = VENDOR_CREDENTIAL_ENV


def scrub_environment(source: dict[str, str] | None = None) -> dict[str, str]:
    """Return a copy without any credential, credential-file locator, or telemetry exporter."""
    return build_child_env(base=os.environ if source is None else source)


def main(argv: list[str] | None = None) -> int:
    """Run a scrubbed child with inherited stdio.

    One leading ``--`` is stripped. Exit codes are 64 for no command, 70 for a spawn failure, the
    child's non-negative code, or ``128 + signal`` when a POSIX child terminates by signal.
    """
    command = list(sys.argv[1:] if argv is None else argv)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        return 64
    env = scrub_environment()
    # Drop secrets from this trusted launcher's mutable environment before the
    # untrusted helper starts. No command shell or string interpolation is involved.
    for name in SENSITIVE_ENV:
        os.environ.pop(name, None)
    try:
        process = subprocess.Popen(command, env=env)  # noqa: S603 -- argv is adapter-generated
        return_code = int(process.wait())
        return return_code if return_code >= 0 else 128 + abs(return_code)
    except (OSError, ValueError):
        return 70


if __name__ == "__main__":
    raise SystemExit(main())
