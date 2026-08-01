"""Bounded ClaudeSdkAdapter implementation fragment."""

from __future__ import annotations

from ..claude_sdk_support import (
    DENIED_MODEL_IO_PERSISTENCE,
    DENIED_MODEL_IO_REPLAY_MISMATCH,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    MAX_DELTA_BYTES,
    MODEL_CALL_BUDGET_EXHAUSTED,
    WORKER_DIED,
    Mapping,
    TurnResult,
    WorkerProtocolError,
    WorkflowServiceError,
    canonical_json_bytes,
    copy,
    hashlib,
    staged_cleanup_paths,
    threading,
)


class ClaudeSdkAdapterWorkerEventsPart:

    def _read_stdout(self) -> None:
        """Delegate bounded frame reading and clean-close EOF handling to the worker client."""

        self._worker_client.read_stdout()

    def _handle_event(self, frame: Mapping[str, Any]) -> None:
        """Validate and route one sequenced worker event to turn state or tool dispatch."""
        event = str(frame["event"])
        body = dict(frame["body"])
        if frame.get("session_id") != self._worker_session_id:
            raise WorkerProtocolError(field="session_id")
        raw_turn_id = frame.get("turn_id")
        with self._state_lock:
            active_turn = self._active_turn
        if event == "initialized":
            if raw_turn_id is not None or active_turn is not None:
                raise WorkerProtocolError(field="turn_id")
        elif event == "fatal":
            if (active_turn is None and raw_turn_id is not None) \
                    or (active_turn is not None and raw_turn_id != active_turn):
                raise WorkerProtocolError(field="turn_id")
        elif event in {"journal.chunk", "sdk.message", "workflow.event"}:
            if raw_turn_id is not None and (active_turn is None or raw_turn_id != active_turn):
                raise WorkerProtocolError(field="turn_id")
        elif active_turn is None or raw_turn_id != active_turn:
            raise WorkerProtocolError(field="turn_id")
        turn_id = str(raw_turn_id or "session")
        seq = int(frame["seq"])
        previous = self._seq_by_turn.get(turn_id, 0)
        if seq <= previous:
            raise WorkerProtocolError(field="seq")
        self._seq_by_turn[turn_id] = seq
        if event == "journal.chunk":
            self._commit_inbound_journal(frame, body)
        elif event == "sdk.message":
            journal_id = body.get("journal_id")
            message, source_model_io_id = self._take_inbound_journal_record(journal_id)
            if not isinstance(journal_id, str):
                raise WorkerProtocolError(field="sdk.message.journal_id")
            with self._state_lock:
                self._workflow_sdk_sources[journal_id] = source_model_io_id
                while len(self._workflow_sdk_sources) > 1024:
                    self._workflow_sdk_sources.pop(next(iter(self._workflow_sdk_sources)))
            sdk_type = message.get("type")
            if not isinstance(sdk_type, str) or body.get("sdk_type") != sdk_type:
                raise WorkerProtocolError(field="sdk.message.type")
            sdk_subtype = message.get("subtype")
            if (sdk_subtype if isinstance(sdk_subtype, str) else None) != body.get("sdk_subtype"):
                if sdk_subtype is not None or "sdk_subtype" in body:
                    raise WorkerProtocolError(field="sdk.message.subtype")
            if body.get("retain") is True:
                journal_id = body.get("journal_id")
                if not isinstance(journal_id, str) or sdk_type != "result":
                    raise WorkerProtocolError(field="sdk.message.retain")
                with self._state_lock:
                    self._sdk_messages[journal_id] = message
            if sdk_type == "system" and sdk_subtype == "compact_boundary":
                metadata = message.get("compact_metadata")
                if not isinstance(metadata, Mapping):
                    raise WorkerProtocolError(field="compact_boundary.metadata")
                trigger = metadata.get("trigger")
                pre_tokens = metadata.get("pre_tokens")
                if trigger not in {"manual", "auto"} or isinstance(pre_tokens, bool) \
                        or not isinstance(pre_tokens, int) or pre_tokens < 0:
                    raise WorkerProtocolError(field="compact_boundary.metadata")
                safe = {
                    "phase": "compact_boundary",
                    "trigger": trigger,
                    "pre_tokens": pre_tokens,
                    "source_model_io_id": source_model_io_id,
                }
                for key in ("post_tokens", "duration_ms"):
                    value = metadata.get(key)
                    if value is not None:
                        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                            raise WorkerProtocolError(field=f"compact_boundary.{key}")
                        safe[key] = value
                preserved = metadata.get("preserved_messages")
                if preserved is not None:
                    if not isinstance(preserved, Mapping) or not isinstance(preserved.get("uuids"), list):
                        raise WorkerProtocolError(field="compact_boundary.preserved_messages")
                    safe["preserved_message_count"] = len(preserved["uuids"])
                safe["preserved_segment_present"] = isinstance(metadata.get("preserved_segment"), Mapping)
                self._emit(
                    "verification", "point", correlation_id=str(raw_turn_id) if raw_turn_id is not None else None,
                    summary="Claude compact boundary committed", payload=safe,
                )
        elif event == "compaction.event":
            call_id = body.get("call_id")
            if body.get("phase") != "pre_compact" or not isinstance(call_id, str) or not call_id:
                raise WorkerProtocolError(field="PreCompact")
            callback_key = f"compact:{call_id}"
            with self._state_lock:
                if callback_key in self._tool_call_ids:
                    raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "call_id")
                self._tool_call_ids.add(callback_key)
            threading.Thread(
                target=self._handle_compaction,
                args=(turn_id, body),
                name="claude-sdk-compaction",
                daemon=True,
            ).start()
        elif event == "workflow.event":
            if self._session_id is None:
                raise WorkerProtocolError(DENIED_MODEL_IO_PERSISTENCE, "session_id")
            try:
                if body.get("kind") == "launching":
                    tool_use_id = body.get("tool_use_id")
                    with self._state_lock:
                        source_model_io_id = self._workflow_source_model_io.get(str(tool_use_id))
                    if not isinstance(source_model_io_id, str):
                        raise WorkerProtocolError(DENIED_MODEL_IO_PERSISTENCE, "workflow.source_model_io_id")
                    body["source_model_io_id"] = source_model_io_id
                else:
                    source_journal_id = body.pop("source_journal_id", None)
                    if not isinstance(source_journal_id, str):
                        raise WorkerProtocolError(DENIED_MODEL_IO_PERSISTENCE, "workflow.source_journal_id")
                    with self._state_lock:
                        source_model_io_id = self._workflow_sdk_sources.get(source_journal_id)
                    if not isinstance(source_model_io_id, str):
                        raise WorkerProtocolError(DENIED_MODEL_IO_PERSISTENCE, "workflow.source_model_io_id")
                    body["source_model_io_id"] = source_model_io_id
                with self._state_lock:
                    occurrence = self._workflow_projection.apply(
                        body,
                        session_id=self._session_id,
                        agent_run_id=self._agent_run_id or "unbound",
                        turn_id=str(raw_turn_id) if raw_turn_id is not None else None,
                    )
            except WorkflowServiceError as error:
                raise WorkerProtocolError(error.code, error.field) from error
            if occurrence.pop("_projection_ignored", False) is True:
                return
            self._publish_workflow(occurrence, source_kind=str(body.get("kind")))
        elif event == "delta":
            text = body.get("text")
            if not isinstance(text, str) or not text or len(text.encode("utf-8")) > MAX_DELTA_BYTES:
                raise WorkerProtocolError(DENIED_WORKER_OVERSIZE, "delta")
            callback = self._delta_cb
            if callback is not None:
                callback({"turn_id": turn_id, "text": text})
        elif event == "tool.invoke":
            call_id = body.get("tool_call_id", body.get("call_id"))
            if not isinstance(call_id, str) or not call_id:
                raise WorkerProtocolError(field="call_id")
            callback_key = f"{call_id}:{body.get('phase')}"
            with self._state_lock:
                if callback_key in self._tool_call_ids:
                    raise WorkerProtocolError(field="duplicate_call_id")
                self._tool_call_ids.add(callback_key)
            threading.Thread(target=self._handle_tool, args=(turn_id, body),
                             name="claude-sdk-tool", daemon=True).start()
        elif event == "tool.open":
            self._emit(
                "tool_call",
                "open",
                correlation_id=str(body.get("tool_call_id") or body.get("call_id") or "") or None,
                summary="Claude tool opened",
                payload=self._safe_tool_metadata(body),
            )
        elif event == "tool.close":
            # The SDK worker knows only whether the model-facing result was accepted.  The host
            # emits the authoritative, sanitized close card after its governed gateway returns.
            pass
        elif event == "turn.open":
            self._emit("turn", "open", correlation_id=turn_id, summary="Claude turn opened",
                       payload={"turn_id": turn_id})
        elif event == "turn.result":
            journal_id = body.get("journal_id")
            if not isinstance(journal_id, str):
                raise WorkerProtocolError(field="turn.result.journal_id")
            with self._state_lock:
                message = self._sdk_messages.pop(journal_id, None)
                authoritative_failure = self._turn_result if self._turn_result is not None and self._turn_result.fatal else None
            if not isinstance(message, Mapping) or message.get("type") != "result":
                raise WorkerProtocolError(field="turn.result.sdk_message")
            subtype = message.get("subtype")
            if not isinstance(subtype, str) or body.get("subtype") != subtype:
                raise WorkerProtocolError(field="turn.result.subtype")
            status = "OK" if body.get("ok") is True else "FAILED"
            final = message.get("result")
            code = body.get("error_code", body.get("code"))
            num_turns = body.get("num_turns")
            if message.get("num_turns") != num_turns:
                raise WorkerProtocolError(field="turn.result.num_turns")
            configured_max = self._profile.get("max_turns")
            if (isinstance(num_turns, bool) or not isinstance(num_turns, int) or num_turns < 0
                    or isinstance(configured_max, bool) or not isinstance(configured_max, int)):
                status = "FAILED"
                final = None
                code = DENIED_WORKER_PROTOCOL
                fatal = True
            elif num_turns > configured_max:
                # Independent host-side ceiling check: a compromised or regressed worker cannot turn an
                # over-budget provider result into a resumable conversation.
                status = "FAILED"
                final = None
                code = MODEL_CALL_BUDGET_EXHAUSTED
                fatal = True
            else:
                fatal = body.get("fatal") is True or code == MODEL_CALL_BUDGET_EXHAUSTED
                if fatal and code == MODEL_CALL_BUDGET_EXHAUSTED:
                    status = "FAILED"
            result = TurnResult(status, vendor_turn_id=turn_id,
                                final_text=final if isinstance(final, str) else None,
                                error_code=code if isinstance(code, str) else None,
                                fatal=fatal)
            marker = "close_ok" if status == "OK" else "close_canceled" if status == "CANCELED" else "close_fail"
            self._settle_turn_outbound(turn_id, "committed")
            self._emit("turn", marker, correlation_id=turn_id, summary=f"Claude turn {status.lower()}",
                       payload={"status": status, "num_turns": num_turns}, code=result.error_code)
            with self._state_lock:
                self._tool_call_ids.clear()
                self._tool_authorization_cache.clear()
                if authoritative_failure is None:
                    self._turn_result = result
                self._turn_done.set()
        elif event == "fatal":
            self._worker_failed(str(body.get("code") or WORKER_DIED), body.get("field"))

    def _handle_compaction(self, turn_id: str, body: Mapping[str, Any]) -> None:
        """Persist the exact empty PreCompact callback result before releasing the SDK hook."""

        prepared: dict[str, Any] | None = None
        try:
            callback, source_model_io_id = self._take_inbound_journal_record(body.get("journal_id"))
            forced_code = body.get("forced_code")
            if forced_code is not None and (not isinstance(forced_code, str) or not forced_code.startswith("DENIED_")):
                raise WorkerProtocolError(field="forced_code")
            trigger = callback.get("trigger")
            custom_instructions = callback.get("custom_instructions")
            if forced_code is None and (callback.get("hook_event_name") != "PreCompact"
                    or trigger not in {"manual", "auto"}
                    or (custom_instructions is not None and not isinstance(custom_instructions, str))):
                raise WorkerProtocolError(field="PreCompact")
            self._emit(
                "verification", "point", correlation_id=turn_id,
                summary="Claude pre-compaction callback committed",
                payload={
                    "phase": "pre_compact",
                    "trigger": trigger if trigger in {"manual", "auto"} else "unknown",
                    "custom_instructions_present": isinstance(custom_instructions, str) and bool(custom_instructions),
                    "source_model_io_id": source_model_io_id,
                },
            )
            callback_output = {} if forced_code is None else {
                "continue": False,
                "stopReason": forced_code,
            }
            prepared = self._prepare_outbound("callback_output", callback_output, turn_id=turn_id)
            self._request(
                "compaction.result",
                session_id=self._worker_session_id,
                turn_id=turn_id,
                body={"call_id": body.get("call_id"), "journal_id": prepared["journal_id"]},
            )
            accepted = self._transition_outbound(prepared["ack"], "accepted")
            self._transition_outbound(accepted, "committed")
            prepared = None
        except Exception:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            self._worker_failed(DENIED_MODEL_IO_PERSISTENCE)

    def _handle_tool(self, turn_id: str, body: Mapping[str, Any]) -> None:
        """Resolve one committed callback input, then persist its exact callback output before return."""

        try:
            callback, original_model_io_id = self._take_inbound_journal_record(body.get("journal_id"))
            forced_code = body.get("forced_code")
            if forced_code is not None and (not isinstance(forced_code, str) or not forced_code.startswith("DENIED_")):
                raise WorkerProtocolError(field="forced_code")
            worker_phase = body.get("phase")
            if worker_phase == "can_use_tool":
                options = callback.get("options")
                raw_name, raw_args = callback.get("tool_name"), callback.get("tool_input")
                raw_call_id = options.get("toolUseID") if isinstance(options, Mapping) else None
                name = body.get("name") if forced_code else raw_name
                args = raw_args if isinstance(raw_args, Mapping) else {} if forced_code else raw_args
                call_id = body.get("call_id") if forced_code else raw_call_id
                phase = callback.get("callback") if callback.get("callback") == "canUseTool" else "canUseTool" if forced_code else callback.get("callback")
                expected_phase = "canUseTool"
            elif worker_phase == "pre_tool_use":
                raw_name, raw_args, raw_call_id = callback.get("tool_name"), callback.get("tool_input"), callback.get("tool_use_id")
                name = body.get("name") if forced_code else raw_name
                args = raw_args if isinstance(raw_args, Mapping) else {} if forced_code else raw_args
                call_id = body.get("call_id") if forced_code else raw_call_id
                phase = callback.get("hook_event_name") if callback.get("hook_event_name") == "PreToolUse" \
                    else "PreToolUse" if forced_code else callback.get("hook_event_name")
                expected_phase = "PreToolUse"
            else:
                name, args, call_id = callback.get("name"), callback.get("input"), callback.get("call_id")
                phase = callback.get("callback")
                expected_phase = "tool"
            if (name != body.get("name") or call_id != body.get("call_id") or phase != expected_phase
                    or not isinstance(name, str) or not isinstance(call_id, str) or not isinstance(args, Mapping)):
                raise WorkerProtocolError(field="callback_input")
            if forced_code is not None:
                payload = {"status": "DENIED", "code": forced_code, "decision": "deny"}
                source_revision_id = None
            elif phase == "canUseTool":
                payload = self._authorize_tool_callback(
                    str(name), dict(args), call_id, phase, turn_id, original_model_io_id,
                )
                authorization = {
                    "name": name,
                    "input_sha256": hashlib.sha256(canonical_json_bytes(dict(args))).hexdigest(),
                    "turn_id": turn_id,
                    "decision": copy.deepcopy(payload),
                    "source_model_io_id": original_model_io_id,
                }
                with self._state_lock:
                    self._tool_authorization_cache[call_id] = authorization
                    if name == "Workflow" and payload.get("status") == "OK" and payload.get("decision") == "allow":
                        self._workflow_source_model_io[call_id] = original_model_io_id
                source_revision_id = None
            elif phase == "PreToolUse":
                input_sha256 = hashlib.sha256(canonical_json_bytes(dict(args))).hexdigest()
                with self._state_lock:
                    authorization = self._tool_authorization_cache.pop(call_id, None)
                if not isinstance(authorization, Mapping) or authorization.get("name") != name \
                        or authorization.get("input_sha256") != input_sha256 \
                        or authorization.get("turn_id") != turn_id \
                        or not isinstance(authorization.get("decision"), Mapping):
                    payload = {
                        "status": "DENIED",
                        "code": DENIED_MODEL_IO_REPLAY_MISMATCH,
                        "decision": "deny",
                    }
                else:
                    payload = copy.deepcopy(dict(authorization["decision"]))
                source_revision_id = None
            else:
                payload, source_revision_id = self._execute_kaizen_tool(
                    str(name), dict(args), call_id, turn_id, original_model_io_id,
                )
            status = str(payload.get("status") or "DENIED").upper()
            code = payload.get("code") if isinstance(payload.get("code"), str) else None
            if phase == "tool":
                safe_result = self._safe_tool_result_metadata(payload)
                recovery_paths = staged_cleanup_paths(safe_result)
                if recovery_paths:
                    with self._state_lock:
                        self._workspace_recovery_paths = recovery_paths
                persistence_required = safe_result.get("partial_apply") is True \
                    or safe_result.get("mismatch_evidence_uncertain") is True \
                    or code == DENIED_WORKSPACE_RECOVERY_REQUIRED
                self._emit(
                    "tool_call",
                    "close_ok" if status == "OK" else "close_fail",
                    correlation_id=call_id,
                    summary=f"Claude tool {status.lower()}",
                    payload={"name": name, "tool_call_id": call_id, "result": safe_result},
                    code=code,
                    persistence_required=persistence_required,
                )
                if payload.get("fatal") is True:
                    self._terminalize_tool_failure(turn_id, code or DENIED_TOOL_UNSUPPORTED)
            callback_output = {
                "call_id": call_id,
                "phase": body.get("phase"),
                "ok": status == "OK",
                ("result" if status == "OK" else "error"): dict(payload),
            }
            prepared = self._prepare_outbound(
                "callback_output",
                callback_output,
                turn_id=turn_id,
                source_revision_id=source_revision_id,
            )
            try:
                self._request(
                    "tool.result",
                    session_id=self._worker_session_id,
                    turn_id=turn_id,
                    body={"journal_id": prepared["journal_id"]},
                )
                accepted = self._transition_outbound(prepared["ack"], "accepted")
                self._transition_outbound(accepted, "committed")
            except Exception:
                self._mark_outbound_uncertain(prepared["ack"])
                raise
        except Exception as error:
            code = DENIED_WORKSPACE_RECOVERY_REQUIRED \
                if isinstance(error, RuntimeError) and str(error) == "critical recorder failure" \
                else DENIED_MODEL_IO_PERSISTENCE
            self._worker_failed(code)

