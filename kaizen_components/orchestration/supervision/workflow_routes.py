"""SupervisorWorkflowRoutesPart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    WorkflowServiceError,
    _WORKFLOW_RELAUNCH_BOOTSTRAP,
    _WorkflowProbeStopBinding,
    _WorkflowProbeToken,
    canonical_workflow_probe_input,
    hashlib,
    json,
    os,
    project_workflow_capabilities,
    secrets,
    unavailable_workflow_capabilities,
    unsupported_workflow_control,
    validate_canonical_workflow_probe_input,
    validate_workflow_input,
    workflow_probe_input_sha256,
)


class SupervisorWorkflowRoutesPart:
    def _workflow_routes(self, session: DrivenSession) -> dict[str, dict[str, Any]]:
        """Project the live adapter's exact per-route probe results; every malformed result stays dark."""

        getter = getattr(session.adapter, "workflow_capability_results", None)
        try:
            raw = getter() if callable(getter) else None
        except Exception:
            raw = None
        return self._project_truthful_workflow_routes(raw)

    @staticmethod
    def _project_truthful_workflow_routes(raw: Any) -> dict[str, dict[str, Any]]:
        """Project complete evidence while forcing routes with no callable pinned control implementation dark."""

        projected = project_workflow_capabilities(raw)
        unsupported = unsupported_workflow_control("pause")
        assert unsupported is not None
        projected["pause"] = {
            "available": False,
            "code": unsupported["code"],
            "reason": unsupported["reason"],
            "authority": "none",
        }
        direct_proven = all(projected[route].get("available") is True for route in ("launch", "status", "stop"))
        for route, code in _WORKFLOW_RELAUNCH_BOOTSTRAP.items():
            capability = projected[route]
            model_route = capability.get("authority") == "model_mediated_workflow"
            if model_route and (capability.get("available") is True or capability.get("code") == code):
                if direct_proven:
                    continue
                projected[route] = {
                    "available": False,
                    "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
                    "reason": "launch, status, and Stop proof must precede relaunch authority",
                    "authority": "model_mediated_workflow",
                }
        return projected

    @staticmethod
    def _workflow_route_denial(route: str, capability: Mapping[str, Any]) -> dict[str, Any]:
        """Return one stable route-specific denial without provider payloads."""

        return {
            "status": "DENIED",
            "code": str(capability.get("code") or "DENIED_WORKFLOW_ROUTE_UNAVAILABLE"),
            "route": route,
            "required_action": str(capability.get("reason") or "the bounded runtime probe has not proven this route"),
        }

    def _mint_workflow_probe_stop_capability(
        self,
        *,
        agent_run_id: str,
        session_id: str,
        workflow_id: str,
        probe_id: str,
    ) -> _WorkflowProbeToken | dict[str, Any]:
        """Mint one non-serializable live-harness Stop capability for an exact canonical owned workflow."""

        denied = {
            "status": "DENIED",
            "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
            "required_action": "run the exact owner-authorized live Workflow probe",
        }
        if os.environ.get("KAIZEN_RUN_LIVE") != "1" or self._live_test_authorized is not True \
                or not readiness.domain_ready(self, "model_provider_writes"):
            return denied
        session = self._get_driven(agent_run_id)
        if session is None or session.engine != "claude" or session.session_id != session_id:
            return denied
        active = [
            item for item in session.workflow_snapshot()
            if item.get("source") != "external" and item.get("state") == "running"
        ]
        if len(active) != 1 or active[0].get("workflow_id") != workflow_id:
            return denied
        occurrence = active[0]
        tool_use_id = occurrence.get("tool_use_id")
        task_id = occurrence.get("provider_task_id")
        source_model_io_id = occurrence.get("source_model_io_id")
        if not all(isinstance(value, str) and value for value in (tool_use_id, task_id, source_model_io_id)):
            return denied
        try:
            expected_sha256 = workflow_probe_input_sha256(probe_id)
        except WorkflowServiceError:
            return denied
        if occurrence.get("input_sha256") != expected_sha256:
            return denied
        try:
            original = self._model_io_store.get(str(source_model_io_id))
            if not isinstance(original, Mapping) or original.get("session_id") != session_id \
                    or original.get("agent_run_id") != agent_run_id \
                    or original.get("direction") != "inbound" \
                    or original.get("boundary_kind") != "callback_input" \
                    or original.get("delivery_state") != "committed":
                return denied
            callback = json.loads(bytes(original["payload"]).decode("utf-8"))
            if not isinstance(callback, Mapping):
                return denied
            options = callback.get("options")
            tool_input = callback.get("tool_input")
            if callback.get("callback") != "canUseTool" or callback.get("tool_name") != "Workflow" \
                    or not isinstance(options, Mapping) or options.get("toolUseID") != tool_use_id:
                return denied
            if validate_canonical_workflow_probe_input(tool_input, probe_id=probe_id) \
                    != canonical_workflow_probe_input(probe_id):
                return denied
        except (KaizenDenied, KeyError, TypeError, UnicodeError, ValueError, WorkflowServiceError):
            return denied
        secret = secrets.token_hex(32)
        token_sha256 = hashlib.sha256(secret.encode("ascii")).hexdigest()
        binding = _WorkflowProbeStopBinding(
            probe_id=probe_id,
            agent_run_id=agent_run_id,
            session_id=session_id,
            workflow_id=workflow_id,
            tool_use_id=str(tool_use_id),
            task_id=str(task_id),
            input_sha256=expected_sha256,
        )
        with self._workflow_probe_stop_lock:
            if self._workflow_probe_stop_capabilities:
                return denied
            self._workflow_probe_stop_capabilities[token_sha256] = binding
        return _WorkflowProbeToken(secret)

    def _consume_workflow_probe_stop_capability(self, token: object) -> dict[str, Any]:
        """Consume one exact private capability before asking its owning adapter to journal and issue Stop."""

        denied = {
            "status": "DENIED",
            "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
            "required_action": "mint a fresh exact live Workflow probe capability",
        }
        if not isinstance(token, _WorkflowProbeToken) or os.environ.get("KAIZEN_RUN_LIVE") != "1" \
                or self._live_test_authorized is not True \
                or not readiness.domain_ready(self, "model_provider_writes"):
            return denied
        token_sha256 = hashlib.sha256(token._secret.encode("ascii")).hexdigest()
        with self._workflow_probe_stop_lock:
            binding = self._workflow_probe_stop_capabilities.pop(token_sha256, None)
        if binding is None:
            return denied
        session = self._get_driven(binding.agent_run_id)
        if session is None or session.engine != "claude" or session.session_id != binding.session_id:
            return denied
        occurrence = next(
            (item for item in session.workflow_snapshot() if item.get("workflow_id") == binding.workflow_id),
            None,
        )
        if not isinstance(occurrence, Mapping) or occurrence.get("source") == "external" \
                or occurrence.get("state") != "running" or occurrence.get("tool_use_id") != binding.tool_use_id \
                or occurrence.get("provider_task_id") != binding.task_id \
                or occurrence.get("input_sha256") != binding.input_sha256:
            return denied
        method = getattr(session.adapter, "probe_stop_workflow", None)
        if not callable(method):
            return denied
        try:
            result = method(
                workflow_id=binding.workflow_id,
                probe_id=binding.probe_id,
                tool_use_id=binding.tool_use_id,
                task_id=binding.task_id,
                input_sha256=binding.input_sha256,
            )
        except Exception:
            result = None
        if not isinstance(result, Mapping):
            return denied
        workflow = result.get("workflow")
        if isinstance(workflow, Mapping):
            session.update_workflow(workflow)
        return dict(result)

    def _handle_workflow_list(self, args: dict[str, Any]) -> dict[str, Any]:
        """List detached live rows or bounded durable history for one exact conversation run."""

        agent_run_id = args.get("agent_run_id")
        if not isinstance(agent_run_id, str) or not agent_run_id or set(args) - {"agent_run_id", "session_id", "refresh"}:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_REQUIRED", "required_action": "provide the active agent_run_id"}
        if "refresh" in args and not isinstance(args.get("refresh"), bool):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": "refresh must be a boolean"}
        session = self._get_driven(agent_run_id)
        if session is None:
            session_id = args.get("session_id")
            if not isinstance(session_id, str) or not session_id:
                return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": "provide the exact historical session_id"}
            try:
                page = self._workflow_journal.page(session_id=session_id, agent_run_id=agent_run_id)
            except KaizenDenied as denied:
                return denied.payload()
            return {
                **page,
                "workflow_capabilities": unavailable_workflow_capabilities(
                    "DENIED_WORKFLOW_CONTROL_LOST",
                    "the owning provider query is no longer live; durable workflow history is read-only",
                ),
            }
        if args.get("session_id") is not None and args.get("session_id") != session.session_id:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": "refresh the active workflow conversation"}
        refresh_result: dict[str, Any] | None = None
        if args.get("refresh") is True:
            refresher = getattr(session.adapter, "refresh_workflow_probe", None)
            if not callable(refresher):
                refresh_result = {"status": "DENIED", "code": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"}
            else:
                try:
                    refreshed = refresher()
                    refresh_result = {
                        "status": "OK" if isinstance(refreshed, Mapping) and refreshed.get("status") == "OK" else "DENIED",
                        **({"code": str(refreshed.get("code"))} if isinstance(refreshed, Mapping) and isinstance(refreshed.get("code"), str) else {}),
                    }
                except Exception as error:  # noqa: BLE001 -- provider payloads never enter the diagnostic response
                    refresh_result = {
                        "status": "DENIED",
                        "code": str(getattr(error, "code", "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")),
                    }
        routes = self._workflow_routes(session)
        terminal = {"failed_to_start", "completed", "failed", "killed", "control_lost"}
        relaunch_terminal = {"failed_to_start", "completed", "failed", "killed"}
        workflows: list[dict[str, Any]] = []
        for occurrence in session.workflow_snapshot():
            external = occurrence.get("source") == "external"
            controls = {
                route: bool(capability.get("available") is True and not external and route != "launch")
                for route, capability in routes.items()
            }
            if occurrence.get("state") in terminal:
                controls["stop"] = False
                controls["pause"] = False
            provider_run_id = occurrence.get("provider_run_id")
            if occurrence.get("state") != "killed" or not isinstance(provider_run_id, str) or not provider_run_id:
                controls["resume"] = False
            if occurrence.get("state") not in relaunch_terminal:
                controls["restart"] = False
                controls["rerun"] = False
            elif not isinstance(provider_run_id, str) or not provider_run_id:
                controls["rerun"] = False
            workflows.append({
                **occurrence,
                "agent_run_id": agent_run_id,
                "source": "external" if external else "kaizen",
                "authority": "observational" if external else "owned",
                "controls": controls,
            })
        return {
            "status": "OK",
            "agent_run_id": agent_run_id,
            "session_id": session.session_id,
            "workflows": workflows,
            "workflow_capabilities": routes,
            **({"workflow_refresh": refresh_result} if refresh_result is not None else {}),
        }

    @staticmethod
    def _workflow_relaunch_denial(code: str, required_action: str, *, field: str | None = None) -> dict[str, Any]:
        """Return one payload-free relaunch denial with an optional stable field."""

        return {
            "status": "DENIED",
            "code": code,
            **({"field": field} if field is not None else {}),
            "required_action": required_action,
        }

    def _workflow_relaunch_source(
        self,
        session: DrivenSession,
        occurrence: Mapping[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Load one exact committed original or selected revision Workflow input within session/run scope."""

        original_id = occurrence.get("source_model_io_id")
        if not isinstance(original_id, str) or not original_id:
            return None, self._workflow_relaunch_denial(
                "DENIED_WORKFLOW_REVISION_LINEAGE", "refresh the committed Workflow source",
            )
        try:
            original = self._model_io_store.get(original_id)
        except Exception:
            original = None
        if not isinstance(original, Mapping) or original.get("session_id") != session.session_id \
                or original.get("agent_run_id") != session.agent_run_id \
                or original.get("direction") != "inbound" or original.get("boundary_kind") != "callback_input" \
                or original.get("delivery_state") != "committed":
            return None, self._workflow_relaunch_denial(
                "DENIED_WORKFLOW_REVISION_LINEAGE", "refresh the committed Workflow source",
            )

        def parse_payload(entry: Mapping[str, Any]) -> Any:
            payload = entry.get("payload")
            if not isinstance(payload, (bytes, bytearray, memoryview)):
                raise ValueError("payload")
            return json.loads(bytes(payload).decode("utf-8"))

        try:
            callback = parse_payload(original)
            source_revision_id = occurrence.get("source_revision_id")
            if source_revision_id is not None:
                if not isinstance(source_revision_id, str) or not source_revision_id:
                    raise ValueError("source_revision_id")
                revision = self._model_io_store.get(source_revision_id)
                if not isinstance(revision, Mapping) or revision.get("session_id") != session.session_id \
                        or revision.get("agent_run_id") != session.agent_run_id \
                        or revision.get("direction") != "internal" or revision.get("boundary_kind") != "revision" \
                        or revision.get("delivery_state") != "recorded":
                    raise ValueError("revision")
                envelope = parse_payload(revision)
                if not isinstance(envelope, Mapping) or set(envelope) != {
                    "edited_payload", "reason", "revises_model_io_id",
                } or envelope.get("revises_model_io_id") != original_id:
                    raise ValueError("revision")
                callback = envelope.get("edited_payload")
            if not isinstance(callback, Mapping) or callback.get("callback") != "canUseTool" \
                    or callback.get("tool_name") != "Workflow" or not isinstance(callback.get("tool_input"), Mapping):
                raise ValueError("callback")
            options = callback.get("options")
            if not isinstance(options, Mapping) or options.get("toolUseID") != occurrence.get("tool_use_id"):
                raise ValueError("callback")
            source_input = validate_workflow_input(callback["tool_input"])
            if "scriptPath" in source_input:
                raise WorkflowServiceError("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.scriptPath")
            return source_input, None
        except WorkflowServiceError as error:
            return None, self._workflow_relaunch_denial(
                error.code, "select an inline or named immutable Workflow source", field=error.field,
            )
        except (KeyError, TypeError, UnicodeError, ValueError):
            return None, self._workflow_relaunch_denial(
                "DENIED_WORKFLOW_REVISION_LINEAGE", "refresh the exact committed Workflow source or revision",
            )
        except Exception:
            return None, self._workflow_relaunch_denial(
                "DENIED_WORKFLOW_REVISION_LINEAGE", "repair model-I/O persistence before relaunch",
            )

    def _cancel_workflow_relaunch(self, session: DrivenSession, latch_id: str) -> bool:
        """Cancel one exact staged adapter latch and clear matching session correlation."""

        cancel = getattr(session.adapter, "cancel_workflow_relaunch", None)
        try:
            result = cancel(latch_id) if callable(cancel) else None
        except Exception:
            result = None
        cleared = isinstance(result, Mapping) and result.get("status") == "OK" \
            and result.get("canceled") is True and result.get("latch_id") == latch_id
        if cleared:
            session.clear_workflow_relaunch(latch_id)
        return cleared

    def _record_completed_workflow_relaunch_proof(self, session: DrivenSession) -> bool:
        """Brighten only a route whose completed successor has exact durable production evidence."""

        pending = session.workflow_relaunch_snapshot()
        if not isinstance(pending, Mapping):
            return False
        intent = pending.get("intent")
        successor_workflow_id = pending.get("successor_workflow_id")
        if not isinstance(intent, Mapping) or not isinstance(successor_workflow_id, str):
            return False
        route = intent.get("route")
        builder = getattr(self._workflow_journal, "build_relaunch_route_proof", None)
        recorder = getattr(session.adapter, "record_workflow_route_probe", None)
        if not isinstance(route, str) or not callable(builder) or not callable(recorder):
            return False
        try:
            proof = builder(
                session_id=session.session_id,
                agent_run_id=session.agent_run_id,
                successor_workflow_id=successor_workflow_id,
            )
            if not isinstance(proof, Mapping) or proof.get("route") != route:
                return False
            recorder(route, proof)
            return self._workflow_routes(session)[route].get("available") is True
        except Exception:
            return False

