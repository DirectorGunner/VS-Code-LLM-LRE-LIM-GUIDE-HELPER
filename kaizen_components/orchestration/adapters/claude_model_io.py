"""DB-first model-I/O journal boundary for the composed Claude provider adapter."""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
from collections.abc import Callable, Mapping
from typing import Any

from ..claude_worker_protocol import JournalAssembler, WorkerProtocolError, validate_journal_chunk
from ..model_io_protocol import canonical_json_bytes, chunk_payload, validate_ack
from .claude_adapter_errors import (
    ClaudeSdkAdapterError,
    DENIED_MODEL_IO_ACK_TIMEOUT,
    DENIED_MODEL_IO_PERSISTENCE,
    DENIED_MODEL_IO_REPLAY_MISMATCH,
)


class ClaudeModelIOJournal:
    """Own exact model-I/O persistence, chunk transfer, ACK transitions, and replay-safe inbound consumption."""

    def __init__(
        self,
        *,
        authority_getter: Callable[[], tuple[Any, str | None, str | None]],
        worker_session_id: str,
        request: Callable[..., dict[str, Any]],
        send_oneway: Callable[..., None],
        kill_worker: Callable[[], bool],
        state_lock: threading.RLock,
    ) -> None:
        """Bind dynamic facade callbacks so tests and orchestration wrappers retain their existing seams."""

        self._authority_getter = authority_getter
        self._worker_session_id = worker_session_id
        self._request = request
        self._send_oneway = send_oneway
        self._kill_worker = kill_worker
        self._state_lock = state_lock
        self.assembler = JournalAssembler()
        self.inbound_payloads: dict[str, bytes] = {}
        self.inbound_model_io_ids: dict[str, str] = {}
        self.outbound_by_turn: dict[str, list[str]] = {}
        self.outbound_ack_metadata: dict[str, dict[str, Any]] = {}

    def require_authority(self) -> tuple[Any, str, str]:
        """Return the bound D15 store/run/session triple or deny before crossing a provider boundary."""

        store, agent_run_id, session_id = self._authority_getter()
        if store is None or agent_run_id is None or session_id is None:
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="create and bind session, run, and ModelIOStore authority before provider use",
            )
        return store, agent_run_id, session_id

    def prepare_outbound(
        self,
        boundary_kind: str,
        envelope: Mapping[str, Any],
        *,
        turn_id: str | None = None,
        context_sha256: str | None = None,
        source_revision_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist canonical outbound bytes before streaming the same bytes into worker memory."""

        store, agent_run_id, session_id = self.require_authority()
        payload = canonical_json_bytes(dict(envelope))
        source_event_id = "sdkout-" + secrets.token_hex(16)
        try:
            ack = store.prepare_outbound(
                session_id=session_id,
                agent_run_id=agent_run_id,
                source_event_id=source_event_id,
                boundary_kind=boundary_kind,
                payload=payload,
                turn_id=turn_id,
                context_sha256=context_sha256,
                source_revision_id=source_revision_id,
            )
            validate_ack(
                ack,
                expected_payload_sha256=hashlib.sha256(payload).hexdigest(),
                expected_payload_bytes=len(payload),
                expected_delivery_state="prepared",
            )
        except Exception as error:
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="repair exact outbound model-I/O persistence before retrying",
            ) from error
        transfer_id = "jo-" + secrets.token_hex(16)
        try:
            response: dict[str, Any] = {}
            for frame in chunk_payload(payload, transfer_id):
                response = self._request(
                    "journal.put",
                    session_id=self._worker_session_id,
                    turn_id=turn_id,
                    body={"boundary_kind": boundary_kind, "source_event_id": source_event_id, "chunk": frame},
                )
                if response.get("transfer_id") != transfer_id or response.get("index") != frame["index"]:
                    raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "journal.put")
            if response.get("complete") is not True:
                raise WorkerProtocolError(DENIED_MODEL_IO_ACK_TIMEOUT, "journal.put")
        except Exception:
            self.transition_outbound(dict(ack), "uncertain")
            raise
        return {"ack": dict(ack), "journal_id": transfer_id, "payload": payload}

    def transition_outbound(self, ack: Mapping[str, Any], delivery_state: str) -> dict[str, Any]:
        """Advance one outbound occurrence atomically and validate its state-bound ACK."""

        store, agent_run_id, _session_id = self.require_authority()
        model_io_id = ack.get("model_io_id")
        if not isinstance(model_io_id, str):
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="repair outbound ACK identity",
            )
        try:
            transition_digest = hashlib.sha256(
                canonical_json_bytes([agent_run_id, model_io_id, delivery_state]),
            ).hexdigest()
            result = store.transition_outbound(
                model_io_id=model_io_id,
                delivery_state=delivery_state,
                transition_source_id=f"sdkout:{delivery_state}:{transition_digest}",
            )
            return validate_ack(
                result,
                expected_payload_sha256=str(ack.get("payload_sha256")),
                expected_payload_bytes=int(ack.get("payload_bytes")),
                expected_model_io_id=model_io_id,
                expected_delivery_state=delivery_state,
            )
        except Exception as error:
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="repair atomic model-I/O delivery transition before continuing",
            ) from error

    def commit_inbound(self, frame: Mapping[str, Any], body: Mapping[str, Any]) -> None:
        """Commit a complete worker transfer before ACK and publish nothing after persistence failure."""

        store, agent_run_id, session_id = self.require_authority()
        clean = validate_journal_chunk(body)
        payload = self.assembler.accept(clean)
        if payload is None:
            return
        chunk = clean["chunk"]
        transfer_id = str(chunk["transfer_id"])
        turn_id = str(frame["turn_id"]) if frame.get("turn_id") is not None else None
        try:
            ack = store.commit_inbound(
                session_id=session_id,
                agent_run_id=agent_run_id,
                source_event_id=str(clean["source_event_id"]),
                boundary_kind=str(clean["boundary_kind"]),
                payload=payload,
                turn_id=turn_id,
                expected_payload_sha256=str(chunk["payload_sha256"]),
                expected_payload_bytes=int(chunk["payload_bytes"]),
            )
            validate_ack(
                ack,
                expected_payload_sha256=str(chunk["payload_sha256"]),
                expected_payload_bytes=int(chunk["payload_bytes"]),
                expected_delivery_state="committed",
            )
        except Exception as error:
            self._kill_worker()
            raise WorkerProtocolError(DENIED_MODEL_IO_PERSISTENCE, "journal.commit") from error
        with self._state_lock:
            self.inbound_payloads[transfer_id] = payload
            self.inbound_model_io_ids[transfer_id] = str(ack["model_io_id"])
        self.assembler.consume(transfer_id)
        self._send_oneway(
            "journal.ack",
            body={"transfer_id": transfer_id, "ack": dict(ack)},
            turn_id=turn_id,
        )

    def take_inbound(self, transfer_id: Any) -> dict[str, Any]:
        """Consume and decode one committed inbound SDK JSON object exactly once."""

        value, _model_io_id = self.take_inbound_record(transfer_id)
        return value

    def take_inbound_record(self, transfer_id: Any) -> tuple[dict[str, Any], str]:
        """Consume one committed payload together with its immutable model-I/O occurrence identity."""

        if not isinstance(transfer_id, str):
            raise WorkerProtocolError(field="journal_id")
        with self._state_lock:
            payload = self.inbound_payloads.pop(transfer_id, None)
            model_io_id = self.inbound_model_io_ids.pop(transfer_id, None)
        if payload is None or model_io_id is None:
            raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "journal_id")
        try:
            value = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise WorkerProtocolError(field="journal.payload") from error
        if not isinstance(value, Mapping):
            raise WorkerProtocolError(field="journal.payload")
        return dict(value), model_io_id

    def settle_turn_outbound(self, turn_id: str, delivery_state: str) -> None:
        """Attempt every accepted occurrence and retain unresolved ACK metadata for recovery."""

        with self._state_lock:
            model_io_ids = list(self.outbound_by_turn.get(turn_id, []))
        settled: set[str] = set()
        failures: list[ClaudeSdkAdapterError] = []
        commit_failed = False
        for model_io_id in model_io_ids:
            with self._state_lock:
                metadata = self.outbound_ack_metadata.get(model_io_id)
            if metadata is None:
                continue
            ack = {"model_io_id": model_io_id, **metadata}
            target_state = "uncertain" if delivery_state == "committed" and commit_failed else delivery_state
            try:
                self.transition_outbound(ack, target_state)
                settled.add(model_io_id)
            except ClaudeSdkAdapterError as error:
                failures.append(error)
                if target_state == "committed":
                    commit_failed = True
                    try:
                        self.transition_outbound(ack, "uncertain")
                        settled.add(model_io_id)
                    except ClaudeSdkAdapterError:
                        pass
        with self._state_lock:
            if settled:
                self.outbound_by_turn[turn_id] = [item for item in model_io_ids if item not in settled]
                for model_io_id in settled:
                    self.outbound_ack_metadata.pop(model_io_id, None)
            if not self.outbound_by_turn.get(turn_id):
                self.outbound_by_turn.pop(turn_id, None)
        if failures:
            raise failures[0]

    def track_turn_outbound(self, turn_id: str, ack: Mapping[str, Any]) -> None:
        """Retain an accepted user-message ACK until a clean terminal SDK result settles the turn."""

        model_io_id = ack.get("model_io_id")
        if not isinstance(model_io_id, str):
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="repair outbound ACK identity",
            )
        with self._state_lock:
            self.outbound_by_turn.setdefault(turn_id, []).append(model_io_id)
            self.outbound_ack_metadata[model_io_id] = {
                "payload_sha256": ack.get("payload_sha256"),
                "payload_bytes": ack.get("payload_bytes"),
                "delivery_state": "accepted",
            }

    def mark_outbound_uncertain(self, ack: Mapping[str, Any]) -> None:
        """Best-effort an unresolved prepared or accepted occurrence to terminal uncertainty."""

        try:
            if ack.get("delivery_state") in {"prepared", "accepted"}:
                self.transition_outbound(ack, "uncertain")
        except ClaudeSdkAdapterError:
            pass

    def clear_inbound(self) -> None:
        """Discard unpublished inbound transfer state after worker failure."""

        with self._state_lock:
            self.inbound_payloads.clear()
            self.inbound_model_io_ids.clear()


__all__ = ["ClaudeModelIOJournal"]
