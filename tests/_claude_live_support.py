"""Authority-gated Claude v6 acceptance through the normal supervisor and installed pinned SDK runtime.

The lane is off unless ``KAIZEN_RUN_LIVE=1``. It never invokes the legacy Claude CLI, discovers no API-key fallback, and performs no install or network setup. Once explicitly enabled, a missing or stale installed runtime is a setup failure; vendor authentication or an empty account catalog is reported as NOT RUN/external-block. Required applicable dark Workflow routes remain failures; Pause stays explicitly unsupported because Stop is not a checkpoint primitive.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests._harness import REPO_ROOT, kaizen  # noqa: E402
from tests._session_drive_support import _rmtree  # noqa: E402

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration.workflow_service import WorkflowServiceError, validate_workflow_route_probe  # noqa: E402

_LIVE = os.environ.get("KAIZEN_RUN_LIVE") == "1"
_WALL_TIMEOUT_SECONDS = 720
_PHASE_TIMEOUT_SECONDS = 180
_RUNTIME_ROOT = Path(os.environ.get("KAIZEN_CLAUDE_PROVIDER_RUNTIME_ROOT", str(REPO_ROOT))).resolve()
_EXTERNAL_BLOCK_CODES = frozenset({"DENIED_AUTH_UNAVAILABLE", "DENIED_MODEL_UNAVAILABLE", "DENIED_SDK_UNAVAILABLE"})
_WORKFLOW_ROUTE_NAMES = (
    "launch", "status", "stop", "pause", "resume", "restart", "save", "rerun", "edit",
    "external_discovery", "private_transcript_scan",
)
_REQUIRED_WORKFLOW_ROUTES = tuple(route for route in _WORKFLOW_ROUTE_NAMES if route != "pause")
_DIRECT_WORKFLOW_ROUTES = ("launch", "status", "stop")

def _assert_p4b_relaunch_evidence(
    case: unittest.TestCase,
    action: str,
    control: dict[str, object],
    predecessor: dict[str, object],
) -> None:
    """Require committed predecessor, intent, callback, distinct successful successor, and exact route evidence."""

    case.assertIn(action, {"resume", "restart", "rerun"})
    case.assertEqual(control.get("status"), "OK")
    proof = control.get("route_proof")
    case.assertIsInstance(proof, dict)
    assert isinstance(proof, dict)
    case.assertEqual(validate_workflow_route_probe(action, proof), proof)
    case.assertEqual(proof.get("source_workflow_id"), predecessor.get("workflow_id"))
    case.assertEqual(proof.get("predecessor_workflow_id"), predecessor.get("workflow_id"))
    case.assertEqual(proof.get("source_model_io_id"), predecessor.get("source_model_io_id"))
    case.assertEqual(proof.get("predecessor_provider_task_id"), predecessor.get("provider_task_id"))
    case.assertEqual(proof.get("predecessor_provider_run_id"), predecessor.get("provider_run_id"))
    case.assertEqual(proof.get("predecessor_state"), predecessor.get("state"))
    case.assertEqual(proof.get("predecessor_terminal_source_model_io_id"), predecessor.get("last_event_model_io_id"))
    case.assertEqual(proof.get("source_input_sha256"), predecessor.get("selected_input_sha256"))
    if predecessor.get("source_revision_id") is None:
        case.assertNotIn("source_revision_id", proof)
        case.assertNotIn("source_revision_input_sha256", proof)
    else:
        case.assertEqual(proof.get("source_revision_id"), predecessor.get("source_revision_id"))
        case.assertEqual(proof.get("source_revision_input_sha256"), predecessor.get("revision_input_sha256"))
    case.assertEqual(control.get("workflow_id"), proof.get("successor_workflow_id"))
    case.assertEqual(control.get("provider_task_id"), proof.get("successor_provider_task_id"))
    case.assertEqual(control.get("provider_run_id"), proof.get("successor_provider_run_id"))
    case.assertEqual(control.get("workflow_state"), "completed")
    case.assertEqual(proof.get("successor_terminal_state"), "completed")
    case.assertTrue(proof.get("successor_terminal_success"))
    if action == "restart":
        case.assertTrue(proof.get("fresh_execution"))
        case.assertTrue(proof.get("resume_from_run_id_absent"))
        case.assertNotIn("cached_results_preserved", proof)
        case.assertEqual(proof.get("expected_input_sha256"), proof.get("source_input_sha256"))
    else:
        case.assertEqual(proof.get("expected_resume_from_run_id"), predecessor.get("provider_run_id"))
        case.assertTrue(proof.get("cached_results_preserved"))
        case.assertNotEqual(proof.get("expected_input_sha256"), proof.get("source_input_sha256"))
    case.assertEqual(proof.get("callback_input_sha256"), proof.get("expected_input_sha256"))
    case.assertEqual(proof.get("replayed_input_sha256"), proof.get("expected_input_sha256"))
    case.assertEqual(proof.get("callback_source_model_io_id"), proof.get("successor_source_model_io_id"))

def _assert_p4b_pause_unsupported(case: unittest.TestCase, control: dict[str, object], capability: dict[str, object]) -> None:
    """Require Pause to remain explicitly dark because Stop is not a checkpoint primitive."""

    case.assertEqual(control.get("status"), "DENIED")
    case.assertEqual(control.get("code"), "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")
    case.assertIs(capability.get("available"), False)
    case.assertEqual(capability.get("code"), "DENIED_WORKFLOW_PAUSE_UNSUPPORTED")
    case.assertEqual(capability.get("authority"), "none")

from tests._claude_live_scenario_source import LIVE_SCENARIO

_LIVE_SCENARIO = LIVE_SCENARIO.replace(
    "__PHASE_TIMEOUT_SECONDS__", str(_PHASE_TIMEOUT_SECONDS),
).replace(
    "__REQUIRED_ROUTES__", repr(_REQUIRED_WORKFLOW_ROUTES),
).replace(
    "__ROUTE_NAMES__", repr(_WORKFLOW_ROUTE_NAMES),
).replace(
    "__DIRECT_ROUTES__", repr(_DIRECT_WORKFLOW_ROUTES),
)

__all__ = tuple(name for name in globals() if not name.startswith('__'))
