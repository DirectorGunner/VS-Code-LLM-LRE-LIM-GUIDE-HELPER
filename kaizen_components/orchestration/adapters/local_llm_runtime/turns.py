"""Bounded LocalLLMAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..local_llm_final_delta import _FinalDeltaExtractor
from ..local_llm_support import (
    BACKEND_ERROR,
    CANONICAL_TOOL_NAMES,
    DENIED_ATTACHMENT_UNSUPPORTED,
    DENIED_CLOSED,
    DENIED_KILLED,
    DENIED_MODEL_CAPABILITY_UNAVAILABLE,
    DENIED_MODEL_MISMATCH,
    DENIED_PARTIAL_APPLY,
    DENIED_TOOL_GATEWAY_UNAVAILABLE,
    MAX_TURNS_EXHAUSTED,
    PARSE_ERROR,
    PARSE_FINAL,
    STREAM_FRAME_CHECKPOINT,
    LocalLLMAdapterError,
    LocalModelIOPersistenceError,
    LocalProviderIOPersistenceError,
    Mapping,
    _MAX_HISTORY_MESSAGES,
    _StreamInterrupted,
    _THINKING_TURN_MAX_BYTES,
    neutralize_at_refs,
    parse_tool_intent,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters.local_llm_shared import LocalLLMAdapterShared
else:
    LocalLLMAdapterShared = object


class LocalLLMAdapterTurnsPart(LocalLLMAdapterShared):

    def _clear_tool_failures(self) -> None:
        """Forget the gateway and partial-apply failures the previous turn's tools recorded; this turn's tools
        record their own, which the loop reads after each call."""
        self._post_apply_failure = None
        self._gateway_failure = None

    def _open_turn(self, turn_id: str) -> None:
        """Emit ``turn open`` exactly once for ``turn_id`` (idempotent; codex parity)."""
        with self._span_lock:
            self._active_turn = turn_id
            if turn_id in self._turn_opened:
                return
            self._turn_opened.add(turn_id)
        self._emit("turn", "open", correlation_id=turn_id, summary="local-llm turn started",
                   payload={"turn_id": turn_id})

    def _close_turn(self, turn_id: str, marker: str, *, status: str | None, code: str | None = None,
                    payload_extra: dict[str, Any] | None = None) -> None:
        """Emit a terminal turn marker exactly once for ``turn_id`` (idempotent). Clears ``_active_turn``
        when it was this turn. kill()/interrupt() and the loop thread race to close; whoever wins emits,
        the loser no-ops (codex._close_turn parity)."""
        with self._span_lock:
            if turn_id in self._turn_closed:
                return
            self._turn_closed.add(turn_id)
            if self._active_turn == turn_id:
                self._active_turn = None
        payload: dict[str, Any] = {"turn_id": turn_id, "status": status}
        if payload_extra:
            payload.update(payload_extra)
        self._emit("turn", marker, correlation_id=turn_id, summary=f"local-llm turn {status or marker}",
                   payload=payload, code=code)
        # Settle the turn's outbound occurrences at its terminal marker (idempotent; a settle
        # failure leaves rows for the boot-time stranded sweep instead of masking the turn result).
        if self._model_io is not None:
            self._model_io.settle_turn(turn_id)

    def start_turn(self, prompt: str, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Run the synchronous Kaizen-owned loop for ONE turn. Every model call counts toward
        ``max_turns`` (parse failures included); the loop never makes a ``max_turns+1``-th chat call.
        EVERY exit path is terminal, it closes the turn span with exactly one marker AND returns a
        status dict.

        Per-iteration: (1) interrupt check -> close_canceled + CANCELED; (2) drain the steer queue into
        user messages; (3) call the chat provider: ANY exception => close_fail BACKEND_ERROR + FAILED;
        (4) count the iteration; (5) parse the reply -> final (close_ok + OK), parse_error/unknown-tool/
        malformed-args (append a corrective user message, no decide(), continue), or a tool intent ->
        decide() (THE GATE) -> allow: run the runner; deny: declined (identical to codex); ask: fail-
        closed via on_approval. Loop exhausted without a final => close_fail MAX_TURNS_EXHAUSTED.
        """
        with self._span_lock:
            if self._killed:
                raise LocalLLMAdapterError(
                    DENIED_KILLED,
                    required_action=word('runtime.orchestration.adapters.required_action.killed_adapter_starts_turns'),
                )
            if self._closed:
                raise LocalLLMAdapterError(
                    DENIED_CLOSED,
                    required_action=word('runtime.orchestration.adapters.required_action.closed_adapter_starts_turns'),
                )
        attachments = self._consume_next_turn_artifacts()
        if not self._backend_flags["completion"]:
            raise LocalLLMAdapterError(
                DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                capability="completion",
                required_action=word('runtime.orchestration.adapters.required_action.select_model_exact_backend'),
            )
        if attachments and not self._backend_flags["vision"]:
            raise LocalLLMAdapterError(
                DENIED_ATTACHMENT_UNSUPPORTED,
                required_action=word('runtime.orchestration.adapters.required_action.select_model_exact_backend_flags'),
            )
        opts = self._provider_options(overrides)
        safe_prompt = neutralize_at_refs(prompt)
        # Resolve the provider BEFORE opening the span: a missing backend (DENIED_BACKEND_OFF) must
        # refuse structurally with NO span opened (codex parity: refusals precede span opens), so the
        # every-exit-path-terminal rule never sees a dangling turn.
        provider = self._resolve_provider()
        turn_id = self._id_factory("turn")
        # Fresh-turn hygiene: the interrupt flag is PER-TURN (a prior turn's interrupt must not cancel
        # this one) and a steer that raced the previous turn's close must not bleed into this one.
        # Exception: an interrupt the supervisor accepted for THIS turn while it was reserved but
        # not yet launched is inherited, never erased, the loop then cancels at its first check.
        with self._span_lock:
            self._interrupt_gate_open = False
            if self._interrupt_pending:
                self._interrupt_pending = False
            else:
                self._interrupt.clear()
        self._clear_tool_failures()
        self._workspace_recovery_paths = ()
        with self._steer_lock:
            self._steer_queue.clear()
        self._open_turn(turn_id)

        # Persist the turn's query configuration and wrap the provider so every request/response
        # pair crosses the model-I/O boundaries. A persistence refusal ends the turn before any
        # provider call (outbound DB failure sends nothing, parity with the Claude journal).
        if self._model_io is not None:
            try:
                provider = self._model_io.begin_turn(provider, turn_id, {
                    "engine": self._engine,
                    "model": self._model,
                    "max_turns": self._max_turns,
                    "options": opts,
                    "system_prompt": self._system_prompt(),
                    "tools": list(CANONICAL_TOOL_NAMES)
                    if self._gateway_mode and self._backend_flags["tools"] else list(self._tools),
                    "backend_flags": dict(self._backend_flags),
                    **({"provider_target_id": self._provider_target_id}
                       if self._provider_target_id is not None else {}),
                    **({"transport_id": self._transport_id}
                       if self._transport_id is not None else {}),
                })
            except LocalModelIOPersistenceError as error:
                self._close_turn(turn_id, "close_fail", status="model_io", code=error.code)
                return {"status": "FAILED", "code": error.code, "turn_id": turn_id, "iterations": 0}

        # Copy accepted history for this request. Commit this prompt only with a final assistant reply;
        # a failed/canceled turn must not leave an orphan user message that breaks role alternation.
        with self._history_lock:
            prior_history = [dict(message) for message in self._history]
        user_content: str | list[dict[str, Any]] = safe_prompt
        if attachments:
            user_content = [
                {"type": "text", "text": safe_prompt},
                *[
                    {"type": "image_url", "image_url": {"url": item["data_url"]}}
                    for item in attachments
                ],
            ]
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._system_prompt()},
            *prior_history,
            {"role": "user", "content": user_content},
        ]
        iterations = 0
        thinking_parts: list[str] = []
        thinking_bytes = 0
        # The display fragments of the CURRENT streaming model call; reset per call so an
        # interrupted or failed call reports exactly what the user already saw of that reply.
        partial_parts: list[str] = []

        def partial_extra() -> dict[str, Any]:
            """Project the accumulated partial for a terminal result without putting text in events."""
            partial = "".join(partial_parts)
            return {"partial": partial} if partial else {}

        while True:
            # (1) Interrupt honored at the iteration top (an in-flight chat/tool call completed first).
            if self._interrupt.is_set():
                self._close_turn(turn_id, "close_canceled", status="interrupt")
                return {"status": "CANCELED", "turn_id": turn_id, "iterations": iterations,
                        **partial_extra()}

            # (2) Drain steered messages injected since the last iteration.
            self._drain_steer_into(messages)

            # Ceiling guard BEFORE the call: never make a (max_turns+1)-th chat call.
            if iterations >= self._max_turns:
                self._close_turn(turn_id, "close_fail", status="max_turns", code=MAX_TURNS_EXHAUSTED,
                                 payload_extra={"iterations": iterations})
                return {"status": "FAILED", "code": MAX_TURNS_EXHAUSTED, "turn_id": turn_id,
                        "iterations": iterations}

            # (3) The model call. ANY exception is a terminal turn failure (codex BACKEND_ERROR parity),
            # except _StreamInterrupted, which is the mid-generation user stop (close_canceled).
            partial_parts.clear()
            try:
                stream_chat = getattr(provider, "stream_chat", None)
                if self._delta_cb is not None and callable(stream_chat):
                    extractor = _FinalDeltaExtractor()

                    def check_interrupt() -> None:
                        if self._interrupt.is_set():
                            raise _StreamInterrupted()

                    def emit(fragment: str) -> None:
                        # Mid-generation stop: honor the interrupt inside the stream instead of
                        # waiting for the full response (the backend closes the socket on raise).
                        check_interrupt()
                        display = extractor.feed(fragment)
                        if display:
                            partial_parts.append(display)
                            self._emit_delta(turn_id, display)

                    setattr(emit, STREAM_FRAME_CHECKPOINT, check_interrupt)
                    resp = stream_chat(messages, emit, **opts) if opts else stream_chat(messages, emit)
                else:
                    resp = provider(messages, **opts) if opts else provider(messages)
            except _StreamInterrupted:
                self._close_turn(turn_id, "close_canceled", status="interrupt",
                                 payload_extra={"iterations": iterations, "mid_stream": True})
                return {"status": "CANCELED", "turn_id": turn_id, "iterations": iterations,
                        **partial_extra()}
            except Exception as error:  # noqa: BLE001 (any provider failure ends the turn terminally)
                error_type = type(error).__name__
                if self._interrupt.is_set():
                    # The user requested this stop; a stream that then dies or times
                    # out closes canceled with its accumulated partial, never as a backend failure.
                    self._close_turn(turn_id, "close_canceled", status="interrupt",
                                     payload_extra={"iterations": iterations, "mid_stream": True,
                                                    "error_type": error_type})
                    return {"status": "CANCELED", "turn_id": turn_id, "iterations": iterations,
                            **partial_extra()}
                if isinstance(error, LocalLLMAdapterError) and error.code == DENIED_MODEL_MISMATCH:
                    failure_code = error.code
                elif isinstance(error, LocalModelIOPersistenceError):
                    failure_code = error.code
                elif isinstance(error, LocalProviderIOPersistenceError):
                    failure_code = error.code
                else:
                    failure_code = BACKEND_ERROR
                self._log(f"chat provider error: {error_type}")
                self._close_turn(turn_id, "close_fail", status="backend_error", code=failure_code,
                                 payload_extra={"iterations": iterations, "error_type": error_type})
                return {"status": "FAILED", "code": failure_code, "turn_id": turn_id,
                        "iterations": iterations, "error_type": error_type, **partial_extra()}

            # (4) EVERY model call counts (parse failures included), the ceiling is on model calls.
            iterations += 1
            response = resp if isinstance(resp, Mapping) else {"text": str(resp)}
            text = response.get("text", "")
            thinking = response.get("thinking", "")
            if not isinstance(text, str) or not isinstance(thinking, str):
                self._close_turn(turn_id, "close_fail", status="backend_error", code=BACKEND_ERROR,
                                 payload_extra={"iterations": iterations, "error_type": "response_shape"})
                return {"status": "FAILED", "code": BACKEND_ERROR, "turn_id": turn_id,
                        "iterations": iterations, "error_type": "response_shape"}
            if thinking:
                if not self._backend_flags["thinking"]:
                    self._close_turn(
                        turn_id, "close_fail", status="backend_capability",
                        code=DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                        payload_extra={"iterations": iterations, "capability": "thinking"},
                    )
                    return {
                        "status": "FAILED", "code": DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                        "turn_id": turn_id, "iterations": iterations, "capability": "thinking",
                    }
                encoded_thinking = thinking.encode("utf-8")
                thinking_bytes += len(encoded_thinking)
                if thinking_bytes > _THINKING_TURN_MAX_BYTES:
                    self._close_turn(turn_id, "close_fail", status="backend_error", code=BACKEND_ERROR,
                                     payload_extra={"iterations": iterations, "error_type": "thinking_limit"})
                    return {"status": "FAILED", "code": BACKEND_ERROR, "turn_id": turn_id,
                            "iterations": iterations, "error_type": "thinking_limit"}
                thinking_parts.append(thinking)

            try:
                native_calls = self._native_tool_intents(response.get("tool_calls"))
            except LocalLLMAdapterError as error:
                self._close_turn(turn_id, "close_fail", status="backend_error", code=error.code,
                                 payload_extra={"iterations": iterations, "error_type": "tool_shape"})
                return {"status": "FAILED", "code": error.code, "turn_id": turn_id,
                        "iterations": iterations, "error_type": "tool_shape"}
            if native_calls:
                if not self._gateway_mode or not self._backend_flags["tools"]:
                    self._close_turn(
                        turn_id, "close_fail", status="backend_capability",
                        code=DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                        payload_extra={"iterations": iterations, "capability": "tools"},
                    )
                    return {
                        "status": "FAILED", "code": DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                        "turn_id": turn_id, "iterations": iterations, "capability": "tools",
                    }
                messages.append({
                    "role": "assistant",
                    "content": text,
                    "tool_calls": [call["wire"] for call in native_calls],
                })
                for call in native_calls:
                    if self._interrupt.is_set():
                        self._close_turn(turn_id, "close_canceled", status="interrupt",
                                         payload_extra={"iterations": iterations})
                        return {"status": "CANCELED", "turn_id": turn_id,
                                "iterations": iterations, **partial_extra()}
                    name = call["name"]
                    if name not in CANONICAL_TOOL_NAMES:
                        denial = json_text({
                            "status": "DENIED", "tool": name,
                            "code": "DENIED_TOOL_UNSUPPORTED", "fatal": False,
                        }, sort_keys=True, separators=(",", ":"))
                        messages.append({
                            "role": "tool", "tool_call_id": call["id"],
                            "name": name, "content": denial,
                        })
                        continue
                    self._run_gateway_tool(
                        turn_id, name, call["args"], messages,
                        provider_tool_call_id=call["id"],
                    )
                    if self._gateway_failure is not None:
                        failure = dict(self._gateway_failure)
                        code = str(failure.get("code") or DENIED_TOOL_GATEWAY_UNAVAILABLE)
                        self._close_turn(
                            turn_id, "close_fail", status="tool_gateway", code=code,
                            payload_extra={"iterations": iterations},
                        )
                        return {"status": "FAILED", "code": code, "turn_id": turn_id,
                                "iterations": iterations}
                    if self._post_apply_failure is not None:
                        failure_code = str(self._post_apply_failure.get("code") or DENIED_PARTIAL_APPLY)
                        self._close_turn(
                            turn_id, "close_fail", status="partial_apply", code=failure_code,
                            payload_extra={
                                key: value for key, value in self._post_apply_failure.items()
                                if key != "code"
                            },
                        )
                        return {"status": "FAILED", "code": failure_code, "turn_id": turn_id,
                                "iterations": iterations, "partial_apply": True}
                continue

            messages.append({"role": "assistant", "content": text})

            # (5) Parse the (untrusted) reply into an intent.
            parsed = parse_tool_intent(text)
            kind = parsed[0]

            if kind == PARSE_FINAL:
                # The satisfied-tool-call detector: the model signalled completion.
                with self._history_lock:
                    self._history.extend((
                        {"role": "user", "content": safe_prompt},
                        {"role": "assistant", "content": parsed[1]},
                    ))
                    del self._history[:-_MAX_HISTORY_MESSAGES]
                self._close_turn(turn_id, "close_ok", status="completed",
                                 payload_extra={"iterations": iterations})
                return {"status": "OK", "final": parsed[1], "thinking": "".join(thinking_parts),
                        "turn_id": turn_id, "iterations": iterations}

            if kind == PARSE_ERROR:
                # No tool; still counted. Feed a corrective message back and loop (never crash the turn).
                messages.append({"role": "user", "content": (
                    f"Your last reply could not be parsed ({parsed[1]}). Reply with EXACTLY ONE JSON "
                    "object: a tool call or a final answer.")})
                continue

            # kind == PARSE_TOOL
            name, args = parsed[1], parsed[2]
            spec = self._tools.get(name)
            known_gateway_tool = self._gateway_mode and self._backend_flags["tools"] \
                and name in CANONICAL_TOOL_NAMES
            if spec is None and not known_gateway_tool:
                # Unknown tool: no decide(), no spans. Correct and re-prompt with the tool list.
                available = ", ".join(CANONICAL_TOOL_NAMES if self._gateway_mode else self._tools.keys()) \
                    or "(none)"
                messages.append({"role": "user", "content": (
                    f"Unknown tool {name!r}. Available tools: {available}. Reply with one JSON object.")})
                continue

            # A stop requested while the reply streamed or parsed must not launch another tool;
            # the turn closes canceled here instead of after one full tool execution.
            if self._interrupt.is_set():
                self._close_turn(turn_id, "close_canceled", status="interrupt",
                                 payload_extra={"iterations": iterations})
                return {"status": "CANCELED", "turn_id": turn_id, "iterations": iterations,
                        **partial_extra()}

            # A canonical tool reaches the one provider-neutral gateway policy/broker/mutation path.
            # Explicit legacy ToolSpecs keep the hermetic/dispatch seam unchanged.
            if known_gateway_tool:
                self._run_gateway_tool(turn_id, name, args, messages)
                if self._gateway_failure is not None:
                    failure = dict(self._gateway_failure)
                    code = str(failure.get("code") or DENIED_TOOL_GATEWAY_UNAVAILABLE)
                    self._close_turn(
                        turn_id, "close_fail", status="tool_gateway", code=code,
                        payload_extra={"iterations": iterations},
                    )
                    return {
                        "status": "FAILED", "code": code, "turn_id": turn_id,
                        "iterations": iterations,
                    }
            elif spec is not None:
                self._run_gated_tool(turn_id, spec, name, args, messages)
            if self._post_apply_failure is not None:
                failure_code = str(self._post_apply_failure.get("code") or DENIED_PARTIAL_APPLY)
                self._close_turn(
                    turn_id, "close_fail", status="partial_apply", code=failure_code,
                    payload_extra={
                        key: value for key, value in self._post_apply_failure.items() if key != "code"
                    },
                )
                return {
                    "status": "FAILED", "code": failure_code, "turn_id": turn_id,
                    "iterations": iterations, "partial_apply": True,
                }

