"""SupervisorWorkflowRevisionPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    PINNED_CLAUDE_SDK_VERSION,
    WorkflowServiceError,
    _public_value,
    discover_external_workflow_events,
    hashlib,
    json,
    observation_route_proofs,
    scan_external_claude_transcripts,
    secrets,
    validate_workflow_input,
    validate_workflow_route_probe,
    workflow_input_sha256,
)


class SupervisorWorkflowRevisionPart:
    def _record_workflow_revision_proof(
        self,
        session: DrivenSession,
        revision_route: str,
        *,
        workflow_id: str,
        source_model_io_id: str,
        source_revision_id: str,
        revision_input_sha256: str,
        lineage_event_id: str,
        expected_source_revision_id: str | None,
    ) -> dict[str, str]:
        """Record a Save/Edit route only from reread immutable revision and journal evidence."""

        builder = getattr(self._workflow_journal, "build_revision_route_proof", None)
        recorder = getattr(session.adapter, "record_workflow_route_probe", None)
        if not callable(builder) or not callable(recorder):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}
        try:
            proof = builder(
                session_id=session.session_id,
                agent_run_id=session.agent_run_id,
                workflow_id=workflow_id,
                source_model_io_id=source_model_io_id,
                source_revision_id=source_revision_id,
                revision_input_sha256=revision_input_sha256,
                revision_route=revision_route,
                lineage_event_id=lineage_event_id,
                expected_source_revision_id=expected_source_revision_id,
            )
            clean = validate_workflow_route_probe(revision_route, proof)
            recorder(revision_route, clean)
        except Exception:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"}
        capability = self._workflow_routes(session)[revision_route]
        if capability.get("available") is True:
            return {"status": "OK", "route": revision_route}
        return {"status": "DENIED", "code": str(capability.get("code") or "DENIED_WORKFLOW_ROUTE_UNPROVEN")}

    def _handle_workflow_revise(self, args: dict[str, Any], *, _locked: bool = False) -> dict[str, Any]:
        """Record one immutable Workflow script edit against its committed callback input."""

        required = {
            "agent_run_id", "workflow_id", "source", "reason", "revision_route", "expected_source_revision_id",
        }
        text_fields = {"agent_run_id", "workflow_id", "source", "reason", "revision_route"}
        expected_revision_id = args.get("expected_source_revision_id")
        if set(args) != required or any(not isinstance(args.get(field), str) or not args.get(field) for field in text_fields) \
                or args.get("revision_route") not in {"save", "edit"} \
                or expected_revision_id is not None and (not isinstance(expected_revision_id, str) or not expected_revision_id):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": "provide the exact workflow revision route and expected source revision"}
        try:
            source_bytes = args["source"].encode("utf-8")
        except UnicodeError:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SOURCE_TOO_LARGE", "required_action": "keep the script at or below 4 MiB"}
        try:
            reason_bytes = args["reason"].encode("utf-8")
        except UnicodeError:
            return {"status": "DENIED", "code": "DENIED_REVISION_REASON", "required_action": "provide a valid UTF-8 revision reason"}
        if not source_bytes or len(source_bytes) > 4 * 1024 * 1024 or b"\x00" in source_bytes:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SOURCE_TOO_LARGE", "required_action": "provide valid UTF-8 script source at or below 4 MiB"}
        if not args["reason"].strip():
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_REVISION_REASON_REQUIRED", "required_action": "provide a nonempty revision reason"}
        if len(reason_bytes) > 4096 or b"\x00" in reason_bytes:
            return {"status": "DENIED", "code": "DENIED_REVISION_REASON", "required_action": "keep the reason valid UTF-8 at or below 4096 bytes"}
        session = self._get_driven(args["agent_run_id"])
        if session is None:
            return self._not_live_session_denial(args["agent_run_id"])
        if not _locked:
            with session.lock:
                return self._handle_workflow_revise(args, _locked=True)
        occurrence = next(
            (item for item in session.workflow_snapshot() if item.get("workflow_id") == args["workflow_id"]),
            None,
        )
        if not isinstance(occurrence, Mapping) or occurrence.get("source") == "external":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_UNKNOWN_TASK", "required_action": "select a Kaizen-owned workflow"}
        if occurrence.get("state") == "control_lost":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_CONTROL_LOST", "required_action": "refresh an actively owned workflow"}
        prior_revision_id = occurrence.get("source_revision_id")
        if prior_revision_id is not None and (not isinstance(prior_revision_id, str) or not prior_revision_id):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_REVISION_LINEAGE", "required_action": "refresh the committed Workflow revision"}
        revision_route = str(args["revision_route"])
        original_id = occurrence.get("source_model_io_id")
        original = self._model_io_store.get(str(original_id)) if isinstance(original_id, str) else None
        if not isinstance(original, Mapping) or original.get("session_id") != session.session_id \
                or original.get("agent_run_id") != session.agent_run_id \
                or original.get("direction") != "inbound" or original.get("boundary_kind") != "callback_input" \
                or original.get("delivery_state") != "committed":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_REVISION_LINEAGE", "required_action": "refresh the committed Workflow source"}
        try:
            edited = json.loads(bytes(original["payload"]).decode("utf-8"))
        except (TypeError, UnicodeError, ValueError):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_REVISION_LINEAGE", "required_action": "repair model-I/O integrity"}
        options = edited.get("options") if isinstance(edited, dict) else None
        tool_input = edited.get("tool_input") if isinstance(edited, dict) else None
        if not isinstance(edited, dict) or edited.get("callback") != "canUseTool" \
                or edited.get("tool_name") != "Workflow" or not isinstance(tool_input, dict) \
                or not isinstance(options, dict) or options.get("toolUseID") != occurrence.get("tool_use_id"):
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_REVISION_LINEAGE", "required_action": "refresh the committed Workflow source"}
        edited_input = dict(tool_input)
        edited_input["script"] = args["source"]
        edited_input.pop("scriptPath", None)
        try:
            edited["tool_input"] = validate_workflow_input(edited_input)
        except WorkflowServiceError as error:
            return {"status": "DENIED", "code": error.code, "field": error.field, "required_action": "repair the Workflow input before saving its revision"}
        revision_input_sha256 = workflow_input_sha256(edited["tool_input"])
        revision_request_sha256 = hashlib.sha256(
            f"{revision_route}\x00{expected_revision_id or original_id}\x00{revision_input_sha256}\x00{args['reason']}".encode("utf-8"),
        ).hexdigest()
        revision_source_event_id = f"workflow-revision:{occurrence['workflow_id']}:{revision_request_sha256}"
        prior_route = occurrence.get("revision_route")
        if isinstance(prior_revision_id, str) and prior_route == revision_route \
                and occurrence.get("revision_input_sha256") == revision_input_sha256:
            try:
                prior_revision = self._model_io_store.get(prior_revision_id)
                prior_payload = bytes(prior_revision["payload"]) if isinstance(prior_revision, Mapping) else b""
                prior_envelope = json.loads(prior_payload.decode("utf-8"))
                exact_retry = isinstance(prior_revision, Mapping) \
                    and prior_revision.get("session_id") == session.session_id \
                    and prior_revision.get("agent_run_id") == session.agent_run_id \
                    and prior_revision.get("direction") == "internal" \
                    and prior_revision.get("boundary_kind") == "revision" \
                    and prior_revision.get("delivery_state") == "recorded" \
                    and prior_revision.get("source_event_id") == revision_source_event_id \
                    and prior_revision.get("payload_bytes") == len(prior_payload) \
                    and prior_revision.get("payload_sha256") == hashlib.sha256(prior_payload).hexdigest() \
                    and prior_envelope == {
                        "edited_payload": edited,
                        "reason": args["reason"],
                        "revises_model_io_id": original_id,
                    }
            except (KeyError, TypeError, UnicodeError, ValueError):
                exact_retry = False
            if exact_retry:
                try:
                    lineage = self._workflow_journal.record_revision_lineage(
                        session_id=session.session_id,
                        agent_run_id=session.agent_run_id,
                        workflow_id=str(occurrence["workflow_id"]),
                        source_model_io_id=str(original_id),
                        source_revision_id=prior_revision_id,
                        revision_input_sha256=revision_input_sha256,
                        revision_route=str(prior_route),
                    )
                except KaizenDenied as denied:
                    return denied.payload()
                recovered = {**occurrence, "event_id": lineage["event_id"], "sequence_no": lineage["sequence_no"]}
                session.update_workflow(recovered)
                return {
                    "status": "OK",
                    "revision_id": prior_revision_id,
                    "payload_sha256": prior_revision["payload_sha256"],
                    "payload_bytes": prior_revision["payload_bytes"],
                    "delivery_state": prior_revision["delivery_state"],
                    "workflow": recovered,
                    "route_proof": self._record_workflow_revision_proof(
                        session,
                        revision_route,
                        workflow_id=str(occurrence["workflow_id"]),
                        source_model_io_id=str(original_id),
                        source_revision_id=prior_revision_id,
                        revision_input_sha256=revision_input_sha256,
                        lineage_event_id=str(lineage["event_id"]),
                        expected_source_revision_id=expected_revision_id,
                    ),
                    "idempotent": True,
                }
        expected_matches = expected_revision_id is None and prior_revision_id is None if revision_route == "save" \
            else isinstance(expected_revision_id, str) and prior_revision_id == expected_revision_id
        if not expected_matches:
            return {
                "status": "DENIED",
                "code": "DENIED_WORKFLOW_REVISION_STALE",
                "required_action": "refresh the workflow and retry against its exact current revision",
            }
        capability = self._workflow_routes(session)[revision_route]
        revision_bootstrap = capability.get("available") is not True \
            and capability.get("authority") == "kaizen_revision" \
            and capability.get("code") == "DENIED_WORKFLOW_ROUTE_UNPROVEN"
        if capability.get("available") is not True and not revision_bootstrap:
            return self._workflow_route_denial(revision_route, capability)
        try:
            revised = self._history_service.revise({
                "agent_run_id": session.agent_run_id,
                "revises_model_io_id": str(original_id),
                "edited_payload": edited,
                "reason": args["reason"],
                "correlation_id": revision_source_event_id,
            })
        except KaizenDenied as denied:
            return denied.payload()
        try:
            lineage = self._workflow_journal.record_revision_lineage(
                session_id=session.session_id,
                agent_run_id=session.agent_run_id,
                workflow_id=str(occurrence["workflow_id"]),
                source_model_io_id=str(original_id),
                source_revision_id=str(revised["revision_id"]),
                revision_input_sha256=revision_input_sha256,
                revision_route=revision_route,
            )
        except KaizenDenied as denied:
            return denied.payload()
        updated = {
            **occurrence,
            "source_revision_id": revised["revision_id"],
            "revision_input_sha256": revision_input_sha256,
            "revision_route": revision_route,
            "event_id": lineage["event_id"],
            "sequence_no": lineage["sequence_no"],
            "source_bytes": len(source_bytes),
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        }
        session.update_workflow(updated)
        route_proof = self._record_workflow_revision_proof(
            session,
            revision_route,
            workflow_id=str(occurrence["workflow_id"]),
            source_model_io_id=str(original_id),
            source_revision_id=str(revised["revision_id"]),
            revision_input_sha256=revision_input_sha256,
            lineage_event_id=str(lineage["event_id"]),
            expected_source_revision_id=expected_revision_id,
        )
        return {**revised, "workflow": updated, "route_proof": route_proof}

    def _handle_workflow_discover(self, args: dict[str, Any]) -> dict[str, Any]:
        """Scan one explicit bounded transcript root and project observations without control authority."""

        agent_run_id = args.get("agent_run_id")
        root = args.get("root")
        if not isinstance(agent_run_id, str) or not agent_run_id or not isinstance(root, str) or not root:
            return {"status": "DENIED", "code": "DENIED_EXTERNAL_SCAN_ROOT", "required_action": "select an explicit read-only transcript root"}
        if set(args) - {"agent_run_id", "session_id", "root"}:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_FIELDS_REQUIRED", "required_action": "use only the advertised discovery fields"}
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._not_live_session_denial(agent_run_id)
        if args.get("session_id") is not None and args.get("session_id") != session.session_id:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_SCOPE_MISMATCH", "required_action": "refresh the active workflow conversation"}
        if session.engine != "claude":
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNAVAILABLE", "required_action": "select an active Claude conversation"}
        routes = self._workflow_routes(session)
        try:
            scanner = _public_value("scan_external_claude_transcripts", scan_external_claude_transcripts)
            discover = _public_value("discover_external_workflow_events", discover_external_workflow_events)
            scan = scanner(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
            observations = discover(scan)
            if any(routes[route].get("available") is not True for route in ("external_discovery", "private_transcript_scan")):
                recorder = getattr(session.adapter, "record_workflow_route_probe", None)
                if not callable(recorder):
                    return self._workflow_route_denial("external_discovery", routes["external_discovery"])
                proofs = observation_route_proofs(scan, probe_id="observation-" + secrets.token_hex(12))
                for route, proof in proofs.items():
                    recorder(route, proof)
                routes = self._workflow_routes(session)
                for route in ("external_discovery", "private_transcript_scan"):
                    if routes[route].get("available") is not True:
                        return self._workflow_route_denial(route, routes[route])
        except WorkflowServiceError as error:
            return {"status": "DENIED", "code": error.code, "field": error.field, "required_action": "select a bounded pinned-version transcript root"}
        except Exception:
            return {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN", "required_action": "repair the bounded discovery proof recorder"}
        workflows: list[dict[str, Any]] = []
        try:
            for observation in observations:
                recorded = self._workflow_journal.record_external(
                    session_id=session.session_id,
                    agent_run_id=agent_run_id,
                    observation=observation,
                )
                occurrence = dict(recorded["projection"])
                session.update_workflow(occurrence)
                workflows.append(occurrence)
        except KaizenDenied as denied:
            return denied.payload()
        return {"status": "OK", "workflows": workflows, "errors": scan.get("errors", []), "authority": "observational"}

