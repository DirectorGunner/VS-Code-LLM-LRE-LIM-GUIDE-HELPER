"""``kaizen.py daemon`` subcommand.

``daemon run`` starts the per-workspace supervisor (single-instance, boot orphan-sweep,
loopback control channel, owned children); ``daemon status`` is a loopback client. The live
control verbs (``steer``, ``approve``, ``cancel``, ``attach``, ``dispatch-poll``,
``orchestrate``) are ALSO thin loopback clients (they resolve the control token like
``status`` and send one JSON-lines request to the live daemon; a clean 'not running' payload
when no daemon listens, never a traceback). These are the open-source, user-controlled ingress
the Control-Ingress invariant mandates.

None of these verbs is a SAVMI leaf: the daemon is a long-lived process manager, not a record
verb, so it sits outside the SAVMI command map by design. These subcommands are the live loopback
drivers for the remote dispatch engine.

``run`` accepts ``--exit-after-boot`` (an undocumented test seam): boot + sweep + exit,
so a CLI-level test can exercise the invariant without backgrounding a live daemon.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from functools import partial

from ..output import emit_error_warned, emit_warned
from ..denials import KaizenDenied
from ..paths import shown_error
from kaizen_components.denial_display import render_denial
from ..savmi.catalogue import active_language, json_requested, word
from .daemon_language import HelpRequested, build_parser, flag_word, selected_help

# `session events` long-polls up to SESSION_LONG_POLL_MAX_S (25s) server-side; the loopback client
# timeout MUST exceed that (send_control default is ~5s) or a legitimate long-poll would time out on the
# wire before the server returns. 30s = the 25s cap + connect/read slack.
_SESSION_EVENTS_TIMEOUT = 30.0
_ANSWERS_FILE_MAX_BYTES = 256 * 1024


def _load_answers_file(path: str) -> dict[str, object]:
    """Read one bounded UTF-8 JSON object for requestUserInput answer transport."""
    raw = Path(path).read_bytes()
    if len(raw) > _ANSWERS_FILE_MAX_BYTES:
        raise ValueError(word("daemon.answers.size"))
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(word("daemon.answers.shape"))
    return value


def build_daemon_parser() -> argparse.ArgumentParser:
    """Build the localized public parser with canonical dispatch destinations."""
    return build_parser()


def daemon_main(argv: list[str]) -> int:
    """Parses `argv`, lazily imports the supervisor runtime, dispatches the resolved subcommand to a loopback control call (or boots the daemon on bare `run`), and returns a process exit code (0 OK / non-zero DENIED). Exit-code contract is the load-bearing detail."""
    as_json = json_requested(argv)
    try:
        parser = build_daemon_parser()
        args = parser.parse_args(argv)
    except HelpRequested as requested:
        return emit_warned({"status": "OK", "message": requested.parser.format_help()}, as_json=as_json)
    except KaizenDenied as denied:
        payload = denied.payload() if as_json else render_denial(denied)
        payload["exit_code"] = denied.exit_code
        if not as_json:
            detail = payload.get("message") or payload.get("reason") or payload.get("field")
            parts = [value for value in (detail, payload.get("diagnostic"), payload.get("usage")) if value]
            if parts:
                payload["message"] = "\n".join(str(value) for value in parts)
        return emit_error_warned(payload, as_json=as_json)
    help_parser = selected_help(parser, args)
    if help_parser is not None:
        emit_warned({"status": "OK", "message": help_parser.format_help()}, as_json=as_json)
        return 2 if args.daemon_command == "session" else 0

    # Every help-only path returns before importing the supervisor or touching runtime state.
    from .supervisor import query_status, run_daemon, send_control

    if not args.json and args.daemon_command != "run":
        language = active_language()
        query_status = partial(query_status, presentation_language=language)
        send_control = partial(send_control, presentation_language=language)

    if args.daemon_command == "status":
        emit_warned(query_status(), as_json=args.json)
        return 0

    if args.daemon_command == "steer":
        control_args: dict = {"instruction": args.instruction}
        if getattr(args, "run_id", None):
            control_args["agent_run_id"] = args.run_id
        if getattr(args, "session_id", None):
            control_args["session_id"] = args.session_id
        return _emit_control(send_control(op="steer", args=control_args), args.json)

    if args.daemon_command == "approve":
        # Exactly one selector: approval_id or the alternate key (correlation_id + session_id).
        has_approval_id = bool(getattr(args, "approval_id", None))
        has_correlation_id = bool(getattr(args, "correlation_id", None))
        has_session_id = bool(getattr(args, "session_id", None))
        valid_selector = has_approval_id and not has_correlation_id and not has_session_id \
            or not has_approval_id and has_correlation_id and has_session_id
        if not valid_selector:
            return emit_error_warned(
                {
                    "status": "DENIED",
                    "code": "DENIED_APPROVE_FIELDS_REQUIRED",
                    "required_action": word("daemon.approve.action", approval=flag_word("approval-id"),
                                            correlation=flag_word("correlation-id"), session=flag_word("session")),
                    "exit_code": 2,
                },
                as_json=args.json,
            )
        approve_args: dict = {"decision": args.decision}
        for key in ("approval_id", "correlation_id", "session_id"):
            value = getattr(args, key, None)
            if value:
                approve_args[key] = value
        if getattr(args, "answers_json_file", None):
            try:
                approve_args["answers"] = _load_answers_file(args.answers_json_file)
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
                return emit_error_warned(
                    {
                        "status": "DENIED",
                        "code": "DENIED_USER_INPUT_ANSWERS_INVALID",
                        "reason": shown_error(error),
                        "required_action": word("daemon.answers.action", flag=flag_word("answers-json-file")),
                    },
                    as_json=args.json,
                )
        return _emit_control(send_control(op="approve", args=approve_args), args.json)

    if args.daemon_command == "cancel":
        return _emit_control(send_control(op="cancel", args={"agent_run_id": args.run_id}), args.json)

    if args.daemon_command == "attach":
        return _emit_control(
            send_control(op="attach", args={
                "session_id": args.session_id,
                "expected_owning_node": args.expected_node,
                "expected_node_epoch": args.expected_epoch,
            }),
            args.json,
        )

    if args.daemon_command == "dispatch-poll":
        return _emit_control(send_control(op="dispatch/poll", args={}), args.json)

    if args.daemon_command == "orchestrate":
        return _emit_control(send_control(op="orchestrate", args={"task": args.task, "scope": args.scope}), args.json)

    if args.daemon_command == "session":
        session_command = getattr(args, "session_command", None)
        if session_command == "capabilities":
            return _emit_control(
                send_control(op="session/capabilities", args={"refresh": bool(getattr(args, "refresh", False))}),
                args.json,
            )
        if session_command == "start":
            control_args: dict = {"engine": args.engine, "prompt": args.prompt}
            if getattr(args, "model", None):
                control_args["model"] = args.model
            # profile: pack the mode/auth/effort flags into the profile object the supervisor validates.
            profile: dict = {}
            if getattr(args, "permission_mode", None):
                profile["permission_mode"] = args.permission_mode
            if getattr(args, "auth_mode", None):
                profile["auth_mode"] = args.auth_mode
            if getattr(args, "reasoning_effort", None):
                profile["reasoning_effort"] = args.reasoning_effort
            if profile:
                control_args["profile"] = profile
            if getattr(args, "full_opt_in", False):
                control_args["full_opt_in"] = True
            if getattr(args, "max_turns", None) is not None:
                control_args["max_turns"] = args.max_turns
            if getattr(args, "approval_timeout", None) is not None:
                control_args["approval_timeout"] = args.approval_timeout
            if getattr(args, "workspace_root", None) is not None:
                control_args["workspace_root"] = args.workspace_root
            return _emit_control(send_control(op="session/start", args=control_args), args.json)
        if session_command == "events":
            control_args = {"agent_run_id": args.run_id, "since": args.since, "wait": args.wait}
            if getattr(args, "limit", None) is not None:
                control_args["limit"] = args.limit
            # Client timeout must exceed the 25s server long-poll cap (see _SESSION_EVENTS_TIMEOUT).
            return _emit_control(
                send_control(op="session/events", args=control_args, timeout=_SESSION_EVENTS_TIMEOUT), args.json
            )
        if session_command == "turn":
            return _emit_control(
                send_control(op="session/turn", args={"agent_run_id": args.run_id, "prompt": args.prompt}),
                args.json,
            )
        if session_command == "close":
            return _emit_control(
                send_control(op="session/close", args={"agent_run_id": args.run_id}),
                args.json,
            )
        if session_command == "list":
            control_args = {}
            if getattr(args, "controller", None):
                control_args["controller"] = args.controller
            if getattr(args, "limit", None) is not None:
                control_args["limit"] = args.limit
            return _emit_control(send_control(op="session/list", args=control_args), args.json)
        if session_command == "steer":
            return _emit_control(
                send_control(op="session/steer", args={"agent_run_id": args.run_id, "instruction": args.instruction}),
                args.json,
            )
        if session_command == "interrupt":
            return _emit_control(send_control(op="session/interrupt", args={"agent_run_id": args.run_id}), args.json)
        if session_command == "kill":
            return _emit_control(send_control(op="session/kill", args={"agent_run_id": args.run_id}), args.json)
        return emit_error_warned(
            {"status": "DENIED", "code": "DENIED_SESSION_COMMAND_INVALID", "exit_code": 2}, as_json=args.json,
        )

    # --parent-watch is False (absent), True (bare flag), or a string OWNER_PID. Split it into the
    # boolean mode flag and an optional owning pid the parent-death watch tracks (invalid pids degrade to
    # the bare-flag construction-time-parent behavior rather than failing the launch).
    parent_watch_value = getattr(args, "parent_watch", False)
    owner_pid: int | None = None
    if isinstance(parent_watch_value, str):
        try:
            candidate = int(parent_watch_value)
        except ValueError:
            candidate = 0
        owner_pid = candidate if candidate > 0 else None
    payload = run_daemon(
        exit_after_boot=getattr(args, "exit_after_boot", False),
        workspace_root=Path(args.workspace_root) if getattr(args, "workspace_root", None) else None,
        parent_watch=bool(parent_watch_value),
        owner_pid=owner_pid,
    )
    exit_code = _emit_control(payload, args.json)
    # A --parent-watch engine that quiesced via the parent-pid poll (not stdin-EOF)
    # still has its stdin-watch daemon thread parked inside a blocking read; normal interpreter finalization
    # then deadlocks on that stdin buffer lock (a fatal _enter_buffered_busy at shutdown), corrupting the
    # exit code. After the payload is emitted, flush and hard-exit so the parked reader cannot wedge the
    # clean exit. Only the long-running parent-watch engine takes this path; every other subcommand returns
    # normally. exit_after_boot never runs the watch thread, so it is excluded.
    if getattr(args, "parent_watch", False) and not getattr(args, "exit_after_boot", False):
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except Exception:  # noqa: BLE001 (a flush failure must not block the escape hatch)
                pass
        os._exit(exit_code)
    return exit_code


def _emit_control(payload: dict, as_json: bool) -> int:
    """Emit a loopback control response: a DENIED payload exits non-zero (its exit_code or 1), an
    OK/not-running payload exits 0."""
    if payload.get("status") == "DENIED":
        return emit_error_warned(payload, as_json=as_json)
    return emit_warned(payload, as_json=as_json)
