"""SupervisorProviderCapturePart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    KaizenDenied,
    TURN_RUNNING,
    TURN_TERMINAL,
    _Namespace,
    agent_runs,
    hashlib,
    json,
    validate_inline_payload,
    validate_provider_chunk,
    validate_provider_event,
    validate_provider_pair,
)


class SupervisorProviderCapturePart:
    @staticmethod
    def _provider_capture_identity(event: Mapping[str, Any]) -> tuple[str, str, str, str]:
        """Return cache key, session engine, run agent_type, and run surface for one capture surface."""

        transport_id = str(event["transport_id"])
        provider = str(event["provider"])
        key = f"{transport_id}:{event['vendor_session_root_id']}"
        engine = "local_llm" if provider in ("ollama", "llama.cpp") else provider
        agent_type = provider if provider in ("codex", "claude") else "other"
        surface = (
            "hook-observed" if transport_id.endswith("-hook")
            else "vscode-extension" if transport_id.endswith("-vscode")
            else "cli"
        )
        return key, engine, agent_type, surface

    def _provider_capture_run(self, event: Mapping[str, Any]) -> tuple[str, str]:
        """Resolve or create one observed C1/T5 for a transport-scoped vendor session."""

        from ... import db, session_records

        key, engine, agent_type, surface = self._provider_capture_identity(event)
        with self._provider_capture_lock:
            session_id = self._provider_capture_sessions.get(key)
            if session_id:
                cached = db.fetch_one(
                    "SELECT state FROM agent_sessions WHERE id = ? AND controller = 'observed' "
                    "AND engine = ? AND vendor_session_root_id = ? AND is_test = 0",
                    (session_id, engine, key),
                )
                if cached is None:
                    self._provider_capture_sessions.pop(key, None)
                    self._provider_capture_runs.pop(key, None)
                    session_id = None
                elif cached[0] != "open":
                    raise KaizenDenied(
                        "DENIED_PROVIDER_SESSION_REUSE",
                        {
                            "transport_id": event["transport_id"],
                            "required_action": "start a fresh provider session with a new vendor session identity",
                        },
                        exit_code=2,
                    )
            if session_id is None:
                row = db.fetch_one(
                    "SELECT id,state FROM agent_sessions WHERE controller = 'observed' AND engine = ? "
                    "AND vendor_session_root_id = ? AND is_test = 0 ORDER BY created_at,id LIMIT 1",
                    (engine, key),
                )
                if row is not None:
                    if row[1] != "open":
                        raise KaizenDenied(
                            "DENIED_PROVIDER_SESSION_REUSE",
                            {
                                "transport_id": event["transport_id"],
                                "required_action": "start a fresh provider session with a new vendor session identity",
                            },
                            exit_code=2,
                        )
                    session_id = str(row[0])
                else:
                    result = session_records.session_start(_Namespace(
                        payload_json=json.dumps({
                            "controller": "observed", "mode": "hooked", "engine": engine,
                            "auth_mode": "none", "vendor_session_root_id": key,
                            "vendor_thread_id": event.get("vendor_thread_id"),
                            "state": "open",
                            "summary": f"observed {event['transport_id']} conversation",
                        }),
                        test=False,
                    ))
                    session_id = str(result["id"])
                self._provider_capture_sessions[key] = session_id
            run_id = self._provider_capture_runs.get(key)
            if run_id:
                state = self._safe_reduce(run_id)
                if state is None or state.get("terminal"):
                    self._provider_capture_runs.pop(key, None)
                    run_id = None
            if run_id is None:
                row = db.fetch_one(
                    "SELECT id FROM agent_runs WHERE session_id = ? AND is_test = 0 "
                    "ORDER BY created_at DESC,id DESC LIMIT 1",
                    (session_id,),
                )
                if row is not None:
                    candidate = str(row[0])
                    state = self._safe_reduce(candidate)
                    if state is not None and not state.get("terminal"):
                        run_id = candidate
                if run_id is None:
                    result = agent_runs.agent_run_start(_Namespace(
                        payload_json=json.dumps({
                            "agent_type": agent_type, "surface": surface, "session_id": session_id,
                            "engine": engine, "auth_mode": "none",
                            "summary": f"observed {event['transport_id']} provider lifecycle", "body": "",
                        }),
                        summary=None, body=None, task_id=None, agent_type=None, surface=None,
                        test=False,
                    ))
                    run_id = str(result["id"])
                    self._record_ownership(run_id)
                self._provider_capture_runs[key] = run_id
            return session_id, run_id

    def _handle_capture_record(self, args: dict[str, Any]) -> dict[str, Any]:
        """Validate one provider-event-v1 delivery and ACK only its committed Turso occurrence."""

        if not readiness.domain_ready(self, "model_provider_writes"):
            return self._model_io_unavailable()
        try:
            if not isinstance(args, dict) or set(args) not in (
                {"event", "payload"}, {"event", "chunk"},
            ):
                raise KaizenDenied(
                    "DENIED_PROVIDER_EVENT_INVALID",
                    {
                        "field": "args",
                        "required_action": "capture/record needs event plus exactly one payload or chunk",
                    },
                    exit_code=2,
                )
            event = validate_provider_event(args.get("event"))
            if "payload" in args:
                payload = validate_inline_payload(args["payload"])
                replay = self._provider_io_store.replay_ack(
                    event,
                    payload_sha256=hashlib.sha256(payload).hexdigest(),
                    payload_bytes=len(payload),
                )
                if replay is not None:
                    self._settle_provider_capture(event, replay)
                    return replay
            else:
                chunk, _decoded = validate_provider_chunk(args["chunk"])
                replay = self._provider_io_store.replay_ack(
                    event,
                    payload_sha256=str(chunk["payload_sha256"]),
                    payload_bytes=int(chunk["payload_bytes"]),
                )
                if replay is not None:
                    self._settle_provider_capture(event, replay)
                    return replay
                payload, next_index = self._provider_chunk_assembler.accept(event, args["chunk"])
                if payload is None:
                    return {
                        "status": "CONTINUE", "type": "provider_io_chunk_continue",
                        "transfer_id": chunk["transfer_id"], "next_index": next_index,
                    }
            session_id, run_id = self._provider_capture_run(event)
            ack = self._provider_io_store.record(
                event, payload, session_id=session_id, agent_run_id=run_id,
            )
            self._settle_provider_capture(event, ack)
            return ack
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- raw provider payloads never enter logs/errors
            self.log(f"provider-I/O capture failed: {type(error).__name__}")
            return {
                "status": "ERROR", "code": "ERROR_PROVIDER_IO_CAPTURE",
                "required_action": "repair provider-I/O persistence before retrying this exact event",
            }

    def _handle_capture_record_pair(self, args: dict[str, Any]) -> dict[str, Any]:
        """Assemble one hook occurrence-plus-gap pair and ACK only their shared Turso COMMIT."""

        if not readiness.domain_ready(self, "model_provider_writes"):
            return self._model_io_unavailable()
        try:
            if not isinstance(args, dict) or set(args) != {"pair", "member", "chunk"}:
                raise KaizenDenied(
                    "DENIED_PROVIDER_IO_PAIR_FORMAT",
                    {
                        "field": "args",
                        "required_action": "pair capture requires exactly pair, member, and chunk",
                    },
                    exit_code=2,
                )
            pair = validate_provider_pair(args.get("pair"))
            replay = self._provider_io_store.replay_pair_ack(pair)
            if replay is not None:
                self._provider_pair_assembler.clear()
                return replay
            payloads, next_member, next_index = self._provider_pair_assembler.accept(args)
            if payloads is None:
                return {
                    "status": "CONTINUE",
                    "type": "provider_io_pair_continue",
                    "pair_id": pair["pair_id"],
                    "next_member": next_member,
                    "next_index": next_index,
                }
            session_id, run_id = self._provider_capture_run(pair["occurrence_event"])
            return self._provider_io_store.record_pair(
                pair,
                payloads[0],
                payloads[1],
                session_id=session_id,
                agent_run_id=run_id,
            )
        except KaizenDenied as denied:
            self._provider_pair_assembler.clear()
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- raw provider payloads never enter logs/errors
            self._provider_pair_assembler.clear()
            self.log(f"provider-I/O atomic pair capture failed: {type(error).__name__}")
            return {
                "status": "ERROR",
                "code": "ERROR_PROVIDER_IO_PAIR_CAPTURE",
                "required_action": "repair atomic provider-I/O persistence before retrying this exact pair",
            }

    def _settle_provider_capture(
        self,
        event: Mapping[str, Any],
        ack: Mapping[str, Any],
        *,
        hook_attested: bool = False,
    ) -> None:
        """Idempotently terminalize a generic observed lifecycle after its durable session_end."""

        if event.get("capture_kind") != "session_end":
            return
        if str(event.get("transport_id") or "").endswith("-hook") and not hook_attested:
            return
        from ... import db

        session_id = str(ack.get("session_id") or "")
        run_id = str(ack.get("agent_run_id") or "")
        if not session_id or not run_id:
            raise RuntimeError("provider session_end ACK lacks durable linkage")
        key, _engine, _agent_type, _surface = self._provider_capture_identity(event)
        with self._provider_capture_lock:
            state = self._safe_reduce(run_id)
            if state is None:
                raise RuntimeError("provider session_end run is unreadable")
            if not state.get("terminal"):
                agent_runs.agent_run_finalize(_Namespace(
                    agent_run_id=run_id,
                    conclusion="success",
                    summary=f"observed {event['transport_id']} lifecycle ended",
                    body="",
                ))

            def close_session(conn: Any, _attempt: int) -> None:
                updated = conn.execute(
                    "UPDATE agent_sessions SET state = 'closed' WHERE id = ? AND is_test = 0",
                    (session_id,),
                )
                if getattr(updated, "rowcount", 1) != 1:
                    raise RuntimeError("provider session_end session is missing")
                row = conn.execute(
                    "SELECT state FROM agent_sessions WHERE id = ? AND is_test = 0", (session_id,),
                ).fetchone()
                if row is None or row[0] != "closed":
                    raise RuntimeError("provider session_end session did not close")

            db.write_tx(close_session)
            self._clear_ownership(run_id)
            if self._provider_capture_runs.get(key) == run_id:
                self._provider_capture_runs.pop(key, None)
            if self._provider_capture_sessions.get(key) == session_id:
                self._provider_capture_sessions.pop(key, None)

    def _handle_session_revise(self, args: dict[str, Any]) -> dict[str, Any]:
        """Persist a user-edited copy as a new immutable revision occurrence."""

        if not readiness.domain_ready(self, "model_provider_writes"):
            return self._model_io_unavailable()
        try:
            return self._history_service.revise(args)
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- edited payloads never enter logs or errors
            self.log(f"model-I/O revision failed: {type(error).__name__}")
            return {"status": "ERROR", "code": "ERROR_MODEL_IO_REVISION",
                    "required_action": "repair the revision record boundary before retrying"}

    def _handle_session_audit_mode(self, args: dict[str, Any]) -> dict[str, Any]:
        """Set one Claude conversation's daemon-enforced Audit Output gate while it is idle."""

        if set(args) != {"agent_run_id", "enabled"} or not isinstance(args.get("enabled"), bool):
            return {
                "status": "DENIED",
                "code": "DENIED_AUDIT_MODE_FIELDS_REQUIRED",
                "required_action": "provide exactly agent_run_id and boolean enabled",
            }
        agent_run_id = args.get("agent_run_id")
        if not isinstance(agent_run_id, str) or not agent_run_id:
            return {
                "status": "DENIED",
                "code": "DENIED_AUDIT_MODE_FIELDS_REQUIRED",
                "required_action": "provide exactly agent_run_id and boolean enabled",
            }
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._not_live_session_denial(agent_run_id)
        if session.engine != "claude" or not readiness.domain_ready(self, "model_provider_writes"):
            return {
                "status": "DENIED",
                "code": "DENIED_AUDIT_OUTPUT_UNAVAILABLE",
                "agent_run_id": agent_run_id,
                "required_action": "use a live Claude conversation with verified model-I/O persistence",
            }
        with session.lock:
            if session.state == TURN_RUNNING:
                return {
                    "status": "DENIED",
                    "code": "DENIED_AUDIT_MODE_TURN_ACTIVE",
                    "agent_run_id": agent_run_id,
                    "turn_state": session.state,
                    "required_action": "change Audit Output only before starting the next turn",
                }
            if session.state == TURN_TERMINAL:
                return self._not_live_session_denial(agent_run_id)
            session.audit_output = args["enabled"]
            enabled = session.audit_output
        return {"status": "OK", "agent_run_id": agent_run_id, "audit_output": enabled}

