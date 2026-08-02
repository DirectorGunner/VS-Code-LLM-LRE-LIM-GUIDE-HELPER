"""Bounded WorkflowJournal implementation fragment."""

from __future__ import annotations

from ..workflow_history_support import (
    MAX_WORKFLOW_HISTORY_EVENTS,
    MAX_WORKFLOW_HISTORY_ROWS,
    MAX_WORKFLOW_PAGE_BYTES,
    MAX_WORKFLOW_PAGE_ROWS,
    PINNED_CLAUDE_SDK_VERSION,
    KaizenDenied,
    Mapping,
    WorkflowServiceError,
    _EVENT_PREFIX,
    _EXTERNAL_EVENT_PREFIX,
    _RELAUNCH_REQUIRED_BODY_KEYS,
    _REVISION_ROUTES,
    _TERMINAL_STATES,
    _bind_durable_revision_route_proof,
    _canonical_json,
    _deny,
    _enum,
    _identifier,
    _sha256,
    _validate_landed_event,
    _workflow_uuid,
    fold_external,
    hashlib,
    json,
    validate_workflow_route_probe,
    workflow_input_sha256,
)


class WorkflowJournalProofsPart:

    def page(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        after_sequence: int = 0,
        limit: int = MAX_WORKFLOW_PAGE_ROWS,
    ) -> dict[str, Any]:
        """Fold a bounded run history and return an ascending stable-cursor page with no live controls."""

        self._ensure_schema()
        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        if isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0:
            _deny("DENIED_WORKFLOW_EVENT_INVALID", "after_sequence", "must be a non-negative integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_WORKFLOW_PAGE_ROWS:
            _deny("DENIED_WORKFLOW_EVENT_INVALID", "limit", "must be an integer from 1 through 100")
        self._validate_run_scope(session_id, agent_run_id)
        events = self._read_projection_events(agent_run_id)
        if len(events) > MAX_WORKFLOW_HISTORY_EVENTS:
            _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "events", "workflow history exceeds the bounded 4096-event fold")
        owned_events = [event for event in events if str(event[2]).startswith(_EVENT_PREFIX)]
        external_events = [event for event in events if str(event[2]).startswith(_EXTERNAL_EVENT_PREFIX)]
        rows = self._fold(owned_events, session_id=session_id, agent_run_id=agent_run_id)
        rows.extend(fold_external(external_events, session_id=session_id, agent_run_id=agent_run_id))
        if len(rows) > MAX_WORKFLOW_HISTORY_ROWS:
            _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "workflows", "combined workflow history exceeds 1024 identities")
        rows.sort(key=lambda row: (row["sequence_no"], row["workflow_id"]))
        eligible = [row for row in rows if row["sequence_no"] > after_sequence]
        selected = eligible[:limit]
        projected = [dict(row) if row.get("source") == "external" else self._historical_view(row) for row in selected]
        result = {
            "status": "OK",
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "after_sequence": after_sequence,
            "next_after_sequence": selected[-1]["sequence_no"] if selected else after_sequence,
            "has_more": len(eligible) > limit,
            "scanned_events": len(events),
            "workflows": projected,
        }
        if len(_canonical_json(result).encode("utf-8")) > MAX_WORKFLOW_PAGE_BYTES:
            _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "response", "bounded workflow page exceeds 1 MiB")
        return result

    def build_revision_route_proof(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        workflow_id: str,
        source_model_io_id: str,
        source_revision_id: str,
        revision_input_sha256: str,
        revision_route: str,
        lineage_event_id: str,
        expected_source_revision_id: str | None,
    ) -> dict[str, Any] | None:
        """Build one Save/Edit proof only from reread immutable revision and journal lineage."""

        self._ensure_schema()
        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        workflow_id = _workflow_uuid(workflow_id)
        source_model_io_id = _identifier(source_model_io_id, "source_model_io_id")
        source_revision_id = _identifier(source_revision_id, "source_revision_id")
        revision_input_sha256 = _sha256(revision_input_sha256, "revision_input_sha256")
        revision_route = _enum(revision_route, "revision_route", _REVISION_ROUTES)
        lineage_event_id = _identifier(lineage_event_id, "lineage_event_id")
        if revision_route == "save":
            if expected_source_revision_id is not None:
                return None
        elif expected_source_revision_id is None:
            return None
        else:
            expected_source_revision_id = _identifier(expected_source_revision_id, "expected_source_revision_id")
        self._validate_run_scope(session_id, agent_run_id)
        events = self._read_projection_events(agent_run_id)
        if len(events) > MAX_WORKFLOW_HISTORY_EVENTS:
            return None
        owned = [event for event in events if str(event[2]).startswith(_EVENT_PREFIX)]
        selected_index = next((index for index, event in enumerate(owned) if event[0] == lineage_event_id), None)
        if selected_index is None:
            return None
        selected = owned[selected_index]
        try:
            event_id, sequence_no, body = _validate_landed_event(selected)
            prior_rows = {
                row["workflow_id"]: row
                for row in self._fold(owned[:selected_index], session_id=session_id, agent_run_id=agent_run_id)
            }
            current_rows = {
                row["workflow_id"]: row
                for row in self._fold(owned, session_id=session_id, agent_run_id=agent_run_id)
            }
        except KaizenDenied:
            return None
        expected_body = {
            "workflow_id": workflow_id,
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "source_model_io_id": source_model_io_id,
            "source_revision_id": source_revision_id,
            "revision_input_sha256": revision_input_sha256,
            "revision_route": revision_route,
            "source_kind": "revision_recorded",
        }
        if any(body.get(field) != value for field, value in expected_body.items()):
            return None
        prior = prior_rows.get(workflow_id)
        current = current_rows.get(workflow_id)
        if prior is None or current is None or current.get("source_revision_id") != source_revision_id \
                or current.get("revision_input_sha256") != revision_input_sha256 \
                or current.get("revision_route") != revision_route:
            return None
        prior_revision_id = prior.get("source_revision_id")
        if revision_route == "save" and prior_revision_id is not None:
            return None
        if revision_route == "edit" and prior_revision_id != expected_source_revision_id:
            return None
        try:
            revision = self._revision_source_evidence(body)
        except KaizenDenied:
            return None
        lineage = self._proof_event_content_hash(agent_run_id, event_id)
        if lineage is None or tuple(lineage["row"]) != tuple(selected) \
                or revision["sequence_no"] >= sequence_no:
            return None
        proof = {
            "status": "proven",
            "sdk_version": PINNED_CLAUDE_SDK_VERSION,
            "route": revision_route,
            "probe_id": event_id,
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "workflow_id": workflow_id,
            "source_model_io_id": source_model_io_id,
            "source_revision_id": source_revision_id,
            "source_revision_event_id": revision["event_id"],
            "source_revision_event_sequence_no": revision["sequence_no"],
            "source_revision_event_sha256": revision["event_sha256"],
            "source_revision_payload_sha256": revision["payload_sha256"],
            "revision_input_sha256": revision_input_sha256,
            "lineage_event_id": event_id,
            "lineage_event_sequence_no": sequence_no,
            "lineage_event_sha256": lineage["content_hash"],
            **({"expected_source_revision_id": expected_source_revision_id} if revision_route == "edit" else {}),
        }
        try:
            return _bind_durable_revision_route_proof(proof)
        except WorkflowServiceError:
            return None

    def build_relaunch_route_proof(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        successor_workflow_id: str,
    ) -> dict[str, Any] | None:
        """Build one Restart proof from exact durable lineage; unsupported evidence remains dark."""

        self._ensure_schema()
        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        successor_workflow_id = _workflow_uuid(successor_workflow_id)
        self._validate_run_scope(session_id, agent_run_id)
        events = self._read_projection_events(agent_run_id)
        if len(events) > MAX_WORKFLOW_HISTORY_EVENTS:
            return None
        owned = [event for event in events if str(event[2]).startswith(_EVENT_PREFIX)]
        try:
            landed = [_validate_landed_event(event) for event in owned]
            workflows = {
                row["workflow_id"]: row
                for row in self._fold(owned, session_id=session_id, agent_run_id=agent_run_id)
            }
        except KaizenDenied:
            return None
        successor = workflows.get(successor_workflow_id)
        if successor is None or successor.get("relaunch_route") != "restart" \
                or successor.get("state") != "completed" \
                or not _RELAUNCH_REQUIRED_BODY_KEYS.issubset(successor):
            return None
        predecessor = workflows.get(str(successor.get("predecessor_workflow_id")))
        if predecessor is None or predecessor.get("state") not in _TERMINAL_STATES:
            return None

        def first_body(workflow_id: str, *, source_kind: str | None = None, terminal: bool = False) -> dict[str, Any] | None:
            for _event_id, _sequence_no, body in landed:
                if body.get("workflow_id") != workflow_id:
                    continue
                if source_kind is not None and body.get("source_kind") != source_kind:
                    continue
                if terminal and (body.get("source_kind") == "revision_recorded" or body.get("state") not in _TERMINAL_STATES):
                    continue
                return body
            return None

        predecessor_creation = first_body(str(predecessor["workflow_id"]), source_kind="launching")
        predecessor_terminal = first_body(str(predecessor["workflow_id"]), terminal=True)
        successor_creation = first_body(successor_workflow_id, source_kind="launching")
        successor_terminal = first_body(successor_workflow_id, terminal=True)
        if any(body is None for body in (
            predecessor_creation, predecessor_terminal, successor_creation, successor_terminal,
        )):
            return None
        assert predecessor_creation is not None
        assert predecessor_terminal is not None
        assert successor_creation is not None
        assert successor_terminal is not None
        try:
            source_sequence = self._validate_model_io_source(predecessor_creation)
            predecessor_terminal_sequence = self._validate_model_io_source(predecessor_terminal)
            successor_callback_sequence = self._validate_model_io_source(successor_creation)
            successor_terminal_sequence = self._validate_model_io_source(successor_terminal)
            _intent_created_sequence, intent_sequence, intent = self._validate_relaunch_intent_source(successor)
        except KaizenDenied:
            return None
        records = {
            "source": self._proof_model_io(agent_run_id, str(predecessor_creation["source_model_io_id"])),
            "predecessor_terminal": self._proof_model_io(
                agent_run_id, str(predecessor_terminal["source_model_io_id"]),
            ),
            "successor_callback": self._proof_model_io(
                agent_run_id, str(successor_creation["source_model_io_id"]),
            ),
            "successor_terminal": self._proof_model_io(
                agent_run_id, str(successor_terminal["source_model_io_id"]),
            ),
        }
        if any(record is None for record in records.values()):
            return None
        source_record = records["source"]
        predecessor_terminal_record = records["predecessor_terminal"]
        callback_record = records["successor_callback"]
        terminal_record = records["successor_terminal"]
        assert source_record is not None
        assert predecessor_terminal_record is not None
        assert callback_record is not None
        assert terminal_record is not None
        callback_value = callback_record.get("value")
        callback_input = callback_value.get("tool_input") if isinstance(callback_value, Mapping) else None
        predecessor_terminal_value = predecessor_terminal_record.get("value")
        terminal_value = terminal_record.get("value")
        predecessor_terminal_status = {
            "completed": "completed",
            "failed": "failed",
            "killed": "stopped",
        }.get(str(predecessor.get("state")))
        if source_record.get("direction") != "inbound" or source_record.get("boundary_kind") != "callback_input" \
                or callback_record.get("direction") != "inbound" or callback_record.get("boundary_kind") != "callback_input" \
                or predecessor_terminal_record.get("direction") != "inbound" \
                or predecessor_terminal_record.get("boundary_kind") != "sdk_message" \
                or terminal_record.get("direction") != "inbound" \
                or terminal_record.get("boundary_kind") != "sdk_message" \
                or not isinstance(callback_input, Mapping) \
                or not isinstance(predecessor_terminal_value, Mapping) \
                or predecessor_terminal_value.get("subtype") != "task_notification" \
                or predecessor_terminal_value.get("task_id") != predecessor.get("provider_task_id") \
                or predecessor_terminal_value.get("status") != predecessor_terminal_status \
                or not isinstance(terminal_value, Mapping) \
                or terminal_value.get("subtype") != "task_notification" \
                or terminal_value.get("task_id") != successor.get("provider_task_id") \
                or terminal_value.get("status") != "completed":
            return None
        try:
            callback_sha256 = workflow_input_sha256(callback_input)
        except WorkflowServiceError:
            return None
        if callback_sha256 != intent.get("expected_input_sha256"):
            return None
        workflow_tool_count, unauthorized_count = self._relaunch_callback_counts(
            agent_run_id,
            callback_record.get("turn_id"),
        )
        predecessor_execution_sha256 = str(predecessor_terminal_record["payload_sha256"])
        successor_execution_sha256 = str(terminal_record["payload_sha256"])
        predecessor_run_id = predecessor.get("provider_run_id")
        successor_run_id = successor.get("provider_run_id")
        fresh_execution = isinstance(predecessor_run_id, str) and isinstance(successor_run_id, str) \
            and predecessor_run_id != successor_run_id \
            and predecessor_execution_sha256 != successor_execution_sha256
        source_sha256 = intent.get("source_input_sha256")
        expected_sha256 = intent.get("expected_input_sha256")
        proof: dict[str, Any] = {
            "status": "proven",
            "sdk_version": PINNED_CLAUDE_SDK_VERSION,
            "route": "restart",
            "probe_id": f"relaunch-restart-{successor_workflow_id}",
            "exact_input_replayed": callback_sha256 == expected_sha256,
            "no_unauthorized_effects": unauthorized_count == 0,
            "source_workflow_id": predecessor["workflow_id"],
            "predecessor_workflow_id": predecessor["workflow_id"],
            "source_model_io_id": predecessor_creation["source_model_io_id"],
            "predecessor_provider_task_id": predecessor.get("provider_task_id"),
            "predecessor_provider_run_id": predecessor_run_id,
            "predecessor_state": predecessor["state"],
            "predecessor_terminal_source_model_io_id": predecessor_terminal["source_model_io_id"],
            "successor_workflow_id": successor_workflow_id,
            "successor_source_model_io_id": successor_creation["source_model_io_id"],
            "successor_provider_task_id": successor.get("provider_task_id"),
            "successor_provider_run_id": successor_run_id,
            "relaunch_intent_model_io_id": successor["relaunch_intent_model_io_id"],
            "relaunch_intent_sha256": successor["relaunch_intent_sha256"],
            "source_input_sha256": source_sha256,
            "expected_input_sha256": expected_sha256,
            "replayed_input_sha256": callback_sha256,
            "callback_input_sha256": callback_sha256,
            "callback_source_model_io_id": successor_creation["source_model_io_id"],
            "terminal_source_model_io_id": successor_terminal["source_model_io_id"],
            "successor_terminal_state": successor["state"],
            "successor_terminal_success": True,
            "workflow_tool_call_count": workflow_tool_count,
            "unauthorized_effect_count": unauthorized_count,
            "source_model_io_sequence_no": source_sequence,
            "predecessor_terminal_sequence_no": predecessor_terminal_sequence,
            "relaunch_intent_sequence_no": intent_sequence,
            "successor_callback_sequence_no": successor_callback_sequence,
            "successor_terminal_sequence_no": successor_terminal_sequence,
            "immutable_source_replayed": source_sha256 == expected_sha256,
            "fresh_execution": fresh_execution,
            "resume_from_run_id_absent": "resumeFromRunId" not in callback_input,
            "predecessor_execution_sha256": predecessor_execution_sha256,
            "successor_execution_sha256": successor_execution_sha256,
            "resume_run_reference_count": int("resumeFromRunId" in callback_input),
        }
        if intent.get("source_revision_id") is not None:
            proof.update({
                "source_revision_id": intent["source_revision_id"],
                "source_revision_input_sha256": source_sha256,
            })
        try:
            return validate_workflow_route_probe("restart", proof)
        except WorkflowServiceError:
            return None

    def _proof_model_io(self, agent_run_id: str, model_io_id: str) -> dict[str, Any] | None:
        """Return one committed exact ModelIO record with its authoritative creation sequence."""

        row = self._read_retry(lambda conn: conn.execute(
            "SELECT m.direction,m.boundary_kind,m.payload,m.payload_sha256,m.payload_bytes,m.delivery_state,"
            "m.turn_id,e.sequence_no FROM model_io_entries m JOIN agent_events e ON e.id = m.created_event_id "
            "WHERE m.agent_run_id = ? AND m.id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = m.agent_run_id AND r.is_test = 0)",
            (agent_run_id, model_io_id),
        ).fetchone())
        if row is None:
            return None
        direction, boundary_kind, payload, payload_sha256, payload_bytes, state, turn_id, sequence_no = row
        if state != "committed" or not isinstance(payload, (bytes, bytearray, memoryview)) \
                or isinstance(payload_bytes, bool) or not isinstance(payload_bytes, int) \
                or not isinstance(sequence_no, int):
            return None
        exact = bytes(payload)
        if len(exact) != payload_bytes or hashlib.sha256(exact).hexdigest() != payload_sha256:
            return None
        try:
            value = json.loads(exact.decode("utf-8"))
        except (UnicodeError, ValueError):
            return None
        return {
            "id": model_io_id,
            "direction": direction,
            "boundary_kind": boundary_kind,
            "turn_id": turn_id,
            "sequence_no": sequence_no,
            "payload_sha256": payload_sha256,
            "value": value,
        }

    def _relaunch_callback_counts(self, agent_run_id: str, turn_id: Any) -> tuple[int, int]:
        """Count distinct top-level Workflow calls and any malformed or unexpected top-level callback."""

        if not isinstance(turn_id, str) or not turn_id:
            return 0, 1
        rows = self._read_retry(lambda conn: list(conn.execute(
            "SELECT payload,payload_sha256,payload_bytes,delivery_state FROM model_io_entries "
            "WHERE agent_run_id = ? AND turn_id = ? AND direction = 'inbound' "
            "AND boundary_kind = 'callback_input' "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = model_io_entries.agent_run_id AND r.is_test = 0) "
            "ORDER BY created_at,id LIMIT ?",
            (agent_run_id, turn_id, MAX_WORKFLOW_HISTORY_EVENTS + 1),
        ).fetchall()))
        if len(rows) > MAX_WORKFLOW_HISTORY_EVENTS:
            return 0, 1
        workflow_tool_ids: set[str] = set()
        unauthorized = 0
        for payload, payload_sha256, payload_bytes, state in rows:
            if state != "committed" or not isinstance(payload, (bytes, bytearray, memoryview)) \
                    or isinstance(payload_bytes, bool) or not isinstance(payload_bytes, int):
                unauthorized += 1
                continue
            exact = bytes(payload)
            if len(exact) != payload_bytes or hashlib.sha256(exact).hexdigest() != payload_sha256:
                unauthorized += 1
                continue
            try:
                value = json.loads(exact.decode("utf-8"))
            except (UnicodeError, ValueError):
                unauthorized += 1
                continue
            if not isinstance(value, Mapping):
                unauthorized += 1
                continue
            options = value.get("options")
            agent_id = options.get("agentID") if isinstance(options, Mapping) else value.get("agent_id")
            if isinstance(agent_id, str) and agent_id:
                continue
            tool_name = value.get("tool_name") or value.get("name")
            tool_use_id = options.get("toolUseID") if isinstance(options, Mapping) else None
            tool_use_id = tool_use_id or value.get("tool_use_id") or value.get("call_id")
            if tool_name == "Workflow" and isinstance(tool_use_id, str) and tool_use_id:
                workflow_tool_ids.add(tool_use_id)
            else:
                unauthorized += 1
        return len(workflow_tool_ids), unauthorized

