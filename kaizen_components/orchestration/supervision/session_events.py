"""SupervisorSessionEventsPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    Mapping,
    SESSION_LONG_POLL_MAX_S,
    TURN_IDLE,
    TURN_RUNNING,
    TURN_TERMINAL,
    _LOOPBACK_RESPONSE_BUDGET,
    _SHUTDOWN_DRIVEN_JOIN_SECONDS,
    json,
    normalize_engine,
    threading,
    time,
)
from .continuation_history import SupervisorContinuationHistoryPart


class SupervisorSessionEventsPart:
    def _handle_session_events(self, args: dict[str, Any]) -> dict[str, Any]:
        """Replay a driven or observed run's authoritative T6 events (connect-per-call). WHERE agent_run_id=? AND
        sequence_no>? ORDER BY sequence_no LIMIT ?. ``since=0`` (default) returns full history (the
        webview replay depends on this gapless-from-1 cursor). Long-poll: return immediately if events
        exist or wait<=0; else poll every 0.5s up to min(wait, SESSION_LONG_POLL_MAX_S). A terminal run
        never waits (its stream is closed). cursor is the max sequence_no returned (or ``since`` when
        empty); terminal/terminal_state come from the reduced run state.

        Only driven app-server runs and runs linked to an observed C1 are readable here. Other ledger
        runs remain outside the conversation API."""
        agent_run_id = args.get("agent_run_id")
        if not agent_run_id:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": "session/events needs an agent_run_id"}
        controller = self._conversation_run_controller(str(agent_run_id))
        if controller is None:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_NOT_DRIVEN",
                    "agent_run_id": agent_run_id,
                    "required_action": "session/events accepts driven or observed conversation runs only"}
        since_raw = args.get("since", 0)
        delta_requested = "delta_since" in args
        delta_since_raw = args.get("delta_since", 0)
        limit_raw = args.get("limit", 500)
        wait_raw = args.get("wait", 0.0)
        if isinstance(since_raw, bool) or not isinstance(since_raw, int) or since_raw < 0:
            return {"status": "DENIED", "code": "DENIED_EVENTS_CURSOR_INVALID",
                    "required_action": "since must be a nonnegative integer"}
        if (isinstance(delta_since_raw, bool) or not isinstance(delta_since_raw, int)
                or delta_since_raw < 0):
            return {"status": "DENIED", "code": "DENIED_DELTA_CURSOR_INVALID",
                    "required_action": "delta_since must be a nonnegative integer"}
        if isinstance(limit_raw, bool) or not isinstance(limit_raw, int) or limit_raw < 0:
            return {"status": "DENIED", "code": "DENIED_EVENTS_LIMIT_INVALID",
                    "required_action": "limit must be a nonnegative integer"}
        if isinstance(wait_raw, bool) or not isinstance(wait_raw, (int, float)) or wait_raw < 0:
            return {"status": "DENIED", "code": "DENIED_EVENTS_WAIT_INVALID",
                    "required_action": "wait must be a nonnegative number"}
        since = since_raw
        delta_since = delta_since_raw
        limit = min(limit_raw, 500)
        wait = float(wait_raw)
        clock = self._clock or __import__("time").monotonic
        sleep = self._sleep or __import__("time").sleep

        events = self._read_run_events(str(agent_run_id), since, limit)
        delta_state = self._run_delta_state(
            str(agent_run_id), controller, delta_since,
        ) if delta_requested else None
        terminal, terminal_state = self._driven_terminal(str(agent_run_id))
        if events or (delta_state is not None and (delta_state[0] or delta_state[2])) or wait <= 0 or terminal:
            return self._events_payload(
                str(agent_run_id), events, since, terminal, terminal_state, controller,
                delta_state=delta_state,
            )

        # Long-poll: 0.5s poll-sleep loop up to the capped wait; a run that terminalizes mid-poll stops.
        deadline = clock() + min(wait, SESSION_LONG_POLL_MAX_S)
        while clock() < deadline:
            sleep(0.5)
            events = self._read_run_events(str(agent_run_id), since, limit)
            delta_state = self._run_delta_state(
                str(agent_run_id), controller, delta_since,
            ) if delta_requested else None
            terminal, terminal_state = self._driven_terminal(str(agent_run_id))
            if events or (delta_state is not None and (delta_state[0] or delta_state[2])) or terminal:
                break
        return self._events_payload(
            str(agent_run_id), events, since, terminal, terminal_state, controller,
            delta_state=delta_state,
        )

    def _run_delta_state(self, agent_run_id: str, controller: str,
                         since: int) -> tuple[list[dict[str, Any]], int, bool]:
        """Read live ephemeral deltas without consuming them; observed runs never stream."""

        if controller != "driven":
            return [], since, False
        session = self._get_driven(agent_run_id)
        if session is None:
            return [], 0, since > 0  # daemon restart/deregistration lost the ephemeral ring
        return session.read_deltas(since)

    def _events_payload(self, agent_run_id: str, events: list[dict[str, Any]], since: int,
                        terminal: bool, terminal_state: str | None, controller: str = "driven",
                        *, delta_state: tuple[list[dict[str, Any]], int, bool] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": "OK", "agent_run_id": agent_run_id, "events": [],
            "cursor": since, "terminal": terminal, "controller": controller,
            "turn_state": (
                self._driven_turn_state(agent_run_id, terminal)
                if controller == "driven" else (TURN_TERMINAL if terminal else "open")
            ),
            "truncated": False,
        }
        if delta_state is not None:
            payload["deltas"], payload["delta_cursor"], payload["delta_dropped"] = delta_state
        if terminal_state is not None:
            payload["terminal_state"] = terminal_state
        batched: list[dict[str, Any]] = payload["events"]
        for event in events:
            candidate = {**payload, "events": [*batched, event], "cursor": event["sequence_no"]}
            if self._response_bytes(candidate) <= _LOOPBACK_RESPONSE_BUDGET:
                batched.append(event)
                payload["cursor"] = event["sequence_no"]
                continue
            if batched:
                payload["truncated"] = True
                break
            # A legacy event may predate body caps. Consume it gaplessly with explicit metadata rather
            # than making its entire run unreplayable behind an oversized frame.
            safe_event = {
                "sequence_no": event["sequence_no"],
                "event_kind": event.get("event_kind"),
                "marker": event.get("marker"),
                "summary": str(event.get("summary") or "")[:256],
                "correlation_id": event.get("correlation_id"),
                "code": event.get("code"),
                "body": None,
                "body_omitted": True,
                "body_omission_code": "PAYLOAD_TOO_LARGE",
            }
            batched.append(safe_event)
            payload["cursor"] = event["sequence_no"]
            payload["truncated"] = len(events) > 1
            payload["body_omitted"] = True
            break
        payload["events_remaining"] = max(0, len(events) - len(batched))
        return payload

    def _driven_turn_state(self, agent_run_id: str, terminal: bool | None = None) -> str:
        session = self._get_driven(agent_run_id)
        if session is not None:
            return session.turn_state
        if terminal is None:
            terminal, _ = self._driven_terminal(agent_run_id)
        return TURN_TERMINAL if terminal else TURN_IDLE

    def _read_run_events(self, agent_run_id: str, since: int, limit: int) -> list[dict[str, Any]]:
        """Connect-per-call read of a run's T6 events after ``since`` (the gapless sequence_no cursor).
        Returns the webview WireEvent shape (sequence_no/event_kind/marker/summary/correlation_id/code/
        body plus durable provider/model attribution on assistant chat messages)."""
        from ... import db

        rows = db.fetch_all(
            "SELECT sequence_no, event_kind, marker, summary, correlation_id, code, body "
            "FROM agent_events WHERE agent_run_id = ? AND sequence_no > ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY sequence_no LIMIT ?",
            (agent_run_id, since, max(0, limit)),
        )
        events: list[dict[str, Any]] = []
        assistant_messages: list[dict[str, Any]] = []
        for row in rows:
            event = {
                "sequence_no": row[0], "event_kind": row[1], "marker": row[2], "summary": row[3],
                "correlation_id": row[4], "code": row[5], "body": row[6],
            }
            if row[1] == "chat_message":
                try:
                    message = json.loads(row[6]) if row[6] else {}
                except (TypeError, ValueError):
                    message = {}
                if isinstance(message, Mapping) and message.get("role") == "assistant":
                    assistant_messages.append(event)
            if row[1] == "turn":
                turn_id = row[4]
                try:
                    body = json.loads(row[6]) if row[6] else {}
                    if isinstance(body, Mapping) and isinstance(body.get("turn_id"), str):
                        turn_id = body["turn_id"]
                except (TypeError, ValueError):
                    pass
                if isinstance(turn_id, str) and turn_id:
                    event["turn_id"] = turn_id
            events.append(event)
        attribution = self._durable_reply_attribution(agent_run_id) if assistant_messages else None
        if attribution is not None:
            for event in assistant_messages:
                event.update(attribution)
        return events

    @staticmethod
    def _durable_reply_attribution(agent_run_id: str) -> dict[str, str] | None:
        """Project one reply label from its persisted T5/profile rows; never infer from live selection."""
        from ... import db

        try:
            row = db.fetch_one(
                "SELECT engine, model FROM agent_runs WHERE id = ? AND is_test = 0",
                (agent_run_id,),
            )
        except Exception:  # noqa: BLE001 -- optional attribution must not make durable transcript unreadable
            return None
        if row is None:
            return None
        engine = normalize_engine(row[0])
        model = row[1]
        if not engine or not isinstance(model, str) or not model or model != model.strip():
            return None
        provider = engine
        if engine == "local_llm":
            try:
                effective = SupervisorContinuationHistoryPart._durable_effective_profile(agent_run_id)
            except Exception:  # noqa: BLE001 -- the exact-unavailable fallback is safer than guessed provenance
                return None
            if effective is None or effective.get("model") != model:
                return None
            provider = effective.get("platform")
        if not isinstance(provider, str) or not provider or provider != provider.strip():
            return None
        return {"provider": provider, "model": model}

    def _driven_terminal(self, agent_run_id: str) -> tuple[bool, str | None]:
        """Terminal state for the events stream: prefer the LIVE driven session's done/result, else the
        reduced ledger state (a run finalized+deregistered still answers terminal from its events)."""
        state = self._safe_reduce(agent_run_id)
        if state is None:
            return False, None
        return bool(state["terminal"]), state.get("terminal_state")

    def _conversation_run_controller(self, agent_run_id: str) -> str | None:
        """Return the public conversation controller for a replayable run, else None."""
        with self._driven_lock:
            if agent_run_id in self._driven:
                return "driven"
        from ... import db

        row = db.fetch_one(
            "SELECT ar.surface, s.controller FROM agent_runs ar "
            "LEFT JOIN agent_sessions s ON s.id = ar.session_id "
            "WHERE ar.id = ? AND ar.is_test = 0 AND s.is_test = 0",
            (agent_run_id,),
        )
        if row and row[0] == "app-server":
            return "driven"
        if row and row[1] == "observed":
            return "observed"
        return None

    def _get_driven(self, agent_run_id: str) -> Any:
        with self._driven_lock:
            return self._driven.get(agent_run_id)

    def _handle_session_steer(self, args: dict[str, Any]) -> dict[str, Any]:
        """Proxy a mid-turn steer to the driven adapter (inject-next-iteration). Unknown/finished run ->
        DENIED_AGENT_RUN_NOT_DRIVEN; no active turn -> the adapter's DENIED_NO_ACTIVE_TURN surfaces."""
        agent_run_id = args.get("agent_run_id")
        instruction = args.get("instruction")
        if not (agent_run_id and instruction):
            return {"status": "DENIED", "code": "DENIED_STEER_FIELDS_REQUIRED",
                    "required_action": "session/steer needs an agent_run_id and instruction"}
        session = self._get_driven(str(agent_run_id))
        if session is None:
            return self._not_live_session_denial(str(agent_run_id))
        if session.turn_state != TURN_RUNNING:
            return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                    "agent_run_id": agent_run_id, "turn_state": session.turn_state,
                    "required_action": "steer is accepted only while a turn is running"}

        try:
            return dict(session.adapter.steer(str(instruction)))
        except Exception as error:  # adapter-specific structured refusal
            payload = getattr(error, "payload", None)
            if callable(payload):
                return payload()
            return {"status": "ERROR", "code": "ERROR_SESSION_STEER",
                    "required_action": "the adapter rejected the steer; inspect session/events"}

    def _handle_session_interrupt(self, args: dict[str, Any]) -> dict[str, Any]:
        """Proxy an interrupt to the driven adapter (honored at the next loop top; non-preemptive).
        Unknown/finished run -> DENIED_AGENT_RUN_NOT_DRIVEN."""
        agent_run_id = args.get("agent_run_id")
        if not agent_run_id:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": "session/interrupt needs an agent_run_id"}
        session = self._get_driven(str(agent_run_id))
        if session is None:
            return self._not_live_session_denial(str(agent_run_id))
        if session.turn_state != TURN_RUNNING:
            return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE",
                    "agent_run_id": agent_run_id, "turn_state": session.turn_state,
                    "required_action": "interrupt is accepted only while a turn is running"}
        return dict(session.adapter.interrupt())

    def _handle_session_kill(self, args: dict[str, Any]) -> dict[str, Any]:
        """Permanently stop a driven run: deny every parked approval waiter (fail-closed), kill the
        adapter (closes any open turn close_canceled), then T8-finalize canceled. Unknown/finished run ->
        DENIED_AGENT_RUN_NOT_DRIVEN. The turn thread's own finalize races this one; whoever wins writes
        the terminal marker (T8 refuses the second), so kill reports killed truthfully either way."""
        agent_run_id = args.get("agent_run_id")
        if not agent_run_id:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED",
                    "required_action": "session/kill needs an agent_run_id"}
        session = self._get_driven(str(agent_run_id))
        if session is None:
            return self._not_live_session_denial(str(agent_run_id))
        denied = session.deny_all_waiters()   # parked asks fail closed BEFORE the adapter dies
        session.mark_terminal()
        termination_proven = self._kill_adapter_proven(session.adapter)
        if session.thread is not None and session.thread is not threading.current_thread():
            session.thread.join(timeout=2.0)
            termination_proven = termination_proven and not session.thread.is_alive()
        if not termination_proven:
            self.log(f"driven kill termination unproven ({agent_run_id})")
        # Finalize canceled directly; a worker racing to finish sees terminal and never writes T8.
        self._finalize_driven(str(agent_run_id), "canceled", {
            "status": "CANCELED", "error_code": "SESSION_KILLED", "fatal": True,
        }, termination_proven=termination_proven)
        if not termination_proven:
            return {
                **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                "killed": False, "waiters_denied": denied, "terminal": True,
                "turn_state": TURN_TERMINAL,
            }
        return {"status": "OK", "agent_run_id": agent_run_id, "killed": True,
                "waiters_denied": denied, "terminal": True, "turn_state": TURN_TERMINAL}

    def _shutdown_driven(self) -> bool:
        """Teardown every live driven session BEFORE loopback stops: deny waiters (fail-closed), kill the
        adapter, join the turn thread briefly, then force-finalize any run left non-terminal. Unproved
        sessions retain their registry, runtime, policy gate, ownership, and writer claim for recovery.
        Idempotent; never raises past shutdown; return whether every owned termination was proven."""
        with self._driven_lock:
            sessions = list(self._driven.values())
        all_terminated = True
        terminations: list[tuple[DrivenSession, bool]] = []
        for session in sessions:
            session.mark_terminal()
            termination_proven = False
            try:
                session.deny_all_waiters()
                termination_proven = self._kill_adapter_proven(session.adapter)
            except Exception:  # noqa: BLE001 -- teardown must not raise past shutdown
                pass
            terminations.append((session, termination_proven))
        join_deadline = time.monotonic() + _SHUTDOWN_DRIVEN_JOIN_SECONDS
        for session, termination_proven in terminations:
            if session.thread is not None:
                session.thread.join(timeout=max(0.0, join_deadline - time.monotonic()))
                termination_proven = termination_proven and not session.thread.is_alive()
            all_terminated = all_terminated and termination_proven
            if not termination_proven:
                continue
            try:
                state = self._safe_reduce(session.agent_run_id)
                if state is None or not state["terminal"]:
                    # Truthful shutdown finalization. An idle-clean run -- its last turn closed close_ok
                    # with no open turn/tool-call/child/approval -- was a fully successful conversation
                    # sitting idle; finalize it success/close_ok so C7/history read completed, not the
                    # misleading canceled/failed a blanket DAEMON_SHUTDOWN produced. It stays resumable
                    # exactly as an explicit session/close does (terminal + C1 row retained). A mid-turn
                    # or unproven-termination run keeps the canceled path (recorded truth).
                    if state is not None and state.get("idle_clean_success"):
                        with session.lock:
                            success_result = (
                                session.result.as_dict() if session.result is not None
                                else {"status": "OK"}
                            )
                        self._finalize_driven(
                            session.agent_run_id, "success", success_result,
                            termination_proven=True,
                        )
                    else:
                        self._finalize_driven(session.agent_run_id, "canceled", {
                            "status": "CANCELED", "error_code": "DAEMON_SHUTDOWN", "fatal": True,
                        }, termination_proven=True)
                elif session.writer_claim_token is not None:
                    token = session.writer_claim_token
                    approvals_reconciled = self._reconcile_approval_orphans(
                        exclude_run_ids={session.agent_run_id},
                    )
                    if self._release_claim(
                        token, termination_proven=approvals_reconciled,
                    ):
                        session.clear_writer_claim(token)
                deregistered = self._deregister_driven(session.agent_run_id)
                if deregistered is not None:
                    deregistered.deny_all_waiters()
                    self._unregister_session_policy_gate(session.agent_run_id)
                    self._cleanup_vendor_runtime(session.adapter)
                    self._clear_ownership(session.agent_run_id)
            except Exception:  # noqa: BLE001 -- teardown finalize is best-effort
                all_terminated = False
        return all_terminated

