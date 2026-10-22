"""DB-first model-I/O binding for the in-process local-LLM adapter.

The local adapter runs in-process, so this binder calls :class:`ModelIOStore` directly with the
model-I/O boundary vocabulary. Per turn: one outbound ``query_configuration`` (the resolved local turn
envelope; ``context_sha256`` hashes its exact canonical bytes), one outbound ``user_message`` per
provider chat call (the exact request envelope, prepared before the HTTP send), and one inbound
``sdk_message`` per complete provider response (committed before any parsing or reuse). Payloads are
``sdk-json-v1`` with a self-describing ``{"provider": "local_llm"}`` envelope key.
Kaizen-owned Ollama and llama.cpp transports additionally commit exact raw wire occurrences through
the existing :class:`ProviderIOStore` before parsing or display.

Source-event ids are deterministic per (turn, call index) so an exact retry replays instead of
duplicating; provider failures transition the in-flight outbound occurrence terminal ``uncertain``;
rows stranded ``prepared``/``accepted`` by process death are swept by the existing boot-time
``recover_stranded`` path.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from kaizen_components.language_text import word
from ...denials import KaizenDenied
from ...backends.openai_compat import STREAM_FRAME_CHECKPOINT
from ..model_io_protocol import canonical_json_bytes
from ..provider_io_protocol import validate_provider_event

PROVIDER_TAG = "local_llm"
WIRE_CAPTURE_MARKER = "_kaizen_exact_wire_capture_v1"
WIRE_OBSERVER_OPTION = "_kaizen_wire_observer"
LOCAL_PROVIDER_TARGETS = {
    "ollama": ("ollama", "ollama"),
    "llama_cpp": ("llama-cpp", "llama.cpp"),
}

# Stream coalescing: flush buffered raw fragments as one committed inbound occurrence when
# either bound trips, so an interrupted run keeps its arrived content without per-token writes.
STREAM_FLUSH_BYTES = 8 * 1024
STREAM_FLUSH_SECONDS = 2.0


class LocalModelIOPersistenceError(Exception):
    """A required model-I/O persistence boundary failed; the provider call must not proceed."""

    def __init__(self, cause: Exception) -> None:
        """Retain the denial cause without exposing payload bytes in the message."""
        super().__init__("DENIED_MODEL_IO_PERSISTENCE")
        self.code = "DENIED_MODEL_IO_PERSISTENCE"
        self.cause_code = getattr(cause, "code", type(cause).__name__)


class LocalProviderIOPersistenceError(Exception):
    """A required provider-wire occurrence failed to commit before publication."""

    def __init__(self, cause: Exception) -> None:
        super().__init__("DENIED_PROVIDER_IO_PERSISTENCE")
        self.code = "DENIED_PROVIDER_IO_PERSISTENCE"
        self.cause_code = getattr(cause, "code", type(cause).__name__)


class LocalModelIOBinder:
    """Own exact local-turn model-I/O persistence over a directly bound :class:`ModelIOStore`.

    Bound once per direct-driven run via ``LocalLLMAdapter.bind_model_io``; ``session_id`` resolves lazily
    through ``session_id_getter`` because the supervisor binds the Kaizen session after construction.
    All mutating paths are lock-guarded: the turn loop thread persists boundaries while ``kill()``
    or interrupt-driven closes may settle the same turn from another thread.
    """

    def __init__(
        self,
        store: Any,
        *,
        agent_run_id: str,
        session_id_getter: Callable[[], str | None],
        logger: Callable[[str], None] | None = None,
        provider_target_id: str | None = None,
        transport_id: str | None = None,
        provider_io_store: Any | None = None,
    ) -> None:
        """Bind the store/run authority pair and the lazy session resolver."""
        self._store = store
        self._agent_run_id = agent_run_id
        self._session_id_getter = session_id_getter
        self._log = logger or (lambda _msg: None)
        identity = LOCAL_PROVIDER_TARGETS.get(provider_target_id or "")
        if (
            (provider_target_id is None) != (transport_id is None)
            or (identity is not None and identity[0] != transport_id)
            or (provider_target_id is not None and identity is None)
        ):
            raise LocalProviderIOPersistenceError(
                KaizenDenied(
                    "DENIED_PROVIDER_TARGET_MISMATCH",
                    {"required_action": word('runtime.orchestration.adapters.required_action.bind_exact_ollama_llama')},
                    exit_code=1,
                ),
            )
        self._provider_target_id = provider_target_id
        self._transport_id = transport_id
        self._provider_id = identity[1] if identity is not None else None
        # Only an injected test double provides a provider-capture store, so
        # production capture reports not-ready.
        self._provider_io_store = provider_io_store if identity is not None else None
        self._lock = threading.RLock()
        # Per-turn state: the query_configuration ack plus every unsettled user_message ack.
        self._turn_config_ack: dict[str, dict[str, Any]] = {}
        self._turn_message_acks: dict[str, list[dict[str, Any]]] = {}
        self._turn_call_index: dict[str, int] = {}
        self._settled_turns: set[str] = set()

    # --- authority -------------------------------------------------------------------------------

    def _require_session(self) -> str:
        """Return the bound session id or fail closed before any provider boundary."""
        session_id = self._session_id_getter()
        if not session_id:
            raise LocalModelIOPersistenceError(
                KaizenDenied("DENIED_MODEL_IO_PERSISTENCE", {"field": "session_id"}, exit_code=1),
            )
        return session_id

    # --- turn lifecycle --------------------------------------------------------------------------

    def begin_turn(self, provider: Callable[..., dict[str, Any]], turn_id: str,
                   envelope: Mapping[str, Any]) -> "_BoundProvider":
        """Persist the turn's ``query_configuration`` and return the provider wrapped for ``turn_id``.

        The configuration row is created ``prepared`` and advanced to ``accepted`` immediately: the
        local turn is admitted and the envelope bound the moment the span opens (there is no remote
        construction handshake to await). It settles ``committed`` in :meth:`settle_turn`.
        """
        session_id = self._require_session()
        payload = canonical_json_bytes({"provider": PROVIDER_TAG, "boundary": "query_configuration",
                                        **dict(envelope)})
        digest = hashlib.sha256(payload).hexdigest()
        try:
            ack = self._store.prepare_outbound(
                session_id=session_id,
                agent_run_id=self._agent_run_id,
                source_event_id=f"local:{turn_id}:qc",
                boundary_kind="query_configuration",
                payload=payload,
                turn_id=turn_id,
                context_sha256=digest,
            )
            ack = self._transition(ack, "accepted")
        except LocalModelIOPersistenceError:
            raise
        except Exception as error:
            raise LocalModelIOPersistenceError(error) from error
        with self._lock:
            self._turn_config_ack[turn_id] = dict(ack)
            self._turn_message_acks.setdefault(turn_id, [])
            self._turn_call_index[turn_id] = 0
            self._settled_turns.discard(turn_id)
        return _BoundProvider(self, provider, turn_id)

    def settle_turn(self, turn_id: str) -> None:
        """Best-effort settle the turn's outbound occurrences ``committed`` at its terminal marker.

        Idempotent and thread-safe (loop thread vs ``kill()`` race). A settle failure only logs:
        the row remains ``accepted`` and the boot-time stranded sweep terminalizes it ``uncertain``,
        which is the honest recovery statement for an unproven commit boundary.
        """
        with self._lock:
            if turn_id in self._settled_turns:
                return
            self._settled_turns.add(turn_id)
            acks = list(self._turn_message_acks.pop(turn_id, []))
            config = self._turn_config_ack.pop(turn_id, None)
            self._turn_call_index.pop(turn_id, None)
        for ack in ([config] if config else []) + acks:
            try:
                if ack.get("delivery_state") == "accepted":
                    self._transition(ack, "committed")
            except Exception as error:  # noqa: BLE001 (settle is best-effort; recovery sweeps the rest)
                self._log(f"model-io settle failed: {getattr(error, 'cause_code', type(error).__name__)}")

    # --- provider-call boundaries ----------------------------------------------------------------

    def record_call(self, turn_id: str, messages: Any, options: Mapping[str, Any]) -> dict[str, Any]:
        """Persist one outbound ``user_message`` (the exact request envelope) before the HTTP send."""
        session_id = self._require_session()
        with self._lock:
            index = self._turn_call_index.get(turn_id, 0)
            payload = canonical_json_bytes({"provider": PROVIDER_TAG, "boundary": "user_message",
                                            "messages": messages, "options": dict(options)})
            try:
                ack = self._store.prepare_outbound(
                    session_id=session_id,
                    agent_run_id=self._agent_run_id,
                    source_event_id=f"local:{turn_id}:um:{index}",
                    boundary_kind="user_message",
                    payload=payload,
                    turn_id=turn_id,
                )
            except Exception as error:
                raise LocalModelIOPersistenceError(error) from error
            self._turn_call_index[turn_id] = index + 1
        return {"ack": dict(ack), "index": index}

    def record_response(self, turn_id: str, call: Mapping[str, Any], response: Any) -> None:
        """Advance the call's outbound row ``accepted`` and commit its inbound ``sdk_message``.

        Runs after the provider returned and BEFORE the response is parsed, displayed, or reused
        (parity with the Claude journal): a persistence failure here raises and terminalizes the turn instead of
        publishing unrecorded model output.
        """
        session_id = self._require_session()
        payload = canonical_json_bytes({"provider": PROVIDER_TAG, "boundary": "sdk_message",
                                        "response": response})
        try:
            ack = self._accept_call(call)
            self._store.commit_inbound(
                session_id=session_id,
                agent_run_id=self._agent_run_id,
                source_event_id=f"local:{turn_id}:sm:{call['index']}",
                boundary_kind="sdk_message",
                payload=payload,
                turn_id=turn_id,
            )
        except LocalModelIOPersistenceError:
            raise
        except Exception as error:
            raise LocalModelIOPersistenceError(error) from error
        self._track_accepted_call(turn_id, ack)

    @property
    def captures_provider_wire(self) -> bool:
        """Return whether this run has one validated local provider identity and capture store."""
        return self._provider_io_store is not None

    def commit_provider_occurrence(
        self,
        turn_id: str,
        call_index: int,
        wire_index: int,
        kind: str,
        payload: bytes,
    ) -> None:
        """Commit one exact bounded provider-wire occurrence before extraction or display."""
        session_id = self._require_session()
        if self._provider_io_store is None or self._provider_id is None or self._transport_id is None:
            raise LocalProviderIOPersistenceError(
                KaizenDenied(
                    "DENIED_PROVIDER_TARGET_MISMATCH",
                    {"required_action": word('runtime.orchestration.adapters.required_action.bind_exact_local_provider')},
                    exit_code=1,
                ),
            )
        turn_identity = hashlib.sha256(canonical_json_bytes([
            self._agent_run_id,
            turn_id,
        ])).hexdigest()
        source_id = f"local-wire:{turn_identity}:{call_index}:{wire_index}"
        capture_kind = {
            "response": "assistant_message",
            "stream_line": "assistant_delta",
            "http_error": "error",
            "capture_gap": "gap",
        }.get(kind)
        if capture_kind is None or not isinstance(payload, bytes):
            raise LocalProviderIOPersistenceError(
                KaizenDenied(
                    "DENIED_PROVIDER_EVENT_INVALID",
                    {"required_action": word('runtime.orchestration.adapters.required_action.capture_supported_exact_local')},
                    exit_code=1,
                ),
            )
        try:
            event = validate_provider_event({
                "type": "provider-event-v1",
                "ingress_event_id": source_id,
                "provider": self._provider_id,
                "transport_id": self._transport_id,
                "vendor_session_root_id": session_id,
                "vendor_turn_id": turn_id,
                "source_event_id": source_id,
                "source_sequence": wire_index,
                "capture_kind": capture_kind,
                "visibility": "capture_gap" if capture_kind == "gap" else "displayed_to_user",
            })
            self._provider_io_store.record(
                event,
                payload=payload,
                session_id=session_id,
                agent_run_id=self._agent_run_id,
            )
        except LocalProviderIOPersistenceError:
            raise
        except Exception as error:
            raise LocalProviderIOPersistenceError(error) from error

    def commit_stream_chunks(self, turn_id: str, call_index: int, flush_index: int,
                             chunks: list[str]) -> None:
        """Commit one coalesced batch of raw stream fragments as an inbound occurrence.

        Deterministic per (turn, call, flush) source ids make exact retries idempotent; a failure
        raises so the stream aborts instead of displaying content the record layer refused.
        """
        session_id = self._require_session()
        payload = canonical_json_bytes({"provider": PROVIDER_TAG, "boundary": "sdk_message",
                                        "kind": "stream_chunks", "call_index": call_index,
                                        "flush_index": flush_index, "chunks": chunks})
        try:
            self._store.commit_inbound(
                session_id=session_id,
                agent_run_id=self._agent_run_id,
                source_event_id=f"local:{turn_id}:sc:{call_index}:{flush_index}",
                boundary_kind="sdk_message",
                payload=payload,
                turn_id=turn_id,
            )
        except LocalModelIOPersistenceError:
            raise
        except Exception as error:
            raise LocalModelIOPersistenceError(error) from error

    def record_call_failure(self, call: Mapping[str, Any]) -> None:
        """Terminalize an in-flight outbound occurrence ``uncertain`` after a provider failure."""
        try:
            self._transition(dict(call["ack"]), "uncertain")
        except Exception as error:  # noqa: BLE001 (recovery must not mask the provider failure)
            self._log(f"model-io uncertain transition failed: {type(error).__name__}")

    def _accept_call(self, call: Mapping[str, Any]) -> dict[str, Any]:
        """Advance one prepared call once and retain the accepted ACK for failure recovery."""
        current = dict(call["ack"])
        if current.get("delivery_state") == "accepted":
            return current
        accepted = self._transition(current, "accepted")
        if isinstance(call, dict):
            call["ack"] = dict(accepted)
        return accepted

    def _track_accepted_call(self, turn_id: str, ack: Mapping[str, Any]) -> None:
        """Register one successfully captured call for terminal committed settlement."""
        with self._lock:
            if turn_id not in self._settled_turns:
                known = self._turn_message_acks.setdefault(turn_id, [])
                if not any(item.get("model_io_id") == ack.get("model_io_id") for item in known):
                    known.append(dict(ack))

    def _transition(self, ack: Mapping[str, Any], delivery_state: str) -> dict[str, Any]:
        """Advance one outbound occurrence with a deterministic idempotent transition source id."""
        model_io_id = str(ack["model_io_id"])
        result = self._store.transition_outbound(
            model_io_id=model_io_id,
            delivery_state=delivery_state,
            transition_source_id=f"localout:{delivery_state}:{model_io_id}",
        )
        merged = dict(ack)
        merged.update(result)
        return merged


class _BoundProvider:
    """The chat provider wrapped for one turn: every call crosses the model-I/O boundaries in order."""

    def __init__(self, binder: LocalModelIOBinder, inner: Callable[..., dict[str, Any]],
                 turn_id: str) -> None:
        """Delegate to ``inner`` while persisting each request/response pair for ``turn_id``."""
        self._binder = binder
        self._inner = inner
        self._turn_id = turn_id
        self._exact_wire = (
            getattr(inner, WIRE_CAPTURE_MARKER, False) is True
            and binder.captures_provider_wire
        )
        # Expose stream_chat only when the inner provider proves it (start_turn feature-detects).
        inner_stream: Callable[..., dict[str, Any]] | None = getattr(inner, "stream_chat", None)
        if callable(inner_stream):
            self.stream_chat = self._make_stream_chat(inner_stream)

    def __call__(self, messages: Any, **opts: Any) -> dict[str, Any]:
        """Persist outbound, call the provider, terminalize on failure, commit inbound, return."""
        call = self._binder.record_call(self._turn_id, messages, opts)
        wire = _WirePersister(self._binder, self._turn_id, call) if self._exact_wire else None
        try:
            if wire is not None:
                bound_opts = dict(opts)
                bound_opts[WIRE_OBSERVER_OPTION] = wire.observe
                response = self._inner(messages, **bound_opts)
                wire.require_occurrence()
                self._binder.record_response(self._turn_id, call, response)
            else:
                response = self._inner(messages, **opts) if opts else self._inner(messages)
                self._binder.record_response(self._turn_id, call, response)
        except Exception:
            self._binder.record_call_failure(call)
            raise
        return response

    def _make_stream_chat(self, inner_stream: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        """Wrap the streaming entrypoint with the same boundary discipline plus chunk flushes."""

        def stream_chat(messages: Any, on_delta: Callable[[str], None], **opts: Any) -> dict[str, Any]:
            """Persist outbound, coalesce-commit arriving fragments, commit the complete response."""
            call = self._binder.record_call(self._turn_id, messages, opts)
            wire = _WirePersister(self._binder, self._turn_id, call) if self._exact_wire else None
            persister = None if wire is not None else _StreamPersister(
                self._binder, self._turn_id, int(call["index"]),
            )

            def sink(fragment: str) -> None:
                """Buffer the raw fragment durably-on-bound before the caller's ephemeral display."""
                if persister is not None:
                    persister.feed(fragment)
                    persister.flush_for_display()
                on_delta(fragment)

            checkpoint = getattr(on_delta, STREAM_FRAME_CHECKPOINT, None)
            if callable(checkpoint):
                setattr(sink, STREAM_FRAME_CHECKPOINT, checkpoint)

            try:
                if wire is not None:
                    bound_opts = dict(opts)
                    bound_opts[WIRE_OBSERVER_OPTION] = wire.observe
                    response = inner_stream(messages, sink, **bound_opts)
                    wire.require_occurrence()
                    self._binder.record_response(self._turn_id, call, response)
                else:
                    response = inner_stream(messages, sink, **opts) if opts \
                        else inner_stream(messages, sink)
                    assert persister is not None
                    persister.flush_final()
                    self._binder.record_response(self._turn_id, call, response)
            except Exception:
                if persister is not None:
                    persister.flush_best_effort()
                self._binder.record_call_failure(call)
                raise
            return response

        return stream_chat


class _StreamPersister:
    """Coalesce one streaming call's raw fragments into committed inbound stream-chunk occurrences."""

    def __init__(self, binder: LocalModelIOBinder, turn_id: str, call_index: int) -> None:
        """Buffer fragments for exactly one provider call, flushing on the byte or time bound."""
        self._binder = binder
        self._turn_id = turn_id
        self._call_index = call_index
        self._fragments: list[str] = []
        self._buffered_bytes = 0
        self._first_buffered_at: float | None = None
        self._flush_index = 0

    def feed(self, fragment: Any) -> None:
        """Buffer one raw fragment and flush when a coalescing bound trips (required persistence)."""
        if not isinstance(fragment, str) or not fragment:
            return
        self._fragments.append(fragment)
        self._buffered_bytes += len(fragment.encode("utf-8"))
        if self._first_buffered_at is None:
            self._first_buffered_at = time.monotonic()
        if self._buffered_bytes >= STREAM_FLUSH_BYTES \
                or time.monotonic() - self._first_buffered_at >= STREAM_FLUSH_SECONDS:
            self._flush()

    def flush_final(self) -> None:
        """Flush the tail buffer at clean stream completion (required persistence)."""
        if self._fragments:
            self._flush()

    def flush_for_display(self) -> None:
        """Commit every fallback fragment before it is released to a display callback."""
        if self._fragments:
            self._flush()

    def flush_best_effort(self) -> None:
        """Keep whatever arrived when the stream aborts; never mask the abort cause."""
        try:
            if self._fragments:
                self._flush()
        except Exception:  # noqa: BLE001 (the abort path already carries the primary failure)
            pass

    def _flush(self) -> None:
        """Commit the buffered fragments as one inbound stream-chunk occurrence."""
        chunks = list(self._fragments)
        index = self._flush_index
        self._binder.commit_stream_chunks(self._turn_id, self._call_index, index, chunks)
        self._fragments.clear()
        self._buffered_bytes = 0
        self._first_buffered_at = None
        self._flush_index += 1


class _WirePersister:
    """Commit exact raw provider bytes in source order before normalized ModelIO completion."""

    def __init__(self, binder: LocalModelIOBinder, turn_id: str, call: dict[str, Any]) -> None:
        self._binder = binder
        self._turn_id = turn_id
        self._call_index = int(call["index"])
        self._wire_index = 0

    def observe(self, kind: str, payload: bytes) -> None:
        """Commit one occurrence; advance its source index only after the store ACKs."""
        if kind not in {"response", "stream_line", "http_error", "capture_gap"}:
            raise LocalProviderIOPersistenceError(
                KaizenDenied("DENIED_PROVIDER_IO_PERSISTENCE", {"field": "wire_kind"}, exit_code=1),
            )
        if not isinstance(payload, bytes):
            raise LocalProviderIOPersistenceError(
                KaizenDenied("DENIED_PROVIDER_IO_PERSISTENCE", {"field": "wire_payload"}, exit_code=1),
            )
        self._binder.commit_provider_occurrence(
            self._turn_id,
            self._call_index,
            self._wire_index,
            kind,
            payload,
        )
        self._wire_index += 1

    def require_occurrence(self) -> None:
        """Fail closed if a marked transport returns output without invoking its observer."""
        if self._wire_index == 0:
            raise LocalProviderIOPersistenceError(
                KaizenDenied("DENIED_PROVIDER_IO_PERSISTENCE", {"field": "wire_response"}, exit_code=1),
            )


__all__ = [
    "LocalModelIOBinder",
    "LocalModelIOPersistenceError",
    "LocalProviderIOPersistenceError",
    "LOCAL_PROVIDER_TARGETS",
    "PROVIDER_TAG",
    "WIRE_CAPTURE_MARKER",
    "WIRE_OBSERVER_OPTION",
]
