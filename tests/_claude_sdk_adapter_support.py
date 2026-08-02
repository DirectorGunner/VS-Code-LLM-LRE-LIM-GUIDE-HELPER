"""State that the suite covers Claude SDK adapter lifecycle, protocol fail-closed behavior, safe metadata, environment sanitization, and capability probes."""
from __future__ import annotations

import hashlib
import json
import os
import queue
import secrets
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests._fixture_isolation import inherited_test_root

from kaizen_components.orchestration.claude_worker_protocol import (
    CAPABILITY_PROBE_FEATURES,
    WorkerProtocolError,
)
from kaizen_components.orchestration.claude_runtime import SDK_VERSION
from kaizen_components.orchestration.workflow_service import (
    WorkflowServiceError,
    workflow_input_sha256,
    workflow_probe_input_sha256,
)
from kaizen_components.orchestration import policy
from kaizen_components.orchestration.apply_evidence import normalize_apply_evidence
from kaizen_components.orchestration.adapters import BrokerApprovalResult, create_adapter
from kaizen_components.orchestration.adapters import claude_cli, claude_sdk
from kaizen_components.orchestration.proposal_executor import WorkspaceProposalExecutor
from kaizen_components.orchestration.adapters.claude_sdk import (
    ClaudeSdkAdapter,
    ClaudeSdkAdapterError,
    _sanitized_worker_env,
    probe_capability,
)
from kaizen_components.orchestration.adapters.claude_model_io import ClaudeModelIOJournal
from kaizen_components.orchestration.adapters.claude_worker_client import ClaudeWorkerClient

FAKE = Path(__file__).with_name("fake_claude_agent_worker.py")
AI_WORK = inherited_test_root()

def authority_manifest() -> dict[str, object]:
    return {
        "ordered_payload_ids": [], "ordered_revision_ids": [], "artifact_hashes": [],
        "policy_snapshot_sha256": "0" * 64,
    }

def probe_with_authority(workspace_root: str | Path, **kwargs):
    return probe_capability(
        workspace_root,
        model_io_store=FakeModelIOStore(),
        session_id="as-probe",
        agent_run_id="ar-probe",
        context_manifest=authority_manifest(),
        **kwargs,
    )

class FakeGateway:
    """State that this gateway double records broker/guard binding and simulates governed-tool cancellation/close proof."""
    def __init__(self) -> None:
        self.broker = None
        self.guard = None
        self.termination_proven = True
        self.cancel_calls = 0
        self.close_calls = 0

    def set_approval_broker(self, callback):
        self.broker = callback

    def set_mutation_guard(self, callback):
        self.guard = callback

    def invoke(self, name, args, *, correlation_id):
        return {"status": "OK", "content": f"{name}:{correlation_id}", "fatal": False}

    def cancel_active_processes(self, _timeout):
        self.cancel_calls += 1
        return {"termination_proven": self.termination_proven, "active_count": 0}

    def close(self):
        self.close_calls += 1
        return True

class FakeModelIOStore:
    """Exact ACK/state double for adapter protocol tests; retains payloads for ordering assertions."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.calls: list[dict] = []
        self.transitions: dict[tuple[str, str], str] = {}

    @staticmethod
    def _ack(model_io_id: str, payload: bytes, state: str) -> dict:
        return {"type": "model_io_ack", "model_io_id": model_io_id,
                "payload_sha256": hashlib.sha256(payload).hexdigest(), "payload_bytes": len(payload),
                "delivery_state": state}

    def prepare_outbound(self, **kwargs):
        model_io_id = "mi-" + secrets.token_hex(8)
        payload = bytes(kwargs["payload"])
        self.rows[model_io_id] = {**kwargs, "payload": payload, "state": "prepared"}
        self.calls.append({"operation": "prepare_outbound", "model_io_id": model_io_id, **kwargs,
                           "payload": payload})
        return self._ack(model_io_id, payload, "prepared")

    def commit_inbound(self, **kwargs):
        model_io_id = "mi-" + secrets.token_hex(8)
        payload = bytes(kwargs["payload"])
        self.rows[model_io_id] = {**kwargs, "payload": payload, "state": "committed"}
        self.calls.append({"operation": "commit_inbound", "model_io_id": model_io_id, **kwargs,
                           "payload": payload})
        return self._ack(model_io_id, payload, "committed")

    def transition_outbound(self, **kwargs):
        row = self.rows[kwargs["model_io_id"]]
        key = (kwargs["model_io_id"], kwargs["transition_source_id"])
        prior = self.transitions.get(key)
        if prior is not None and prior != kwargs["delivery_state"]:
            raise ValueError("transition replay mismatch")
        self.transitions[key] = kwargs["delivery_state"]
        row["state"] = kwargs["delivery_state"]
        self.calls.append({"operation": "transition_outbound", **kwargs})
        return self._ack(kwargs["model_io_id"], row["payload"], kwargs["delivery_state"])

__all__ = tuple(name for name in globals() if not name.startswith('__'))
