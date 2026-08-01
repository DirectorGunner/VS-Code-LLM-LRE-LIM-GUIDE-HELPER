"""H2.3/H2.4 supervisor integration: fail-closed capabilities, gates, and vendor lifecycle."""

from __future__ import annotations

import json
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests._harness import REPO_ROOT, kaizen  # noqa: E402
from tests._claude_sdk_adapter_support import probe_with_authority  # noqa: E402
from tests._session_drive_support import _DEAD_OLLAMA, _PREAMBLE, _DrivenSubprocess, _rmtree  # noqa: E402

sys.path.insert(0, str(REPO_ROOT))

FAKE_CLAUDE_WORKER = str(Path(__file__).resolve().parents[1] / "fake_claude_agent_worker.py")

__all__ = tuple(name for name in globals() if not name.startswith('__'))
