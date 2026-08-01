"""Codex app-server adapter (v8 M4): each exit criterion asserted against a HERMETIC fake.

The real ``codex`` binary is NEVER invoked here -- every test drives ``fake_codex_app_server.py`` as a
REAL subprocess (so spawn/ownership/reader paths are exercised) via children.spawn_owned. PolicyEngine
is constructed directly in-process (no DB -- test_policy.py owns the DB legs); the recorder is a pure
in-memory list. Tests must pass on Windows (primary) and be POSIX-tolerant.

Exit criteria -> proving test:
- handshake + version gate ........... VersionGateTest
- assert_required_methods fixture .... MethodSurfaceTest
- approval per-item approve + deny ... ApprovalInterceptionTest
- interrupt closes spans ............. InterruptTest
- second-controller lease ............ SecondControllerTest
- side-channel deny/wrap matrix ...... SideChannelMatrixTest
- measured containment (ARC-065) ..... MeasuredContainmentTest
- unknown server request survives .... UnknownServerRequestTest
- stdout-pristine .................... StdoutPristineTest
- every-exit-path-terminal ........... TerminalOnKillTest
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tests._harness import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import children, policy  # noqa: E402
from kaizen_components.orchestration.adapters import codex as C  # noqa: E402

FAKE = str(Path(__file__).resolve().parent / "fake_codex_app_server.py")
COMPATIBLE_SCHEMA = {
    "methods": set(C.REQUIRED_METHODS),
    "missing_methods": [],
    "bounded_read_access": True,
    "pre_tool_command_hook": True,
    "post_tool_command_hook": True,
    "read_only_fields": ["access", "networkAccess", "type"],
    "workspace_write_fields": ["networkAccess", "readOnlyAccess", "type", "writableRoots"],
}
CODEX_SOURCE_ROOT = REPO_ROOT / "kaizen_components" / "orchestration" / "adapters"

# --- helpers ----------------------------------------------------------------------------------

def codex_source_text() -> str:
    """Join the bounded modules that implement the public Codex adapter."""
    paths = [
        CODEX_SOURCE_ROOT / "codex.py",
        CODEX_SOURCE_ROOT / "codex_protocol_support.py",
        CODEX_SOURCE_ROOT / "codex_lease_support.py",
        CODEX_SOURCE_ROOT / "codex_rpc_support.py",
        *(sorted((CODEX_SOURCE_ROOT / "codex_runtime").glob("*.py"))),
    ]
    return "\n".join(path.read_text(encoding="utf-8") for path in paths)

def fake_cmd(version: str = "0.130.0", scenario: str = "plain-turn") -> list[str]:
    return [sys.executable, FAKE, "--version-string", version, "--scenario", scenario]

def engine(rules=(), protected=()) -> policy.PolicyEngine:
    # vendor=[] so the engine does not resolve the real ~/.claude / ~/.codex config paths in a unit test.
    return policy.PolicyEngine(list(protected), list(rules), [])

def allow_all_exec() -> policy.PolicyEngine:
    # A permissive engine: allow any exec (used to prove the approve path drives an "approved" reply).
    return engine(rules=[{
        "id": "r_allow_any", "rule_type": "allow", "verb": "exec",
        "match_kind": "path_prefix", "pattern": "", "engine": None, "enabled": True,
    }])

def make_adapter(eng: policy.PolicyEngine, *, version: str = "0.130.0", scenario: str = "plain-turn",
                 lease_path: Path | None = None, recorder=None) -> C.CodexAdapter:
    events: list = recorder if recorder is not None else []
    adapter = C.CodexAdapter(
        eng,
        cmd=fake_cmd(version, scenario),
        recorder=events.append,
        logger=lambda _msg: None,  # silence the adapter's stderr logging during tests
        lease_path=lease_path,
        request_timeout=45.0,
        approval_timeout=45.0,
    )
    adapter.bind_session("as_test_codex")
    adapter.policy_engine.record_ask = lambda decision, _session: {
        "status": "OK", "id": f"ap_{decision.correlation_hash[:12]}", "created": True,
    }
    adapter.test_events = events  # type: ignore[attr-defined]
    return adapter

def snapshot(mode: str = "ask") -> policy.PolicySnapshot:
    return policy.build_policy_snapshot(
        "codex",
        mode,
        str(REPO_ROOT),
        [str(Path(REPO_ROOT) / "AI" / "work")],
        [],
        protected_paths=[],
        vendor_config_paths=[],
    )

def make_h2_adapter(
    *,
    mode: str = "ask",
    scenario: str = "plain-turn",
    auth_mode: str = "subscription",
    env: dict[str, str] | None = None,
    approval_timeout: float = 2.0,
    turn_timeout: float = 2.0,
    logger=None,
) -> C.CodexAdapter:
    snap = snapshot(mode)
    events: list[dict] = []
    adapter = C.CodexAdapter(
        snap.build_engine(),
        cmd=fake_cmd(scenario=scenario),
        recorder=events.append,
        logger=logger or (lambda _message: None),
        env=env,
        request_timeout=2.0,
        approval_timeout=approval_timeout,
        turn_timeout=turn_timeout,
        schema_capabilities=COMPATIBLE_SCHEMA,
    )
    adapter.test_events = events  # type: ignore[attr-defined]
    profile = {
        "model": "gpt-fake",
        "reasoning_effort": "medium",
        "permission_mode": mode,
        "auth_mode": auth_mode,
    }
    adapter.open(profile, snap)
    adapter.bind_session("as_test_codex_h2")
    adapter.policy_engine.record_ask = lambda decision, _session: {
        "status": "OK", "id": f"ap_{decision.correlation_hash[:12]}", "created": True,
    }
    return adapter

def markers(events: list, kind: str) -> list:
    return [(e["marker"], e.get("correlation_id"), e.get("payload", {})) for e in events if e["event_kind"] == kind]

# Generous default so a loaded machine (real-subprocess spawn + JSON-RPC round-trips) never trips a
# wait before the fake finishes its turn -- the assertions still fail fast on a genuine break because
# the predicate flips as soon as the terminal event lands.
def wait_for(predicate, timeout: float = 45.0, interval: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False

# --- allow-permissive engine (path_prefix allow on exec must NOT allow an opaque command; the policy
# contract forbids widening an exec via path_prefix). For the "approve" leg we need a genuine allow, so
# use an exact_command allow keyed to the fake's scenario command normal-form. ----------------------

def exact_allow_for(command_argv: list) -> policy.PolicyEngine:
    normal = " ".join(" ".join(str(p) for p in command_argv).split())
    return engine(rules=[{
        "id": "r_exact_allow", "rule_type": "allow", "verb": "exec",
        "match_kind": "exact_command", "pattern": normal, "engine": None, "enabled": True,
    }])

# The benign command the fake's approval/plain scenarios carry (adapter joins argv with spaces).
FAKE_APPROVAL_CMD = ["powershell", "-Command", "Set-Content probe.txt hi"]

__all__ = tuple(name for name in globals() if not name.startswith('__'))
