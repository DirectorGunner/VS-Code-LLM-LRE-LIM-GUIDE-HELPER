"""Bounded ClaudeCliAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, Sequence, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..claude_cli_support import (
    DENIED_AUTH_MODE_MISMATCH,
    DENIED_EFFORT_UNSUPPORTED,
    DENIED_MODEL_REQUIRED,
    DENIED_PROVIDER_IO_PERSISTENCE,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    MAX_LINE_BYTES,
    MAX_PROMPT_BYTES,
    MAX_STDERR_PAYLOAD_BYTES,
    ClaudeCliAdapterError,
    Mapping,
    Path,
    _PERMISSION_MODES,
    _TRANSPORTS,
    _message_parts,
    _safe_text,
    _source_id,
    children,
    hashlib,
    threading,
    uuid,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, MutationGuard
    from kaizen_components.orchestration.adapters.claude_cli_shared import ClaudeCliAdapterShared
else:
    ClaudeCliAdapterShared = object


class ClaudeCliAdapterSessionPart(ClaudeCliAdapterShared):
    """One owned Claude CLI child per turn with a stable resumable vendor session id."""

    def __init__(
        self,
        *,
        cmd: Sequence[str] | None = None,
        engine_name: str = "claude",
        transport_id: str = "claude-cli",
        recorder: Callable[[dict[str, Any]], None] | None = None,
        logger: Callable[[str], None] | None = None,
        approval_timeout: float = 300.0,
        spawner: Callable[..., children.OwnedChild] | None = None,
        env: Mapping[str, str] | None = None,
        workspace_root: str | Path | None = None,
        data_root: str | Path | None = None,
    ) -> None:
        del data_root
        direct = list(cmd or ())
        if direct and any(not isinstance(value, str) or not value or "\x00" in value for value in direct):
            raise ValueError("cmd must be a direct nonempty argv")
        if transport_id not in _TRANSPORTS:
            raise ValueError("unsupported Claude transport")
        self.engine_name = "claude" if engine_name in ("claude", "claude_cli") else str(engine_name)
        self.transport_id = transport_id
        self._cmd = direct
        self._recorder = recorder or (lambda _event: None)
        self._logger = logger or (lambda _message: None)
        self._approval_timeout = float(approval_timeout)
        self._spawner = spawner or children.spawn_owned
        self._env_extra = dict(env or {})
        self._workspace_root = Path(workspace_root).resolve() if workspace_root is not None else None
        self._state_lock = threading.RLock()
        self._capture_lock = threading.RLock()
        self._child: children.OwnedChild | None = None
        self._active_turn: str | None = None
        self._session_id: str | None = None
        self._vendor_session_id = str(uuid.uuid4())
        self._source_sequence = 0
        self._turn_count = 0
        self._profile: dict[str, Any] = {}
        self._closed = False
        self._cancel_requested = False
        self._capture_failure: str | None = None
        self._gap_turns: set[str] = set()
        self._terminal_turns: set[str] = set()
        self._delta_cb: Callable[[dict[str, Any]], None] | None = None
        self._approval_cb: Callable[[dict[str, Any]], str] | None = None
        self._approval_broker_cb: ApprovalBrokerCallback | None = None
        self._mutation_guard: MutationGuard | None = None
        self._audit_gate: ApprovalBrokerCallback | None = None
        self._workflow_cb: Callable[[dict[str, Any]], Mapping[str, Any] | None] | None = None
        self._workflow_authorizer: Callable[[dict[str, Any]], Mapping[str, Any]] | None = None

    @property
    def active_turn_id(self) -> str | None:
        with self._state_lock:
            return self._active_turn

    @property
    def effective_profile(self) -> dict[str, Any]:
        with self._state_lock:
            return dict(self._profile)

    def bind_session(self, session_id: str) -> None:
        if not isinstance(session_id, str) or not session_id or "\x00" in session_id:
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.bind_valid_session_id'),
            )
        self._session_id = session_id

    def capabilities(self) -> dict[str, Any]:
        return {
            "engine": self.engine_name,
            "transport_id": self.transport_id,
            "session": True,
            "turn": True,
            "steer": False,
            "approval": False,
            "subagent": False,
            "resume": True,
            "streaming": True,
            "permission_modes": list(_PERMISSION_MODES),
        }

    def open(self, profile: Mapping[str, Any], policy_snapshot: Any) -> Mapping[str, Any]:
        if self._closed or self._profile:
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.use_fresh_claude_cli'),
            )
        if not self._cmd:
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.supply_supervisor_validated_claude'),
            )
        if not Path(self._cmd[0]).is_absolute():
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.supply_absolute_supervisor_validated'),
            )
        if profile.get("auth_mode", "subscription") != "subscription":
            raise ClaudeCliAdapterError(
                DENIED_AUTH_MODE_MISMATCH,
                required_action=word('runtime.orchestration.adapters.required_action.select_installed_claude_subscription'),
            )
        model = profile.get("model")
        if not isinstance(model, str) or not model or "\x00" in model:
            raise ClaudeCliAdapterError(
                DENIED_MODEL_REQUIRED,
                required_action=word('runtime.orchestration.adapters.required_action.select_exact_provider_advertised'),
            )
        permission_mode = profile.get("permission_mode", "plan")
        if permission_mode not in _PERMISSION_MODES:
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.select_plan_ask_agent'),
            )
        if profile.get("reasoning_effort") is not None:
            raise ClaudeCliAdapterError(
                DENIED_EFFORT_UNSUPPORTED,
                required_action=word('runtime.orchestration.adapters.required_action.clear_reasoning_effort_claude'),
            )
        workspace = self._workspace_root
        if workspace is None:
            root = getattr(policy_snapshot, "workspace_root", None)
            if not isinstance(root, str) or not root:
                raise ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.provide_immutable_workspace_policy'),
                )
            workspace = Path(root).resolve()
            self._workspace_root = workspace
        self._profile = {
            "model": model,
            "model_selector": model,
            "resolved_model": None,
            "auth_mode": "subscription",
            "permission_mode": str(permission_mode),
        }
        return {
            "status": "OK",
            "profile": dict(self._profile),
            "vendor_session_root_id": self._vendor_session_id,
            "transport_id": self.transport_id,
        }

    def _argv(self) -> list[str]:
        permission = _PERMISSION_MODES[str(self._profile["permission_mode"])]
        session = (
            f"--session-id={self._vendor_session_id}"
            if self._turn_count == 0
            else f"--resume={self._vendor_session_id}"
        )
        return [
            *self._cmd,
            "--print",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--tools", "",
            "--max-turns", "1",
            "--permission-mode", permission,
            "--model", str(self._profile["model"]),
            session,
        ]

    def _child_env(self) -> dict[str, str]:
        env = children.compose_child_env()
        env.update(self._env_extra)
        for key in children.STRIP_ENV:
            env.pop(key, None)
        env.update(children.FORCE_ENV)
        return env

    def _record_capture(
        self,
        capture_kind: str,
        raw: bytes,
        *,
        turn_id: str,
        display_text: str | None = None,
        source_event_id: str | None = None,
        source_timestamp: str | None = None,
        summary: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        with self._capture_lock:
            self._source_sequence += 1
            sequence = self._source_sequence
            event: dict[str, Any] = {
                "event_kind": "provider_activity",
                "marker": "point",
                "correlation_id": turn_id,
                "summary": summary or f"Claude CLI {capture_kind}",
                "payload": {
                    "capture_kind": capture_kind,
                    "source_sequence": sequence,
                    "transport_id": self.transport_id,
                },
                "provider_capture": {
                    "type": "provider-event-v1",
                    "ingress_event_id": "pio-ingress-" + uuid.uuid4().hex,
                    "provider": "claude",
                    "transport_id": self.transport_id,
                    "vendor_session_root_id": self._vendor_session_id,
                    "vendor_turn_id": turn_id,
                    "source_sequence": sequence,
                    "capture_kind": capture_kind,
                    "visibility": "capture_gap" if capture_kind == "gap" else "displayed_to_user",
                    "payload": raw,
                },
            }
            if metadata is not None:
                event["payload"].update(dict(metadata))
            capture = event["provider_capture"]
            try:
                display_safe = (
                    display_text
                    if isinstance(display_text, str)
                    and len(display_text.encode("utf-8")) <= MAX_PROMPT_BYTES
                    else None
                )
            except UnicodeEncodeError:
                display_safe = None
            if display_safe is not None:
                capture["display_text"] = display_safe
            source_safe = _safe_text(source_event_id)
            if source_safe is not None:
                occurrence_id = f"{source_safe}:occurrence:{sequence}"
                if len(occurrence_id.encode("utf-8")) > 512:
                    occurrence_id = f"sha256:{hashlib.sha256(source_safe.encode('utf-8')).hexdigest()}:{sequence}"
                capture["source_event_id"] = occurrence_id
            timestamp_safe = _safe_text(source_timestamp)
            if timestamp_safe is not None:
                capture["source_timestamp"] = timestamp_safe
            try:
                self._recorder(event)
            except Exception as error:
                with self._state_lock:
                    self._capture_failure = DENIED_PROVIDER_IO_PERSISTENCE
                self._logger(f"Claude CLI provider capture failed ({type(error).__name__})")
                raise ClaudeCliAdapterError(
                    DENIED_PROVIDER_IO_PERSISTENCE,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_turso_provider_capture'),
                ) from error

    def _record_gap(self, turn_id: str, reason: str, *, after_terminal: bool = False) -> None:
        with self._state_lock:
            if (
                turn_id in self._gap_turns
                or (turn_id in self._terminal_turns and not after_terminal)
                or self._capture_failure is not None
            ):
                return
            self._gap_turns.add(turn_id)
        body = json_text({"type": "capture_gap", "reason": reason}, separators=(",", ":")).encode("utf-8")
        self._record_capture(
            "gap",
            body,
            turn_id=turn_id,
            display_text="Capture gap: provider-visible content may be missing",
            summary="Claude CLI capture gap",
        )

    def _record_limit_bytes_and_gap(
        self,
        stream: str,
        raw: bytes,
        turn_id: str,
        reason: str,
        *,
        after_terminal: bool = False,
    ) -> None:
        """Retain already-read limit bytes as an unparsed error occurrence before the explicit gap."""

        with self._capture_lock:
            self._record_capture(
                "error",
                raw,
                turn_id=turn_id,
                summary=f"Claude CLI {stream} retained capture-limit bytes",
            )
            self._record_gap(turn_id, reason, after_terminal=after_terminal)

    def _delta(self, turn_id: str, text: str) -> None:
        callback = self._delta_cb
        if callback is None:
            return
        try:
            callback({"turn_id": turn_id, "text": text})
        except Exception as error:  # UI streaming is not the durable capture authority.
            self._logger(f"Claude CLI delta callback failed ({type(error).__name__})")

    def _drain_stderr(
        self,
        child: children.OwnedChild,
        turn_id: str,
        errors: list[ClaudeCliAdapterError],
    ) -> None:
        """Drain bounded provider-visible stderr concurrently so its pipe can never deadlock the child."""

        stream = child.process.stderr
        if stream is None:
            return
        stream = getattr(stream, "buffer", stream)
        total = 0
        try:
            while True:
                line = stream.readline(MAX_LINE_BYTES + 1)
                if line in ("", b""):
                    return
                raw = line if isinstance(line, bytes) else line.encode("utf-8")
                if len(raw) > MAX_LINE_BYTES:
                    self._record_limit_bytes_and_gap(
                        "stderr",
                        raw,
                        turn_id,
                        "stderr_line_limit_exceeded",
                        after_terminal=True,
                    )
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_OVERSIZE,
                        required_action=word('runtime.orchestration.adapters.required_action.reduce_claude_cli_stderr'),
                    )
                total += len(raw)
                if total > MAX_STDERR_PAYLOAD_BYTES:
                    self._record_limit_bytes_and_gap(
                        "stderr",
                        raw,
                        turn_id,
                        "stderr_payload_limit_exceeded",
                        after_terminal=True,
                    )
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_OVERSIZE,
                        required_action=word('runtime.orchestration.adapters.required_action.reduce_claude_cli_stderr_output'),
                    )
                text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                self._record_capture(
                    "error",
                    raw,
                    turn_id=turn_id,
                    display_text=text or None,
                    summary="Claude CLI stderr",
                )
        except ClaudeCliAdapterError as error:
            errors.append(error)
            try:
                child.kill_tree()
            except Exception:
                pass
        except (OSError, ValueError):
            try:
                self._record_gap(turn_id, "stderr_read_failed", after_terminal=True)
                errors.append(ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_claude_cli_stderr'),
                ))
            except ClaudeCliAdapterError as error:
                errors.append(error)
            try:
                child.kill_tree()
            except Exception:
                pass

    def _capture_frame(self, frame: Mapping[str, Any], raw: bytes, turn_id: str) -> None:
        """Commit one exact stdout occurrence before interpreting its semantic shape."""

        frame_type = frame.get("type")
        source = _source_id(frame)
        timestamp = _safe_text(frame.get("timestamp"))
        kind = "status"
        display: str | None = None
        metadata: dict[str, Any] | None = None
        session_id = frame.get("session_id")
        if session_id is not None and session_id != self._vendor_session_id:
            kind = "error"
            display = "Claude session identity mismatch"
        elif not isinstance(frame_type, str) or not frame_type:
            kind = "error"
            display = "Malformed Claude stream-json output"
        elif frame_type == "stream_event":
            event = frame.get("event")
            source = _source_id(frame, event if isinstance(event, Mapping) else None)
            nested = event if isinstance(event, Mapping) else {}
            event_type = nested.get("type")
            if not isinstance(event_type, str):
                kind = "error"
                display = "Malformed Claude stream_event output"
            elif event_type == "content_block_delta":
                delta = nested.get("delta")
                delta_type = delta.get("type") if isinstance(delta, Mapping) else None
                value = delta.get("thinking", delta.get("text")) if isinstance(delta, Mapping) else None
                if delta_type == "text_delta" and isinstance(value, str) and value:
                    kind = "assistant_delta"
                    display = value
                elif delta_type in ("thinking_delta", "reasoning_delta") \
                        and isinstance(value, str) and value:
                    kind = "visible_reasoning_summary"
                    display = value
                elif delta_type in ("input_json_delta", "tool_use_delta"):
                    kind = "action_progress"
                    display = "Claude requested unsupported tool or approval control"
                elif not isinstance(delta_type, str) or delta_type in (
                    "text_delta", "thinking_delta", "reasoning_delta",
                ):
                    kind = "error"
                    display = "Malformed Claude content delta output"
            elif event_type == "content_block_start":
                block = nested.get("content_block")
                block_type = block.get("type") if isinstance(block, Mapping) else None
                value = block.get("thinking", block.get("text")) if isinstance(block, Mapping) else None
                if not isinstance(block, Mapping):
                    kind = "error"
                    display = "Malformed Claude content block output"
                elif block_type in ("tool_use", "server_tool_use"):
                    kind = "action_start"
                    display = "Claude requested unsupported tool or approval control"
                elif block_type in ("thinking", "reasoning"):
                    kind = "visible_reasoning_summary"
                    display = value if isinstance(value, str) else None
                elif block_type == "text" and isinstance(value, str) and value:
                    kind = "assistant_delta"
                    display = value
            elif event_type in ("tool_use", "tool_result", "input_json_delta"):
                kind = "action_start"
                display = "Claude requested unsupported tool or approval control"
        elif frame_type == "system":
            subtype = frame.get("subtype")
            model = frame.get("model")
            resolved_model = _safe_text(model)
            kind = "session_start" if subtype == "init" else "status"
            if subtype == "init":
                metadata = {"model_selector": str(self._profile["model_selector"])}
                if resolved_model is not None:
                    metadata["resolved_model"] = resolved_model
                elif model is not None:
                    kind = "error"
                    display = "Malformed Claude effective model metadata"
        elif frame_type == "assistant":
            text, reasoning, unsupported = _message_parts(frame.get("message"))
            if unsupported:
                kind = "action_start"
                display = "Claude requested unsupported tool or approval control"
            elif text:
                kind = "assistant_message"
                display = "".join(text)
            elif reasoning:
                kind = "visible_reasoning_summary"
                display = "\n".join(reasoning)
            else:
                kind = "assistant_message"
        elif frame_type == "result":
            is_error = frame.get("is_error") is True or frame.get("subtype") not in (None, "success")
            result = frame.get("result")
            kind = "error" if is_error or result is not None and not isinstance(result, str) \
                else "assistant_final"
            display = result if isinstance(result, str) and result else None
        elif frame_type in ("control_request", "approval_request"):
            kind = "approval_request"
            display = "Claude requested unsupported tool or approval control"
        elif frame_type in ("control_response", "approval_response"):
            kind = "approval_result"
            display = "Claude requested unsupported tool or approval control"
        elif frame_type in ("tool_progress", "tool_result", "tool_use"):
            kind = "action_progress" if frame_type == "tool_progress" else "action_result" \
                if frame_type == "tool_result" else "action_start"
            display = "Claude requested unsupported tool or approval control"
        elif frame_type == "error":
            kind = "error"
            value = frame.get("error")
            display = value if isinstance(value, str) else None
        self._record_capture(
            kind,
            raw,
            turn_id=turn_id,
            display_text=display,
            source_event_id=source,
            source_timestamp=timestamp,
            metadata=metadata,
        )

