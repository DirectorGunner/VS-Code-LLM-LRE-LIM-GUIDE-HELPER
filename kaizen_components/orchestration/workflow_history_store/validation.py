"""Bounded WorkflowJournal implementation fragment."""

from __future__ import annotations

from ..workflow_history_support import (
    MODEL_IO_ENTRY_METADATA_COLUMNS,
    KaizenDenied,
    Mapping,
    WorkflowServiceError,
    _SOURCE_BOUNDARIES,
    _TERMINAL_STATES,
    _canonical_json,
    _deny,
    event_source,
    hashlib,
    json,
    utc_text_hash,
    validate_model_io_event_body,
    validate_workflow_relaunch_intent,
    workflow_input_sha256,
    workflow_relaunch_intent_sha256,
)


class WorkflowJournalValidationPart:

    def _validate_run_scope(self, session_id: str, agent_run_id: str) -> None:
        """Require the run to exist and be bound to the requested session."""

        row = self._read_retry(lambda conn: conn.execute(
            "SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0", (agent_run_id,),
        ).fetchone())
        if row is None:
            _deny("DENIED_WORKFLOW_SCOPE_MISMATCH", "agent_run_id", "run does not exist")
        if row[0] != session_id:
            _deny("DENIED_WORKFLOW_SCOPE_MISMATCH", "session_id", "run is not bound to the requested session")

    def _validate_model_io_source(self, body: Mapping[str, Any]) -> int:
        """Validate metadata-only D15 creation evidence and return its authoritative event sequence."""

        metadata_select = ",".join(f"m.{column}" for column in MODEL_IO_ENTRY_METADATA_COLUMNS)
        row = self._read_retry(lambda conn: conn.execute(
            f"SELECT {metadata_select},e.agent_run_id,e.sequence_no,e.source_event_id,e.correlation_id,"
            "e.event_kind,e.marker,e.body FROM model_io_entries m JOIN agent_events e ON e.id = m.created_event_id "
            "WHERE m.id = ? AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = m.agent_run_id AND r.is_test = 0)",
            (body["source_model_io_id"],),
        ).fetchone())
        if row is None:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "committed source occurrence does not exist")
        width = len(MODEL_IO_ENTRY_METADATA_COLUMNS)
        entry = dict(zip(MODEL_IO_ENTRY_METADATA_COLUMNS, row[:width], strict=True))
        event_run_id, sequence_no, source_id, correlation_id, event_kind, marker, raw_event_body = row[width:]
        if entry["session_id"] != body["session_id"] or entry["agent_run_id"] != body["agent_run_id"]:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "source occurrence is outside the workflow session/run")
        if entry["direction"] != "inbound" or entry["delivery_state"] != "committed":
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "delivery_state", "source occurrence is not committed inbound model I/O")
        if entry["boundary_kind"] != _SOURCE_BOUNDARIES[body["source_kind"]]:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "boundary_kind", "source boundary does not prove this workflow event kind")
        if (
            event_run_id != entry["agent_run_id"]
            or source_id != event_source("create", entry["agent_run_id"], entry["source_event_id"])
            or correlation_id != entry["id"]
            or event_kind != "model_io"
            or marker != "point"
            or not isinstance(sequence_no, int)
        ):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "created_event_id", "model-I/O creation event identity is invalid")
        try:
            event_body = validate_model_io_event_body(raw_event_body)
        except KaizenDenied as error:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "created_event_id", error.code)
        expected = {
            "model_io_id": entry["id"],
            "direction": entry["direction"],
            "boundary_kind": entry["boundary_kind"],
            "payload_bytes": entry["payload_bytes"],
            "payload_sha256": entry["payload_sha256"],
            "previous_delivery_state": None,
            "delivery_state": entry["delivery_state"],
        }
        if any(event_body.get(key) != value for key, value in expected.items()):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "created_event_id", "model-I/O creation metadata changed")
        return sequence_no

    def _validate_revision_source(self, body: Mapping[str, Any]) -> tuple[int, str]:
        """Validate one same-run recorded Workflow revision and return its sequence and input digest."""

        evidence = self._revision_source_evidence(body)
        return int(evidence["sequence_no"]), str(evidence["input_sha256"])

    def _revision_source_evidence(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Return exact immutable revision identity, sequence, event hash, payload hash, and input hash."""

        metadata_select = ",".join(f"m.{column}" for column in MODEL_IO_ENTRY_METADATA_COLUMNS)
        row = self._read_retry(lambda conn: conn.execute(
            f"SELECT {metadata_select},m.payload,e.agent_run_id,e.sequence_no,e.source_event_id,e.correlation_id,"
            "e.event_kind,e.marker,e.summary,e.body,e.content_hash "
            "FROM model_io_entries m JOIN agent_events e ON e.id = m.created_event_id "
            "WHERE m.id = ? AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = m.agent_run_id AND r.is_test = 0)",
            (body["source_revision_id"],),
        ).fetchone())
        if row is None:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "recorded revision does not exist")
        width = len(MODEL_IO_ENTRY_METADATA_COLUMNS)
        entry = dict(zip(MODEL_IO_ENTRY_METADATA_COLUMNS, row[:width], strict=True))
        payload = row[width]
        event_run_id, sequence_no, source_id, correlation_id, event_kind, marker, summary, raw_event_body, content_hash = row[width + 1:]
        if entry["session_id"] != body["session_id"] or entry["agent_run_id"] != body["agent_run_id"]:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision is outside the workflow session/run")
        if (entry["direction"], entry["boundary_kind"], entry["payload_format"], entry["delivery_state"]) \
                != ("internal", "revision", "revision-json-v1", "recorded"):
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "source is not a recorded revision")
        if (
            event_run_id != entry["agent_run_id"]
            or source_id != event_source("create", entry["agent_run_id"], entry["source_event_id"])
            or correlation_id != entry["id"]
            or event_kind != "model_io"
            or marker != "point"
            or not isinstance(sequence_no, int)
        ):
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "created_event_id", "revision creation event identity is invalid")
        clean_event = {
            "source_event_id": source_id,
            "correlation_id": correlation_id,
            "event_kind": event_kind,
            "marker": marker,
            "summary": summary,
            "body": raw_event_body,
        }
        expected_event_sha256 = utc_text_hash({
            "id": entry["created_event_id"],
            "agent_run_id": entry["agent_run_id"],
            **clean_event,
        })
        if summary != f"Model I/O internal revision recorded." or content_hash != expected_event_sha256:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "created_event_id", "revision creation event hash changed")
        try:
            event_body = validate_model_io_event_body(raw_event_body)
        except KaizenDenied as error:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "created_event_id", error.code)
        expected = {
            "model_io_id": entry["id"],
            "direction": "internal",
            "boundary_kind": "revision",
            "payload_bytes": entry["payload_bytes"],
            "payload_sha256": entry["payload_sha256"],
            "previous_delivery_state": None,
            "delivery_state": "recorded",
            "revises_model_io_id": body["source_model_io_id"],
            "author": "user",
        }
        if event_body != expected:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "created_event_id", "revision creation metadata changed")
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision payload is not exact bytes")
        exact = bytes(payload)
        if len(exact) != entry["payload_bytes"] or hashlib.sha256(exact).hexdigest() != entry["payload_sha256"]:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision payload integrity changed")
        try:
            envelope = json.loads(exact.decode("utf-8"))
        except (UnicodeError, ValueError):
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision payload is malformed")
        if not isinstance(envelope, dict) or set(envelope) != {"edited_payload", "reason", "revises_model_io_id"} \
                or _canonical_json(envelope).encode("utf-8") != exact \
                or envelope.get("revises_model_io_id") != body["source_model_io_id"]:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision envelope lineage is invalid")
        reason = envelope.get("reason")
        edited = envelope.get("edited_payload")
        tool_input = edited.get("tool_input") if isinstance(edited, dict) else None
        options = edited.get("options") if isinstance(edited, dict) else None
        if not isinstance(reason, str) or not reason.strip() or len(reason.encode("utf-8")) > 4096 or "\x00" in reason \
                or not isinstance(edited, dict) or edited.get("callback") != "canUseTool" \
                or edited.get("tool_name") != "Workflow" or not isinstance(tool_input, Mapping) \
                or not isinstance(options, Mapping) or options.get("toolUseID") != body.get("tool_use_id"):
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision is not the selected Workflow callback")
        try:
            digest = workflow_input_sha256(tool_input)
        except WorkflowServiceError:
            _deny("DENIED_WORKFLOW_REVISION_LINEAGE", "source_revision_id", "revision Workflow input is invalid")
        return {
            "event_id": entry["created_event_id"],
            "sequence_no": sequence_no,
            "event_sha256": content_hash,
            "payload_sha256": entry["payload_sha256"],
            "input_sha256": digest,
        }

    def _proof_event_content_hash(self, agent_run_id: str, event_id: str) -> dict[str, Any] | None:
        """Return one exact workflow event row only when its stored content hash recomputes."""

        row = self._read_retry(lambda conn: conn.execute(
            "SELECT id,sequence_no,source_event_id,correlation_id,event_kind,marker,summary,body,content_hash "
            "FROM agent_events WHERE agent_run_id = ? AND id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (agent_run_id, event_id),
        ).fetchone())
        if row is None:
            return None
        landed = tuple(row[:8])
        stored_sha256 = row[8]
        event_id, _sequence_no, source_event_id, correlation_id, event_kind, marker, summary, raw_body = landed
        expected_sha256 = utc_text_hash({
            "id": event_id,
            "agent_run_id": agent_run_id,
            "event_kind": event_kind,
            "marker": marker,
            "source_event_id": source_event_id,
            "correlation_id": correlation_id,
            "summary": summary,
            "body": raw_body,
        })
        if stored_sha256 != expected_sha256:
            return None
        return {"row": landed, "content_hash": stored_sha256}

    def _load_workflow_callback_input(self, model_io_id: str, tool_use_id: str) -> dict[str, Any]:
        """Return one exact committed canUseTool Workflow input after byte-integrity checks."""

        row = self._read_retry(lambda conn: conn.execute(
            "SELECT payload,payload_bytes,payload_sha256 FROM model_io_entries WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = model_io_entries.agent_run_id AND r.is_test = 0)",
            (model_io_id,),
        ).fetchone())
        if row is None or not isinstance(row[0], (bytes, bytearray, memoryview)):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "Workflow callback bytes are unavailable")
        exact = bytes(row[0])
        if len(exact) != row[1] or hashlib.sha256(exact).hexdigest() != row[2]:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "Workflow callback integrity changed")
        try:
            callback = json.loads(exact.decode("utf-8"))
        except (UnicodeError, ValueError):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "Workflow callback is malformed")
        tool_input = callback.get("tool_input") if isinstance(callback, dict) else None
        options = callback.get("options") if isinstance(callback, dict) else None
        if not isinstance(callback, dict) or callback.get("callback") != "canUseTool" or callback.get("tool_name") != "Workflow" \
                or not isinstance(tool_input, Mapping) or not isinstance(options, Mapping) \
                or options.get("toolUseID") != tool_use_id:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "source is not the selected Workflow callback")
        try:
            workflow_input_sha256(tool_input)
        except WorkflowServiceError:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "source_model_io_id", "Workflow callback input is invalid")
        return dict(tool_input)

    def _validate_relaunch_callback(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Return the exact successor Workflow input after revalidating its committed callback bytes."""

        tool_input = self._load_workflow_callback_input(
            str(body["source_model_io_id"]),
            str(body["tool_use_id"]),
        )
        digest = workflow_input_sha256(tool_input)
        if digest != body.get("relaunch_expected_input_sha256"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_expected_input_sha256", "successor callback input changed")
        return tool_input

    def _validate_relaunch_intent_source(self, body: Mapping[str, Any]) -> tuple[int, int, dict[str, Any]]:
        """Validate exact outbound intent bytes and the durable prepared-to-accepted transition."""

        metadata_select = ",".join(MODEL_IO_ENTRY_METADATA_COLUMNS)
        row = self._read_retry(lambda conn: conn.execute(
            f"SELECT {metadata_select},payload FROM model_io_entries WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = model_io_entries.agent_run_id AND r.is_test = 0)",
            (body["relaunch_intent_model_io_id"],),
        ).fetchone())
        if row is None:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "durable relaunch intent is absent")
        width = len(MODEL_IO_ENTRY_METADATA_COLUMNS)
        entry = dict(zip(MODEL_IO_ENTRY_METADATA_COLUMNS, row[:width], strict=True))
        payload = row[width]
        if entry["session_id"] != body["session_id"] or entry["agent_run_id"] != body["agent_run_id"] \
                or (entry["direction"], entry["boundary_kind"], entry["payload_format"]) \
                != ("outbound", "control_request", "sdk-json-v1"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent is outside the exact relaunch boundary")
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent payload is unavailable")
        exact = bytes(payload)
        if len(exact) != entry["payload_bytes"] or hashlib.sha256(exact).hexdigest() != entry["payload_sha256"]:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent payload integrity changed")
        try:
            parsed = json.loads(exact.decode("utf-8"))
            intent = validate_workflow_relaunch_intent(parsed)
        except (UnicodeError, ValueError, WorkflowServiceError):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent payload is malformed")
        if _canonical_json(intent).encode("utf-8") != exact \
                or workflow_relaunch_intent_sha256(intent) != body.get("relaunch_intent_sha256"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_sha256", "durable intent bytes changed")
        events = self._read_retry(lambda conn: list(conn.execute(
            "SELECT id,agent_run_id,sequence_no,source_event_id,correlation_id,event_kind,marker,body FROM agent_events "
            "WHERE agent_run_id = ? AND correlation_id = ? AND event_kind = 'model_io' "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0) "
            "ORDER BY sequence_no,id",
            (body["agent_run_id"], body["relaunch_intent_model_io_id"]),
        ).fetchall()))
        accepted_sequence: int | None = None
        created_sequence: int | None = None
        last_state: str | None = None
        immutable = {
            "model_io_id": entry["id"],
            "direction": "outbound",
            "boundary_kind": "control_request",
            "payload_bytes": entry["payload_bytes"],
            "payload_sha256": entry["payload_sha256"],
        }
        for index, (event_id, event_run_id, sequence_no, source_event_id, correlation_id, event_kind, marker, raw_body) in enumerate(events):
            try:
                event_body = validate_model_io_event_body(raw_body)
            except KaizenDenied as error:
                _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", error.code)
            if event_run_id != entry["agent_run_id"] or correlation_id != entry["id"] \
                    or event_kind != "model_io" or marker != "point" or not isinstance(sequence_no, int) \
                    or set(event_body) != set(immutable) | {"previous_delivery_state", "delivery_state"} \
                    or any(event_body.get(key) != value for key, value in immutable.items()):
                _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent event lineage changed")
            expected_source = event_source("create", entry["agent_run_id"], entry["source_event_id"])
            if index == 0:
                if event_id != entry["created_event_id"] or source_event_id != expected_source \
                        or event_body.get("previous_delivery_state") is not None \
                        or event_body.get("delivery_state") != "prepared":
                    _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent creation event changed")
                created_sequence = sequence_no
            elif not isinstance(source_event_id, str) or len(source_event_id) != len("model_io:transition:") + 64 \
                    or not source_event_id.startswith("model_io:transition:") \
                    or any(character not in "0123456789abcdef" for character in source_event_id.rsplit(":", 1)[-1]) \
                    or (last_state, event_body.get("delivery_state")) not in {
                        ("prepared", "accepted"), ("prepared", "uncertain"),
                        ("accepted", "committed"), ("accepted", "uncertain"),
                    } or event_body.get("previous_delivery_state") != last_state:
                _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent transition chain changed")
            if event_body.get("delivery_state") == "accepted" and event_body.get("previous_delivery_state") == "prepared":
                accepted_sequence = sequence_no
            last_state = event_body.get("delivery_state")
        if created_sequence is None or accepted_sequence is None or last_state != entry["delivery_state"]:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent lacks a durable accepted transition")
        return created_sequence, accepted_sequence, intent

    def _validate_relaunch_creation(
        self,
        body: Mapping[str, Any],
        workflows: Mapping[str, Mapping[str, Any]],
        successor_source_sequence: int,
    ) -> int:
        """Validate durable predecessor state, selected revision, and exact successor callback lineage."""

        predecessor = workflows.get(str(body.get("predecessor_workflow_id")))
        if predecessor is None:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "predecessor_workflow_id", "durable predecessor does not exist")
        route = body.get("relaunch_route")
        state = predecessor.get("state")
        if route == "resume" and state != "killed":
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "predecessor_workflow_id", "Resume predecessor is not killed")
        if route in {"restart", "rerun"} and state not in _TERMINAL_STATES:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "predecessor_workflow_id", "relaunch predecessor is not terminal")
        if body.get("relaunch_source_revision_id") != predecessor.get("source_revision_id"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_source_revision_id", "selected predecessor revision changed")
        intent_created_sequence, intent_sequence, intent = self._validate_relaunch_intent_source(body)
        original_source_model_io_id = predecessor.get("original_source_model_io_id")
        if intent.get("session_id") != body.get("session_id") \
                or intent.get("route") != route \
                or intent.get("source_workflow_id") != body.get("predecessor_workflow_id") \
                or intent.get("source_model_io_id") != original_source_model_io_id \
                or intent.get("source_revision_id") != body.get("relaunch_source_revision_id") \
                or intent.get("predecessor_state") != state \
                or intent.get("expected_input_sha256") != body.get("relaunch_expected_input_sha256"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent metadata does not select the predecessor")
        if predecessor.get("source_revision_id") is None:
            source_input = self._load_workflow_callback_input(
                str(original_source_model_io_id),
                str(predecessor.get("tool_use_id")),
            )
            source_digest = workflow_input_sha256(source_input)
        else:
            _revision_sequence, source_digest = self._validate_revision_source({
                "session_id": body["session_id"],
                "agent_run_id": body["agent_run_id"],
                "source_model_io_id": original_source_model_io_id,
                "source_revision_id": predecessor["source_revision_id"],
                "tool_use_id": predecessor.get("tool_use_id"),
            })
        if source_digest != intent.get("source_input_sha256"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "intent source does not match the predecessor callback")
        tool_input = self._validate_relaunch_callback(body)
        if tool_input != intent.get("expected_input"):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_expected_input_sha256", "successor callback differs from durable intent")
        provider_run_id = predecessor.get("provider_run_id")
        if route in {"resume", "rerun"}:
            if not isinstance(provider_run_id, str) or tool_input.get("resumeFromRunId") != provider_run_id:
                _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "provider_run_id", "relaunch does not select the predecessor run")
        elif "resumeFromRunId" in tool_input:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_route", "Restart cannot resume cached provider state")
        sequence_no = predecessor.get("sequence_no")
        if not isinstance(sequence_no, int):
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "predecessor_workflow_id", "predecessor sequence is invalid")
        if not sequence_no < intent_created_sequence < intent_sequence < successor_source_sequence:
            _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "relaunch_intent_model_io_id", "relaunch evidence is out of causal order")
        return intent_sequence

    def _read_landed_event(self, agent_run_id: str, source_event_id: str) -> tuple[Any, ...] | None:
        """Read one workflow projection by its deterministic T6 dedup identity."""

        return self._read_retry(lambda conn: conn.execute(
            "SELECT id,sequence_no,source_event_id,correlation_id,event_kind,marker,summary,body "
            "FROM agent_events WHERE agent_run_id = ? AND source_event_id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (agent_run_id, source_event_id),
        ).fetchone())

