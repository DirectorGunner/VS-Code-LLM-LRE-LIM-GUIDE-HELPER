"""Offline unit + compiled-worker integration tests for the Claude runtime installer, source/lock integrity gates, and the vendored TS worker stdout protocol; Windows-first, AI/work-rooted fixtures; audited-artifact pinning contract."""
from __future__ import annotations

import json
import hashlib
import base64
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from tests._fixture_isolation import inherited_test_root

from kaizen_components.orchestration import claude_runtime as runtime_module
from kaizen_components.db_schema import DDL, INDEXES
from kaizen_components.orchestration.adapters.claude_model_io import ClaudeModelIOJournal
from kaizen_components.orchestration.claude_worker_protocol import (
    CAPABILITY_PROBE_FEATURES,
    JournalAssembler,
    TOOL_SCHEMA_CONTRACT,
    validate_capability_probe_result,
)
from kaizen_components.orchestration.model_io_protocol import canonical_json_bytes, chunk_payload
from kaizen_components.orchestration.model_io_store import ModelIOStore
from kaizen_components.orchestration.workflow_service import (
    canonical_workflow_probe_input,
    workflow_input_sha256,
    workflow_probe_input_sha256,
)
from kaizen_components.orchestration.claude_runtime import (
    ClaudeRuntimeError,
    NODE_TYPES_VERSION,
    SDK_PACKAGE,
    SDK_VERSION,
    ZOD_VERSION,
    cleanup_abandoned_partials,
    install_runtime,
    resolve_worker_command,
    runtime_capability,
    validate_runtime,
    _npm_environment,
)
from kaizen_components.orchestration import tool_gateway

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = REPO_ROOT / "kaizen_components" / "orchestration" / "vendor_workers" / "claude_agent"
WORK_ROOT = inherited_test_root()
SOURCE_MODULES = (
    "worker.ts", "worker-base.ts", "worker-initialization.ts", "worker-results.ts",
    "worker-support.ts", "worker-turn.ts", "protocol.ts", "sdk_session.ts",
    "tool_bridge.ts", "workflow_probe.ts", "journal.ts", "workflow.ts",
)
WORKER_MODULES = SOURCE_MODULES[:6]
COMPILED_MODULE_HASHES = {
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

# Exact artifact set whose native implementation was statically audited for the
# per-submitted-SDKUserMessage ``maxTurns`` reset contract.  Dependency updates
# must fail this gate until the replacement runtime receives the same audit.
AUDITED_SDK_VERSION = "0.3.207"
AUDITED_PACKAGE_LOCK_SHA256 = "d62fbfafec4a4d7b3697f077ed993542282317343c333720b2b973485f2aa3c1"
AUDITED_SDK_TARBALL_INTEGRITY = (
    "sha512-y0PkQRmQBi96MHiN5Xzfq+GaddxCZCqI/cXEQBLYBLXGa4i1nDSlulQqkMBj2Ror"
    "rrSGQJ6Wdw+uhu6OfHNPzA=="
)
AUDITED_WINDOWS_NATIVE_PACKAGE = "@anthropic-ai/claude-agent-sdk-win32-x64"
AUDITED_WINDOWS_NATIVE_TARBALL_INTEGRITY = (
    "sha512-YPjVT0q6aXEM2MgN4CI6/9fqiTXwETji+4NoPOzCYuqAkhXZqp30Jsk7/NHqYGNN"
    "SfURKrsuAoliKB0rsbpbjg=="
)
AUDITED_WINDOWS_NATIVE_RUNTIME_VERSION = b"2.1.207"
AUDITED_WINDOWS_NATIVE_SHA256 = "781fdc2c89868b1cb05cc22c253ef142a0b44e7cc36236aecd6335745c7d42d0"

def hash_and_find(path: Path, needle: bytes) -> tuple[str, bool]:
    """Stream path in 1 MiB chunks and retain only the overlap needed to find a boundary-spanning needle."""
    digest = hashlib.sha256()
    found, overlap = False, b""
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            window = overlap + chunk
            found = found or needle in window
            tail = len(needle) - 1
            overlap = window[-tail:] if tail > 0 else b""
    return digest.hexdigest(), found

def expected_source_identity(source: Path) -> str:
    """Recompute the deterministic source identity over every tracked worker source file."""
    digest = hashlib.sha256(b"agent-kaizen.claude-runtime.source-v1\0")
    for name in (
        "package.json", "package-lock.json", "runtime-manifest.json", "tsconfig.json",
        *SOURCE_MODULES,
    ):
        digest.update(name.encode("utf-8") + b"\0" + bytes.fromhex(hashlib.sha256(
            (source / name).read_bytes(),
        ).hexdigest()))
    return digest.hexdigest()

def source_text(*names: str) -> str:
    """Join authoritative TypeScript module text for assertions spanning an intentional worker seam."""
    expanded = [module for name in names for module in (WORKER_MODULES if name == "worker.ts" else (name,))]
    return "\n".join((SOURCE_ROOT / name).read_text(encoding="utf-8") for name in dict.fromkeys(expanded))

def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")

def package_lock(*, marker: str = "a", sdk_version: str = SDK_VERSION) -> dict[str, object]:
    """Builds a lockfileVersion-3 fixture mirroring the audited dependency/native set; marker forces cold-target identity change; sdk_version drives fail-closed cases."""
    integrity = "sha512-" + base64.b64encode(bytes(64)).decode("ascii")

    def package_entry(name: str, version: str, *, optional: bool = False) -> dict[str, object]:
        leaf = name.rsplit("/", 1)[-1]
        entry: dict[str, object] = {
            "version": version,
            "resolved": f"https://registry.npmjs.org/{name}/-/{leaf}-{version}.tgz",
            "integrity": integrity,
        }
        if optional:
            entry["optional"] = True
        return entry

    packages: dict[str, object] = {
        "": {
            "name": "@agent-kaizen/claude-agent-worker",
            "version": "0.1.0",
            "dependencies": {SDK_PACKAGE: sdk_version, "zod": ZOD_VERSION},
            "devDependencies": {"@types/node": NODE_TYPES_VERSION, "typescript": "5.9.3"},
        },
        "node_modules/@anthropic-ai/claude-agent-sdk": package_entry(SDK_PACKAGE, sdk_version),
        "node_modules/zod": package_entry("zod", ZOD_VERSION),
        "node_modules/typescript": package_entry("typescript", "5.9.3"),
        "node_modules/@types/node": package_entry("@types/node", NODE_TYPES_VERSION),
    }
    for native_package in runtime_module._NATIVE_PACKAGES:
        packages[f"node_modules/{native_package}"] = package_entry(
            native_package, sdk_version, optional=True,
        )
    return {
        "name": "@agent-kaizen/claude-agent-worker",
        "version": "0.1.0",
        "lockfileVersion": 3,
        "requires": True,
        "marker": marker,
        "packages": packages,
    }

class FakeNpmRunner:
    """Deterministic stand-in for npm ci/tsc/prune, materializing node_modules + dist fixtures; native=False simulates the missing win32-x64 binary."""
    def __init__(self, *, native: bool = True) -> None:
        self.calls: list[tuple[list[str], Path, dict[str, str]]] = []
        self.native = native

    def __call__(self, argv, *, cwd, env, **_kwargs):
        args, root, child_env = list(argv), Path(cwd), dict(env)
        self.calls.append((args, root, child_env))
        if len(args) > 1 and args[1] == "ci":
            write_json(root / "node_modules/@anthropic-ai/claude-agent-sdk/package.json",
                       {"name": SDK_PACKAGE, "version": SDK_VERSION, "type": "module"})
            (root / "node_modules/@anthropic-ai/claude-agent-sdk/index.js").write_text(
                "export const query = true;\n", encoding="utf-8")
            write_json(root / "node_modules/zod/package.json", {"name": "zod", "version": ZOD_VERSION})
            compiler = root / "node_modules/typescript/bin/tsc"
            compiler.parent.mkdir(parents=True, exist_ok=True)
            compiler.write_text("compiler", encoding="utf-8")
            write_json(root / "node_modules/typescript/package.json", {
                "name": "typescript", "version": "5.9.3",
            })
            write_json(root / "node_modules/@types/node/package.json", {
                "name": "@types/node", "version": NODE_TYPES_VERSION,
            })
            if self.native:
                native = root / "node_modules/@anthropic-ai/claude-agent-sdk-win32-x64/claude.exe"
                native.parent.mkdir(parents=True, exist_ok=True)
                native.write_bytes(b"native-fixture")
                write_json(native.parent / "package.json", {
                    "name": "@anthropic-ai/claude-agent-sdk-win32-x64", "version": SDK_VERSION,
                })
        elif len(args) > 1 and Path(args[1]).name == "tsc":
            dist = root / "dist"
            dist.mkdir(parents=True, exist_ok=True)
            for relative in COMPILED_MODULE_HASHES:
                module = Path(relative).stem
                (root / relative).write_text(
                    f"export const {module.replace('-', '_')}Fixture = true;\n", encoding="utf-8",
                )
        elif len(args) > 1 and args[1] == "prune":
            shutil.rmtree(root / "node_modules/typescript")
            shutil.rmtree(root / "node_modules/@types/node")
        return subprocess.CompletedProcess(args, 0, "", "")

class RuntimeFixture(unittest.TestCase):
    def setUp(self) -> None:
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="claude-runtime-test-", dir=WORK_ROOT)
        self.root = Path(self.temporary.name)
        self.runtime = self.root / "runtime"
        self.source = self.root / "source"
        self.source.mkdir()
        for name in ("runtime-manifest.json", "package.json", "tsconfig.json", *SOURCE_MODULES):
            shutil.copy2(SOURCE_ROOT / name, self.source / name)
        write_json(self.source / "package-lock.json", package_lock())
        self.node = self.root / "node.exe"
        self.npm = self.root / "npm.cmd"
        self.node.write_bytes(b"node-fixture")
        self.npm.write_bytes(b"npm-fixture")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def install(self, runner: FakeNpmRunner | None = None, *, source: Path | None = None):
        fake = runner or FakeNpmRunner()
        result = install_runtime(
            self.runtime,
            node_executable=self.node,
            npm_executable=self.npm,
            source_root=source or self.source,
            runner=fake,
            system="win32",
            machine="AMD64",
        )
        return result, fake

__all__ = tuple(name for name in globals() if not name.startswith('__'))
