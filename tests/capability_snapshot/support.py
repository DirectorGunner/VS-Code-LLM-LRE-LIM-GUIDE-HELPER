"""Zero-process C9 capability-snapshot read + casing normalization (ARC-039 / ARC-023).

After a VSIX reinstall the extension "forgets" discovered providers even though ``capability_snapshots``
still holds the rows, because the bootstrap capability load required a live daemon and the DB was never
consulted daemon-less. C9 ``capability-snapshot`` closes that gap: a pure DB read that emits the SAME wire
shape ``session/capabilities`` serves (``{status, engines:[...probed_at...], workspace_targeting}``) for a
casing-normalized ``--workspace-root``, so the composer hydrates identically from the daemon or from this
read. The secondary trap -- a ``d:\\`` vs ``D:\\`` activation missing case-sensitively matched rows
(gotcha g_20260722035221_985f161e34) -- is closed by normalizing the workspace-root key on write AND read.

The C9 CLI read runs the real ``kaizen.py`` op out-of-process against an isolated data plane (the suite
idiom); the casing/write/normalize behavior is exercised in a scratch-plane subprocess because
``paths.REPO_ROOT`` is import-frozen and the shared runner never opens the scratch plane in-process.
Every spawn is bounded by an explicit timeout (the doc-example GOTCHA).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._harness import REPO_ROOT, kaizen, run
from kaizen_components import capability_snapshots as cs
from kaizen_components.orchestration.session_reads import _offline_provider_targets

# Written in the scratch plane by a child process. Probes THREE engines under the UPPERCASE drive letter and
# normalizes on write; the parent then proves a LOWERCASE-root read (both C9 CLI and the module read) still
# hits those rows and returns the byte-identical daemon-hydration shape. A 'discovering' engine is not written
# (mirroring the daemon), so C9 emits only real snapshots -- never an invented placeholder.
_FIXTURE_BUILDER = r"""
import json, os, sys
sys.path.insert(0, os.environ["KAIZEN_REPO_ROOT_REPO"])
from kaizen_components import capability_snapshots as cs

UP = os.environ["FIXTURE_UP_ROOT"]
probed = "2026-07-22T19:38:00+00:00"
cs.upsert_snapshot(UP, "local_llm", {"id": "local_llm", "label": "Local", "drivable": True,
                                     "availability": {"state": "available"},
                                     "models": [{"id": "persisted-local-model", "label": "Persisted Local Model"}],
                                     "default_model": "persisted-local-model"}, probed_at=probed)
cs.upsert_snapshot(UP, "codex", {"id": "codex", "label": "Codex", "drivable": True,
                                 "availability": {"state": "available"},
                                 "models": [{"id": "persisted-codex-model", "label": "Persisted Codex Model"}],
                                 "default_model": "persisted-codex-model"}, probed_at=probed)
cs.upsert_snapshot(UP, "claude", {"id": "claude", "label": "Claude", "drivable": True,
                                  "availability": {"state": "available"},
                                  "models": [{"id": "persisted-claude-model", "label": "Persisted Claude Model"}],
                                  "default_model": "persisted-claude-model"}, probed_at=probed)
targets = {}
for transport_id, provider_id, digest in (
    ("codex-vscode", "codex", "1" * 64),
    ("claude-vscode", "claude", "2" * 64),
    ("codex-cli", "codex", "3" * 64),
    ("claude-cli", "claude", "4" * 64),
):
    model_id = transport_id + "-persisted"
    targets[transport_id] = {
        "id": provider_id, "transport_id": transport_id, "drivable": True,
        "availability": {"state": "available"},
        "models": [{"id": model_id, "label": model_id}], "default_model": model_id,
        "auth_modes": ["subscription"], "permission_modes": ["plan"],
        "provenance": {"transport_id": transport_id, "command_sha256": digest},
    }
for transport_id, provider_id, digest in (
    ("ollama", "ollama", "5" * 64),
    ("llama-cpp", "openai_compatible", "6" * 64),
):
    model_id = transport_id + "-persisted"
    targets[transport_id] = {
        "id": provider_id, "transport_id": transport_id, "managed": True, "drivable": True,
        "availability": {"state": "available"},
        "models": [{"id": model_id, "label": model_id}], "default_model": model_id,
        "auth_modes": ["none"], "permission_modes": ["plan"],
        "provenance": {
            "transport_id": transport_id, "managed": True, "endpoint_config_hash": digest,
        },
    }
cs.upsert_provider_target_snapshot(UP, cs.provider_target_snapshot(targets), probed_at=probed)

from kaizen_components.db import fetch_all
distinct = sorted(r[0] for r in fetch_all("SELECT DISTINCT workspace_root FROM capability_snapshots", ()))

print("DISTINCT_ROOTS " + json.dumps(distinct, ensure_ascii=True))
print("NORMALIZE_UP " + cs.normalize_workspace_root(UP))
print("NORMALIZE_POSIX " + cs.normalize_workspace_root("/home/x/proj"))
"""

# fix F3 #5 (ARC-039/ARC-042): runs a REAL forced capability pass in the scratch plane with fake probes
# (no vendor processes, no live endpoints) and lets the real per-engine persist path land rows in the
# frozen capability_snapshots identity. The parent then proves the zero-process C9 CLI read serves them.
_FORCED_PASS_BUILDER = r"""
import os, sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, os.environ["KAIZEN_REPO_ROOT_REPO"])
from kaizen_components.orchestration import supervisor as supervisor_module

root = Path(os.environ["KAIZEN_REPO_ROOT"])
sup = supervisor_module.Supervisor(root, workspace_root=root)
models = [{"id": "forced-local-model", "label": "forced-local-model", "reasoning_efforts": []}]
local = {
    "id": "local_llm", "label": "Local Model", "drivable": True,
    "availability": {"state": "available", "code": None, "message": ""},
    "platforms": [{
        "id": "ollama", "label": "Ollama", "protocol": "ollama",
        "availability": {"state": "available", "code": None, "message": ""},
        "models": list(models), "default_model": None,
        "_endpoint_config_hash": "a" * 64,
    }],
    "default_platform": "ollama", "models": list(models), "default_model": None,
    "default_reasoning_effort": None, "auth_modes": ["none"], "permission_modes": ["plan"], "warnings": [],
}
codex = {"id": "codex", "label": "Codex", "drivable": False,
         "availability": {"state": "unavailable", "code": "DENIED_ENGINE_UNAVAILABLE", "message": ""},
         "models": [], "default_model": None, "default_reasoning_effort": None,
         "auth_modes": ["subscription"], "permission_modes": [], "warnings": []}
claude = {"id": "claude", "label": "Claude", "drivable": False,
          "availability": {"state": "unavailable", "code": "DENIED_SDK_UNAVAILABLE", "message": ""},
          "models": [], "default_model": None, "default_reasoning_effort": None,
          "auth_modes": ["subscription"], "permission_modes": ["plan"], "warnings": []}
with mock.patch.object(sup, "_local_llm_capability", return_value=local), \
        mock.patch.object(sup, "_codex_capability", return_value=codex), \
        mock.patch.object(sup, "_claude_capability", return_value=claude), \
        mock.patch.object(sup, "_claude_endpoint_changed", return_value=True), \
        mock.patch.object(sup, "_refresh_provider_target_capabilities"), \
        mock.patch.object(sup, "log"):
    sup._refresh_capabilities(wait=True, force=True)
print("FORCED_PASS_DONE")
"""

_DRIFT_STATE = r"""
import json, os, sys
sys.path.insert(0, os.environ["KAIZEN_REPO_ROOT_REPO"])
import sqlite3
from kaizen_components.paths import DB_PATH

MUTATION_KEYS = (
    "CORRUPT_MANIFEST", "SCHEMA_VERSION_OVERRIDE", "MIGRATION_ID_OVERRIDE", "SNAPSHOT_JSON_OVERRIDE",
)
conn = sqlite3.connect(str(DB_PATH))
try:
    if any(name in os.environ for name in MUTATION_KEYS):
        conn.execute("BEGIN IMMEDIATE")
    if os.environ.get("CORRUPT_MANIFEST") == "1":
        conn.execute("UPDATE schema_version SET manifest_hash = ? WHERE id = 'current'",
                     ("deliberate-additive-manifest-drift",))
    if "SCHEMA_VERSION_OVERRIDE" in os.environ:
        conn.execute("UPDATE schema_version SET schema_version = ? WHERE id = 'current'",
                     (int(os.environ["SCHEMA_VERSION_OVERRIDE"]),))
    if "MIGRATION_ID_OVERRIDE" in os.environ:
        conn.execute("UPDATE schema_version SET migration_id = ? WHERE id = 'current'",
                     (os.environ["MIGRATION_ID_OVERRIDE"],))
    if "SNAPSHOT_JSON_OVERRIDE" in os.environ:
        conn.execute("UPDATE capability_snapshots SET snapshot_json = ? WHERE engine_id = 'codex'",
                     (os.environ["SNAPSHOT_JSON_OVERRIDE"],))
    if any(name in os.environ for name in MUTATION_KEYS):
        conn.execute("COMMIT")
    state = {
        "schema": list(conn.execute(
            "SELECT schema_version, migration_id, manifest_hash FROM schema_version WHERE id = 'current'"
        ).fetchone()),
        "columns": [row[1] for row in conn.execute("PRAGMA table_info(capability_snapshots)").fetchall()],
        "snapshots": [list(row) for row in conn.execute(
            "SELECT workspace_root, engine_id, snapshot_json, endpoint_config_hash, probed_at, content_hash, is_test "
            "FROM capability_snapshots ORDER BY workspace_root, engine_id"
        ).fetchall()],
    }
finally:
    conn.close()
print(json.dumps(state, ensure_ascii=True, sort_keys=True))
"""

_BREAK_SNAPSHOT_TABLE = r"""
import os, sys
sys.path.insert(0, os.environ["KAIZEN_REPO_ROOT_REPO"])
import sqlite3
from kaizen_components.paths import DB_PATH

conn = sqlite3.connect(str(DB_PATH))
try:
    conn.execute("BEGIN")
    conn.execute("DROP TABLE capability_snapshots")
    if os.environ["BREAK_MODE"] == "invalid_shape":
        conn.execute("CREATE TABLE capability_snapshots (workspace_root TEXT, engine_id TEXT)")
    conn.execute("COMMIT")
finally:
    conn.close()
"""

def _canonical(value: object) -> str:
    """Key-sorted canonical JSON so two response dicts compare byte-for-byte."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True)

__all__ = tuple(name for name in globals() if not name.startswith('__'))
