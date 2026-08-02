"""Bounded ClaudeSdkAdapter implementation fragment."""

from __future__ import annotations

from ..claude_sdk_support import (
    DENIED_AUTH_MODE_MISMATCH,
    DENIED_AUTH_UNAVAILABLE,
    DENIED_MODEL_IO_PERSISTENCE,
    DENIED_MODEL_IO_REPLAY_MISMATCH,
    DENIED_MODEL_REQUIRED,
    DENIED_MODEL_UNAVAILABLE,
    DENIED_SDK_UNAVAILABLE,
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_PROTOCOL,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    MAX_TURNS_DEFAULT,
    TOOL_NAMES,
    TOOL_SCHEMA_CONTRACT,
    WORKER_DIED,
    ClaudeSdkAdapterError,
    Mapping,
    Path,
    WorkerProtocolError,
    _INITIALIZE_TIMEOUT_SECONDS,
    _REQUEST_TIMEOUT_SECONDS,
    _SYSTEM_PROMPT,
    _runtime_command,
    _sanitize_public_models,
    _sanitized_worker_env,
    canonical_context_manifest,
    canonical_json_bytes,
    context_sha256,
    copy,
    hashlib,
    os,
    subprocess,
    threading,
    time,
    validate_profile,
    validate_workflow_relaunch_intent,
)


class ClaudeSdkAdapterWorkflowRelaunchPart:

    def open(self, profile: Mapping[str, Any], policy_snapshot: Any) -> Mapping[str, Any]:
        """Subscription-only, oauth-proven, exact tool allowlist + effective-model match; spawns worker/reader/stderr threads + gateway; kill()+raise on any failure."""
        if self._child is not None or self._closed:
            raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL, required_action="use a fresh worker adapter")
        self._require_model_io()
        auth_mode = profile.get("auth_mode", "subscription")
        if auth_mode != "subscription":
            raise ClaudeSdkAdapterError(DENIED_AUTH_MODE_MISMATCH,
                                        required_action="select the existing subscription authentication mode")
        catalog_probe = profile.get("_catalog_probe") is True
        model = profile.get("model")
        effort = profile.get("reasoning_effort")
        if model is None and not catalog_probe:
            raise ClaudeSdkAdapterError(DENIED_MODEL_REQUIRED, required_action="select an account-advertised Claude model")
        if effort is not None and model is None:
            raise ClaudeSdkAdapterError(DENIED_MODEL_REQUIRED, required_action="select a model before an explicit effort")
        if self._context_manifest_inputs is None:
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="bind the frozen context manifest before creating the provider query",
            )
        workspace = self._workspace_root
        if workspace is None:
            raw_workspace = getattr(policy_snapshot, "workspace_root", None)
            if not isinstance(raw_workspace, str) or not raw_workspace:
                raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL,
                                            required_action="provide the immutable workspace policy root")
            workspace = Path(os.path.abspath(raw_workspace))
            self._workspace_root = workspace
        runtime = self._runtime_root or workspace
        command = self._worker_command
        if command is None:
            try:
                command = _runtime_command(runtime)
            except Exception as error:
                raise ClaudeSdkAdapterError(
                    DENIED_SDK_UNAVAILABLE,
                    required_action="install or repair the pinned Claude Agent SDK provider runtime",
                ) from error
        session_root = self._session_runtime_root(create=True)
        cache_root = runtime / "AI" / "runtime" / "orchestration" / "ui-cache"
        temporary = session_root / "temp"
        temporary.mkdir(parents=True, exist_ok=True)
        cache_root.mkdir(parents=True, exist_ok=True)
        command_root = Path(command[0]).expanduser().resolve().parent
        env = _sanitized_worker_env({
            **self._env_extra,
            "PATH": str(command_root),
            "TEMP": str(temporary),
            "TMP": str(temporary),
            "TMPDIR": str(temporary),
            "SQLITE_TMPDIR": str(temporary),
            "XDG_CACHE_HOME": str(cache_root),
            "KAIZEN_WORKSPACE_ROOT": str(workspace),
            "KAIZEN_CLAUDE_SESSION_ROOT": str(session_root),
            "KAIZEN_CLAUDE_CACHE_ROOT": str(cache_root),
        })
        try:
            self._child = self._spawner(
                list(command), cwd=str(workspace), env=env, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        except Exception as error:
            raise ClaudeSdkAdapterError(
                DENIED_SDK_UNAVAILABLE, required_action="repair the owned Node worker runtime",
            ) from error
        process = self._child.process
        if process.stdin is None or process.stdout is None or process.stderr is None:
            self._terminate_unproven()
            raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL,
                                        required_action="repair worker stdio ownership")
        self._reader = threading.Thread(target=self._read_stdout, name="claude-sdk-worker-stdout", daemon=True)
        self._stderr_reader = threading.Thread(
            target=self._drain_stderr, name="claude-sdk-worker-stderr", daemon=True,
        )
        self._reader.start()
        self._stderr_reader.start()
        max_turns = profile.get("max_turns", MAX_TURNS_DEFAULT)
        configuration = {
            "context_manifest_version": "kaizen-context-manifest-v1",
            **copy.deepcopy(self._context_manifest_inputs),
            "system_prompt_revision": hashlib.sha256(_SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
            "tool_schema_contract": copy.deepcopy(list(TOOL_SCHEMA_CONTRACT)),
            "tool_schema_revision": hashlib.sha256(canonical_json_bytes(list(TOOL_SCHEMA_CONTRACT))).hexdigest(),
            "catalog_probe": catalog_probe,
            **({"model": model} if model is not None else {}),
            **({"reasoning_effort": effort} if effort is not None else {}),
            "effort_selection": effort if effort is not None else "provider_default",
            "max_turns": max_turns,
            "auth_mode": auth_mode,
            "permission_mode": profile.get("permission_mode", "plan"),
            "sdk": {
                "cwd": str(workspace),
                "system_prompt": _SYSTEM_PROMPT,
                "permission_mode": "dontAsk",
                "persist_session": False,
                "setting_sources": [],
                "settings": {"enableWorkflows": True, "workflowKeywordTriggerEnabled": False},
                "kaizen_tools": list(TOOL_NAMES),
                "builtin_tools": ["Workflow"],
            },
        }
        prepared: dict[str, Any] | None = None
        control_prepared: list[dict[str, Any]] = []
        try:
            control_journal_ids: dict[str, str] = {}
            for key, operation in (("initialization_result", "initializationResult"),
                                   ("mcp_server_status", "mcpServerStatus")):
                control = self._prepare_outbound("control_request", {"op": operation})
                control_prepared.append(control)
                control_journal_ids[key] = control["journal_id"]
            payload = canonical_context_manifest(configuration)
            manifest_digest = context_sha256(configuration)
            if hashlib.sha256(payload).hexdigest() != manifest_digest:
                raise ClaudeSdkAdapterError(DENIED_MODEL_IO_PERSISTENCE, required_action="repair context canonicalization")
            prepared = self._prepare_outbound(
                "query_configuration",
                configuration,
                context_sha256=manifest_digest,
            )
            initialized = self._request(
                "initialize", session_id=self._worker_session_id,
                body={"journal_id": prepared["journal_id"], "control_journal_ids": control_journal_ids},
                timeout=_INITIALIZE_TIMEOUT_SECONDS,
            )
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            for control in control_prepared:
                control["ack"] = self._transition_outbound(control["ack"], "accepted")
            models = _sanitize_public_models(initialized.get("models"))
            control = self._take_inbound_journal(initialized.get("control_journal_id"))
            if control.get("operation") != "initializationResult" or not isinstance(control.get("result"), Mapping):
                raise WorkerProtocolError(field="initializationResult")
            if _sanitize_public_models(control["result"].get("models")) != models:
                raise WorkerProtocolError(field="initializationResult.models")
            mcp_control = self._take_inbound_journal(initialized.get("mcp_control_journal_id"))
            if mcp_control != {
                "operation": "mcpServerStatus",
                "result": [{"name": "kaizen", "status": "connected"}],
            }:
                raise WorkerProtocolError(field="mcpServerStatus")
            auth_source = initialized.get("auth_source")
            if auth_source != "oauth":
                code = DENIED_AUTH_UNAVAILABLE if auth_source in (None, "") else DENIED_AUTH_MODE_MISMATCH
                raise ClaudeSdkAdapterError(code, required_action="authenticate through the vendor-owned subscription flow")
            if model is not None:
                # validate_profile rejects effort without an explicit model before effective-model
                # comparison, so the comparison below always has a concrete requested model.
                validated = validate_profile(models, model, effort, max_turns, auth_mode)
                effective_model = initialized.get("effective_model", initialized.get("selected_model", model))
                if effective_model != model:
                    raise ClaudeSdkAdapterError(DENIED_MODEL_UNAVAILABLE,
                                                required_action="select the exact account model reported at initialization")
                self._profile = {**validated, "permission_mode": profile.get("permission_mode", "plan")}
            else:
                self._profile = {"auth_mode": auth_mode, "max_turns": max_turns,
                                 "permission_mode": profile.get("permission_mode", "plan")}
            if tuple(initialized.get("tools") or ()) != TOOL_NAMES:
                raise ClaudeSdkAdapterError(DENIED_TOOL_UNSUPPORTED,
                                            required_action="repair the exact Kaizen tool allowlist")
            expected_compaction = {
                "pre_compact_hook": True,
                "compact_boundary": True,
                "authority": f"pinned-sdk-{initialized.get('runtime_version')}",
            }
            if initialized.get("compaction") != expected_compaction:
                raise ClaudeSdkAdapterError(
                    DENIED_WORKER_PROTOCOL,
                    required_action="repair pinned SDK compaction boundary registration",
                )
            self._models = models
            self._gateway = self._make_gateway(policy_snapshot)
            runtime_version = initialized.get("runtime_version")
            self._initialized_runtime_version = runtime_version if isinstance(runtime_version, str) else None
            result = {"status": "OK", "profile": dict(self._profile), "models": self.models,
                      "runtime_kind": "claude-agent-sdk", "runtime_version": runtime_version,
                      "workflow": self.workflow_capability_results(),
                      "workflow_runtime": {
                          "configured": initialized.get("workflow_configured") is True,
                          "tool_reported": initialized.get("builtin_tools") == ["Workflow"],
                          "code": initialized.get("workflow_unavailable_code"),
                      },
                      "compaction": expected_compaction}
            self._transition_outbound(prepared["ack"], "committed")
            for control in control_prepared:
                self._transition_outbound(control["ack"], "committed")
            control_prepared.clear()
            prepared = None
            return result
        except ClaudeSdkAdapterError:
            if prepared is not None:
                try:
                    self._transition_outbound(prepared["ack"], "uncertain")
                except ClaudeSdkAdapterError:
                    pass
            for control in control_prepared:
                self._mark_outbound_uncertain(control["ack"])
            self.kill()
            raise
        except WorkerProtocolError as error:
            if prepared is not None:
                try:
                    self._transition_outbound(prepared["ack"], "uncertain")
                except ClaudeSdkAdapterError:
                    pass
            for control in control_prepared:
                self._mark_outbound_uncertain(control["ack"])
            self.kill()
            raise ClaudeSdkAdapterError(
                error.code, required_action="repair the private worker protocol", field=error.field,
            ) from error
        except Exception as error:
            if prepared is not None:
                try:
                    self._transition_outbound(prepared["ack"], "uncertain")
                except ClaudeSdkAdapterError:
                    pass
            for control in control_prepared:
                self._mark_outbound_uncertain(control["ack"])
            self.kill()
            raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL,
                                        required_action="repair the private worker initialization") from error

    def stage_workflow_relaunch(self, intent: Mapping[str, Any]) -> Mapping[str, Any]:
        """Persist and stage one immutable relaunch intent while the owned Query is idle."""

        try:
            clean = validate_workflow_relaunch_intent(intent)
        except WorkerProtocolError as error:
            raise ClaudeSdkAdapterError(
                error.code,
                required_action="rebuild the immutable workflow relaunch intent",
                field=error.field,
            ) from error
        with self._state_lock:
            if self._child is None or self._closed:
                raise ClaudeSdkAdapterError(WORKER_DIED, required_action="reopen the Claude conversation")
            if self._active_turn is not None or self._workflow_relaunch_stage is not None:
                raise ClaudeSdkAdapterError(
                    "DENIED_SESSION_NOT_IDLE",
                    required_action="stage a workflow relaunch only while the conversation is idle",
                )
            if self._next_attachments:
                raise ClaudeSdkAdapterError(
                    "DENIED_WORKFLOW_EVENT_INVALID",
                    required_action="clear staged attachments before relaunching an immutable workflow",
                    field="workflow.relaunch.attachments",
                )
            if clean["session_id"] != self._session_id:
                raise ClaudeSdkAdapterError(
                    "DENIED_WORKFLOW_EVENT_INVALID",
                    required_action="stage only an intent owned by the bound conversation",
                    field="workflow.relaunch.session_id",
                )
            stage: dict[str, Any] = {
                "intent": copy.deepcopy(clean),
                "prepared": None,
                "staged_at": time.monotonic(),
                "state": "staged",
                "ready_event": threading.Event(),
                "release_event": threading.Event(),
            }
            self._workflow_relaunch_receipt = None
            self._workflow_relaunch_stage = stage
        try:
            prepared = self._prepare_outbound("control_request", clean)
        except Exception:
            with self._state_lock:
                if self._workflow_relaunch_stage is stage:
                    self._workflow_relaunch_stage = None
            raise
        with self._state_lock:
            if self._workflow_relaunch_stage is not stage or self._closed:
                orphaned = True
            else:
                stage["prepared"] = prepared
                stage["latch_id"] = prepared["journal_id"]
                stage["intent_model_io_id"] = prepared["ack"]["model_io_id"]
                orphaned = False
        if orphaned:
            self._mark_outbound_uncertain(prepared["ack"])
            raise ClaudeSdkAdapterError(WORKER_DIED, required_action="reopen the Claude conversation")
        return {
            "status": "OK",
            "latch_id": stage["latch_id"],
            "intent_model_io_id": prepared["ack"]["model_io_id"],
            "route": clean["route"],
            "expected_input_sha256": clean["expected_input_sha256"],
        }

    def cancel_workflow_relaunch(self, latch_id: str) -> Mapping[str, Any]:
        """Cancel one unresolved idle relaunch latch and terminalize its prepared control as uncertain."""

        with self._state_lock:
            stage = self._workflow_relaunch_stage
            if self._active_turn is not None or not isinstance(stage, Mapping) \
                    or stage.get("latch_id") != latch_id:
                return {"status": "DENIED", "code": DENIED_MODEL_IO_REPLAY_MISMATCH}
            self._workflow_relaunch_stage = None
        if not self._settle_workflow_relaunch_stage(stage):
            self.kill()
            return {"status": "ERROR", "code": DENIED_WORKSPACE_RECOVERY_REQUIRED}
        return {"status": "OK", "canceled": True, "latch_id": latch_id}

    def wait_workflow_relaunch_ready(
        self,
        latch_id: str,
        intent_model_io_id: str,
        timeout: float = _REQUEST_TIMEOUT_SECONDS,
    ) -> Mapping[str, Any]:
        """Wait for the worker's latch-ready ACK without accepting or releasing the relaunch intent."""

        if not isinstance(latch_id, str) or not latch_id or not isinstance(intent_model_io_id, str) \
                or not intent_model_io_id or isinstance(timeout, bool) \
                or not isinstance(timeout, (int, float)) or timeout < 0:
            return {"status": "DENIED", "code": DENIED_MODEL_IO_REPLAY_MISMATCH}
        with self._state_lock:
            candidates = (self._workflow_relaunch_active, self._workflow_relaunch_stage)
            stage = next((item for item in candidates if isinstance(item, Mapping)
                          and item.get("latch_id") == latch_id
                          and item.get("intent_model_io_id") == intent_model_io_id), None)
            receipt = self._workflow_relaunch_receipt
            if stage is None and isinstance(receipt, Mapping) \
                    and receipt.get("latch_id") == latch_id \
                    and receipt.get("intent_model_io_id") == intent_model_io_id:
                if receipt.get("status") == "OK":
                    return {
                        "status": "OK", "ready": True, "latch_id": latch_id,
                        "intent_model_io_id": intent_model_io_id, "turn_id": receipt["turn_id"],
                    }
                return dict(receipt)
            ready_event = stage.get("ready_event") if isinstance(stage, Mapping) else None
        if not isinstance(ready_event, threading.Event) or not ready_event.wait(float(timeout)):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}
        ready = stage.get("ready") if isinstance(stage, Mapping) else None
        if isinstance(ready, Mapping):
            return dict(ready)
        code = stage.get("failure_code") if isinstance(stage, Mapping) else None
        return {
            "status": "ERROR",
            "code": str(code) if isinstance(code, str) else DENIED_WORKSPACE_RECOVERY_REQUIRED,
            "latch_id": latch_id,
            "intent_model_io_id": intent_model_io_id,
        }

    def release_workflow_relaunch(
        self,
        latch_id: str,
        intent_model_io_id: str,
        turn_id: str,
    ) -> Mapping[str, Any]:
        """Durably accept one ready relaunch intent, then release its exact queued SDK message once."""

        if any(not isinstance(item, str) or not item for item in (latch_id, intent_model_io_id, turn_id)):
            return {"status": "DENIED", "code": DENIED_MODEL_IO_REPLAY_MISMATCH}
        leader = False
        with self._state_lock:
            stage = self._workflow_relaunch_active
            receipt = self._workflow_relaunch_receipt
            if not isinstance(stage, Mapping):
                if isinstance(receipt, Mapping) and receipt.get("latch_id") == latch_id \
                        and receipt.get("intent_model_io_id") == intent_model_io_id \
                        and receipt.get("turn_id") == turn_id:
                    replay = dict(receipt)
                    if replay.get("status") == "OK":
                        replay["idempotent"] = True
                    return replay
                return {"status": "DENIED", "code": DENIED_MODEL_IO_REPLAY_MISMATCH}
            if stage.get("latch_id") != latch_id or stage.get("intent_model_io_id") != intent_model_io_id \
                    or stage.get("turn_id") != turn_id:
                return {"status": "DENIED", "code": DENIED_MODEL_IO_REPLAY_MISMATCH}
            state = stage.get("state")
            if state == "released":
                replay = dict(stage["release_result"])
                replay["idempotent"] = True
                return replay
            if state == "releasing":
                release_event = stage.get("release_event")
            elif state == "ready":
                stage["state"] = "releasing"
                release_event = stage.get("release_event")
                leader = True
            elif state == "failed":
                return dict(self._workflow_relaunch_receipt or {
                    "status": "ERROR", "code": DENIED_WORKSPACE_RECOVERY_REQUIRED,
                })
            else:
                return {"status": "DENIED", "code": "DENIED_SESSION_NOT_IDLE"}
        if not leader:
            if not isinstance(release_event, threading.Event) \
                    or not release_event.wait(_REQUEST_TIMEOUT_SECONDS):
                return {"status": "ERROR", "code": DENIED_WORKSPACE_RECOVERY_REQUIRED}
            with self._state_lock:
                result = stage.get("release_result") if isinstance(stage, Mapping) else None
                receipt = self._workflow_relaunch_receipt
            replay = dict(result if isinstance(result, Mapping) else receipt or {
                "status": "ERROR", "code": DENIED_WORKSPACE_RECOVERY_REQUIRED,
            })
            if replay.get("status") == "OK":
                replay["idempotent"] = True
            return replay

        prepared = stage.get("prepared")
        ack = prepared.get("ack") if isinstance(prepared, Mapping) else None
        try:
            if not isinstance(ack, Mapping):
                raise ClaudeSdkAdapterError(
                    DENIED_MODEL_IO_REPLAY_MISMATCH,
                    required_action="repair the exact relaunch intent acknowledgement",
                )
            accepted = self._transition_outbound(ack, "accepted")
            prepared["ack"] = accepted
            self._track_turn_outbound(turn_id, accepted)
            with self._state_lock:
                stage["intent_accepted"] = True
            response = self._request(
                "turn.release",
                session_id=self._worker_session_id,
                turn_id=turn_id,
                body={"relaunch_journal_id": latch_id},
                timeout=_REQUEST_TIMEOUT_SECONDS,
            )
            expected = {"released": True, "idempotent": False, "relaunch_journal_id": latch_id}
            if response != expected:
                raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "turn.release")
            result = {
                "status": "OK", "released": True, "idempotent": False,
                "latch_id": latch_id, "intent_model_io_id": intent_model_io_id, "turn_id": turn_id,
            }
            with self._state_lock:
                if self._workflow_relaunch_active is not stage or stage.get("state") != "releasing":
                    raise WorkerProtocolError(DENIED_MODEL_IO_REPLAY_MISMATCH, "workflow.relaunch.state")
                stage["state"] = "released"
                stage["release_result"] = result
                self._workflow_relaunch_receipt = dict(result)
                stage["release_event"].set()
            return result
        except Exception:
            if isinstance(ack, Mapping) and stage.get("intent_accepted") is not True:
                self._mark_outbound_uncertain(ack)
            try:
                self._settle_turn_outbound(turn_id, "uncertain")
            except ClaudeSdkAdapterError:
                pass
            failure = self._fail_workflow_relaunch_stage(stage, DENIED_WORKSPACE_RECOVERY_REQUIRED)
            self.kill()
            return failure

    def _fail_workflow_relaunch_stage(self, stage: Mapping[str, Any], code: str) -> dict[str, Any]:
        """Wake two-phase relaunch waiters with one correlation-preserving terminal failure."""

        failure = {
            "status": "ERROR", "code": code,
            "latch_id": stage.get("latch_id"),
            "intent_model_io_id": stage.get("intent_model_io_id"),
            **({"turn_id": stage["turn_id"]} if isinstance(stage.get("turn_id"), str) else {}),
        }
        with self._state_lock:
            if isinstance(stage, dict):
                stage["state"] = "failed"
                stage["failure_code"] = code
                stage["release_result"] = failure
                for key in ("ready_event", "release_event"):
                    event = stage.get(key)
                    if isinstance(event, threading.Event):
                        event.set()
            self._workflow_relaunch_receipt = dict(failure)
        return failure

