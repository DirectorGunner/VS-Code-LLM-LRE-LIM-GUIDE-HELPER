"""Bounded WorkflowJournal implementation fragment."""

from __future__ import annotations

from ..workflow_history_support import (
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    MAX_WORKFLOW_EVENT_BYTES,
    MAX_WORKFLOW_HISTORY_EVENTS,
    WORKFLOW_PROJECTION_SCHEMA,
    KaizenDenied,
    SimpleNamespace,
    _CONTROL_CONFIDENCE,
    _EVENT_PREFIX,
    _EVENT_SUMMARY,
    _EXTERNAL_EVENT_SUMMARY,
    _OPTIONAL_BODY_KEYS,
    _RELAUNCH_REQUIRED_BODY_KEYS,
    _RELAUNCH_ROUTES,
    _REVISION_ROUTES,
    _SOURCE_KINDS,
    _STATES,
    _STOP_STATES,
    _canonical_json,
    _deny,
    _enum,
    _event_source_id,
    _external_identity_source,
    _external_snapshot_source,
    _identifier,
    _sha256,
    _validate_body,
    _validate_external_body,
    _validate_external_observation,
    _validate_landed_event,
    _validate_landed_external_event,
    _workflow_uuid,
    agent_event_add,
    uuid,
)


class WorkflowJournalRecordingPart:
    """Write strict durable workflow snapshots and reconstruct bounded read-only history."""

    def __init__(
        self,
        *,
        event_writer: Callable[[Any], dict[str, Any]] | None = None,
        read_retry: Callable[[Callable[[Any], Any]], Any] | None = None,
        ensure_schema: Callable[[], None] | None = None,
        uuid_factory: Callable[[], Any] | None = None,
    ) -> None:
        """Bind T6, metadata-read, schema-gate, and UUID providers; defaults use the Kaizen data plane."""

        db_module = None
        if read_retry is None or ensure_schema is None:
            from ... import db as db_module
        self._event_writer = event_writer or agent_event_add
        self._read_retry = read_retry or db_module.read_retry
        self._ensure_schema = ensure_schema or db_module.ensure_schema
        self._uuid_factory = uuid_factory or uuid.uuid4

    def record(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        source_model_io_id: str,
        source_kind: str,
        state: str,
        workflow_id: str | None = None,
        tool_use_id: str | None = None,
        provider_task_id: str | None = None,
        provider_run_id: str | None = None,
        control_confidence: str = "owning_query",
        stop_state: str = "not_requested",
        predecessor_workflow_id: str | None = None,
        relaunch_route: str | None = None,
        relaunch_intent_model_io_id: str | None = None,
        relaunch_intent_sha256: str | None = None,
        relaunch_expected_input_sha256: str | None = None,
        relaunch_source_revision_id: str | None = None,
    ) -> dict[str, Any]:
        """Append or exactly replay one projection after validating its committed same-run/session model-I/O lineage."""

        self._ensure_schema()
        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        source_model_io_id = _identifier(source_model_io_id, "source_model_io_id")
        source_kind = _enum(source_kind, "source_kind", _SOURCE_KINDS)
        state = _enum(state, "state", _STATES)
        control_confidence = _enum(control_confidence, "control_confidence", _CONTROL_CONFIDENCE)
        stop_state = _enum(stop_state, "stop_state", _STOP_STATES)
        generated_workflow_id = workflow_id is None
        if workflow_id is None:
            if source_kind != "launching":
                _deny("DENIED_WORKFLOW_EVENT_INVALID", "workflow_id", "only a launching event may mint workflow identity")
            workflow_id = _workflow_uuid(str(self._uuid_factory()))
        else:
            workflow_id = _workflow_uuid(workflow_id)

        body: dict[str, Any] = {
            "schema": WORKFLOW_PROJECTION_SCHEMA,
            "source": "kaizen",
            "workflow_id": workflow_id,
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "source_model_io_id": source_model_io_id,
            "source_kind": source_kind,
            "state": state,
            "control_confidence": control_confidence,
            "stop_state": stop_state,
        }
        for field, value in (
            ("tool_use_id", tool_use_id),
            ("provider_task_id", provider_task_id),
            ("provider_run_id", provider_run_id),
        ):
            if value is not None:
                body[field] = _identifier(value, field)
        relaunch_values = {
            "predecessor_workflow_id": predecessor_workflow_id,
            "relaunch_route": relaunch_route,
            "relaunch_intent_model_io_id": relaunch_intent_model_io_id,
            "relaunch_intent_sha256": relaunch_intent_sha256,
            "relaunch_expected_input_sha256": relaunch_expected_input_sha256,
        }
        if any(value is not None for value in (*relaunch_values.values(), relaunch_source_revision_id)):
            if source_kind != "launching" or any(value is None for value in relaunch_values.values()):
                _deny("DENIED_WORKFLOW_EVENT_INVALID", "relaunch", "relaunch lineage requires one complete launching projection")
            body.update({
                "predecessor_workflow_id": _workflow_uuid(predecessor_workflow_id),
                "relaunch_route": _enum(relaunch_route, "relaunch_route", _RELAUNCH_ROUTES),
                "relaunch_intent_model_io_id": _identifier(
                    relaunch_intent_model_io_id, "relaunch_intent_model_io_id",
                ),
                "relaunch_intent_sha256": _sha256(relaunch_intent_sha256, "relaunch_intent_sha256"),
                "relaunch_expected_input_sha256": _sha256(
                    relaunch_expected_input_sha256, "relaunch_expected_input_sha256",
                ),
            })
            if relaunch_source_revision_id is not None:
                body["relaunch_source_revision_id"] = _identifier(
                    relaunch_source_revision_id, "relaunch_source_revision_id",
                )
        source_sequence = self._validate_model_io_source(body)
        minimum_sequence = source_sequence
        if _RELAUNCH_REQUIRED_BODY_KEYS.issubset(body):
            events = self._read_projection_events(agent_run_id)
            if len(events) > MAX_WORKFLOW_HISTORY_EVENTS:
                _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "events", "workflow history exceeds the bounded 4096-event fold")
            owned = [event for event in events if str(event[2]).startswith(_EVENT_PREFIX)]
            workflows = {
                row["workflow_id"]: row
                for row in self._fold(owned, session_id=session_id, agent_run_id=agent_run_id)
            }
            minimum_sequence = max(
                minimum_sequence,
                self._validate_relaunch_creation(body, workflows, source_sequence),
            )
        return self._write_projection(body, minimum_sequence=minimum_sequence, generated_workflow_id=generated_workflow_id)

    def record_revision_lineage(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        workflow_id: str,
        source_model_io_id: str,
        source_revision_id: str,
        revision_input_sha256: str,
        revision_route: str,
    ) -> dict[str, Any]:
        """Append one exact metadata-only Save/Edit link after its immutable Workflow revision commits."""

        self._ensure_schema()
        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        workflow_id = _workflow_uuid(workflow_id)
        source_model_io_id = _identifier(source_model_io_id, "source_model_io_id")
        source_revision_id = _identifier(source_revision_id, "source_revision_id")
        revision_input_sha256 = _sha256(revision_input_sha256, "revision_input_sha256")
        revision_route = _enum(revision_route, "revision_route", _REVISION_ROUTES)
        self._validate_run_scope(session_id, agent_run_id)
        events = self._read_projection_events(agent_run_id)
        if len(events) > MAX_WORKFLOW_HISTORY_EVENTS:
            _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "events", "workflow history exceeds the bounded 4096-event fold")
        owned_events = [event for event in events if str(event[2]).startswith(_EVENT_PREFIX)]
        current = next(
            (row for row in self._fold(owned_events, session_id=session_id, agent_run_id=agent_run_id)
             if row["workflow_id"] == workflow_id),
            None,
        )
        creation = next(
            (body for _event_id, _sequence, body in map(_validate_landed_event, owned_events)
             if body["workflow_id"] == workflow_id and body["source_kind"] == "launching"),
            None,
        )
        if current is None or creation is None:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "workflow_id", "workflow creation is not durably recorded")
        if creation["source_model_io_id"] != source_model_io_id:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_model_io_id", "revision does not select the workflow callback")
        current_link = (
            current.get("source_revision_id"),
            current.get("revision_input_sha256"),
            current.get("revision_route"),
        )
        selected_link = (source_revision_id, revision_input_sha256, revision_route)
        if revision_route == "save" and current.get("source_revision_id") is not None and current_link != selected_link:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "revision_route", "Save requires an unrevised workflow")
        if revision_route == "edit" and current.get("source_revision_id") is None:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "revision_route", "Edit requires the exact current revision")
        body: dict[str, Any] = {
            "schema": WORKFLOW_PROJECTION_SCHEMA,
            "source": "kaizen",
            "workflow_id": workflow_id,
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "source_model_io_id": source_model_io_id,
            "source_kind": "revision_recorded",
            "state": current["state"],
            "control_confidence": current["control_confidence"],
            "stop_state": current["stop_state"],
            "source_revision_id": source_revision_id,
            "revision_input_sha256": revision_input_sha256,
            "revision_route": revision_route,
        }
        for field in _OPTIONAL_BODY_KEYS:
            if field in current:
                body[field] = current[field]
        original_sequence = self._validate_model_io_source(body)
        revision_sequence, calculated_sha256 = self._validate_revision_source(body)
        if calculated_sha256 != revision_input_sha256:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "revision_input_sha256", "recorded revision input digest changed")
        if current.get("source_revision_id") is not None and current_link != selected_link \
                and revision_sequence <= current["sequence_no"]:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "recorded revision is stale for this workflow")
        landed = self._read_landed_event(agent_run_id, _event_source_id(body))
        if landed is not None:
            _event_id, _sequence_no, landed_body = _validate_landed_event(landed)
            if any(landed_body.get(key) != body.get(key) for key in (
                "workflow_id", "session_id", "agent_run_id", "source_model_io_id",
                "source_revision_id", "revision_input_sha256", "revision_route",
            )):
                _deny("DENIED_WORKFLOW_REPLAY_MISMATCH", "source_event_id", "revision retry metadata changed")
            return self._write_projection(
                landed_body,
                minimum_sequence=max(original_sequence, revision_sequence),
            )
        return self._write_projection(body, minimum_sequence=max(original_sequence, revision_sequence))

    def _write_projection(
        self,
        body: Mapping[str, Any],
        *,
        minimum_sequence: int,
        generated_workflow_id: bool = False,
    ) -> dict[str, Any]:
        """Write or exactly replay one validated internal projection after all authoritative sources."""

        raw_body = _canonical_json(body)
        if len(raw_body.encode("utf-8")) > MAX_WORKFLOW_EVENT_BYTES:
            _deny("DENIED_WORKFLOW_EVENT_INVALID", "body", "projection metadata exceeds 8192 bytes")
        try:
            _validate_body(raw_body)
        except KaizenDenied as error:
            if error.code == "DENIED_WORKFLOW_HISTORY_CORRUPT":
                _deny("DENIED_WORKFLOW_EVENT_INVALID", error.fields.get("field", "body"), error.fields.get("reason", "invalid body"))
            raise
        source = _event_source_id(body)
        payload = {
            "event_kind": "verification",
            "marker": "point",
            "source_event_id": source,
            "correlation_id": body["workflow_id"],
            "summary": _EVENT_SUMMARY,
            "body": raw_body,
        }
        ack = self._event_writer(SimpleNamespace(
            agent_run_id=body["agent_run_id"],
            payload_json=_canonical_json(payload),
            payload_json_file=None,
            summary=None,
            summary_file=None,
            body=None,
            body_file=None,
        ))
        landed = self._read_landed_event(body["agent_run_id"], source)
        if landed is None:
            _deny("DENIED_WORKFLOW_HISTORY_PERSISTENCE", "source_event_id", "T6 acknowledged no readable event")
        event_id, sequence_no, landed_body = _validate_landed_event(landed)
        if not isinstance(sequence_no, int) or sequence_no <= minimum_sequence:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "sequence_no", "projection does not follow its model-I/O source events")
        if ack.get("id") != event_id or ack.get("sequence_no") != sequence_no:
            _deny("DENIED_WORKFLOW_HISTORY_PERSISTENCE", "event_id", "T6 ACK does not identify the landed event")
        compared_keys = set(body)
        if generated_workflow_id and body.get("source_kind") == "launching":
            compared_keys.remove("workflow_id")
        if any(landed_body.get(key) != body.get(key) for key in compared_keys) or set(landed_body) != set(body):
            _deny("DENIED_WORKFLOW_REPLAY_MISMATCH", "source_event_id", "projection retry metadata changed")
        return {
            "status": "OK",
            "workflow_id": landed_body["workflow_id"],
            "event_id": event_id,
            "sequence_no": sequence_no,
            "source_event_id": source,
            "deduplicated": bool(ack.get("deduplicated")),
            "projection": {**landed_body, "event_id": event_id, "sequence_no": sequence_no},
        }

    def record_external(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        observation: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Persist one folded read-only external observation with a race-stable random workflow identity."""

        self._ensure_schema()
        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        self._validate_run_scope(session_id, agent_run_id)
        observed = _validate_external_observation(observation)
        stable = {
            "schema": EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
            "source": "external",
            "authority": "observational",
            "control_confidence": "none",
            "controls": {},
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "observation_key": observed["observation_key"],
            "root_fingerprint": observed["root_fingerprint"],
            "relative_path": observed["relative_path"],
            "scope": observed["scope"],
            "provider_task_id": observed["provider_task_id"],
        }
        candidate_identity = {
            **stable,
            "record_kind": "identity",
            "workflow_id": _workflow_uuid(str(self._uuid_factory())),
        }
        identity_source = _external_identity_source(candidate_identity)
        identity_ack = self._write_external_event(candidate_identity, identity_source)
        landed_identity = identity_ack["body"]
        if any(landed_identity.get(key) != value for key, value in stable.items()):
            _deny("DENIED_WORKFLOW_REPLAY_MISMATCH", "observation_key", "external identity retry metadata changed")
        snapshot = {
            **stable,
            "record_kind": "snapshot",
            "workflow_id": landed_identity["workflow_id"],
            "state": observed["state"],
            "last_event_kind": observed["last_event_kind"],
            "event_count": observed["event_count"],
            "snapshot_sha256": observed["snapshot_sha256"],
        }
        snapshot_source = _external_snapshot_source(snapshot)
        snapshot_ack = self._write_external_event(snapshot, snapshot_source)
        if snapshot_ack["body"] != snapshot:
            _deny("DENIED_WORKFLOW_REPLAY_MISMATCH", "snapshot_sha256", "external snapshot retry metadata changed")
        projected = {key: value for key, value in snapshot.items() if key != "record_kind"}
        projected.update({"event_id": snapshot_ack["event_id"], "sequence_no": snapshot_ack["sequence_no"], "freshness": "current"})
        return {
            "status": "OK",
            "workflow_id": landed_identity["workflow_id"],
            "event_id": snapshot_ack["event_id"],
            "sequence_no": snapshot_ack["sequence_no"],
            "source_event_id": snapshot_source,
            "deduplicated": bool(snapshot_ack["deduplicated"]),
            "projection": projected,
        }

    def _write_external_event(self, body: Mapping[str, Any], source_event_id: str) -> dict[str, Any]:
        """Write or replay one exact external verification point and reread its durable authority."""

        raw_body = _canonical_json(body)
        try:
            _validate_external_body(raw_body)
        except KaizenDenied as error:
            if error.code == "DENIED_WORKFLOW_HISTORY_CORRUPT":
                _deny("DENIED_WORKFLOW_EVENT_INVALID", error.fields.get("field", "body"), error.fields.get("reason", "invalid body"))
            raise
        payload = {
            "event_kind": "verification",
            "marker": "point",
            "source_event_id": source_event_id,
            "correlation_id": body["workflow_id"],
            "summary": _EXTERNAL_EVENT_SUMMARY,
            "body": raw_body,
        }
        ack = self._event_writer(SimpleNamespace(
            agent_run_id=body["agent_run_id"],
            payload_json=_canonical_json(payload),
            payload_json_file=None,
            summary=None,
            summary_file=None,
            body=None,
            body_file=None,
        ))
        landed = self._read_landed_event(body["agent_run_id"], source_event_id)
        if landed is None:
            _deny("DENIED_WORKFLOW_HISTORY_PERSISTENCE", "source_event_id", "T6 acknowledged no readable external event")
        event_id, sequence_no, landed_body = _validate_landed_external_event(landed)
        if ack.get("id") != event_id or ack.get("sequence_no") != sequence_no:
            _deny("DENIED_WORKFLOW_HISTORY_PERSISTENCE", "event_id", "T6 ACK does not identify the landed external event")
        return {
            "event_id": event_id,
            "sequence_no": sequence_no,
            "body": landed_body,
            "deduplicated": bool(ack.get("deduplicated")),
        }

