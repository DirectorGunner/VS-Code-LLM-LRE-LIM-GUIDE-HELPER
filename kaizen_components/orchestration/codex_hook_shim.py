#!/usr/bin/env python3
"""Neutral Codex lifecycle capture plus session-scoped PreToolUse defense in depth.

Project Observe hooks commit exact bounded stdin and an explicit visibility gap through the daemon's direct Turso capture plane before reporting success. The adapter-injected policy command remains separate: it uses an opaque gate bound to the active immutable policy snapshot and cannot replace Codex's sandbox or native approval channel.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration.child_environment import VENDOR_CREDENTIAL_ENV  # noqa: E402

# The credential-boundary check at ``run`` stays an EXACT-name presence assertion, not the full
# classifier: this shim runs behind ``vendor_env_scrub``, and asserting the absence of every
# secret-classed name would fail closed in any environment that merely holds an unrelated token.
_SENSITIVE_ENV = VENDOR_CREDENTIAL_ENV
MAX_STDIN_BYTES = 32 * 1024 * 1024
MAX_DISPLAY_TEXT_BYTES = 64 * 1024
# The exact fields a post-action attestation forwards. Everything else in a PostToolUse payload --
# transcript paths, tool output, reasoning -- is deliberately dropped: the daemon classifies the
# executed action's identity and targets, and nothing else is evidence (ARC-065).
ATTEST_PAYLOAD_FIELDS = ("tool_name", "tool_input", "tool_use_id", "session_id", "cwd")
MAX_ATTEST_PAYLOAD_BYTES = 64 * 1024
OBSERVE_CAPTURE_KINDS = {
    "SessionStart": "session_start",
    "UserPromptSubmit": "user_prompt",
    "PreToolUse": "action_start",
    "PermissionRequest": "approval_request",
    "PostToolUse": "action_result",
    "PreCompact": "status",
    "PostCompact": "status",
    "SubagentStart": "action_start",
    "SubagentStop": "action_result",
    "Stop": "assistant_final",
}


class ProviderCaptureUnavailable(RuntimeError):
    """The exact occurrence and deterministic visibility gap were not committed."""


class HookInputInvalid(ValueError):
    """Bounded hook bytes that must be durably recorded before intake fails."""

    def __init__(self, reason: str, raw: bytes, *, truncated: bool = False) -> None:
        super().__init__(
            "hook payload exceeds 32 MiB"
            if truncated
            else f"hook payload is invalid: {reason}"
        )
        self.reason = reason
        self.raw = raw
        self.truncated = truncated


def _log(message: str) -> None:
    print(f"[codex_hook_shim] {message}", file=sys.stderr, flush=True)


def _deny(reason: str) -> tuple[dict[str, Any], int]:
    """Builds the canonical fail-closed PreToolUse deny body + exit-code-2 tuple (the single shape used by every failure path)."""
    return ({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }, 2)


def _send(gate_id: str, profile_hash: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    from kaizen_components.orchestration.supervisor import send_control

    return send_control(
        op="session/policy-check",
        args={"gate_id": gate_id, "profile_hash": profile_hash, "payload": payload},
        timeout=timeout,
    )


def _send_attest(gate_id: str, profile_hash: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    """Deliver post-action evidence on its OWN op, never on the decision op.

    A distinct op keeps a post-hook fault from ever rendering as a permission decision: the pre-gate's
    fail-closed handler and this evidence handler share transport and nothing else."""
    from kaizen_components.orchestration.supervisor import send_control

    return send_control(
        op="session/policy-attest",
        args={"gate_id": gate_id, "profile_hash": profile_hash, "payload": payload},
        timeout=timeout,
    )


def _authenticated_payload(gate_id: str, profile_hash: str, read_payload: Callable[[], Any]) -> dict[str, Any]:
    """The preamble both governed modes share: credential boundary, then a usable identity + payload."""
    if any(name in os.environ for name in _SENSITIVE_ENV):
        raise RuntimeError("credential boundary unavailable")
    payload = read_payload()
    if not gate_id or not profile_hash or not isinstance(payload, dict):
        raise ValueError("invalid hook identity or payload")
    return payload


def bounded_attest_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Project one PostToolUse payload onto the bounded attestation fields.

    Bounded twice: by field set, and by serialized size -- an oversized ``tool_input`` is dropped
    rather than forwarded, which the daemon then classifies as a mismatch instead of accepting an
    unbounded frame."""
    bounded = {
        field: payload.get(field)
        for field in ATTEST_PAYLOAD_FIELDS
        if payload.get(field) is not None
    }
    encoded = json.dumps(bounded, ensure_ascii=True, sort_keys=True, default=str)
    if len(encoded.encode("utf-8")) > MAX_ATTEST_PAYLOAD_BYTES:
        bounded.pop("tool_input", None)
        bounded["payload_overflow"] = True
    return bounded


def _read_observe_payload() -> tuple[dict[str, Any], bytes]:
    """Read one exact bounded Codex hook occurrence without consulting its transcript path."""

    stream = getattr(sys.stdin, "buffer", sys.stdin)
    value = stream.read(MAX_STDIN_BYTES + 1)
    raw = value.encode("utf-8") if isinstance(value, str) else bytes(value)
    if len(raw) > MAX_STDIN_BYTES:
        raise HookInputInvalid("payload_limit_exceeded", raw[:MAX_STDIN_BYTES], truncated=True)
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HookInputInvalid("malformed_json", raw) from error
    if not isinstance(payload, dict):
        raise HookInputInvalid("non_object_json", raw)
    return payload, raw


def _identity_bytes(value: Any, raw: bytes) -> bytes:
    if value is None:
        return raw
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _safe_identifier(value: Any, field: str, raw: bytes, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if isinstance(value, str) and value and value == value.strip() and "\x00" not in value \
            and len(value.encode("utf-8")) <= 512:
        return value
    digest = hashlib.sha256(field.encode("ascii") + b"\0" + _identity_bytes(value, raw)).hexdigest()
    return f"codex-hook-{field}-sha256-{digest}"


def _display_text(event: str, payload: Mapping[str, Any]) -> str:
    value: Any = {
        "SessionStart": "Codex session started",
        "UserPromptSubmit": payload.get("prompt"),
        "PreToolUse": payload.get("tool_name"),
        "PermissionRequest": payload.get("tool_name"),
        "PostToolUse": payload.get("tool_name"),
        "PreCompact": "Codex conversation compaction started",
        "PostCompact": payload.get("compact_summary") or "Codex conversation compaction completed",
        "SubagentStart": payload.get("agent_type"),
        "SubagentStop": payload.get("last_assistant_message") or payload.get("agent_type"),
        "Stop": payload.get("last_assistant_message"),
    }.get(event)
    if not isinstance(value, str) or not value \
            or len(value.encode("utf-8")) > MAX_DISPLAY_TEXT_BYTES:
        return f"Codex {event}"
    return value


def _capture_event(
    event: str,
    payload: Mapping[str, Any],
    raw: bytes,
    ingress_event_id: str,
) -> dict[str, Any]:
    capture: dict[str, Any] = {
        "type": "provider-event-v1",
        "ingress_event_id": ingress_event_id,
        "provider": "codex",
        "transport_id": "codex-hook",
        "vendor_session_root_id": _safe_identifier(payload.get("session_id"), "session", raw),
        "capture_kind": OBSERVE_CAPTURE_KINDS[event],
        "visibility": "displayed_to_user",
        "display_text": _display_text(event, payload),
    }
    turn_value = next(
        (
            payload.get(field)
            for field in ("turn_id", "tool_use_id", "agent_id")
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
    occurrence_ingress_event_id: str,
) -> tuple[dict[str, Any], bytes]:
    event: dict[str, Any] = {
        "type": "provider-event-v1",
        "ingress_event_id": f"{occurrence_ingress_event_id}:gap-after",
        "provider": "codex",
        "transport_id": "codex-hook",
        "vendor_session_root_id": occurrence["vendor_session_root_id"],
        "capture_kind": "gap",
        "visibility": "capture_gap",
        "display_text": (
            "Codex hooks expose partial lifecycle payloads only; project trust and execution, "
            "transient UI or reasoning, and CLI-versus-IDE attribution are not observable."
        ),
    }
    if occurrence.get("vendor_turn_id") is not None:
        event["vendor_turn_id"] = occurrence["vendor_turn_id"]
    raw = json.dumps(
        {
            "type": "capture_gap",
            "after_ingress_event_id": occurrence_ingress_event_id,
            "reason": "codex_hook_lifecycle_visibility_boundary",
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return event, raw


def _error_capture_events(
    reason: str,
    raw: bytes,
    ingress_event_id: str,
    *,
    truncated: bool,
) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    payload_sha256 = hashlib.sha256(raw).hexdigest()
    error_identity = hashlib.sha256(
        f"codex\0{reason}\0{payload_sha256}".encode("ascii")
    ).hexdigest()
    occurrence = {
        "type": "provider-event-v1",
        "ingress_event_id": ingress_event_id,
        "provider": "codex",
        "transport_id": "codex-hook",
        "vendor_session_root_id": f"codex-hook-error-sha256-{error_identity}",
        "capture_kind": "error",
        "visibility": "displayed_to_user",
        "display_text": (
            f"Codex hook input exceeded the storage bound; retained prefix sha256 {payload_sha256}."
            if truncated
            else f"Codex hook input could not be interpreted ({reason}); payload sha256 {payload_sha256}."
        ),
    }
    gap = {
        "type": "provider-event-v1",
        "ingress_event_id": f"{ingress_event_id}:gap-after",
        "provider": "codex",
        "transport_id": "codex-hook",
        "vendor_session_root_id": occurrence["vendor_session_root_id"],
        "capture_kind": "gap",
        "visibility": "capture_gap",
        "display_text": (
            f"Codex hook input exceeded the storage bound; only the exact {len(raw)}-byte prefix was retained."
            if truncated
            else "Codex hook input was retained exactly, but its lifecycle event could not be interpreted."
        ),
    }
    gap_raw = json.dumps(
        {
            "type": "capture_gap",
            "after_ingress_event_id": ingress_event_id,
            "reason": "codex_hook_input_truncated" if truncated else "codex_hook_input_invalid",
            "failure_reason": reason,
            "retained_payload_bytes": len(raw),
            "retained_payload_sha256": payload_sha256,
            "truncated": truncated,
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


def _commit_error_capture(
    reason: str,
    raw: bytes,
    *,
    truncated: bool,
    timeout: float,
) -> dict[str, Any]:
    invocation_id = f"codex-hook-{uuid.uuid4().hex}"
    occurrence_ingress = f"{invocation_id}:error"
    occurrence, gap, gap_raw = _error_capture_events(
        reason,
        raw,
        occurrence_ingress,
        truncated=truncated,
    )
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
        "provider": "codex",
        "transport_id": "codex-hook",
        "failure_reason": reason,
        "retained_payload_sha256": hashlib.sha256(raw).hexdigest(),
        "retained_payload_bytes": len(raw),
        "truncated": truncated,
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
    timeout: float,
) -> dict[str, Any]:
    invocation_id = f"codex-hook-{uuid.uuid4().hex}"
    occurrence_ingress = f"{invocation_id}:occurrence"
    occurrence = _capture_event(event, payload, raw, occurrence_ingress)
    gap, gap_raw = _gap_event(occurrence, occurrence_ingress)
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
        "type": "provider_hook_capture_attestation_v1",
        "provider": "codex",
        "transport_id": "codex-hook",
        "hook_event_name": event,
        "vendor_session_root_id": occurrence["vendor_session_root_id"],
        "occurrence_ingress_event_id": occurrence["ingress_event_id"],
        "occurrence_provider_io_id": occurrence_ack["provider_io_id"],
        "gap_ingress_event_id": gap["ingress_event_id"],
        "gap_provider_io_id": gap_ack["provider_io_id"],
        "session_id": occurrence_ack["session_id"],
        "agent_run_id": occurrence_ack["agent_run_id"],
    }


def _send_observe(
    hook_event_name: str,
    payload: dict[str, Any],
    capture: Mapping[str, Any],
    timeout: float,
) -> dict[str, Any]:
    """Attest already-committed exact bytes without sending them through hooks/record."""

    from kaizen_components.orchestration.supervisor import send_control

    return send_control(
        op="hooks/record",
        args={
            "provider": "codex",
            "hook_event_name": hook_event_name,
            "payload": payload,
            "capture_attestation": dict(capture),
        },
        timeout=timeout,
    )


def run_observe(
    *,
    timeout: float = 10.0,
    read_payload: Callable[[], tuple[dict[str, Any], bytes]] | None = None,
    commit: Callable[[str, Mapping[str, Any], bytes, float], dict[str, Any]] | None = None,
    commit_error: Callable[..., dict[str, Any]] | None = None,
    send: Callable[[str, dict[str, Any], Mapping[str, Any], float], dict[str, Any]] | None = None,
) -> int:
    """Acknowledge a neutral lifecycle hook only after exact occurrence and gap commits."""

    read_payload = read_payload or _read_observe_payload
    commit = commit or _commit_hook_capture
    commit_error = commit_error or _commit_error_capture
    send = send or _send_observe
    try:
        try:
            payload, raw = read_payload()
        except HookInputInvalid as error:
            commit_error(error.reason, error.raw, truncated=error.truncated, timeout=timeout)
            raise
        hook_event_name = payload.get("hook_event_name")
        if not isinstance(hook_event_name, str) or hook_event_name not in OBSERVE_CAPTURE_KINDS:
            commit_error("unsupported_event", raw, truncated=False, timeout=timeout)
            raise HookInputInvalid("unsupported_event", raw)
        capture = commit(hook_event_name, payload, raw, timeout)
        small_payload = {
            "hook_event_name": hook_event_name,
            "session_id": capture["vendor_session_root_id"],
        }
        response = send(hook_event_name, small_payload, capture, timeout)
        if response.get("status") != "OK" or response.get("recorded") is not True \
                or response.get("capture_recorded") is not True \
                or response.get("gap_provider_io_id") != capture.get("gap_provider_io_id"):
            raise RuntimeError(str(response.get("code") or "provider capture not committed"))
        return 0
    except Exception as error:  # noqa: BLE001 -- a failed recording must be visible to Codex
        _log(f"Observe capture failure: {type(error).__name__}")
        return 1


def run(
    gate_id: str,
    profile_hash: str,
    *,
    timeout: float = 5.0,
    read_payload: Callable[[], Any] | None = None,
    send: Callable[[str, str, dict[str, Any], float], dict[str, Any]] | None = None,
    write: Callable[[str], Any] | None = None,
) -> int:
    """Execute one hook decision, including the credential-boundary check; injection points keep the fail-closed contract hermetically testable."""
    read_payload = read_payload or (lambda: json.loads(sys.stdin.buffer.read().decode("utf-8")))
    send = send or _send
    flush_stdout = write is None
    write = write or sys.stdout.write
    try:
        payload = _authenticated_payload(gate_id, profile_hash, read_payload)
        response = send(gate_id, profile_hash, payload, timeout)
        if response.get("status") != "OK":
            raise RuntimeError(str(response.get("code") or "policy gate unavailable"))
        raw_decision = response.get("result")
        decision = raw_decision if isinstance(raw_decision, str) else ""
        if decision not in ("allow", "ask", "deny"):
            raise ValueError("invalid daemon decision")
        # A synchronous Codex hook cannot safely park for Kaizen's C4 approval UI.
        # An ASK at this defense-in-depth layer therefore denies; the app-server's
        # native approval channel remains the only interactive approval path.
        if decision == "ask":
            decision = "deny"
            response = {**response, "reason": "interactive approval must use the native Codex approval channel"}
        body: dict[str, Any] = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
            }
        }
        reason = response.get("reason")
        if reason:
            body["hookSpecificOutput"]["permissionDecisionReason"] = str(reason)
        exit_code = 2 if decision == "deny" else 0
    except Exception as error:  # noqa: BLE001 -- a hook crash would fail open; always render a real deny
        _log(f"policy gate failure: {type(error).__name__}")
        body, exit_code = _deny("Kaizen session policy gate unavailable (fail-closed)")
    write(json.dumps(body, ensure_ascii=True))
    if flush_stdout:
        sys.stdout.flush()
    return exit_code


def run_attest(
    gate_id: str,
    profile_hash: str,
    *,
    timeout: float = 5.0,
    read_payload: Callable[[], Any] | None = None,
    send: Callable[[str, str, dict[str, Any], float], dict[str, Any]] | None = None,
    write: Callable[[str], Any] | None = None,
) -> int:
    """Record one bounded post-action attestation. EVIDENCE, never a decision.

    A post-hook has nothing to park on and nothing to refuse: the action already ran. So this mode
    emits no ``permissionDecision`` at all -- a rejected or unreachable attestation surfaces as a
    non-zero exit code, and the daemon's own record of the unattested mutation is what governs the
    NEXT one. Overloading ``run``'s deny body here would let an evidence fault masquerade as a policy
    decision, which is exactly the confusion a separate mode exists to prevent."""
    read_payload = read_payload or (lambda: json.loads(sys.stdin.buffer.read().decode("utf-8")))
    send = send or _send_attest
    flush_stdout = write is None
    write = write or sys.stdout.write
    attested = False
    try:
        payload = _authenticated_payload(gate_id, profile_hash, read_payload)
        response = send(gate_id, profile_hash, bounded_attest_payload(payload), timeout)
        if response.get("status") != "OK":
            raise RuntimeError(str(response.get("code") or "attestation refused"))
        attested = response.get("attested") is True
    except Exception as error:  # noqa: BLE001 -- an unrecorded attestation must be visible to Codex
        _log(f"post-action attestation failure: {type(error).__name__}")
    write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "attested": attested,
    }}, ensure_ascii=True))
    if flush_stdout:
        sys.stdout.flush()
    return 0 if attested else 1


def main(argv: list[str] | None = None) -> int:
    """Parse the process arguments and delegate the complete fail-closed decision to run."""
    parser = argparse.ArgumentParser(description="Codex PreToolUse to Kaizen session policy gate")
    parser.add_argument("--agent-kaizen-observe-v1", action="store_true")
    parser.add_argument("--agent-kaizen-attest-v1", action="store_true")
    parser.add_argument("--gate-id")
    parser.add_argument("--profile-hash")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    if args.agent_kaizen_observe_v1:
        if args.gate_id or args.profile_hash or args.agent_kaizen_attest_v1:
            parser.error("Observe capture does not accept policy-gate identity")
        return run_observe(timeout=args.timeout)
    if not args.gate_id or not args.profile_hash:
        parser.error("--gate-id and --profile-hash are required for the policy gate")
    if args.agent_kaizen_attest_v1:
        return run_attest(args.gate_id, args.profile_hash, timeout=args.timeout)
    return run(args.gate_id, args.profile_hash, timeout=args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
