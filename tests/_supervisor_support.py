"""Supervisor core (v8 M1): crash/restart truthful finalize, single-instance, loopback
auth, cp1252 --json regression, and env composition.

Every test drives the real CLI (``kaizen.py``) as a subprocess against an isolated
data plane (the repo idiom), except the pure loopback-auth test which exercises the
in-process server directly. The undocumented ``daemon run --exit-after-boot`` seam runs
boot + orphan-sweep + exit so a CLI test never has to background a live daemon.
"""

from __future__ import annotations

import argparse
import json
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from tests._harness import KAIZEN, REPO_ROOT, kaizen, run
from tests._fixture_isolation import inherited_test_root

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import engine as engine_module  # noqa: E402
from kaizen_components.orchestration import loopback  # noqa: E402
from kaizen_components.orchestration import supervisor as supervisor_module  # noqa: E402
from kaizen_components.orchestration.writer_lease import (  # noqa: E402
    OwnershipRegistry,
    OwnershipStateError,
    WRITER_MARKER_KEY,
    WorkspaceWriterLease,
)
from tests.test_session_drive import _DrivenSubprocess  # noqa: E402  -- driven-subprocess harness (imported, not modified)
from kaizen_components.orchestration.workspace_path_authority import (  # noqa: E402
    WorkspacePathAuthority,
    WorkspacePathError,
)
from kaizen_components.orchestration.proposal_executor import WorkspaceProposalExecutor  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    allocate_test_component,
    cleanup_test_component,
    resolve_test_context,
)


def _allocate_supervisor_fixture(test: unittest.TestCase, category: str) -> Path:
    """Allocate one strictly cleaned component beneath the inherited test run."""
    inherited_test_root()
    context = resolve_test_context(REPO_ROOT)
    if context.outer:
        raise RuntimeError("supervisor fixtures require an inherited test context")
    root = allocate_test_component(context, category)
    test.addCleanup(cleanup_test_component, context, root)
    return root

def _runtime_dir(root: Path) -> Path:
    """Return and create the orchestration runtime directory beneath the supplied workspace."""
    d = root / "AI" / "runtime" / "orchestration" / "runtime"
    d.mkdir(parents=True, exist_ok=True)
    return d

class _LocalPlatformHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args) -> None:
        return

    def _send(self, payload: object, status: int = 200) -> None:
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 -- stdlib handler contract
        self.server.requests.append(("GET", self.path, self.headers.get("Authorization"), None))
        if self.path == "/api/tags":
            self._send(self.server.ollama_payload)
        elif self.path == "/v1/models":
            self._send(self.server.generic_payload)
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802 -- stdlib handler contract
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        self.server.requests.append(("POST", self.path, self.headers.get("Authorization"), payload))
        if self.path == "/api/show":
            self._send({"capabilities": self.server.ollama_capabilities})
            return
        self._send({
            "model": self.server.chat_model,
            "choices": [{"message": {"content": '{"final":"ok"}'}}],
        })

def _open_run(root: Path, summary: str = "supervisor test run") -> str:
    """Open a T5 fixture run through the CLI and return its asserted-success identifier."""
    rc, payload = kaizen(root, "T5", "--payload-json", '{"agent_type":"other","surface":"cli"}',
                         "--summary", summary)
    assert rc == 0, payload
    return payload["id"]

__all__ = tuple(name for name in globals() if not name.startswith('__'))
