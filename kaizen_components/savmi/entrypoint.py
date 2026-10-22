"""The CLI entry point and source-lock record handlers used by SAVMI services."""
from __future__ import annotations

import importlib
import sys

from kaizen_components.denial_display import render_denial

# The internal process bridges, each routed by its first argument to the module and function that run it.
_BRIDGES = {
    # `daemon` is a process-manager subcommand, not a record verb, so it sits outside the SAVMI
    # command map by design.
    "daemon": ("kaizen_components.orchestration.daemon_cli", "daemon_main"),
    # Internal extension bridge: one bounded stdin JSON request keeps Profile transfer passphrases out
    # of argv, environment variables, logs, and plaintext temporary files. Like ``daemon``, this is not
    # a public record verb and therefore stays outside the SAVMI command map.
    "profile-store": ("kaizen_components.composer_profile_store", "profile_store_main"),
    # The composer's daemon-less capability read: one stdin request naming the workspace root,
    # answered from the persisted snapshot with no engine started. Not a record verb either.
    "capability-snapshot": ("kaizen_components.capability_snapshot_bridge", "capability_snapshot_main"),
    "runtime-availability": ("kaizen_components.runtime_availability_bridge", "runtime_availability_main"),
}
_REPROSE_CONTROLLER = ("manage", "engines", "reprose")


def _run_bridge(argv: list[str]) -> int:
    """Import and run one bridge once the project check passes, answering a denial raised on the way as savmi_main
    answers one.

    The project selection, made when the check first imports it, refuses an unresolved KAIZEN or DEVROOT and a
    working directory outside the allowed locations, and the check refuses a project that cannot run; the caller gets
    that typed denial and its exit code, never a traceback.
    """
    from kaizen_components.denials import KaizenDenied

    module_name, function = _BRIDGES[argv[0]]
    try:
        from kaizen_components.project_check import check

        check()
        return getattr(importlib.import_module(module_name), function)(argv[1:])
    except KaizenDenied as denied:
        from kaizen_components.output import emit_error
        from kaizen_components.savmi.catalogue import json_requested

        as_json = json_requested(argv)
        payload = denied.payload() if as_json or argv[0] != "daemon" else render_denial(denied)
        payload["exit_code"] = denied.exit_code
        return emit_error(payload, as_json=as_json)


def _line_feed_when_redirected() -> None:
    """End lines with a bare line feed on standard output and standard error unless the stream is a terminal.

    A text stream on Windows writes a carriage return before each line feed, so an answer redirected to a file or a
    pipe carries line endings the repository refuses. A terminal keeps the ending its platform writes. A stream
    object without a reconfigure method, such as an absent stream or an in-memory one, is left alone.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and not stream.isatty():
            reconfigure(newline="\n")


def main(argv: list[str] | None = None) -> int:
    """Route internal process bridges and the public SAVMI surface."""
    _line_feed_when_redirected()
    argv = list(sys.argv[1:]) if argv is None else list(argv)
    # The launcher console applies only to the Reprose controller command, so every other command starts without
    # loading the Reprose engine.
    if tuple(argv[:3]) != _REPROSE_CONTROLLER:
        return _dispatch(argv)
    from kaizen_components.reprose_engine.controllers.launcher_console import controller_console

    with controller_console(argv):
        return _dispatch(argv)


def root_matches(token: str) -> bool:
    """Whether a first argument names the daemon, canonically or in the active language, read from the catalogue
    alone so a command that is not the daemon's never loads it."""
    from kaizen_components.savmi.catalogue import word
    from kaizen_components.savmi.catalogue.validation import normalize_token

    return normalize_token(token) in {"daemon", normalize_token(word("daemon.root.daemon"))}


def _dispatch(argv: list[str]) -> int:
    if argv[:1] and argv[0] in _BRIDGES:
        return _run_bridge(argv)
    # Public daemon spelling resolves through the same admitted catalogue as the SAVMI surface.
    # Exact private bridge names above remain a canonical stdin-JSON transport boundary.
    from kaizen_components.denials import KaizenDenied

    try:
        if argv and root_matches(argv[0]):
            return _run_bridge(["daemon", *argv[1:]])
    except KaizenDenied as denied:
        from kaizen_components.output import emit_error
        from kaizen_components.savmi.catalogue import json_requested

        as_json = json_requested(argv)
        payload = denied.payload() if as_json else render_denial(denied)
        payload["exit_code"] = denied.exit_code
        return emit_error(payload, as_json=as_json)
    # Remaining argv is the SAVMI three-selector surface.
    from kaizen_components.savmi.runner import savmi_main

    return savmi_main(argv)
