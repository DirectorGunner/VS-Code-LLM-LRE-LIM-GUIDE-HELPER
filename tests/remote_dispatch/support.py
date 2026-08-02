"""Remote dispatch + cross-machine attach (v8 M14, plan §B.5, gate F4).

Layered like the fleet suite:

- ENGINE + APPLY legs run an in-process ``FleetStore(db_path=<scratch>, node=<injected>)`` (the
  test_control_http idiom): construction + append + the reducer touch ONLY fleet.db + git, never
  kaizen.db, so no real plane is mutated and no node_identity.json is minted.
- attach_session / approval / D7-CLI / supervisor legs need kaizen.db, so they run in a SUBPROCESS
  pinned to a fresh scratch KAIZEN_REPO_ROOT (test_fleet_coordination / test_supervisor convention:
  paths.REPO_ROOT is import-frozen, so a subprocess carries its own plane and nothing leaks).

The EXIT lab ("a second scratch node runs a dispatched refactor; the laptop approves over the ledger")
is a SINGLE-MACHINE two-plane lab per the owner's locked decision: two node identities against ONE
shared fleet.db file (the sync-server stand-in -- documented in that test's docstring), with the
dispatcher's C4 approval seeded in a scratch kaizen.db.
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

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests._harness import REPO_ROOT, IsolatedDBTest, kaizen  # noqa: E402

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.fleet import coordination, dispatch_remote, reducers  # noqa: E402
from kaizen_components.fleet.store import FleetStore  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    cleanup_test_component,
    resolve_test_context,
)

GIT = shutil.which("git")


def _strict_remove(path: str | Path) -> None:
    cleanup_test_component(resolve_test_context(REPO_ROOT), path)

def _node(node_id: str) -> dict:
    """A minimal injected node identity dict (no node_identity.json is ever minted)."""
    return {"node_id": node_id, "created_at": "2026-01-01T00:00:00+00:00"}

def _held_lease(store: FleetStore, scope_key: str, holder: str) -> None:
    """Make ``store``'s node the coordinator and grant ``holder`` a lease on ``scope_key`` (the dispatch
    lease gate is on a GRANTED holder)."""
    coordination.claim_coordinator(store, summary="claim")
    coordination.grant_lease(
        store, scope_key, holder, summary="grant",
        assumed_epoch=coordination.current_coordinator(store)["epoch"],
    )

def _run_git(*args: str) -> subprocess.CompletedProcess[str]:
    """Run Git with bounded execution and fail with complete diagnostics."""
    result = subprocess.run([GIT, *args], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(
            f"Git failed: argv={result.args!r}; returncode={result.returncode}; "
            f"stdout={result.stdout!r}; stderr={result.stderr!r}"
        )
    return result

def _git(repo: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run Git against the supplied repository with checked captured output."""
    return _run_git("-C", repo, *args)

def _scratch_git_repo() -> str:
    repo = tempfile.mkdtemp(prefix="kz-rd-repo-")
    _run_git("init", "-q", repo)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", k, v)
    Path(repo, "a.txt").write_text("line one\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    return repo

def _scratch_runner(repo: str):
    """A git runner bound to ``repo`` (coordination._default_git_runner shape) for apply legs."""
    return coordination._default_git_runner(repo)

# --- in-process scratch store base ---------------------------------------------------------------

class _StoreCase(unittest.TestCase):
    """A scratch in-process FleetStore over a temp fleet.db with an injected node identity."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-rd-"))
        self.addCleanup(_strict_remove, self.root)

    def store(self, node_id: str, *, db_path: Path | None = None) -> FleetStore:
        """Create an auto-closed scratch FleetStore with a stable node identity."""
        s = FleetStore(db_path=db_path or (self.root / "fleet.db"), node=_node(node_id))
        self.addCleanup(s.close)
        return s

# --- engine: full lifecycle ----------------------------------------------------------------------

# --- apply (needs an approval; real git apply on a scratch repo) ---------------------------------

# --- attach_session + decide_approval (scratch kaizen.db subprocess) -----------------------------

_KZDB_PREAMBLE = r"""
import json, os, subprocess, sys
from pathlib import Path
from kaizen_components import db, session_records
from kaizen_components.denials import KaizenDenied
from kaizen_components.workspace_allocation import cleanup_test_component, resolve_test_context

def checked_git(git, *args):
    result = subprocess.run([git, *args], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(
            f"Git failed: argv={result.args!r}; returncode={result.returncode}; "
            f"stdout={result.stdout!r}; stderr={result.stderr!r}"
        )
    return result

def strict_remove(path):
    cleanup_test_component(resolve_test_context(Path.cwd()), path)

def new_session(**cols):
    sid = db.new_id("as")
    now = db.now()
    keys = ["id", "created_at", "controller", "mode", "auth_mode", "state", "summary", "content_hash", "is_test"]
    vals = {"id": sid, "created_at": now, "controller": "kaizen", "mode": "orchestrate",
            "auth_mode": "none", "state": "open", "summary": "s", "content_hash": "h", "is_test": 0}
    extra_keys = [k for k in cols if k not in keys]
    keys = keys + extra_keys
    vals.update(cols)
    def op(conn, _a):
        conn.execute("INSERT INTO agent_sessions (" + ",".join(keys) + ") VALUES (" + ",".join("?" for _ in keys) + ")",
                     tuple(vals[k] for k in keys))
    db.write_tx(op)
    return sid

def new_approval(session_id, state="open"):
    aid = db.new_id("apr")
    now = db.now()
    def op(conn, _a):
        conn.execute("INSERT INTO approval_requests (id, created_at, updated_at, session_id, request_type, state, summary, content_hash, is_test) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (aid, now, now, session_id, "tool_approval", state, "approve me", "h", 0))
    db.write_tx(op)
    return aid

out = None
try:
    exec(BODY)
    print("RESULT " + json.dumps(out))
except KaizenDenied as e:
    print("RESULT " + json.dumps({"_denied": e.code, "_exit": e.exit_code}))
"""

class _KzdbSubprocess(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-rd-kzdb-"))
        self.addCleanup(_strict_remove, self.root)
        self.assertEqual(kaizen(self.root, "K1")[0], 0)

    def plane(self, body: str, *, env: dict | None = None) -> dict:
        """Execute a body against a scratch kaizen.db plane and return its RESULT or structured denial."""
        script = "BODY = " + repr(body) + "\n" + _KZDB_PREAMBLE
        full_env = dict(os.environ)
        full_env["KAIZEN_REPO_ROOT"] = str(self.root)
        if env:
            full_env.update(env)
        proc = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True,
            cwd=str(REPO_ROOT), env=full_env, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                return json.loads(line[len("RESULT "):])
        self.fail(f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

# --- D7 via the real CLI (op-coverage sees D7) ---------------------------------------------------

_ACTIVE = {"KAIZEN_DIST_MODE": "active"}
_OBSERVE = {"KAIZEN_DIST_MODE": "observe"}

# --- supervisor loopback (scratch plane subprocess) ----------------------------------------------

_SUP_PREAMBLE = r"""
import json, sys
from types import SimpleNamespace
from kaizen_components import db, session_records
from kaizen_components.orchestration.supervisor import Supervisor
from kaizen_components.denials import KaizenDenied

def open_run(summary="run"):
    from kaizen_components import agent_runs
    ns = SimpleNamespace()
    ns.task_id = None; ns.summary = summary; ns.body = ""
    ns.payload_json = json.dumps({"agent_type": "other", "surface": "cli"}); ns.payload_json_file = None
    ns.test = False
    return agent_runs.agent_run_start(ns)["id"]

def new_session(**cols):
    sid = db.new_id("as"); now = db.now()
    base = {"id": sid, "created_at": now, "controller": "kaizen", "mode": "orchestrate",
            "auth_mode": "none", "state": "open", "summary": "s", "content_hash": "h", "is_test": 0}
    base.update(cols)
    keys = list(base)
    def op(conn, _a):
        conn.execute("INSERT INTO agent_sessions (" + ",".join(keys) + ") VALUES (" + ",".join("?" for _ in keys) + ")",
                     tuple(base[k] for k in keys))
    db.write_tx(op)
    return sid

def new_approval(session_id, state="open"):
    aid = db.new_id("apr"); now = db.now()
    def op(conn, _a):
        conn.execute("INSERT INTO approval_requests (id, created_at, updated_at, session_id, request_type, state, summary, content_hash, is_test) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (aid, now, now, session_id, "tool_approval", state, "approve", "h", 0))
    db.write_tx(op)
    return aid

out = None
try:
    exec(BODY)
    print("RESULT " + json.dumps(out))
except KaizenDenied as e:
    print("RESULT " + json.dumps({"_denied": e.code, "_exit": e.exit_code}))
"""

class _SupSubprocess(unittest.TestCase):
    """Drives a REAL in-process Supervisor pinned to a fresh scratch KAIZEN_REPO_ROOT in a subprocess
    (test_supervisor convention). Distribution is on so the daemon holds a fleet.db handle."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-rd-sup-"))
        self.addCleanup(_strict_remove, self.root)
        self.assertEqual(kaizen(self.root, "K1")[0], 0)

    def drive(self, body: str, *, env: dict | None = None) -> dict:
        """Execute a supervisor body in observe mode against a scratch two-plane environment and return RESULT."""
        script = "BODY = " + repr(body) + "\n" + _SUP_PREAMBLE
        full_env = dict(os.environ)
        full_env["KAIZEN_REPO_ROOT"] = str(self.root)
        full_env["KAIZEN_DIST_MODE"] = "observe"
        if env:
            full_env.update(env)
        proc = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True,
            cwd=str(REPO_ROOT), env=full_env, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                return json.loads(line[len("RESULT "):])
        self.fail(f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

# --- EXIT: single-machine two-plane lab ----------------------------------------------------------

__all__ = tuple(name for name in globals() if not name.startswith('__'))
