from __future__ import annotations

import hashlib
import json
import os
import threading
import unittest
from unittest import mock

from kaizen_components.orchestration.connection_service import WORKFLOW_ROUTE_AUTHORITIES, WORKFLOW_ROUTES
from kaizen_components.orchestration.session_drive import DrivenSession, TURN_IDLE
from kaizen_components.orchestration.supervisor import Supervisor
from kaizen_components.orchestration.workflow_contract import _bind_durable_revision_route_proof
from kaizen_components.orchestration.workflow_service import (
    PINNED_CLAUDE_SDK_VERSION,
    build_workflow_relaunch_intent,
    canonical_workflow_probe_input,
    workflow_input_sha256,
    workflow_probe_input_sha256,
    workflow_relaunch_intent_sha256,
)

def _revision_route_proof(arguments: dict[str, object], *, lineage_sequence_no: int) -> dict[str, object]:
    """Return exact-shape revision proof bytes for supervisor unit seams."""

    route = str(arguments["revision_route"])
    revision_id = str(arguments["source_revision_id"])
    lineage_event_id = str(arguments["lineage_event_id"])
    proof: dict[str, object] = {
        "status": "proven",
        "sdk_version": PINNED_CLAUDE_SDK_VERSION,
        "route": route,
        "probe_id": lineage_event_id,
        "session_id": arguments["session_id"],
        "agent_run_id": arguments["agent_run_id"],
        "workflow_id": arguments["workflow_id"],
        "source_model_io_id": arguments["source_model_io_id"],
        "source_revision_id": revision_id,
        "source_revision_event_id": f"created-{revision_id}",
        "source_revision_event_sequence_no": lineage_sequence_no - 1,
        "source_revision_event_sha256": hashlib.sha256(f"event:{revision_id}".encode()).hexdigest(),
        "source_revision_payload_sha256": hashlib.sha256(f"payload:{revision_id}".encode()).hexdigest(),
        "revision_input_sha256": arguments["revision_input_sha256"],
        "lineage_event_id": lineage_event_id,
        "lineage_event_sequence_no": lineage_sequence_no,
        "lineage_event_sha256": hashlib.sha256(f"lineage:{lineage_event_id}".encode()).hexdigest(),
    }
    if route == "edit":
        proof["expected_source_revision_id"] = arguments["expected_source_revision_id"]
    return proof

class _Adapter:
    def __init__(self) -> None:
        self.stop_calls = 0
        self.route_probes: dict[str, dict[str, object]] = {}

    def workflow_capability_results(self) -> dict[str, object]:
        return {
            "routes": [
                {
                    "route": route,
                    "available": route in {"launch", "status", "stop"} or route in self.route_probes,
                    "authority": WORKFLOW_ROUTE_AUTHORITIES[route],
                    **({} if route in {"launch", "status", "stop"} or route in self.route_probes else {"code": f"DENIED_WORKFLOW_{route.upper()}_MODEL_MEDIATION_REQUIRED" if route in {"resume", "restart", "rerun"} else "DENIED_WORKFLOW_ROUTE_UNPROVEN"}),
                }
                for route in WORKFLOW_ROUTES
            ],
        }

    def stop_workflow(self, workflow_id: str) -> dict[str, object]:
        self.stop_calls += 1
        return {
            "status": "OK",
            "invoked": self.stop_calls == 1,
            "idempotent": self.stop_calls > 1,
            "workflow": {
                "workflow_id": workflow_id,
                "session_id": "session-1",
                "state": "stopping",
                "source": "kaizen",
            },
        }

    def record_workflow_route_probe(self, route: str, proof: dict[str, object]) -> dict[str, object]:
        self.route_probes[route] = dict(proof)
        return self.workflow_capability_results()

__all__ = tuple(name for name in globals() if not name.startswith('__'))
