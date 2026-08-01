"""Bounded ClaudeSdkAdapter implementation fragment."""

from __future__ import annotations

from ..claude_sdk_support import (
    CAPABILITY_PROBE_FEATURES,
    DENIED_MODEL_IO_PERSISTENCE,
    DENIED_WORKER_PROTOCOL,
    DENIED_WORKFLOW_UNAVAILABLE,
    WORKER_DIED,
    ClaudeModelIOJournal,
    ClaudeSdkAdapterError,
    ClaudeWorkerClient,
    Mapping,
    Path,
    WorkerProtocolError,
    WorkflowProjection,
    WorkflowServiceError,
    _CAPABILITY_CONTEXT,
    _CAPABILITY_IMAGE,
    _CAPABILITY_PROBE_TIMEOUT_SECONDS,
    _CAPABILITY_PROMPT,
    _REQUEST_TIMEOUT_SECONDS,
    _sanitize_public_models,
    children,
    copy,
    os,
    sanitize_model_catalog,
    secrets,
    threading,
    validate_capability_probe_result,
    validate_workflow_probe,
    validate_workflow_route_probe,
    workflow_capabilities,
)


class ClaudeSdkAdapterSessionPart:
    """One owned Node worker and one in-memory SDK streaming session per conversation."""

    def __init__(
        self,
        *,
        engine_name: str = "claude",
        recorder: Callable[[dict[str, Any]], None] | None = None,
        logger: Callable[[str], None] | None = None,
        approval_timeout: float = 300.0,
        spawner: Callable[..., children.OwnedChild] | None = None,
        env: Mapping[str, str] | None = None,
        workspace_root: str | Path | None = None,
        runtime_root: str | Path | None = None,
        worker_command: Sequence[str] | None = None,
        gateway_factory: Callable[..., Any] | None = None,
        apply_recovery_callback_factory: Callable[
            [], Callable[[Mapping[str, Any] | None], bool] | None
        ] | None = None,
        workspace_path_authority: Any | None = None,
        workflow_probe: Mapping[str, Any] | None = None,
        workflow_route_probes: Mapping[str, Any] | None = None,
        stop_condition: Callable[[], bool] | None = None,
    ) -> None:
        """Injection seams (spawner, gateway_factory, apply_recovery_callback_factory, workspace_path_authority); `claude_cli`->`claude` collapse.

        ``stop_condition`` (fix glue-shutdown / PART B #3): a predicate the owning supervisor supplies so the
        kill path can SKIP the record-plane relaunch-stage settlement transitions while the daemon is stopping
        -- those writes must never delay shutdown teardown. Absent, kill settles as before."""
        self.engine_name = "claude" if engine_name in ("claude", "claude_cli") else str(engine_name)
        self._recorder = recorder or (lambda _event: None)
        self._logger = logger or (lambda _message: None)
        self._approval_timeout = float(approval_timeout)
        self._spawner = spawner or children.spawn_owned
        self._env_extra = dict(env or {})
        self._workspace_root = Path(os.path.abspath(workspace_root)) if workspace_root is not None else None
        self._runtime_root = Path(runtime_root).resolve() if runtime_root is not None else None
        self._worker_command = list(worker_command) if worker_command is not None else None
        self._gateway_factory = gateway_factory
        self._apply_recovery_callback_factory = apply_recovery_callback_factory
        self._workspace_path_authority = workspace_path_authority
        self._workflow_probe = dict(workflow_probe) if isinstance(workflow_probe, Mapping) else None
        self._workflow_probe_source_model_io_id: str | None = None
        self._workflow_probe_stop_correlation: dict[str, Any] | None = None
        self._workflow_route_probes = dict(workflow_route_probes or {})
        self._stop_condition = stop_condition
        self._gateway: Any = None
        self._child: children.OwnedChild | None = None
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None
        self._state_lock = threading.RLock()
        self._model_io_store: Any = None
        self._agent_run_id: str | None = None
        self._context_manifest_inputs: dict[str, Any] | None = None
        self._sdk_messages: dict[str, dict[str, Any]] = {}
        self._turn_done = threading.Event()
        self._turn_result: TurnResult | None = None
        self._fatal_code: str | None = None
        self._session_id: str | None = None
        self._worker_session_id = "ws-" + secrets.token_hex(12)
        self._active_turn: str | None = None
        self._seq_by_turn: dict[str, int] = {}
        self._tool_call_ids: set[str] = set()
        self._profile: dict[str, Any] = {}
        self._models: list[dict[str, Any]] = []
        self._initialized_runtime_version: str | None = None
        self._delta_cb: Callable[[dict[str, Any]], None] | None = None
        self._approval_cb: Callable[[dict[str, Any]], str] | None = None
        self._approval_broker_cb: ApprovalBrokerCallback | None = None
        self._audit_gate: ApprovalBrokerCallback | None = None
        self._workflow_cb: Callable[[dict[str, Any]], Mapping[str, Any] | None] | None = None
        self._workflow_authorizer: Callable[[dict[str, Any]], Mapping[str, Any]] | None = None
        self._workflow_projection = WorkflowProjection()
        self._workflow_source_model_io: dict[str, str] = {}
        self._workflow_sdk_sources: dict[str, str] = {}
        self._workflow_relaunch_stage: dict[str, Any] | None = None
        self._workflow_relaunch_active: dict[str, Any] | None = None
        self._workflow_relaunch_receipt: dict[str, Any] | None = None
        self._tool_authorization_cache: dict[str, dict[str, Any]] = {}
        self._mutation_guard: MutationGuard | None = None
        self._next_attachments: list[dict[str, Any]] = []
        self._closed = False
        self._stderr_bytes = 0
        self._tool_termination_proven = True
        self._workspace_recovery_paths: tuple[str, ...] = ()
        self._worker_client = ClaudeWorkerClient(
            child_getter=lambda: self._child,
            worker_session_id=self._worker_session_id,
            event_handler=lambda frame: self._handle_event(frame),
            failure_handler=lambda code, field=None: self._worker_failed(code, field),
            closed_getter=lambda: self._closed,
        )
        self._write_lock = self._worker_client.write_lock
        self._pending_lock = self._worker_client.pending_lock
        self._pending = self._worker_client.pending
        self._model_io_journal = ClaudeModelIOJournal(
            authority_getter=lambda: (self._model_io_store, self._agent_run_id, self._session_id),
            worker_session_id=self._worker_session_id,
            request=lambda op, **kwargs: self._request(op, **kwargs),
            send_oneway=lambda op, **kwargs: self._send_oneway(op, **kwargs),
            kill_worker=lambda: self._kill_tree(),
            state_lock=self._state_lock,
        )
        self._journal_assembler = self._model_io_journal.assembler
        self._inbound_journals = self._model_io_journal.inbound_payloads
        self._inbound_model_io_ids = self._model_io_journal.inbound_model_io_ids
        self._outbound_by_turn = self._model_io_journal.outbound_by_turn
        self._outbound_ack_metadata = self._model_io_journal.outbound_ack_metadata

    @property
    def active_turn_id(self) -> str | None:
        with self._state_lock:
            return self._active_turn

    @property
    def workspace_recovery_paths(self) -> tuple[str, ...]:
        with self._state_lock:
            return self._workspace_recovery_paths

    @property
    def models(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._models)

    def bind_session(self, session_id: str) -> None:
        """Bind the durable Kaizen session identity used by every subsequent model-I/O occurrence."""

        if not isinstance(session_id, str) or not session_id:
            raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL, required_action="bind a valid Kaizen session id")
        self._session_id = session_id

    def bind_model_io(self, store: Any, agent_run_id: str) -> None:
        """Bind the D15 store and run identity before worker spawn; missing store methods fail before provider use."""

        required = ("prepare_outbound", "commit_inbound", "transition_outbound")
        if any(not callable(getattr(store, name, None)) for name in required) or not isinstance(agent_run_id, str) or not agent_run_id:
            raise ClaudeSdkAdapterError(DENIED_MODEL_IO_PERSISTENCE, required_action="bind a valid ModelIOStore and agent run")
        self._model_io_store = store
        self._agent_run_id = agent_run_id

    def bind_context_manifest(self, manifest: Mapping[str, Any]) -> None:
        """Bind the frozen ordered context inputs used to construct the exact query_configuration payload."""

        required = {"ordered_payload_ids", "ordered_revision_ids", "artifact_hashes", "policy_snapshot_sha256"}
        if not isinstance(manifest, Mapping) or set(manifest) != required:
            raise ClaudeSdkAdapterError(
                DENIED_MODEL_IO_PERSISTENCE,
                required_action="bind the exact ordered context IDs, artifact hashes, and policy snapshot hash",
            )
        clean = copy.deepcopy(dict(manifest))
        if any(not isinstance(clean[key], list) for key in ("ordered_payload_ids", "ordered_revision_ids", "artifact_hashes")):
            raise ClaudeSdkAdapterError(DENIED_MODEL_IO_PERSISTENCE, required_action="bind ordered context manifest lists")
        if any(not isinstance(item, str) or not item for key in ("ordered_payload_ids", "ordered_revision_ids") for item in clean[key]):
            raise ClaudeSdkAdapterError(DENIED_MODEL_IO_PERSISTENCE, required_action="bind valid context occurrence IDs")
        hashes = [clean["policy_snapshot_sha256"], *clean["artifact_hashes"]]
        if any(not isinstance(item, str) or len(item) != 64 or any(char not in "0123456789abcdef" for char in item) for item in hashes):
            raise ClaudeSdkAdapterError(DENIED_MODEL_IO_PERSISTENCE, required_action="bind lowercase SHA-256 context hashes")
        self._context_manifest_inputs = clean

    def on_workflow(self, callback: Callable[[dict[str, Any]], Mapping[str, Any] | None]) -> None:
        """Register the normalized committed-workflow projection callback used by the owning conversation service."""

        self._workflow_cb = callback

    def set_workflow_authorizer(self, callback: Callable[[dict[str, Any]], Mapping[str, Any]] | None) -> None:
        """Bind the Kaizen policy/approval resolver for Workflow canUseTool and PreToolUse callbacks; absent means deny."""

        self._workflow_authorizer = callback

    def workflow_capability_results(self) -> dict[str, Any]:
        """Return every route with conservative pinned-runtime proof state and no inferred provider control."""

        return workflow_capabilities(
            self._initialized_runtime_version or "",
            workflow_probe=self._workflow_probe,
            route_probes=self._workflow_route_probes,
        )

    def record_workflow_route_probe(self, route: str, proof: Mapping[str, Any]) -> dict[str, Any]:
        """Accept one exact bounded route proof and update no other Workflow capability."""

        try:
            clean = validate_workflow_route_probe(route, proof)
        except WorkflowServiceError as error:
            raise ClaudeSdkAdapterError(
                error.code,
                field=error.field,
                required_action="complete and persist the exact bounded Workflow route proof before enabling it",
            ) from error
        with self._state_lock:
            self._workflow_route_probes = {**self._workflow_route_probes, route: copy.deepcopy(clean)}
            return self.workflow_capability_results()

    def _require_workflow_probe_terminal_lineage(self) -> dict[str, Any]:
        """Return the authoritative post-Stop probe only when terminal model-I/O lineage agrees."""

        with self._state_lock:
            correlation = copy.deepcopy(self._workflow_probe_stop_correlation)
            occurrences = self._workflow_projection.snapshot()
        if not isinstance(correlation, Mapping):
            raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.probe_stop")
        occurrence = next(
            (item for item in occurrences if item.get("workflow_id") == correlation.get("workflow_id")),
            None,
        )
        expected = {
            "tool_use_id": correlation.get("tool_use_id"),
            "provider_task_id": correlation.get("task_id"),
            "input_sha256": correlation.get("input_sha256"),
            "stop_control_model_io_id": correlation.get("stop_control_model_io_id"),
        }
        if not isinstance(occurrence, Mapping) or any(
            occurrence.get(field) != value for field, value in expected.items()
        ) or occurrence.get("state") not in {"killed", "completed", "failed"} \
                or occurrence.get("stop_issued") is not True \
                or occurrence.get("control_confidence") != "owning_query":
            raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.probe.lineage")
        terminal_source = occurrence.get("last_event_model_io_id")
        if not isinstance(terminal_source, str) or terminal_source == correlation.get("stop_control_model_io_id"):
            raise WorkflowServiceError("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.probe.terminal")
        return dict(correlation)

    def _finalize_workflow_probe(
        self,
        proof: Mapping[str, Any],
        source_model_io_id: str,
        *,
        outbound_ack: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Enable direct Workflow routes only from one validated persisted proof matching terminal lineage."""

        clean = validate_workflow_probe(proof)
        correlation = self._require_workflow_probe_terminal_lineage()
        for field in ("probe_id", "workflow_id", "tool_use_id", "task_id", "input_sha256"):
            if clean.get(field) != correlation.get(field):
                raise WorkerProtocolError(field=f"workflow.probe.{field}")
        if not isinstance(source_model_io_id, str) or not source_model_io_id:
            raise WorkerProtocolError(field="workflow.probe.source_model_io_id")
        if outbound_ack is not None:
            self._transition_outbound(outbound_ack, "committed")
        with self._state_lock:
            self._workflow_probe = copy.deepcopy(clean)
            self._workflow_probe_source_model_io_id = source_model_io_id
        return copy.deepcopy(clean)

    def refresh_workflow_probe(self) -> dict[str, Any]:
        """Persist the worker proof only after the retained private Stop has matching terminal lineage."""

        if self._child is None or self._closed or self._child.poll() is not None:
            raise ClaudeSdkAdapterError(WORKER_DIED, required_action="restart the owning Claude conversation")
        prepared: dict[str, Any] | None = None
        try:
            correlation = self._require_workflow_probe_terminal_lineage()
            probe_id = str(correlation["probe_id"])
            prepared = self._prepare_outbound(
                "control_request", {"op": "workflow.probe", "probe_id": probe_id},
            )
            response = self._request(
                "workflow.capabilities",
                session_id=self._worker_session_id,
                body={"journal_id": prepared["journal_id"]},
            )
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            if set(response) != {"workflow_probe", "control_journal_id"}:
                raise WorkerProtocolError(field="workflow.probe")
            proof = validate_workflow_probe(response.get("workflow_probe"))
            persisted, source_model_io_id = self._take_inbound_journal_record(response.get("control_journal_id"))
            if persisted != {"operation": "workflow.probe", "result": proof}:
                raise WorkerProtocolError(field="workflow.probe.control_result")
            proof = self._finalize_workflow_probe(
                proof,
                source_model_io_id,
                outbound_ack=prepared["ack"],
            )
            prepared = None
            return {
                "status": "OK",
                "workflow_probe": copy.deepcopy(proof),
                "source_model_io_id": source_model_io_id,
                "workflow_capabilities": self.workflow_capability_results(),
            }
        except ClaudeSdkAdapterError:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            raise
        except (WorkerProtocolError, WorkflowServiceError) as error:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            raise ClaudeSdkAdapterError(
                getattr(error, "code", DENIED_WORKFLOW_UNAVAILABLE),
                field=getattr(error, "field", "workflow.probe"),
                required_action="complete the bounded live Workflow lifecycle before refreshing proof",
            ) from error

    def workflow_snapshot(self) -> list[dict[str, Any]]:
        """Return detached Kaizen-owned workflow occurrences for status/list projection."""

        with self._state_lock:
            return [self._workflow_view(item) for item in self._workflow_projection.snapshot()]

    def probe_features(self) -> tuple[str, ...]:
        """Exercise each advanced worker path independently without starting a model turn."""

        if self._child is None or self._closed:
            return ()
        try:
            image_ref = self._stage_binary_artifact(
                "capability", _CAPABILITY_IMAGE, media_type="image/png",
            )
        except Exception:
            return ()
        proven: list[str] = []
        for feature in CAPABILITY_PROBE_FEATURES:
            child = self._child
            if child is None or child.poll() is not None:
                break
            challenge = "cp-" + secrets.token_hex(16)
            body: dict[str, Any] = {"feature": feature, "challenge": challenge}
            if feature == "image_attachments":
                body.update({"prompt": _CAPABILITY_PROMPT.decode("utf-8"), "image_ref": image_ref})
            elif feature == "governed_context":
                body.update({"prompt": _CAPABILITY_PROMPT.decode("utf-8"),
                             "context": _CAPABILITY_CONTEXT.decode("utf-8")})
            try:
                raw = self._request(
                    "capability.probe", session_id=self._worker_session_id, body=body,
                    timeout=_CAPABILITY_PROBE_TIMEOUT_SECONDS,
                )
                persisted = self._take_inbound_journal(raw.get("control_journal_id"))
                expected = {key: value for key, value in raw.items() if key != "control_journal_id"}
                if persisted != {"operation": "capability.probe", "result": expected}:
                    raise WorkerProtocolError(field="capability.control_result")
                result = validate_capability_probe_result(expected, feature=feature, challenge=challenge)
                if feature == "diff_snapshots":
                    expected = f"KAIZEN_CAPABILITY_DIFF:{challenge}"
                    if self._read_runtime_reference(result["artifact_ref"], maximum=1024) != expected:
                        raise WorkerProtocolError(field="capability.artifact_ref")
                    self._discard_runtime_reference(result["artifact_ref"])
                proven.append(feature)
            except (ClaudeSdkAdapterError, WorkerProtocolError, OSError, UnicodeError, ValueError):
                # Advanced capabilities are optional. A malformed, refused, or unavailable probe keeps
                # this exact feature dark while basic authenticated chat remains independently usable.
                continue
        return tuple(proven)

    def refresh_models(self) -> list[dict[str, Any]]:
        """Replace the catalog from the worker's live ``supportedModels()`` result or fail closed."""

        if self._child is None or self._closed or self._child.poll() is not None:
            raise ClaudeSdkAdapterError(
                WORKER_DIED, required_action="restart the Claude capability probe before refreshing models",
            )
        prepared: dict[str, Any] | None = None
        try:
            prepared = self._prepare_outbound("control_request", {"op": "supportedModels"})
            refreshed = self._request(
                "initialize", session_id=self._worker_session_id,
                body={"journal_id": prepared["journal_id"]}, timeout=_REQUEST_TIMEOUT_SECONDS,
            )
            prepared["ack"] = self._transition_outbound(prepared["ack"], "accepted")
            models = _sanitize_public_models(refreshed.get("models"))
            control = self._take_inbound_journal(refreshed.get("control_journal_id"))
            if control.get("operation") != "supportedModels" or _sanitize_public_models(control.get("models")) != models:
                raise WorkerProtocolError(field="supportedModels")
            self._transition_outbound(prepared["ack"], "committed")
            prepared = None
        except ClaudeSdkAdapterError:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            raise
        except WorkerProtocolError as error:
            if prepared is not None:
                self._mark_outbound_uncertain(prepared["ack"])
            raise ClaudeSdkAdapterError(
                error.code, required_action="refresh a valid account model catalog",
                field=error.field,
            ) from error
        self._models = models
        return self.models

