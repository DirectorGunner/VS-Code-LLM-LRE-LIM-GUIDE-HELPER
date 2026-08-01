#!/usr/bin/env python3
r"""Passive Claude hook capture and the two existing synchronous policy gates.

Every supported hook invocation commits its exact bounded stdin and a deterministic visibility-gap
occurrence through the daemon's direct Turso capture/record protocol before this shim can exit
successfully. The hook transport is shared by Claude CLI and Claude Code Extension, so captured rows
remain deliberately unattributed to either surface and never claim transient or hidden reasoning.

Only UserPromptSubmit and PreToolUse ask the daemon for a policy decision. All other supported events
are record-only and emit no provider control output. Setup, FileChanged, and WorktreeCreate are not
registered because a generic observer would change their semantics or cannot safely match their scope.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MAX_STDIN_BYTES = 32 * 1024 * 1024
MAX_DISPLAY_TEXT_BYTES = 64 * 1024
MAX_DECISION_REQUEST_BYTES = 512 * 1024

class ProviderCaptureUnavailable(RuntimeError):
    """The exact occurrence and its visibility gap were not both committed."""

class DaemonUnreachable(RuntimeError):
    """The capture is durable, but no usable policy decision was returned."""

class DecisionPayloadUnavailable(RuntimeError):
    """The bounded policy projection cannot safely represent the decision input."""

class HookInputOversize(ValueError):
    """The exact storable prefix of an over-limit hook invocation."""

    def __init__(self, prefix: bytes) -> None:
        super().__init__("hook payload exceeds 32 MiB")
        self.prefix = prefix

def _log(message: str) -> None:
    print(f"[claude_hook_shim] {message}", file=sys.stderr, flush=True)
def _read_stdin_bytes() -> bytes:
    stream = getattr(sys.stdin, "buffer", sys.stdin)
    raw_value = stream.read(MAX_STDIN_BYTES + 1)
    raw = raw_value.encode("utf-8") if isinstance(raw_value, str) else bytes(raw_value)
    if len(raw) > MAX_STDIN_BYTES:
        raise HookInputOversize(raw[:MAX_STDIN_BYTES])
    return raw
def _read_stdin_payload() -> tuple[dict[str, Any], bytes]:
    """Return parsed hook JSON plus the exact bytes; empty input retains the legacy empty-object shape."""

    raw = _read_stdin_bytes()
    if not raw.strip():
        return {}, raw
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("hook payload must be one JSON object")
    return payload, raw
def _read_stdin_json() -> dict[str, Any]:
    payload, _raw = _read_stdin_payload()
    return payload
def _identity_bytes(value: Any, raw: bytes) -> bytes:
    if value is None:
        return raw
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
def _safe_identifier(
    value: Any,
    field: str,
    raw: bytes,
    *,
    optional: bool = False,
) -> str | None:
    if value is None and optional:
        return None
    if isinstance(value, str) and value and value == value.strip() and "\x00" not in value \
            and len(value.encode("utf-8")) <= 512:
        return value
    digest = hashlib.sha256(field.encode("ascii") + b"\0" + _identity_bytes(value, raw)).hexdigest()
    return f"claude-hook-{field}-sha256-{digest}"
def _display_text(event: str, payload: Mapping[str, Any]) -> str:
    candidates: dict[str, Any] = {
        "SessionStart": "Claude session started",
        "UserPromptSubmit": payload.get("prompt"),
        "UserPromptExpansion": payload.get("prompt") or payload.get("command_name"),
        "PreToolUse": payload.get("tool_name"),
        "PermissionRequest": payload.get("tool_name"),
        "PermissionDenied": payload.get("tool_name"),
        "PostToolUse": payload.get("tool_name"),
        "PostToolUseFailure": payload.get("error") or payload.get("tool_name"),
        "PostToolBatch": "Claude tool batch completed",
        "Notification": payload.get("message"),
        "SubagentStart": payload.get("agent_type"),
        "SubagentStop": payload.get("last_assistant_message") or payload.get("agent_type"),
        "TaskCreated": payload.get("subject") or payload.get("task_id"),
        "TaskCompleted": payload.get("subject") or payload.get("task_id"),
        "Stop": payload.get("last_assistant_message"),
        "StopFailure": payload.get("last_assistant_message") or payload.get("error"),
        "TeammateIdle": payload.get("teammate_name") or payload.get("teammate_id"),
        "InstructionsLoaded": payload.get("file_path") or payload.get("load_reason"),
        "ConfigChange": payload.get("source"),
        "CwdChanged": payload.get("new_cwd"),
        "PreCompact": "Claude conversation compaction started",
        "PostCompact": payload.get("compact_summary") or "Claude conversation compaction completed",
        "Elicitation": payload.get("message") or payload.get("server_name"),
        "ElicitationResult": payload.get("action"),
        "SessionEnd": payload.get("reason") or "Claude session ended",
        "WorktreeRemove": payload.get("worktree_path"),
    }
    value = candidates.get(event)
    if not isinstance(value, str) or not value \
            or len(value.encode("utf-8")) > MAX_DISPLAY_TEXT_BYTES:
        return f"Claude {event}"
    return value
def _capture_event(event: str, payload: Mapping[str, Any], raw: bytes, ingress_event_id: str) -> dict[str, Any]:
    from kaizen_components.orchestration import hooked

    vendor_session_id = _safe_identifier(payload.get("session_id"), "session", raw)
    capture: dict[str, Any] = {
        "type": "provider-event-v1",
        "ingress_event_id": ingress_event_id,
        "provider": "claude",
        "transport_id": "claude-hook",
        "vendor_session_root_id": vendor_session_id,
        "capture_kind": hooked.OBSERVE_CAPTURE_KINDS[event],
        "visibility": "displayed_to_user",
        "display_text": _display_text(event, payload),
    }
    turn_value = next(
        (
            payload.get(field)
            for field in ("turn_id", "tool_use_id", "agent_id", "task_id", "teammate_id")
            if payload.get(field) is not None
        ),
        None,
    )
    turn_id = _safe_identifier(turn_value, "turn", raw, optional=True)
    if turn_id is not None:
        capture["vendor_turn_id"] = turn_id
    return capture
def _gap_event(
    occurrence: Mapping[str, Any],
    ingress_event_id: str,
) -> tuple[dict[str, Any], bytes]:
    gap_ingress = f"{ingress_event_id}:gap-after"
    gap_text = (
        "Claude hooks expose partial lifecycle payloads only; CLI-versus-extension attribution and "
        "transient or hidden reasoning are not observable."
    )
    event: dict[str, Any] = {
        "type": "provider-event-v1",
        "ingress_event_id": gap_ingress,
        "provider": "claude",
        "transport_id": "claude-hook",
        "vendor_session_root_id": occurrence["vendor_session_root_id"],
        "capture_kind": "gap",
        "visibility": "capture_gap",
        "display_text": gap_text,
    }
    if occurrence.get("vendor_turn_id") is not None:
        event["vendor_turn_id"] = occurrence["vendor_turn_id"]
    payload = json.dumps(
        {
            "type": "capture_gap",
            "after_ingress_event_id": ingress_event_id,
            "reason": "claude_hook_partial_shared_unattributed",
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return event, payload
def _oversize_capture_events(
    raw: bytes,
    ingress_event_id: str,
) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    payload_sha256 = hashlib.sha256(raw).hexdigest()
    error_identity = hashlib.sha256(
        f"claude\0payload_limit_exceeded\0{payload_sha256}".encode("ascii")
    ).hexdigest()
    occurrence = {
        "type": "provider-event-v1",
        "ingress_event_id": ingress_event_id,
        "provider": "claude",
        "transport_id": "claude-hook",
        "vendor_session_root_id": f"claude-hook-error-sha256-{error_identity}",
        "capture_kind": "error",
        "visibility": "displayed_to_user",
        "display_text": f"Claude hook input exceeded the storage bound; retained prefix sha256 {payload_sha256}.",
    }
    gap = {
        "type": "provider-event-v1",
        "ingress_event_id": f"{ingress_event_id}:gap-after",
        "provider": "claude",
        "transport_id": "claude-hook",
        "vendor_session_root_id": occurrence["vendor_session_root_id"],
        "capture_kind": "gap",
        "visibility": "capture_gap",
        "display_text": f"Claude hook input exceeded the storage bound; only the exact {len(raw)}-byte prefix was retained.",
    }
    gap_raw = json.dumps(
        {
            "type": "capture_gap",
            "after_ingress_event_id": ingress_event_id,
            "reason": "claude_hook_input_truncated",
            "failure_reason": "payload_limit_exceeded",
            "retained_payload_bytes": len(raw),
            "retained_payload_sha256": payload_sha256,
            "truncated": True,
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return occurrence, gap, gap_raw
def _commit_provider_pair(
    occurrence: Mapping[str, Any],
    occurrence_raw: bytes,
    gap: Mapping[str, Any],
    gap_raw: bytes,
    *,
    pair_id: str,
    timeout: float,
) -> dict[str, Any]:
    from kaizen_components.orchestration.provider_io_protocol import provider_capture_pair_frames
    from kaizen_components.orchestration.supervisor import send_control

    frames = provider_capture_pair_frames(
        occurrence,
        occurrence_raw,
        gap,
        gap_raw,
        pair_id,
    )
    final: dict[str, Any] | None = None
    for index, frame in enumerate(frames):
        response = send_control(op="capture/record-pair", args=frame, timeout=timeout)
        if response.get("running") is False:
            raise ProviderCaptureUnavailable("daemon not running")
        if response.get("status") == "OK":
            final = response
            break
        next_frame = frames[index + 1] if index + 1 < len(frames) else None
        if next_frame is None or response.get("status") != "CONTINUE" \
                or response.get("next_member") != next_frame["member"] \
                or response.get("next_index") != next_frame["chunk"]["index"]:
            raise ProviderCaptureUnavailable(str(response.get("code") or "provider chunk rejected"))
    occurrence_ack = (final or {}).get("occurrence")
    gap_ack = (final or {}).get("gap")
    if final is None or final.get("status") != "OK" \
            or final.get("type") != "provider_io_pair_ack" \
            or final.get("pair_id") != pair_id \
            or not isinstance(occurrence_ack, Mapping) \
            or not isinstance(gap_ack, Mapping) \
            or occurrence_ack.get("payload_sha256") != hashlib.sha256(occurrence_raw).hexdigest() \
            or occurrence_ack.get("payload_bytes") != len(occurrence_raw) \
            or gap_ack.get("payload_sha256") != hashlib.sha256(gap_raw).hexdigest() \
            or gap_ack.get("payload_bytes") != len(gap_raw) \
            or occurrence_ack.get("session_id") != gap_ack.get("session_id") \
            or occurrence_ack.get("agent_run_id") != gap_ack.get("agent_run_id"):
        raise ProviderCaptureUnavailable(str((final or {}).get("code") or "provider capture not committed"))
    return final
def _commit_oversize_capture(raw: bytes, *, timeout: float) -> dict[str, Any]:
    invocation_id = f"claude-hook-{uuid.uuid4()}"
    occurrence_ingress = f"{invocation_id}:error"
    occurrence, gap, gap_raw = _oversize_capture_events(raw, occurrence_ingress)
    pair_ack = _commit_provider_pair(
        occurrence,
        raw,
        gap,
        gap_raw,
        pair_id=invocation_id,
        timeout=timeout,
    )
    occurrence_ack = pair_ack["occurrence"]
    gap_ack = pair_ack["gap"]
    return {
        "type": "provider_hook_error_capture_attestation_v1",
        "provider": "claude",
        "transport_id": "claude-hook",
        "failure_reason": "payload_limit_exceeded",
        "retained_payload_sha256": hashlib.sha256(raw).hexdigest(),
        "retained_payload_bytes": len(raw),
        "truncated": True,
        "occurrence_ingress_event_id": occurrence["ingress_event_id"],
        "occurrence_provider_io_id": occurrence_ack["provider_io_id"],
        "gap_ingress_event_id": gap["ingress_event_id"],
        "gap_provider_io_id": gap_ack["provider_io_id"],
        "session_id": occurrence_ack["session_id"],
        "agent_run_id": occurrence_ack["agent_run_id"],
    }
def _commit_hook_capture(
    event: str,
    payload: Mapping[str, Any],
    raw: bytes,
    *,
    timeout: float,
) -> dict[str, Any]:
    ingress = f"claude-hook-{uuid.uuid4()}"
    occurrence = _capture_event(event, payload, raw, ingress)
    gap, gap_raw = _gap_event(occurrence, ingress)
    pair_ack = _commit_provider_pair(
        occurrence,
        raw,
        gap,
        gap_raw,
        pair_id=ingress,
        timeout=timeout,
    )
    occurrence_ack = pair_ack["occurrence"]
    gap_ack = pair_ack["gap"]
    return {
        "type": "provider_hook_capture_attestation_v1",
        "provider": "claude",
        "transport_id": "claude-hook",
        "hook_event_name": event,
        "vendor_session_root_id": occurrence["vendor_session_root_id"],
        "occurrence_ingress_event_id": occurrence["ingress_event_id"],
        "occurrence_provider_io_id": occurrence_ack["provider_io_id"],
        "gap_ingress_event_id": gap["ingress_event_id"],
        "gap_provider_io_id": gap_ack["provider_io_id"],
        "session_id": occurrence_ack["session_id"],
        "agent_run_id": occurrence_ack["agent_run_id"],
    }
def _small_hook_payload(
    event: str,
    payload: Mapping[str, Any],
    capture: Mapping[str, Any],
    *,
    decision: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "hook_event_name": event,
        "session_id": capture["vendor_session_root_id"],
    }
    fields = (
        ("prompt", "cwd", "permission_mode", "epoch")
        if event == "UserPromptSubmit"
        else ("tool_name", "tool_input", "tool_use_id", "cwd", "permission_mode", "epoch")
        if event == "PreToolUse"
        else ("source", "model", "reason")
    )
    for field in fields:
        if field in payload:
            result[field] = payload[field]
    if decision:
        if event == "UserPromptSubmit" and not isinstance(result.get("prompt"), str):
            raise DecisionPayloadUnavailable("UserPromptSubmit prompt is not text")
        if event == "PreToolUse" and (
            not isinstance(result.get("tool_name"), str)
            or not isinstance(result.get("tool_input"), Mapping)
        ):
            raise DecisionPayloadUnavailable("PreToolUse tool identity is invalid")
        encoded = json.dumps(result, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_DECISION_REQUEST_BYTES:
            raise DecisionPayloadUnavailable("policy projection exceeds 512 KiB")
    return result
def _daemon_decide(
    hook_event_name: str,
    payload: dict[str, Any],
    *,
    timeout: float,
    capture: Mapping[str, Any],
) -> dict[str, Any]:
    from kaizen_components.orchestration.supervisor import send_control

    response = send_control(
        op="hooks/decide",
        args={
            "hook_event_name": hook_event_name,
            "payload": payload,
            "capture_attestation": dict(capture),
        },
        timeout=timeout,
    )
    if response.get("running") is False:
        raise DaemonUnreachable("daemon not running after committed capture")
    if response.get("capture_recorded") is not True:
        raise ProviderCaptureUnavailable(str(response.get("code") or "capture attestation rejected"))
    if response.get("status") != "OK":
        raise DaemonUnreachable(str(response.get("code") or "DENIED_HOOK_DECISION"))
    return response
def _daemon_record(
    hook_event_name: str,
    payload: dict[str, Any],
    *,
    timeout: float,
    capture: Mapping[str, Any],
) -> dict[str, Any]:
    from kaizen_components.orchestration.supervisor import send_control

    response = send_control(
        op="hooks/record",
        args={
            "hook_event_name": hook_event_name,
            "payload": payload,
            "capture_attestation": dict(capture),
        },
        timeout=timeout,
    )
    if response.get("running") is False or response.get("status") != "OK" \
            or response.get("recorded") is not True:
        raise ProviderCaptureUnavailable(str(response.get("code") or "capture attestation unavailable"))
    return response

def _outcome_from_response(hook_event_name: str, response: dict[str, Any], *, strict: bool):
    from kaizen_components.orchestration import hooked, policy

    if hook_event_name == hooked.USER_PROMPT_SUBMIT:
        return hooked.userpromptsubmit_output(
            block=bool(response.get("block")),
            reason=str(response.get("reason") or ""),
            strict=strict,
        )
    decision = policy.Decision(
        result=str(response.get("result") or policy.ASK),
        reason=str(response.get("reason") or ""),
        dedupe_key=str(response.get("dedupe_key") or ""),
        rule_id=response.get("rule_id"),
        invariant_id=response.get("invariant_id"),
    )
    return hooked.pretooluse_output(decision, strict=strict)
def _unreachable_outcome(hooked_mod, event: str, *, strict: bool, reason: str):
    return hooked_mod.fail_closed_output(event, reason=reason) if strict else hooked_mod.passthrough_output(event)
def run(mode: str, event: str, *, timeout: float = 5.0) -> int:
    """Capture first, then passively record or obtain one of the two supported policy decisions."""

    try:
        from kaizen_components.orchestration import hooked
    except Exception as error:  # noqa: BLE001
        return _emergency_fail_closed(event, f"shim import error: {type(error).__name__}: {error}")
    if mode not in hooked.MODES:
        return _emergency_fail_closed(event, f"invalid hook mode: {mode!r}")
    if event not in hooked.HOOK_EVENTS:
        return _emergency_fail_closed(event, f"unsupported hook event: {event!r}")
    strict = mode == hooked.MODE_STRICT
    record_only = event in hooked.RECORD_ONLY_EVENTS
    try:
        raw = _read_stdin_bytes()
    except HookInputOversize as error:
        try:
            _commit_oversize_capture(error.prefix, timeout=timeout)
        except Exception as capture_error:  # noqa: BLE001
            _log(f"oversize capture error (not acknowledged): {type(capture_error).__name__}: {capture_error}")
        _log("stdin read error: hook payload exceeds 32 MiB")
        return 2 if record_only else _render(
            hooked,
            _unreachable_outcome(hooked, event, strict=True, reason="unreadable hook payload"),
        )
    except Exception as error:  # noqa: BLE001
        _log(f"stdin read error: {error}")
        return 2 if record_only else _render(
            hooked,
            _unreachable_outcome(hooked, event, strict=True, reason="unreadable hook payload"),
        )
    try:
        parsed = json.loads(raw) if raw.strip() else {}
        if not isinstance(parsed, dict):
            raise ValueError("hook payload must be one JSON object")
        parse_error: Exception | None = None
    except Exception as error:  # noqa: BLE001
        parsed = {}
        parse_error = error
    try:
        capture = _commit_hook_capture(event, parsed, raw, timeout=timeout)
    except Exception as error:  # noqa: BLE001
        _log(f"capture error (not acknowledged): {type(error).__name__}: {error}")
        return 2 if record_only else _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=True,
                reason=f"provider capture unavailable: {type(error).__name__}",
            ),
        )
    if parse_error is not None:
        _log(f"stdin parse error after exact capture: {parse_error}")
        return 2 if record_only else _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=strict,
                reason="hook payload was captured but cannot be evaluated",
            ),
        )
    try:
        small = _small_hook_payload(event, parsed, capture, decision=not record_only)
    except DecisionPayloadUnavailable as error:
        _log(f"decision projection unavailable after exact capture: {error}")
        return _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=strict,
                reason="hook payload was captured but cannot be evaluated",
            ),
        )
    if record_only:
        try:
            _daemon_record(event, small, timeout=timeout, capture=capture)
        except Exception as error:  # noqa: BLE001
            _log(f"record attestation error: {type(error).__name__}: {error}")
            return 2
        return 0
    try:
        response = _daemon_decide(event, small, timeout=timeout, capture=capture)
    except ProviderCaptureUnavailable as error:
        _log(f"capture attestation unavailable ({error}); blocking")
        return _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=True,
                reason=f"provider capture unavailable: {error}",
            ),
        )
    except DaemonUnreachable as error:
        _log(f"policy unavailable after committed capture ({error})")
        return _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=strict,
                reason=f"policy daemon unavailable: {error}",
            ),
        )
    except Exception as error:  # noqa: BLE001
        _log(f"decide error: {type(error).__name__}: {error}")
        return _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=strict,
                reason=f"governor error: {type(error).__name__}",
            ),
        )
    try:
        return _render(hooked, _outcome_from_response(event, response, strict=strict))
    except Exception as error:  # noqa: BLE001
        _log(f"render error: {type(error).__name__}: {error}")
        return _render(
            hooked,
            _unreachable_outcome(
                hooked,
                event,
                strict=strict,
                reason=f"render error: {type(error).__name__}",
            ),
        )
def _render(hooked_mod, outcome) -> int:
    text = hooked_mod.render(outcome)
    if text:
        sys.stdout.write(text)
        sys.stdout.flush()
    return outcome.exit_code
def _emergency_fail_closed(event: str, message: str) -> int:
    _log(message)
    if event not in {"PreToolUse", "UserPromptSubmit"}:
        return 2
    if event == "UserPromptSubmit":
        body = {"decision": "block", "reason": "policy governor unavailable (fail-closed)"}
    else:
        body = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "policy governor unavailable (fail-closed)",
            }
        }
    sys.stdout.write(json.dumps(body, ensure_ascii=True))
    sys.stdout.flush()
    return 2
def main(argv: list[str] | None = None) -> int:
    from kaizen_components.orchestration import hooked

    parser = argparse.ArgumentParser(
        prog="claude_hook_shim.py",
        description="Capture shared Claude lifecycle hooks and govern the two documented policy gates.",
    )
    parser.add_argument("--mode", default="hooked-strict", choices=list(hooked.MODES))
    parser.add_argument("--event", required=True, choices=list(hooked.HOOK_EVENTS))
    parser.add_argument("--timeout", type=float, default=5.0, help="per-loopback-request timeout seconds")
    args = parser.parse_args(argv)
    return run(args.mode, args.event, timeout=args.timeout)

__all__ = ["main", "run"]

if __name__ == "__main__":
    raise SystemExit(main())
