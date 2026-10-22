"""Bounded in-process workflow journal.

The journal carries the public surface (record, record_external, page) over
bounded in-process state: live
workflow tracking and same-daemon history remain truthful, and a restarted
daemon reports an empty history rather than a fabricated one. The typed
durable re-platforming belongs to the SAVMI refactor backlog.

record_revision_lineage denies: workflow revision recording has no durable
substrate to prove lineage against.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Mapping
from typing import Any, NoReturn

from kaizen_components.language_text import word
from ..denials import KaizenDenied
from .workflow_projection import (
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    MAX_WORKFLOW_EVENT_BYTES,
    MAX_WORKFLOW_HISTORY_EVENTS,
    MAX_WORKFLOW_HISTORY_ROWS,
    MAX_WORKFLOW_PAGE_BYTES,
    MAX_WORKFLOW_PAGE_ROWS,
    WORKFLOW_PROJECTION_SCHEMA,
    _CONTROL_CONFIDENCE,
    _OPTIONAL_BODY_KEYS,
    _RELAUNCH_BODY_KEYS,
    _RELAUNCH_REQUIRED_BODY_KEYS,
    _RELAUNCH_ROUTES,
    _REVISION_BODY_KEYS,
    _SOURCE_KINDS,
    _STATES,
    _STOP_STATES,
    _TERMINAL_STATES,
    _TRANSITIONS,
    _canonical_json,
    _deny,
    _enum,
    _event_source_id,
    _identifier,
    _sha256,
    _validate_external_observation,
    _workflow_uuid,
)


class WorkflowJournal:
    """Same-process workflow projections."""

    def __init__(
        self,
        *,
        event_writer: Any = None,
        read_retry: Any = None,
        ensure_schema: Any = None,
        uuid_factory: Any = None,
    ) -> None:
        """Injection seams are accepted for construction compatibility and never consulted."""

        del event_writer, read_retry, ensure_schema
        self._uuid_factory = uuid_factory or uuid.uuid4
        self._lock = threading.RLock()
        # per agent_run_id: sequence counter, ack-by-source, folded projections,
        # and external identity reuse by observation key.
        self._runs: dict[str, dict[str, Any]] = {}

    def _run_state(self, agent_run_id: str) -> dict[str, Any]:
        return self._runs.setdefault(agent_run_id, {
            "sequence": 0,
            "acks": {},
            "workflows": {},
            "external_identity": {},
            "event_count": 0,
        })

    def _next_event(self, run: dict[str, Any]) -> tuple[str, int]:
        run["sequence"] += 1
        run["event_count"] += 1
        if run["event_count"] > MAX_WORKFLOW_HISTORY_EVENTS:
            _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "events",
                  "workflow history exceeds the bounded 4096-event fold")
        return f"wfm_{run['sequence']:08d}", run["sequence"]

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
        """Append or exactly replay one validated in-process projection."""

        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        source_model_io_id = _identifier(source_model_io_id, "source_model_io_id")
        source_kind = _enum(source_kind, "source_kind", _SOURCE_KINDS)
        state = _enum(state, "state", _STATES)
        control_confidence = _enum(control_confidence, "control_confidence", _CONTROL_CONFIDENCE)
        stop_state = _enum(stop_state, "stop_state", _STOP_STATES)
        if workflow_id is None:
            if source_kind != "launching":
                _deny("DENIED_WORKFLOW_EVENT_INVALID", "workflow_id",
                      "only a launching event may mint workflow identity")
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
                _deny("DENIED_WORKFLOW_EVENT_INVALID", "relaunch",
                      "relaunch lineage requires one complete launching projection")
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
        raw_body = _canonical_json(body)
        if len(raw_body.encode("utf-8")) > MAX_WORKFLOW_EVENT_BYTES:
            _deny("DENIED_WORKFLOW_EVENT_INVALID", "body", "projection metadata exceeds 8192 bytes")
        source = _event_source_id(body)

        with self._lock:
            run = self._run_state(agent_run_id)
            prior = run["acks"].get(source)
            if prior is not None:
                if prior["raw_body"] != raw_body and not (
                    source_kind == "launching" and workflow_id != prior["projection"]["workflow_id"]
                ):
                    _deny("DENIED_WORKFLOW_REPLAY_MISMATCH", "source_event_id",
                          "projection retry metadata changed")
                return {key: value for key, value in prior.items() if key != "raw_body"} | {
                    "deduplicated": True,
                }
            workflows = run["workflows"]
            current = workflows.get(workflow_id)
            if source_kind == "launching":
                if current is not None:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "workflow_id",
                          "workflow has multiple creation events")
                if len(workflows) >= MAX_WORKFLOW_HISTORY_ROWS:
                    _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "workflows",
                          "workflow history exceeds 1024 identities")
                if _RELAUNCH_REQUIRED_BODY_KEYS.issubset(body) \
                        and body["predecessor_workflow_id"] not in workflows:
                    _deny("DENIED_WORKFLOW_HISTORY_LINEAGE", "predecessor_workflow_id",
                          "successor names an unknown predecessor")
            else:
                if current is None:
                    _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "workflow_id",
                          "workflow update precedes its creation")
                if current["state"] not in _TERMINAL_STATES:
                    if body["state"] not in _TRANSITIONS[current["state"]]:
                        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "state",
                              "workflow state transition is invalid")
                    if current["control_confidence"] == "lost" and control_confidence != "lost":
                        _deny("DENIED_WORKFLOW_HISTORY_CORRUPT", "control_confidence",
                              "lost workflow control cannot be regained from history")
            event_id, sequence_no = self._next_event(run)
            if source_kind == "launching":
                projection = {**body, "original_source_model_io_id": source_model_io_id}
            else:
                assert current is not None  # an event after the creation read its workflow above
                preserved = {
                    key: value for key, value in current.items()
                    if key in (_OPTIONAL_BODY_KEYS | _REVISION_BODY_KEYS | _RELAUNCH_BODY_KEYS)
                    or key == "original_source_model_io_id"
                }
                if current["state"] in _TERMINAL_STATES:
                    projection = dict(current)
                else:
                    projection = {**current, **body}
                    for key, value in preserved.items():
                        projection.setdefault(key, value)
            projection.update({"event_id": event_id, "sequence_no": sequence_no})
            workflows[projection["workflow_id"]] = projection
            ack = {
                "status": "OK",
                "workflow_id": projection["workflow_id"],
                "event_id": event_id,
                "sequence_no": sequence_no,
                "source_event_id": source,
                "deduplicated": False,
                "projection": dict(projection),
                "raw_body": raw_body,
            }
            run["acks"][source] = ack
            return {key: value for key, value in ack.items() if key != "raw_body"}

    def record_revision_lineage(self, **kwargs: Any) -> NoReturn:
        """Revision lineage proved recorded model-I/O rows; retired."""

        del kwargs
        raise KaizenDenied(
            "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            {"required_action": word('runtime.orchestration.required_action.workflow_revision_recording_retired')},
            exit_code=2,
        )

    def record_external(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        observation: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Fold one read-only external observation into the in-process history."""

        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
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
        with self._lock:
            run = self._run_state(agent_run_id)
            identity = run["external_identity"].get(observed["observation_key"])
            if identity is None:
                identity = _workflow_uuid(str(self._uuid_factory()))
                run["external_identity"][observed["observation_key"]] = identity
            snapshot = {
                **stable,
                "workflow_id": identity,
                "state": observed["state"],
                "last_event_kind": observed["last_event_kind"],
                "event_count": observed["event_count"],
                "snapshot_sha256": observed["snapshot_sha256"],
            }
            source = f"external:{observed['observation_key']}:{observed['snapshot_sha256']}"
            prior = run["acks"].get(source)
            if prior is not None:
                return {key: value for key, value in prior.items() if key != "raw_body"} | {
                    "deduplicated": True,
                }
            event_id, sequence_no = self._next_event(run)
            projection = {**snapshot, "event_id": event_id, "sequence_no": sequence_no,
                          "freshness": "current"}
            run["workflows"][identity] = projection
            ack = {
                "status": "OK",
                "workflow_id": identity,
                "event_id": event_id,
                "sequence_no": sequence_no,
                "source_event_id": source,
                "deduplicated": False,
                "projection": dict(projection),
                "raw_body": _canonical_json(snapshot),
            }
            run["acks"][source] = ack
            return {key: value for key, value in ack.items() if key != "raw_body"}

    @staticmethod
    def _historical_view(row: Mapping[str, Any]) -> dict[str, Any]:
        """Detached historical projection with no live controls or owning confidence."""

        view = dict(row)
        authoritative_state = view["state"]
        if authoritative_state not in _TERMINAL_STATES:
            view["last_authoritative_state"] = authoritative_state
            view["state"] = "control_lost"
        view.update({
            "control_confidence": "lost",
            "authority": "owned",
            "freshness": "historical",
            "controls": {},
        })
        return view

    def page(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        after_sequence: int = 0,
        limit: int = MAX_WORKFLOW_PAGE_ROWS,
    ) -> dict[str, Any]:
        """Return the bounded same-process history page; a restarted daemon holds none."""

        session_id = _identifier(session_id, "session_id")
        agent_run_id = _identifier(agent_run_id, "agent_run_id")
        if isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0:
            _deny("DENIED_WORKFLOW_EVENT_INVALID", "after_sequence", "must be a non-negative integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_WORKFLOW_PAGE_ROWS:
            _deny("DENIED_WORKFLOW_EVENT_INVALID", "limit", "must be an integer from 1 through 100")
        with self._lock:
            run = self._runs.get(agent_run_id)
            rows = [
                dict(row) for row in (run["workflows"].values() if run else ())
                if row.get("session_id") == session_id
            ]
        rows.sort(key=lambda row: (row["sequence_no"], row["workflow_id"]))
        eligible = [row for row in rows if row["sequence_no"] > after_sequence]
        selected = eligible[:limit]
        projected = [
            dict(row) if row.get("source") == "external" else self._historical_view(row)
            for row in selected
        ]
        result = {
            "status": "OK",
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "after_sequence": after_sequence,
            "next_after_sequence": selected[-1]["sequence_no"] if selected else after_sequence,
            "has_more": len(eligible) > limit,
            "scanned_events": run["event_count"] if run else 0,
            "workflows": projected,
            # This page covers
            # this daemon process only, disclosed rather than silently truncated.
            "durability": "in-process",
        }
        if len(_canonical_json(result).encode("utf-8")) > MAX_WORKFLOW_PAGE_BYTES:
            _deny("DENIED_WORKFLOW_HISTORY_LIMIT", "response", "bounded workflow page exceeds 1 MiB")
        return result


__all__ = ["WorkflowJournal"]
