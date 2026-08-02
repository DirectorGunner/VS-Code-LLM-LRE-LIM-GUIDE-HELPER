"""Offline-safe installer and resolver for the pinned Claude Agent SDK worker.

The provider package is source material.  A usable runtime exists only after an
audited npm lock is installed into the local runtime root and every recorded
artifact is revalidated.  This module never performs credential discovery.
"""

from __future__ import annotations

import base64
import errno
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


SDK_PACKAGE = "@anthropic-ai/claude-agent-sdk"
SDK_VERSION = "0.3.207"
ZOD_VERSION = "4.4.3"
TYPESCRIPT_VERSION = "5.9.3"
NODE_TYPES_VERSION = "22.20.1"
WORKER_PROTOCOL = 1
RUNTIME_KIND = "claude-agent-sdk"
RUNTIME_RELATIVE = Path("AI") / "runtime" / "orchestration" / "provider-runtime" / "claude-agent"
SOURCE_RELATIVE = Path("vendor_workers") / "claude_agent"
INTEGRITY_FILE = "runtime-integrity.json"
CURRENT_FILE = "current.json"
MAX_JSON_BYTES = 1 << 20
PARTIAL_MAX_AGE_SECONDS = 24 * 60 * 60
_INTEGRITY_SCHEMA = 3
_COMPILED_OUTPUT_FIELDS = {
    "dist/worker.js": "worker_sha256",
    "dist/worker-base.js": "worker_base_sha256",
    "dist/worker-initialization.js": "worker_initialization_sha256",
    "dist/worker-results.js": "worker_results_sha256",
    "dist/worker-support.js": "worker_support_sha256",
    "dist/worker-turn.js": "worker_turn_sha256",
    "dist/protocol.js": "protocol_sha256",
    "dist/sdk_session.js": "sdk_session_sha256",
    "dist/tool_bridge.js": "tool_bridge_sha256",
    "dist/workflow_probe.js": "workflow_probe_sha256",
    "dist/journal.js": "journal_sha256",
    "dist/workflow.js": "workflow_sha256",
}
_BLOCKED_RUNTIME_ENV_EXACT = frozenset({
    "NODE_OPTIONS", "NODE_PATH", "SENTRY_DSN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
})
_BLOCKED_NPM_ENV_EXACT = frozenset({
    "ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "NODE_EXTRA_CA_CERTS", "NODE_TLS_REJECT_UNAUTHORIZED",
})
_NPM_REGISTRY = "https://registry.npmjs.org/"
_NATIVE_PACKAGES = tuple(
    f"@anthropic-ai/claude-agent-sdk-{os_id}-{arch}"
    for os_id in ("darwin", "linux", "win32")
    for arch in ("arm64", "x64")
)
_INSTALLER_LOCK_TIMEOUT_SECONDS = 30.0
_TARGET_NAME_RE = re.compile(r"^[0-9a-f]{64}-(?:darwin|linux|win32)-(?:arm64|x64)$")
_SOURCE_IDENTITY_DOMAIN = b"agent-kaizen.claude-runtime.source-v1\0"
_SOURCE_INPUTS = (
    "package.json", "package-lock.json", "runtime-manifest.json", "tsconfig.json",
    "worker.ts", "worker-base.ts", "worker-initialization.ts", "worker-results.ts",
    "worker-support.ts", "worker-turn.ts",
    "protocol.ts", "sdk_session.ts", "tool_bridge.ts", "workflow_probe.ts", "journal.ts", "workflow.ts",
)
_INSTALLER_THREAD_LOCKS: dict[str, threading.Lock] = {}
_INSTALLER_THREAD_LOCKS_GUARD = threading.Lock()


class ClaudeRuntimeError(RuntimeError):
    """Sanitized runtime failure exposing stable code and field attributes; code defaults to DENIED_SDK_UNAVAILABLE."""

    def __init__(self, code: str = "DENIED_SDK_UNAVAILABLE", field: str = "runtime") -> None:
        super().__init__(f"{code}: {field}")
        self.code = code
        self.field = field


Runner = Callable[..., subprocess.CompletedProcess[str]]


def _public_value(name: str, default: Any) -> Any:
    public_module = sys.modules.get("kaizen_components.orchestration.claude_runtime")
    return getattr(public_module, name, default) if public_module is not None else default



__all__ = tuple(name for name in globals() if not name.startswith("__"))
