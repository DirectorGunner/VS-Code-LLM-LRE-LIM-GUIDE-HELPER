"""Bounded ClaudeCliAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, NoReturn, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..claude_cli_support import (
    CLAUDE_CLI_CANCELED,
    CLAUDE_CLI_CHILD_EXITED,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    MAX_LINE_BYTES,
    MAX_PROMPT_BYTES,
    MAX_TURN_PAYLOAD_BYTES,
    ClaudeCliAdapterError,
    Mapping,
    TurnResult,
    _message_parts,
    _safe_text,
    json,
    subprocess,
    threading,
    uuid,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration import children
    from kaizen_components.orchestration.adapters.claude_cli_shared import ClaudeCliAdapterShared
else:
    ClaudeCliAdapterShared = object


class ClaudeCliAdapterStreamPart(ClaudeCliAdapterShared):

    def _unsupported(self) -> NoReturn:
        raise ClaudeCliAdapterError(
            DENIED_TOOL_UNSUPPORTED,
            required_action=word('runtime.orchestration.adapters.required_action.use_observe_mode_governed'),
        )

    def _handle_stream_event(
        self,
        frame: Mapping[str, Any],
        turn_id: str,
    ) -> tuple[str | None, str | None]:
        nested = frame.get("event")
        if not isinstance(nested, Mapping) or not isinstance(nested.get("type"), str):
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_stream_event'),
            )
        event_type = str(nested["type"])
        if event_type == "content_block_delta":
            delta = nested.get("delta")
            if not isinstance(delta, Mapping) or not isinstance(delta.get("type"), str):
                raise ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_content_delta'),
                )
            delta_type = delta["type"]
            if delta_type == "text_delta":
                text = delta.get("text")
                if not isinstance(text, str) or not text:
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_PROTOCOL,
                        required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_text'),
                    )
                self._delta(turn_id, text)
                return text, None
            if delta_type in ("thinking_delta", "reasoning_delta"):
                text = delta.get("thinking", delta.get("text"))
                if not isinstance(text, str) or not text:
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_PROTOCOL,
                        required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_reasoning'),
                    )
                return None, text
            if delta_type in ("input_json_delta", "tool_use_delta"):
                self._unsupported()
            return None, None
        if event_type == "content_block_start":
            block = nested.get("content_block")
            if not isinstance(block, Mapping):
                raise ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_content'),
                )
            block_type = block.get("type")
            if block_type in ("tool_use", "server_tool_use"):
                self._unsupported()
            if block_type in ("thinking", "reasoning"):
                text = block.get("thinking", block.get("text"))
                return None, text if isinstance(text, str) else None
            text = block.get("text") if block_type == "text" else None
            if isinstance(text, str) and text:
                self._delta(turn_id, text)
                return text, None
            return None, None
        if event_type in ("tool_use", "tool_result", "input_json_delta"):
            self._unsupported()
        return None, None

    def _handle_frame(
        self,
        frame: Mapping[str, Any],
        raw: bytes,
        turn_id: str,
    ) -> tuple[str | None, str | None, str | None, str | None]:
        self._capture_frame(frame, raw, turn_id)
        frame_type = frame.get("type")
        if not isinstance(frame_type, str) or not frame_type:
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_stream'),
            )
        session_id = frame.get("session_id")
        if session_id is not None and session_id != self._vendor_session_id:
            raise ClaudeCliAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action=word('runtime.orchestration.adapters.required_action.restart_claude_conversation_matching'),
            )
        if frame_type == "stream_event":
            delta, reasoning = self._handle_stream_event(frame, turn_id)
            return delta, reasoning, None, None
        if frame_type == "system":
            subtype = frame.get("subtype")
            model = frame.get("model")
            resolved_model = _safe_text(model)
            if subtype == "init" and model is not None and resolved_model is None:
                raise ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_effective'),
                )
            if subtype == "init" and resolved_model is not None:
                with self._state_lock:
                    self._profile["resolved_model"] = resolved_model
            return None, None, None, None
        if frame_type == "assistant":
            text, _reasoning, unsupported = _message_parts(frame.get("message"))
            if unsupported:
                self._unsupported()
            joined = "".join(text)
            return None, None, joined or None, None
        if frame_type == "result":
            is_error = frame.get("is_error") is True or frame.get("subtype") not in (None, "success")
            text = frame.get("result")
            if text is not None and not isinstance(text, str):
                raise ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_terminal'),
                )
            code = frame.get("error_code")
            return None, None, text if isinstance(text, str) else "", (
                str(code) if is_error and isinstance(code, str) else DENIED_WORKER_PROTOCOL if is_error else None
            )
        if frame_type in ("control_request", "approval_request"):
            self._unsupported()
        if frame_type in ("control_response", "approval_response"):
            self._unsupported()
        if frame_type in ("tool_progress", "tool_result", "tool_use"):
            self._unsupported()
        if frame_type == "error":
            return None, None, None, DENIED_WORKER_PROTOCOL
        return None, None, None, None

    def _wire_prompt(self, prompt: str) -> bytes:
        return (
            json_text({
                    "type": "user",
                    "message": {
                        "role": "user",
                        "content": [{"type": "text", "text": prompt}],
                    },
                }, separators=(",", ":"))
            + "\n"
        ).encode("utf-8")

    def run_turn(self, prompt: str) -> TurnResult:
        if not isinstance(prompt, str) or not prompt or len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
            return TurnResult("FAILED", error_code=DENIED_WORKER_OVERSIZE, fatal=False)
        with self._state_lock:
            if self._closed or not self._profile:
                return TurnResult("FAILED", error_code=DENIED_WORKER_PROTOCOL, fatal=True)
            if self._active_turn is not None:
                return TurnResult("FAILED", error_code="DENIED_SESSION_NOT_IDLE", fatal=False)
            turn_id = "claude-turn-" + uuid.uuid4().hex
            self._active_turn = turn_id
            self._cancel_requested = False
            self._capture_failure = None
            self._gap_turns.discard(turn_id)
            self._terminal_turns.discard(turn_id)

        wire = self._wire_prompt(prompt)
        child: children.OwnedChild | None = None
        stderr_reader: threading.Thread | None = None
        stderr_errors: list[ClaudeCliAdapterError] = []
        partial: list[str] = []
        final: str | None = None
        result_error: str | None = None
        terminal_seen = False
        try:
            self._record_capture(
                "user_prompt", wire, turn_id=turn_id, display_text=prompt,
                source_event_id=f"user:{turn_id}",
            )
            child = self._spawner(
                self._argv(),
                cwd=str(self._workspace_root) if self._workspace_root is not None else None,
                env=self._child_env(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            with self._state_lock:
                self._child = child
            process = child.process
            if process.stdin is None or process.stdout is None or process.stderr is None:
                raise ClaudeCliAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_claude_cli_stdio'),
                )
            stderr_reader = threading.Thread(
                target=self._drain_stderr,
                args=(child, turn_id, stderr_errors),
                name="claude-cli-stderr",
                daemon=True,
            )
            stderr_reader.start()
            stdin = getattr(process.stdin, "buffer", process.stdin)
            stdin.write(wire if stdin is not process.stdin else wire.decode("utf-8"))
            stdin.flush()
            process.stdin.close()
            stdout = getattr(process.stdout, "buffer", process.stdout)
            total = 0
            while True:
                line = stdout.readline(MAX_LINE_BYTES + 1)
                if line in ("", b""):
                    break
                raw = line if isinstance(line, bytes) else line.encode("utf-8")
                if len(raw) > MAX_LINE_BYTES:
                    self._record_limit_bytes_and_gap(
                        "stdout",
                        raw,
                        turn_id,
                        "line_limit_exceeded",
                        after_terminal=True,
                    )
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_OVERSIZE,
                        required_action=word('runtime.orchestration.adapters.required_action.reduce_claude_cli_stream'),
                    )
                total += len(raw)
                if total > MAX_TURN_PAYLOAD_BYTES:
                    self._record_limit_bytes_and_gap(
                        "stdout",
                        raw,
                        turn_id,
                        "turn_payload_limit_exceeded",
                        after_terminal=True,
                    )
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_OVERSIZE,
                        required_action=word('runtime.orchestration.adapters.required_action.reduce_claude_cli_turn'),
                    )
                try:
                    frame = json.loads(raw)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._record_capture(
                        "error", raw, turn_id=turn_id,
                        display_text="Malformed Claude stream-json output",
                    )
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_PROTOCOL,
                        required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_stream'),
                    )
                if not isinstance(frame, Mapping):
                    self._record_capture(
                        "error", raw, turn_id=turn_id,
                        display_text="Malformed Claude stream-json root",
                    )
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_PROTOCOL,
                        required_action=word('runtime.orchestration.adapters.required_action.repair_malformed_claude_stream'),
                    )
                delta, _reasoning, message, error = self._handle_frame(frame, raw, turn_id)
                if delta is not None:
                    partial.append(delta)
                if message is not None:
                    final = message
                if error is not None:
                    result_error = error
                if frame.get("type") == "result":
                    if terminal_seen:
                        raise ClaudeCliAdapterError(
                            DENIED_WORKER_PROTOCOL,
                            required_action=word('runtime.orchestration.adapters.required_action.repair_duplicate_claude_terminal'),
                        )
                    terminal_seen = True
                    with self._state_lock:
                        self._terminal_turns.add(turn_id)
                    final = message
            return_code = process.wait(timeout=1.0)
            if stderr_reader is not None:
                stderr_reader.join(1.0)
                if stderr_reader.is_alive():
                    self._record_gap(turn_id, "stderr_drain_timeout")
                    raise ClaudeCliAdapterError(
                        DENIED_WORKER_PROTOCOL,
                        required_action=word('runtime.orchestration.adapters.required_action.repair_claude_cli_stderr_termination'),
                    )
            if stderr_errors:
                raise stderr_errors[0]
            with self._state_lock:
                canceled = self._cancel_requested
                capture_failure = self._capture_failure
            if capture_failure is not None:
                return TurnResult(
                    "FAILED",
                    vendor_turn_id=turn_id,
                    error_code=capture_failure,
                    fatal=True,
                    partial_text="".join(partial) or None,
                )
            if canceled:
                return TurnResult(
                    "CANCELED",
                    vendor_turn_id=turn_id,
                    error_code=CLAUDE_CLI_CANCELED,
                    fatal=False,
                    partial_text="".join(partial) or None,
                )
            if not terminal_seen or return_code != 0:
                if not terminal_seen:
                    self._record_gap(turn_id, "stdout_ended_before_terminal")
                return TurnResult(
                    "FAILED",
                    vendor_turn_id=turn_id,
                    error_code=result_error or CLAUDE_CLI_CHILD_EXITED,
                    fatal=True,
                    partial_text="".join(partial) or None,
                )
            if result_error is not None:
                return TurnResult(
                    "FAILED",
                    vendor_turn_id=turn_id,
                    error_code=result_error,
                    fatal=False,
                    partial_text="".join(partial) or None,
                )
            if final is None:
                final = "".join(partial)
            if not final:
                return TurnResult(
                    "FAILED",
                    vendor_turn_id=turn_id,
                    error_code=DENIED_WORKER_PROTOCOL,
                    fatal=True,
                )
            self._turn_count += 1
            return TurnResult("OK", vendor_turn_id=turn_id, final_text=final, fatal=False)
        except ClaudeCliAdapterError as error:
            with self._state_lock:
                canceled = self._cancel_requested
                capture_failure = self._capture_failure
                terminal = turn_id in self._terminal_turns
            if not terminal and capture_failure is None:
                try:
                    self._record_gap(turn_id, "turn_failed_before_terminal")
                except ClaudeCliAdapterError:
                    pass
                with self._state_lock:
                    capture_failure = self._capture_failure
            if capture_failure is not None:
                return TurnResult(
                    "FAILED",
                    vendor_turn_id=turn_id,
                    error_code=capture_failure,
                    fatal=True,
                    partial_text="".join(partial) or None,
                )
            if canceled:
                return TurnResult(
                    "CANCELED",
                    vendor_turn_id=turn_id,
                    error_code=CLAUDE_CLI_CANCELED,
                    fatal=False,
                    partial_text="".join(partial) or None,
                )
            return TurnResult(
                "FAILED",
                vendor_turn_id=turn_id,
                error_code=error.code,
                fatal=True,
                partial_text="".join(partial) or None,
            )
        except (OSError, subprocess.SubprocessError) as error:
            self._logger(f"Claude CLI child failure ({type(error).__name__})")
            with self._state_lock:
                canceled = self._cancel_requested
                capture_failure = self._capture_failure
                terminal = turn_id in self._terminal_turns
            if not terminal and capture_failure is None:
                try:
                    self._record_gap(turn_id, "child_failed_before_terminal")
                except ClaudeCliAdapterError:
                    pass
                with self._state_lock:
                    capture_failure = self._capture_failure
            code = capture_failure or (
                stderr_errors[0].code
                if stderr_errors
                else CLAUDE_CLI_CANCELED
                if canceled
                else CLAUDE_CLI_CHILD_EXITED
            )
            return TurnResult(
                "FAILED" if capture_failure is not None or not canceled else "CANCELED",
                vendor_turn_id=turn_id,
                error_code=code,
                fatal=capture_failure is not None or not canceled,
                partial_text="".join(partial) or None,
            )
        finally:
            if child is not None and child.poll() is None:
                try:
                    child.kill_tree()
                except Exception as error:
                    self._logger(f"Claude CLI cleanup failed ({type(error).__name__})")
            if child is not None:
                for stream in (child.process.stdin, child.process.stdout, child.process.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass
            if stderr_reader is not None:
                stderr_reader.join(1.0)
            with self._state_lock:
                if self._child is child:
                    self._child = None
                self._active_turn = None
                self._gap_turns.discard(turn_id)
                self._terminal_turns.discard(turn_id)

