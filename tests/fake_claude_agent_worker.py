"""Deterministic subprocess fixture for the private Claude worker protocol; never imports an SDK.

Runtime roots come from ``KAIZEN_CLAUDE_SESSION_ROOT`` and ``KAIZEN_CLAUDE_CACHE_ROOT``. ``KAIZEN_FAKE_CLAUDE_*`` variables select authentication, profile, catalog, probe-tampering, and fault-injection scenarios used by the owning tests.
"""

from __future__ import annotations

import json
import hashlib
import base64
import os
import secrets
import sys
import time
from pathlib import Path


CAPABILITY_EVIDENCE = {
    "streaming": "sdk-delta-parser-and-32k-fragmentation",
    "image_attachments": "verified-reference-to-sdk-image-block",
    "governed_context": "verified-reference-to-governed-prompt",
    "diff_snapshots": "proposal-outbox-reference-roundtrip",
    "controlled_tools": "exact-kaizen-tool-schema-set",
    "process_execution": "direct-argv-process-schema",
}

MAX_FRAME_BYTES = 1024 * 1024
JOURNAL_CHUNK_BYTES = 192 * 1024
HOST_JOURNALS: dict[str, bytes] = {}
HOST_JOURNAL_PARTS: dict[str, list[bytes]] = {}


def hang_forever() -> None:
    while True:
        time.sleep(60)


def emit(value: dict) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def response(request: dict, *, body: dict | None = None, error: dict | None = None) -> None:
    value = {"v": 1, "type": "response", "id": request["id"], "ok": error is None}
    if error is not None:
        value["error"] = error
    else:
        value["body"] = body or {}
    emit(value)


def event(request: dict, name: str, seq: int, body: dict) -> None:
    value = {"v": 1, "type": "event", "event": name,
             "session_id": request.get("session_id", "fake-session"), "seq": seq, "body": body}
    if request.get("turn_id"):
        value["turn_id"] = request["turn_id"]
    emit(value)


def accept_host_journal(request: dict) -> None:
    """Accept one ordered host chunk and expose verified complete bytes only after its final part."""

    body = request.get("body") or {}
    chunk = body.get("chunk") or {}
    transfer_id = chunk.get("transfer_id")
    index, count = chunk.get("index"), chunk.get("count")
    raw = base64.b64decode(chunk.get("data_b64", ""), validate=True)
    parts = HOST_JOURNAL_PARTS.setdefault(transfer_id, [])
    if index != len(parts):
        raise ValueError("journal order")
    parts.append(raw)
    complete = len(parts) == count
    if complete:
        payload = b"".join(parts)
        if len(payload) != chunk.get("payload_bytes") or hashlib.sha256(payload).hexdigest() != chunk.get("payload_sha256"):
            raise ValueError("journal hash")
        HOST_JOURNALS[transfer_id] = payload
        HOST_JOURNAL_PARTS.pop(transfer_id, None)
    response(request, body={"transfer_id": transfer_id, "index": index, "complete": complete})


def consume_host_journal(journal_id: object) -> dict:
    """Consume one completed host transfer exactly once as a JSON object."""

    if not isinstance(journal_id, str):
        raise ValueError("journal id")
    payload = HOST_JOURNALS.pop(journal_id)
    value = json.loads(payload.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("journal payload")
    return value


def commit_inbound(request: dict, value: dict, boundary_kind: str, source_event_id: str, seq: int) -> tuple[str, int]:
    """Emit one exact chunked SDK boundary and synchronously wait for its committed DB ACK."""

    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    transfer_id = "ji-" + secrets.token_hex(12)
    digest = hashlib.sha256(payload).hexdigest()
    chunks = [payload[index:index + JOURNAL_CHUNK_BYTES] for index in range(0, len(payload), JOURNAL_CHUNK_BYTES)] or [b""]
    for index, raw in enumerate(chunks):
        seq += 1
        event(request, "journal.chunk", seq, {
            "boundary_kind": boundary_kind,
            "source_event_id": source_event_id,
            "chunk": {
                "type": "model_io_chunk", "transfer_id": transfer_id, "index": index,
                "count": len(chunks), "payload_bytes": len(payload), "payload_sha256": digest,
                "data_b64": base64.b64encode(raw).decode("ascii"),
            },
        })
    acknowledgement = json.loads(sys.stdin.readline())
    if acknowledgement.get("op") != "journal.ack" or acknowledgement.get("body", {}).get("transfer_id") != transfer_id:
        raise ValueError("journal ack")
    ack = acknowledgement["body"].get("ack") or {}
    if ack.get("payload_sha256") != digest or ack.get("payload_bytes") != len(payload) or ack.get("delivery_state") != "committed":
        raise ValueError("journal ack metadata")
    response(acknowledgement, body={"accepted": True})
    return transfer_id, seq


def read_reference(value: dict) -> bytes:
    """Resolve ref under runtime\\ | cache root; reject abs/empty/./.. parts + symlink escape (relative_to re-check); verify bytes+sha256; ValueError on any mismatch."""
    if not isinstance(value, dict) or value.get("root") not in ("runtime", "cache"):
        raise ValueError("bad reference")
    root_name = "KAIZEN_CLAUDE_SESSION_ROOT" if value["root"] == "runtime" else "KAIZEN_CLAUDE_CACHE_ROOT"
    root_value = os.environ.get(root_name)
    if not root_value:
        raise ValueError(f"missing required environment variable: {root_name}")
    root = Path(root_value).resolve()
    relative = Path(value["path"])
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("bad reference path")
    target = (root / relative).resolve(strict=True)
    target.relative_to(root)
    content = target.read_bytes()
    if len(content) != value.get("bytes") or hashlib.sha256(content).hexdigest() != value.get("sha256"):
        raise ValueError("bad reference content")
    return content


def capability_probe(request: dict) -> dict:
    """Build proof frame; feature must be known + challenge str; image/governed verify staged refs; diff_snapshots writes outbox artifact; DARK/MALFORMED/CROSS_CLAIM tamper output."""
    body = request.get("body") or {}
    feature = body.get("feature")
    challenge = body.get("challenge")
    if feature not in CAPABILITY_EVIDENCE or not isinstance(challenge, str):
        raise ValueError("bad capability probe")
    dark = set(filter(None, os.environ.get("KAIZEN_FAKE_CLAUDE_PROBE_DARK", "").split(",")))
    if feature == "image_attachments":
        if body.get("prompt") != "KAIZEN_CAPABILITY_PROBE_PROMPT":
            raise ValueError("bad image prompt")
        image = read_reference(body.get("image_ref"))
        if not image.startswith(b"\x89PNG\r\n\x1a\n") or body["image_ref"].get("media_type") != "image/png":
            raise ValueError("bad image")
    elif feature == "governed_context":
        if body.get("prompt") != "KAIZEN_CAPABILITY_PROBE_PROMPT" \
                or body.get("context") != "KAIZEN_CAPABILITY_CONTEXT":
            raise ValueError("bad governed context")
    result = {
        "probe_version": 1,
        "feature": feature,
        "challenge": challenge,
        "status": "unsupported" if feature in dark else "proven",
    }
    # This NUL-delimited material is the protocol's locked capability-proof digest contract.
    material = f"kaizen-capability-probe-v1\0{feature}\0{challenge}\0{CAPABILITY_EVIDENCE[feature]}"
    result["evidence_sha256"] = hashlib.sha256(material.encode("utf-8")).hexdigest()
    if feature == "diff_snapshots" and feature not in dark:
        content = f"KAIZEN_CAPABILITY_DIFF:{challenge}".encode("utf-8")
        digest = hashlib.sha256(content).hexdigest()
        relative = Path("outbox") / "sha256" / digest[:2] / f"{digest}.utf8"
        session_root = os.environ.get("KAIZEN_CLAUDE_SESSION_ROOT")
        if not session_root:
            raise ValueError("missing required environment variable: KAIZEN_CLAUDE_SESSION_ROOT")
        target = Path(session_root).resolve() / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        result["artifact_ref"] = {
            "root": "runtime", "path": relative.as_posix(), "sha256": digest,
            "bytes": len(content), "encoding": "utf-8",
        }
    if feature == os.environ.get("KAIZEN_FAKE_CLAUDE_PROBE_MALFORMED"):
        result["evidence_sha256"] = "0" * 64
    if feature == os.environ.get("KAIZEN_FAKE_CLAUDE_PROBE_CROSS_CLAIM"):
        result["feature"] = "streaming" if feature != "streaming" else "image_attachments"
    return result


def model_catalog(*, refresh: bool) -> list[dict]:
    """SDK-shape fixture catalog; REPLACE/MALFORMED+refresh drive add/remove/dup; NO_EFFORT strips efforts."""
    mode = os.environ.get("KAIZEN_FAKE_CLAUDE_REFRESH_CATALOG", "")
    efforts = [] if os.environ.get("KAIZEN_FAKE_CLAUDE_NO_EFFORT") == "1" else ["low", "high"]

    def entry(model_id: str, label: str) -> dict:
        return {
            "value": model_id,
            "displayName": label,
            "description": "offline fixture",
            "supportedEffortLevels": efforts,
            "supportsAdaptiveThinking": True,
            "supportsFastMode": False,
        }

    if mode == "replace":
        return [
            entry("claude-stable-model", "Claude Stable Model"),
            entry("claude-new-model" if refresh else "claude-removed-model",
                  "Claude New Model" if refresh else "Claude Removed Model"),
        ]
    if mode == "malformed" and refresh:
        duplicate = entry("claude-test-model", "Claude Test Model")
        return [duplicate, dict(duplicate)]
    return [entry("claude-test-model", "Claude Test Model")]


def emit_turn(
    request: dict,
    envelope: dict,
    relaunch_intent: dict | None,
    seq: int,
    *,
    emit_open: bool = True,
) -> int:
    """Emit one deterministic fake SDK turn only after its caller authorizes model input."""

    if emit_open:
        seq += 1
        event(request, "turn.open", seq, {})
    text = str(envelope.get("fixture_text") or "FAKE_CLAUDE_OK")
    for fragment in (text[: len(text) // 2], text[len(text) // 2 :]):
        if fragment:
            sdk_message = {"type": "stream_event", "event": {
                "type": "content_block_delta", "delta": {"type": "text_delta", "text": fragment},
            }}
            journal_id, seq = commit_inbound(
                request, sdk_message, "sdk_message", "sdk-stream-" + secrets.token_hex(6), seq,
            )
            seq += 1
            event(request, "sdk.message", seq, {
                "journal_id": journal_id, "sdk_type": "stream_event", "retain": False,
            })
            seq += 1
            event(request, "delta", seq, {"text": fragment})
    assistant = {"type": "assistant", "message": {"model": "claude-test-model"}}
    assistant_journal, seq = commit_inbound(
        request, assistant, "sdk_message", "sdk-assistant-" + secrets.token_hex(6), seq,
    )
    seq += 1
    event(request, "sdk.message", seq, {
        "journal_id": assistant_journal, "sdk_type": "assistant", "retain": False,
    })
    result_message = {
        "type": "result", "subtype": "success", "is_error": False, "result": text,
        "num_turns": 1, "stop_reason": "end_turn", "terminal_reason": "completed",
    }
    result_journal, seq = commit_inbound(
        request, result_message, "sdk_message", "sdk-result-" + secrets.token_hex(6), seq,
    )
    seq += 1
    event(request, "sdk.message", seq, {
        "journal_id": result_journal, "sdk_type": "result", "sdk_subtype": "success", "retain": True,
    })
    seq += 1
    event(request, "turn.result", seq, {
        "ok": relaunch_intent is None, "subtype": "success", "fatal": False, "num_turns": 1,
        "stop_reason": "end_turn", "terminal_reason": "completed",
        "model": "claude-test-model", "journal_id": result_journal,
        **({"code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"} if relaunch_intent is not None else {}),
    })
    return seq


def main() -> int:
    """Stdin->stdout JSON loop; dispatch initialize/capability.probe/turn.*/session.close/tool.result; FAULT injects protocol/oversize/hang/death; return 2 on exception, 0 on clean close."""
    seq = 0
    initialize_count = 0
    pending_relaunch: dict | None = None
    fault = os.environ.get("KAIZEN_FAKE_CLAUDE_FAULT", "")
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if request.get("v") != 1 or request.get("type") != "request":
                raise ValueError("bad frame")
            op = request.get("op")
            if op == "journal.put":
                accept_host_journal(request)
            elif op == "initialize":
                if fault == "initialize-field":
                    response(request, error={"code": "DENIED_WORKER_PROTOCOL", "field": "account"})
                    continue
                if fault == "initialize-invalid-field":
                    response(request, error={
                        "code": "DENIED_WORKER_PROTOCOL",
                        "field": "account\nPRIVATE_FIELD_MUST_NOT_ESCAPE",
                    })
                    continue
                if fault == "initialize-oversize-field":
                    response(request, error={
                        "code": "DENIED_WORKER_PROTOCOL",
                        "field": "PRIVATE_FIELD_MUST_NOT_ESCAPE" + ("x" * 128),
                    })
                    continue
                if fault == "malformed-stdout":
                    sys.stdout.write("{not-json}\n")
                    sys.stdout.flush()
                    hang_forever()
                if fault == "oversize-stdout":
                    sys.stdout.write("x" * (MAX_FRAME_BYTES + 1) + "\n")
                    sys.stdout.flush()
                    hang_forever()
                if fault == "multibyte-oversize-stdout":
                    sys.stdout.buffer.write((b"\xc3\xa9" * ((MAX_FRAME_BYTES // 2) + 1)) + b"\n")
                    sys.stdout.buffer.flush()
                    hang_forever()
                if fault == "stderr-flood":
                    sys.stderr.write("PRIVATE_STDERR_MUST_NOT_ESCAPE:" + "s" * (70 * 1024) + "\n")
                    sys.stderr.flush()
                body = request.get("body") or {}
                refreshing = initialize_count > 0
                mcp_control_journal_id = None
                if refreshing:
                    if consume_host_journal(body.get("journal_id")) != {"op": "supportedModels"}:
                        raise ValueError("bad supportedModels control request")
                    configuration = {}
                else:
                    configuration = consume_host_journal(body.get("journal_id"))
                    control_ids = body.get("control_journal_ids") or {}
                    if consume_host_journal(control_ids.get("initialization_result")) != {"op": "initializationResult"}:
                        raise ValueError("bad initializationResult control request")
                    if consume_host_journal(control_ids.get("mcp_server_status")) != {"op": "mcpServerStatus"}:
                        raise ValueError("bad mcpServerStatus control request")
                if ("model" in configuration and configuration["model"] is None) \
                        or ("reasoning_effort" in configuration and configuration["reasoning_effort"] is None):
                    raise ValueError("null profile field")
                auth_source = os.environ.get("KAIZEN_FAKE_CLAUDE_AUTH_SOURCE", "oauth")
                models = model_catalog(refresh=refreshing)
                operation = "supportedModels" if refreshing else "initializationResult"
                raw_control = {"operation": operation, "models": models} if refreshing else {
                    "operation": operation,
                    "result": {"commands": [], "agents": [], "output_style": "default",
                               "available_output_styles": [], "models": models,
                               "account": {"apiKeySource": auth_source, "tokenSource": auth_source}},
                }
                if not refreshing:
                    init_message = {
                        "type": "system", "subtype": "init", "apiKeySource": auth_source,
                        "model": configuration.get("model", models[0]["value"]), "permissionMode": "dontAsk",
                        "tools": ["mcp__kaizen__kaizen_read_file", "mcp__kaizen__kaizen_list_files",
                                  "mcp__kaizen__kaizen_search_text", "mcp__kaizen__kaizen_run_process",
                                  "mcp__kaizen__kaizen_propose_changes", "Workflow"],
                        "agents": [], "skills": [], "plugins": [],
                        "mcp_servers": [{"name": "kaizen", "status": "connected"}],
                    }
                    journal_id, seq = commit_inbound(request, init_message, "sdk_message", "sdk-init", seq)
                    seq += 1
                    event(request, "sdk.message", seq, {
                        "journal_id": journal_id, "sdk_type": "system", "sdk_subtype": "init", "retain": False,
                    })
                    mcp_control_journal_id, seq = commit_inbound(
                        request,
                        {"operation": "mcpServerStatus", "result": [{"name": "kaizen", "status": "connected"}]},
                        "control_result",
                        "ctl-mcp-status",
                        seq,
                    )
                control_journal_id, seq = commit_inbound(
                    request, raw_control, "control_result", f"ctl-initialize-{initialize_count}", seq,
                )
                runtime_version = os.environ.get("KAIZEN_FAKE_CLAUDE_RUNTIME_VERSION", "0.3.207")
                initialized = {
                    "runtime_kind": "claude-agent-sdk",
                    "runtime_version": runtime_version,
                    "auth_source": auth_source,
                    "effective_model": configuration.get("model", models[0]["value"]),
                    "models": models,
                    "tools": ["kaizen_read_file", "kaizen_list_files", "kaizen_search_text",
                              "kaizen_run_process", "kaizen_propose_changes"],
                    "builtin_tools": ["Workflow"],
                    "workflow_configured": True,
                    "workflow_unavailable_code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
                    "compaction": {
                        "pre_compact_hook": True,
                        "compact_boundary": True,
                        "authority": f"pinned-sdk-{runtime_version}",
                    },
                    "control_journal_id": control_journal_id,
                }
                if mcp_control_journal_id is not None:
                    initialized["mcp_control_journal_id"] = mcp_control_journal_id
                if os.environ.get("KAIZEN_FAKE_CLAUDE_CLAIM_SUBSCRIPTION") == "1":
                    initialized["auth_mode"] = "subscription"
                initialize_count += 1
                seq += 1
                event(request, "initialized", seq, initialized)
                response(request, body=initialized)
            elif op == "capability.probe":
                proof = capability_probe(request)
                journal_id, seq = commit_inbound(
                    request,
                    {"operation": "capability.probe", "result": proof},
                    "control_result",
                    f"ctl-capability-{proof['challenge']}",
                    seq,
                )
                response(request, body={**proof, "control_journal_id": journal_id})
            elif op == "turn.start":
                if fault == "worker-death-on-turn":
                    os._exit(23)
                turn_body = request.get("body") or {}
                envelope = consume_host_journal(turn_body.get("journal_id"))
                relaunch_journal_id = turn_body.get("relaunch_journal_id")
                if relaunch_journal_id is None:
                    seq += 1
                    event(request, "turn.open", seq, {})
                    response(request, body={"accepted": True})
                    seq = emit_turn(request, envelope, None, seq, emit_open=False)
                else:
                    relaunch_intent = consume_host_journal(relaunch_journal_id)
                    pending_relaunch = {
                        "turn_id": request.get("turn_id"),
                        "latch_id": relaunch_journal_id,
                        "envelope": envelope,
                        "intent": relaunch_intent,
                    }
                    response(request, body={
                        "accepted": True,
                        "relaunch_ready": True,
                        "release_required": True,
                        "relaunch_journal_id": relaunch_journal_id,
                    })
            elif op == "turn.release":
                body = request.get("body") or {}
                latch_id = body.get("relaunch_journal_id")
                if set(body) != {"relaunch_journal_id"} or pending_relaunch is None \
                        or request.get("turn_id") != pending_relaunch["turn_id"] \
                        or latch_id != pending_relaunch["latch_id"]:
                    response(request, error={
                        "code": "DENIED_MODEL_IO_REPLAY_MISMATCH", "field": "relaunch_journal_id",
                    })
                    continue
                response(request, body={
                    "released": True, "idempotent": False, "relaunch_journal_id": latch_id,
                })
                hold = float(os.environ.get("KAIZEN_FAKE_CLAUDE_RELEASE_HOLD_SECONDS", "0"))
                if hold > 0:
                    time.sleep(hold)
                seq = emit_turn(
                    request,
                    pending_relaunch["envelope"],
                    pending_relaunch["intent"],
                    seq,
                )
                pending_relaunch = None
            elif op == "turn.steer":
                consume_host_journal((request.get("body") or {}).get("journal_id"))
                response(request, body={"accepted": True})
            elif op in ("turn.interrupt", "session.close"):
                if fault == "hang-interrupt" and op == "turn.interrupt":
                    hang_forever()
                if fault == "hang-close" and op == "session.close":
                    hang_forever()
                control = consume_host_journal((request.get("body") or {}).get("journal_id"))
                result = {"op": op, "closed": True} if op == "session.close" else {
                    "op": op, "turn_id": request.get("turn_id"), "interrupted": True,
                }
                journal_id, seq = commit_inbound(
                    request, result, "control_result", "ctl-" + request["id"], seq,
                )
                response(request, body={"accepted": True, "journal_id": journal_id})
                if op == "session.close":
                    break
            elif op == "tool.result":
                consume_host_journal((request.get("body") or {}).get("journal_id"))
                response(request, body={"accepted": True})
            else:
                response(request, error={"code": "DENIED_WORKER_PROTOCOL"})
        except Exception:
            emit({"v": 1, "type": "event", "event": "fatal", "session_id": "fake-session",
                  "seq": max(1, seq + 1), "body": {"code": "DENIED_WORKER_PROTOCOL"}})
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
