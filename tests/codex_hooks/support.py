"""Neutral Codex lifecycle-hook Observe capture and project config ownership."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests._harness import kaizen
from kaizen_components.orchestration import codex_hook_shim
from kaizen_components.orchestration.provider_io_protocol import (
    CODEX_OBSERVE_HOOK_EVENTS,
    validate_provider_event,
)
from kaizen_components.orchestration.supervisor import Supervisor
from kaizen_components.paths import REPO_ROOT

_CAPTURE_PREAMBLE = r'''
import json
from pathlib import Path
from kaizen_components import db
from kaizen_components.orchestration.supervisor import Supervisor

sup = Supervisor(repo_root=Path(ROOT))
sup._live_test_authorized = True
sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
out = {}
exec(BODY)
print("RESULT " + json.dumps(out, ensure_ascii=True))
'''

def _run_capture(root: Path, body: str) -> dict:
    script = "ROOT = " + repr(str(root)) + "\nBODY = " + repr(body) + "\n" + _CAPTURE_PREAMBLE
    env = dict(os.environ)
    env["KAIZEN_REPO_ROOT"] = str(root)
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    line = next((item for item in proc.stdout.splitlines() if item.startswith("RESULT ")), None)
    if line is None:
        raise AssertionError(
            f"driver failed rc={proc.returncode}; stdout={proc.stdout!r}; stderr={proc.stderr[-1200:]!r}"
        )
    return json.loads(line[len("RESULT "):])

__all__ = tuple(name for name in globals() if not name.startswith('__'))
