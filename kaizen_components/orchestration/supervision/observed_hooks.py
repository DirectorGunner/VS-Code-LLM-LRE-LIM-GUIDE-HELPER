"""SupervisorObservedHooksPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    KaizenDenied,
    _Namespace,
    agent_runs,
    hashlib,
    json,
    validate_provider_event,
    validate_provider_pair,
)


class SupervisorObservedHooksPart:
    def _record_observed_payload(self, payload: dict[str, Any],
                                 response: dict[str, Any] | None = None,
                                 *,
                                 hook_exact: tuple[str, bytes] | None = None) -> dict[str, Any]:
        """Append one observed hook delivery under the vendor session's current linked T5."""
        from .. import hooked

        vendor_session_id = str(payload.get("session_id") or "").strip()
        event = str(payload.get("hook_event_name") or "")
        if not vendor_session_id:
            return {"recorded": False, "code": "OBSERVED_SESSION_ID_MISSING"}

        with self._hook_runs_lock:
            if event == hooked.SESSION_START:
                run_id, deduplicated = self._start_observed_lifecycle(vendor_session_id, payload)
                if hook_exact is not None:
                    self._capture_observed_hook(run_id, payload, hook_exact)
                return {"recorded": True, "session_id": self._hook_sessions[vendor_session_id],
                        "agent_run_id": run_id, "deduplicated": deduplicated}
            if event == hooked.SESSION_END:
                run_id = self._hook_run_for(vendor_session_id, create=False)
                if run_id is not None and hook_exact is not None:
                    self._capture_observed_hook(run_id, payload, hook_exact)
                return self._end_observed_lifecycle(vendor_session_id, payload)

            run_id = self._hook_run_for(vendor_session_id, create=True)
            if run_id is None:
                return {"recorded": False, "code": "OBSERVED_RUN_UNAVAILABLE"}
            captured = hook_exact is not None
            if hook_exact is not None:
                self._capture_observed_hook(run_id, payload, hook_exact)

            if event == hooked.USER_PROMPT_SUBMIT:
                chat_source = (
                    f"provider-hook:{hook_exact[0]}"
                    if captured else
                    self._record_observed_chat(run_id, "user", str(payload.get("prompt") or ""))
                )
                self._record_observed_policy_point(
                    run_id, payload, response or {}, source_event_id=f"{chat_source}-policy"
                )
            elif event == hooked.PRE_TOOL_USE:
                self._record_observed_policy_point(run_id, payload, response or {})
            elif event == hooked.STOP:
                message = payload.get("last_assistant_message")
                if isinstance(message, str) and message:
                    chat_source = (
                        f"provider-hook:{hook_exact[0]}"
                        if captured else
                        self._record_observed_chat(run_id, "assistant", message)
                    )
                    stop_source = f"{chat_source}-stop"
                else:
                    stop_source = self._turn_scoped_source_id(run_id, "stop-empty", payload)
                self._record_observed_hook_point(
                    run_id, "Stop", source_event_id=stop_source, code="stop"
                )
            elif event == hooked.STOP_FAILURE:
                self._record_observed_stop_failure(run_id, payload)
            elif event in hooked.RECORD_ONLY_EVENTS:
                source_event_id = self._turn_scoped_source_id(
                    run_id,
                    self._safe_hook_code(event),
                    payload,
                )
                self._record_observed_hook_point(
                    run_id,
                    event,
                    source_event_id=source_event_id,
                    code=self._safe_hook_code(event),
                )
            else:
                return {"recorded": False, "code": "OBSERVED_EVENT_INVALID"}
            return {"recorded": True, "session_id": self._hook_sessions[vendor_session_id],
                    "agent_run_id": run_id}

    def _capture_observed_hook(
        self,
        run_id: str,
        payload: Mapping[str, Any],
        hook_exact: tuple[str, bytes],
    ) -> dict[str, Any]:
        """Commit exact Claude hook bytes through the same append-only provider-I/O plane."""

        from .. import hooked
        from ... import db

        ingress_event_id, raw = hook_exact
        hook_event = str(payload.get("hook_event_name") or "")
        capture_kind = hooked.OBSERVE_CAPTURE_KINDS.get(hook_event)
        if capture_kind is None:
            raise KaizenDenied(
                "DENIED_PROVIDER_EVENT_KIND",
                {
                    "hook_event_name": hook_event,
                    "required_action": "capture one supported Claude hook event",
                },
                exit_code=2,
            )
        display_text: Any = {
            hooked.SESSION_START: "Claude session started",
            hooked.USER_PROMPT_SUBMIT: payload.get("prompt"),
            hooked.PRE_TOOL_USE: payload.get("tool_name"),
            hooked.STOP: payload.get("last_assistant_message"),
            hooked.STOP_FAILURE: payload.get("last_assistant_message") or payload.get("error"),
            hooked.SESSION_END: payload.get("reason"),
        }.get(hook_event)
        if not isinstance(display_text, str) or len(display_text.encode("utf-8")) > 1024 * 1024:
            display_text = f"Claude {hook_event}"
        row = db.fetch_one("SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0", (run_id,))
        if row is None:
            raise KaizenDenied(
                "DENIED_PROVIDER_IO_RUN",
                {"agent_run_id": run_id, "required_action": "capture into one existing observed run"},
                exit_code=2,
            )
        event: dict[str, Any] = {
            "type": "provider-event-v1",
            "ingress_event_id": ingress_event_id,
            "provider": "claude",
            "transport_id": "claude-hook",
            "vendor_session_root_id": str(payload["session_id"]),
            "capture_kind": capture_kind,
            "visibility": "displayed_to_user",
            "display_text": display_text,
        }
        tool_use_id = payload.get("tool_use_id")
        if hook_event == hooked.PRE_TOOL_USE and isinstance(tool_use_id, str) and tool_use_id:
            event["vendor_turn_id"] = tool_use_id
            event["source_event_id"] = f"claude-tool-use:{tool_use_id}"
        occurrence_event = validate_provider_event(event)
        gap_text = (
            "Claude hooks expose partial lifecycle payloads only; CLI-versus-extension attribution and "
            "transient or hidden reasoning are not observable."
        )
        gap_payload = json.dumps(
            {
                "type": "capture_gap",
                "after_ingress_event_id": ingress_event_id,
                "reason": "claude_hook_partial_shared_unattributed",
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        gap_event = validate_provider_event({
            "type": "provider-event-v1",
            "ingress_event_id": f"{ingress_event_id}:gap-after",
            "provider": "claude",
            "transport_id": "claude-hook",
            "vendor_session_root_id": str(payload["session_id"]),
            "capture_kind": "gap",
            "visibility": "capture_gap",
            "display_text": gap_text,
        })
        pair = validate_provider_pair({
            "type": "provider_io_pair_v1",
            "pair_id": ingress_event_id,
            "occurrence_event": occurrence_event,
            "gap_event": gap_event,
            "occurrence_payload_bytes": len(raw),
            "occurrence_payload_sha256": hashlib.sha256(raw).hexdigest(),
            "gap_payload_bytes": len(gap_payload),
            "gap_payload_sha256": hashlib.sha256(gap_payload).hexdigest(),
        })
        pair_ack = self._provider_io_store.record_pair(
            pair,
            raw,
            gap_payload,
            session_id=str(row[0]),
            agent_run_id=run_id,
        )
        return pair_ack["occurrence"]

    @staticmethod
    def _hook_digest(value: Any) -> str:
        """Return a 128-bit hex digest of canonical JSON-native hook identity fields."""

        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def _session_start_source_id(self, payload: dict[str, Any]) -> str:
        """Stable SessionStart dedupe id over field-subset (session_id, source, model, transcript_path, cwd)."""
        stable = {key: payload.get(key) for key in (
            "session_id", "source", "model", "transcript_path", "cwd"
        )}
        return f"claude-session-start-{self._hook_digest(stable)}"

    def _observed_session_for(self, vendor_session_id: str, *, create: bool) -> str | None:
        """Resolve/create observed claude session for a vendor id; cache→DB truth; create-gated."""
        from ... import db, session_records

        cached = self._hook_sessions.get(vendor_session_id)
        if cached:
            row = db.fetch_one("SELECT id FROM agent_sessions WHERE id = ? AND is_test = 0", (cached,))
            if row:
                return cached
            self._hook_sessions.pop(vendor_session_id, None)
        durable_vendor_session_id = f"claude-hook:{vendor_session_id}"
        row = db.fetch_one(
            "SELECT id FROM agent_sessions WHERE controller = 'observed' AND engine = 'claude' "
            "AND vendor_session_root_id = ? AND is_test = 0 ORDER BY created_at, id LIMIT 1",
            (durable_vendor_session_id,),
        )
        if row:
            session_id = str(row[0])
            self._hook_sessions[vendor_session_id] = session_id
            return session_id
        if not create:
            return None
        result = session_records.session_start(_Namespace(
            payload_json=json.dumps({
                "controller": "observed", "mode": "hooked", "engine": "claude",
                "auth_mode": "none", "vendor_session_root_id": durable_vendor_session_id,
                "state": "open", "summary": "observed unclassified Claude hook conversation",
            }),
            test=False,
        ))
        session_id = str(result["id"])
        self._hook_sessions[vendor_session_id] = session_id
        return session_id

    def _latest_observed_run(self, session_id: str) -> tuple[str, bool] | None:
        """(run_id, terminal?) of newest run for a session, else None."""
        from ... import db

        row = db.fetch_one(
            "SELECT id FROM agent_runs WHERE session_id = ? AND is_test = 0 "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (session_id,),
        )
        if not row:
            return None
        run_id = str(row[0])
        state = self._safe_reduce(run_id)
        return run_id, bool(state and state.get("terminal"))

    def _hook_run_for(self, vendor_session_id: str, *, create: bool = True) -> str | None:
        """Resolve the active observed T5 from memory or DB truth, optionally opening one."""
        existing = self._hook_runs.get(vendor_session_id)
        if existing:
            state = self._safe_reduce(existing)
            if state is not None and not state.get("terminal"):
                return existing
            self._hook_runs.pop(vendor_session_id, None)
        session_id = self._observed_session_for(vendor_session_id, create=create)
        if session_id is None:
            return None
        latest = self._latest_observed_run(session_id)
        if latest and not latest[1]:
            self._hook_runs[vendor_session_id] = latest[0]
            return latest[0]
        if not create:
            return None
        return self._open_observed_run(vendor_session_id, session_id)

    def _open_observed_run(self, vendor_session_id: str, session_id: str,
                           *, model: str | None = None) -> str:
        """Opens a T5 observed run, records ownership, caches; returns run_id."""
        run_payload: dict[str, Any] = {
            "agent_type": "claude", "surface": "hook-observed", "session_id": session_id,
            "engine": "claude", "auth_mode": "none",
            "summary": "observed unclassified Claude hook lifecycle", "body": "",
        }
        if model:
            run_payload["model"] = model
        run_result = agent_runs.agent_run_start(_Namespace(
            payload_json=json.dumps(run_payload),
            summary=None, body=None, task_id=None, agent_type=None, surface=None,
            test=False,
        ))
        run_id = str(run_result["id"])
        self._record_ownership(run_id)
        self._hook_runs[vendor_session_id] = run_id
        return run_id

    def _start_observed_lifecycle(self, vendor_session_id: str,
                                  payload: dict[str, Any]) -> tuple[str, bool]:
        """Idempotent SessionStart: dedupe by source id, supersede stale run, open + record start."""
        session_id = self._observed_session_for(vendor_session_id, create=True)
        assert session_id is not None
        source_event_id = self._session_start_source_id(payload)
        current = self._hook_run_for(vendor_session_id, create=False)
        if current and self._event_exists(current, source_event_id):
            return current, True
        if current:
            self._finalize_observed_run(
                vendor_session_id, current, "canceled", "observed lifecycle superseded by SessionStart"
            )
        model_value = payload.get("model")
        model = str(model_value) if isinstance(model_value, str) and model_value else None
        run_id = self._open_observed_run(vendor_session_id, session_id, model=model)
        source = self._safe_hook_code(payload.get("source") or "startup")
        self._record_observed_hook_point(
            run_id, "SessionStart", source_event_id=source_event_id, code=source,
            body={"hook_event_name": "SessionStart", "source": source},
        )
        return run_id, False

    def _end_observed_lifecycle(self, vendor_session_id: str,
                                payload: dict[str, Any]) -> dict[str, Any]:
        """SessionEnd: record end point + finalize; dedup/already-final payload shape."""
        session_id = self._observed_session_for(vendor_session_id, create=False)
        if session_id is None:
            return {"recorded": False, "code": "OBSERVED_SESSION_NOT_FOUND"}
        run_id = self._hook_run_for(vendor_session_id, create=False)
        if run_id is None:
            latest = self._latest_observed_run(session_id)
            if latest and latest[1]:
                return {"recorded": True, "session_id": session_id, "agent_run_id": latest[0],
                        "deduplicated": True, "finalized": True, "finalized_now": False}
            return {"recorded": False, "session_id": session_id, "code": "OBSERVED_RUN_NOT_ACTIVE"}
        reason = self._safe_hook_code(payload.get("reason") or "session_end")
        source_event_id = f"claude-session-end-{self._hook_digest({
            'session_id': payload.get('session_id'), 'reason': reason,
        })}"
        self._record_observed_hook_point(
            run_id, "SessionEnd", source_event_id=source_event_id, code=reason,
            body={"hook_event_name": "SessionEnd", "reason": reason},
        )
        finalized = self._finalize_observed_run(
            vendor_session_id, run_id, "success", "observed Claude lifecycle ended"
        )
        return {"recorded": True, "session_id": session_id, "agent_run_id": run_id,
                "deduplicated": not finalized, "finalized": True, "finalized_now": finalized}

    def _finalize_observed_run(self, vendor_session_id: str, run_id: str,
                               conclusion: str, summary: str) -> bool:
        """Finalize, tolerate ALREADY_FINALIZED, drop cache + clear ownership; returns finalized-now."""
        finalized = True
        try:
            agent_runs.agent_run_finalize(_Namespace(
                agent_run_id=run_id, conclusion=conclusion, summary=summary, body=""
            ))
        except KaizenDenied as denied:
            if denied.code != "DENIED_AGENT_RUN_ALREADY_FINALIZED":
                raise
            finalized = False
        if self._hook_runs.get(vendor_session_id) == run_id:
            self._hook_runs.pop(vendor_session_id, None)
        self._clear_ownership(run_id)
        return finalized

    def _event_exists(self, run_id: str, source_event_id: str) -> bool:
        """True iff an agent_event (run_id, source_event_id) exists."""
        from ... import db

        return bool(db.fetch_one(
            "SELECT id FROM agent_events WHERE agent_run_id = ? AND source_event_id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (run_id, source_event_id),
        ))

    def _record_observed_chat(self, run_id: str, role: str, text: str) -> str:
        """Records a chat_message event; returns its source_event_id."""
        source_event_id = self._chat_source_event_id(run_id, role, text)
        self._record_chat_message(
            run_id, role, text, source="observed", source_event_id=source_event_id
        )
        return source_event_id

    def _chat_source_event_id(self, run_id: str, role: str, text: str) -> str:
        """Dedupe id for a chat msg (reuse last if same role+digest, else ordinal+digest)."""
        from ... import db

        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]
        latest = db.fetch_one(
            "SELECT source_event_id, body FROM agent_events WHERE agent_run_id = ? "
            "AND event_kind = 'chat_message' AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY sequence_no DESC LIMIT 1",
            (run_id,),
        )
        if latest and str(latest[0] or "").endswith(f"-{digest}"):
            try:
                latest_body = json.loads(latest[1] or "{}")
            except (TypeError, ValueError):
                latest_body = {}
            if latest_body.get("role") == role:
                return str(latest[0])
        count_row = db.fetch_one(
            "SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'chat_message' "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (run_id,),
        )
        ordinal = int(count_row[0] if count_row else 0) + 1
        return f"claude-chat-{role}-{ordinal}-{digest}"

    def _turn_scoped_source_id(self, run_id: str, label: str, payload: dict[str, Any]) -> str:
        """Per-turn dedupe id from chat count and stable hook identity fields."""
        from ... import db

        count_row = db.fetch_one(
            "SELECT COUNT(*) FROM agent_events WHERE agent_run_id = ? AND event_kind = 'chat_message' "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (run_id,),
        )
        turn_ordinal = int(count_row[0] if count_row else 0)
        stable = {key: payload.get(key) for key in (
            "session_id", "hook_event_name", "tool_use_id", "error_type", "error", "reason",
        )}
        return f"claude-{label}-{turn_ordinal}-{self._hook_digest(stable)}"

    def _record_observed_policy_point(self, run_id: str, payload: dict[str, Any],
                                      response: dict[str, Any],
                                      source_event_id: str | None = None) -> None:
        """Records a PreToolUse/UserPromptSubmit decision point."""
        event = str(payload.get("hook_event_name") or "")
        if response.get("block") is not None:
            decision = "block" if response.get("block") else "allow"
        else:
            decision = self._safe_hook_code(response.get("result") or "unknown")
        tool_name = self._safe_hook_code(payload.get("tool_name") or "tool")
        tool_use_id = str(payload.get("tool_use_id") or "").strip()
        if source_event_id is None:
            digest = self._hook_digest(tool_use_id) if tool_use_id else self._hook_digest({
                "event": event, "tool": tool_name, "tool_input": payload.get("tool_input")
            })
            source_event_id = f"claude-policy-{digest}"
        correlation_id = tool_use_id or str(payload.get("session_id") or "")
        body = {
            "hook_event_name": event,
            "decision": decision,
            "tool_name": tool_name if event == "PreToolUse" else None,
            "tool_use_id": tool_use_id or None,
            "rule_id": response.get("rule_id"),
            "invariant_id": response.get("invariant_id"),
        }
        self._record_observed_hook_point(
            run_id, event, source_event_id=source_event_id, code=decision,
            correlation_id=correlation_id, body={k: v for k, v in body.items() if v is not None},
        )

    def _record_observed_stop_failure(self, run_id: str, payload: dict[str, Any]) -> None:
        """Maps StopFailure error_type to a failure event_kind; funnels directly (not via hook_point)."""
        error_value: Any = payload.get("error_type") or payload.get("error") or payload.get("reason")
        if isinstance(error_value, dict):
            error_value = error_value.get("type") or error_value.get("code") or error_value.get("name")
        error_type = self._safe_hook_code(error_value or "unknown")
        event_kind = {
            "rate_limit": "rate_limit",
            "billing_error": "auth",
            "authentication_failed": "auth",
            "invalid_request": "context",
        }.get(error_type, "transport")
        source_event_id = self._turn_scoped_source_id(run_id, f"stop-failure-{error_type}", payload)
        self.funnel_event(
            run_id, event_kind, "point",
            summary=f"observed StopFailure {error_type}", code=error_type,
            source_event_id=source_event_id,
            body=json.dumps({"hook_event_name": "StopFailure", "error_type": error_type}),
        )

    @staticmethod
    def _safe_hook_code(value: Any) -> str:
        """Sanitize to lowercase alnum/_-. , <=80 chars, "unknown" fallback."""
        text = str(value or "unknown").strip().lower().replace(" ", "_")
        safe = "".join(ch for ch in text if ch.isalnum() or ch in ("_", "-", "."))
        return (safe or "unknown")[:80]

    def _record_observed_hook_point(self, run_id: str, event: str, *, source_event_id: str,
                                    code: str, correlation_id: str | None = None,
                                    body: dict[str, Any] | None = None) -> None:
        """Funnels a generic observed "hook_event" point."""
        self.funnel_event(
            run_id, "hook_event", "point", summary=f"observed {event} {code}",
            correlation_id=correlation_id, code=code, source_event_id=source_event_id,
            body=json.dumps(body or {"hook_event_name": event}),
        )

