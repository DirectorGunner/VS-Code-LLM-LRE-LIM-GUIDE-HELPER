"""Git mirror + strict conflict handling (v8 M12, plan §B.4 — the authoritative contract).

Hermetic. Two harness styles, mirroring the existing suite:

1. **In-process, fake store + REAL git against SCRATCH repos** (the bulk). ``mirror.py`` takes an
   injected store and git_runner, so a lightweight ``FakeStore`` (an in-memory coord_event list that
   runs the real :mod:`fleet.reducers`) plus a real ``git`` runner bound to a tempfile repo exercises
   the append/reduce/refuse/FF/fork/merge/fan-in/fetch logic with ZERO DB and ZERO network. Every git
   operation runs inside SCRATCH temp repos these tests ``git init`` — never the real repo's tree.
2. **Subprocess scratch-plane** (``_ScratchSubprocess``, the test_fleet_coordination pattern) for the
   two legs that need a REAL ``FleetStore`` + ``HandoffEngine`` push→confirm and a real
   ``digest()["conflicts"]`` — a fresh ``KAIZEN_REPO_ROOT`` per test so no real AI/db is touched.

Real-git classes are ``skipUnless(shutil.which("git"))``. The runner pins temporary storage beneath
``AI/work``; tests assert no synced coord_event payload carries that absolute scratch path, proving
the basename/index/sha-only discipline holds.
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests._harness import REPO_ROOT, kaizen  # noqa: E402

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.fleet import mirror, reducers  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    cleanup_test_component,
    resolve_test_context,
)

GIT = shutil.which("git")

# --- a DB-free fake store: an in-memory coord_event list over the REAL reducers -------------------

class FakeStore:
    """A minimal FleetStore stand-in for mirror.py: it records appended coord_events in a list and
    reads them back, so the real reducers (current_leases / reduce_conflicts) run over them. NO DB, NO
    network. ``append_coord_event`` mirrors the real signature and validates (kind x marker) against the
    registry so a bad pair fails here exactly as it would in the store."""

    def __init__(self, node_id: str = "nMirrorTest00", watermark: int = -1) -> None:
        self._node_id = node_id
        self._events: list[dict] = []
        self._watermark = watermark
        self._seq = 0

    @property
    def node_id(self) -> str:
        return self._node_id

    def watermark(self, project_id: str | None = None) -> int:
        return self._watermark

    def append_coord_event(self, event_kind, marker, *, summary, scope_key=None, epoch=None, payload=None, project_id=None, source_event_id=None):
        from kaizen_components.schemas.registry import COORD_EVENT_KIND_MARKERS

        assert event_kind in COORD_EVENT_KIND_MARKERS and marker in COORD_EVENT_KIND_MARKERS[event_kind], (
            f"unregistered coord pair ({event_kind}, {marker})"
        )
        self._seq += 1
        eid = f"ce_{self._seq:04d}_{self._node_id[-6:]}"
        created = f"2026-07-09T00:00:{self._seq:02d}+00:00"
        row = {
            "id": eid, "created_at": created, "node_id": self._node_id, "project_id": project_id,
            "event_kind": event_kind, "marker": marker, "scope_key": scope_key, "epoch": epoch,
            "payload": payload if isinstance(payload, dict) else None,
        }
        self._events.append(row)
        return {"status": "OK", "id": eid, "event_kind": event_kind, "marker": marker}

    def coord_events(self) -> list[dict]:
        return list(self._events)

    # Test helpers.
    def events_of(self, kind, marker=None):
        return [e for e in self._events if e["event_kind"] == kind and (marker is None or e["marker"] == marker)]

    def grant_self(self, scope_key, epoch=1, seq=1):
        """Inject a lease/granted so this node is the reduced active holder of scope_key."""
        self.append_coord_event("lease", "granted", summary="grant", scope_key=scope_key, epoch=epoch,
                                payload={"grant_seq": seq, "holder": self._node_id, "mode": "authoritative", "ttl_s": 900})

# --- scratch git helpers (in-process; SCRATCH repos only) ----------------------------------------

def _run_git(*args, cwd=None):
    result = subprocess.run([GIT, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    if result.returncode != 0:
        raise AssertionError(f"scratch git failed: argv={args!r}; rc={result.returncode}; stdout={result.stdout!r}; stderr={result.stderr!r}")
    return result

def make_scratch_repo(where: str) -> str:
    # -b main pins the initial branch so the default-branch name is deterministic regardless of the
    # host's init.defaultBranch (master vs main) -- a mismatch makes a clone land on an UNBORN branch
    # and turns a clean handoff into a false fork (proven empirically).
    _run_git("init", "-q", "-b", "main", where)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _run_git("-C", where, "config", k, v)
    (Path(where) / "base.txt").write_text("base\n", encoding="utf-8")
    _run_git("-C", where, "add", "-A")
    _run_git("-C", where, "commit", "-qm", "base")
    return where

def make_bare_hub(where: str) -> str:
    _run_git("init", "--bare", "-q", "-b", "main", where)
    return where

def clone_from(src: str, dst: str) -> str:
    _run_git("clone", "-q", src, dst)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _run_git("-C", dst, "config", k, v)
    return dst

def head_sha(repo: str) -> str:
    return _run_git("-C", repo, "rev-parse", "HEAD").stdout.strip()

def runner_for(repo: str):
    from kaizen_components.fleet.coordination import _default_git_runner

    return _default_git_runner(repo)

def strict_remove(path: str | Path) -> None:
    """Remove one inherited-run fixture with the shared strict Windows cleanup policy."""

    cleanup_test_component(resolve_test_context(REPO_ROOT), path)

class _TmpBase(unittest.TestCase):
    def tmpdir(self, prefix="kz-m-"):
        d = tempfile.mkdtemp(prefix=prefix)
        self.addCleanup(strict_remove, d)
        return d

    def assertNoAbsPathInPayloads(self, store, needle):
        """No synced coord_event payload may carry the absolute scratch path (the redaction pass-path
        rejects home/temp paths; mirror keeps only basename/index/sha)."""
        blob = json.dumps([e["payload"] for e in store.coord_events()])
        self.assertNotIn(json.dumps(needle)[1:-1], blob, "an absolute scratch path leaked into a synced payload")

# --- naming ---------------------------------------------------------------------------------------

# --- transport guard ------------------------------------------------------------------------------

# --- ahead/behind + classify (real git) ----------------------------------------------------------

# --- acquire_scope: exit criteria (real git + fake store) ----------------------------------------

# --- merge-conflict blocking span (real git) -----------------------------------------------------

# --- fan-in (real git) ---------------------------------------------------------------------------

# --- fetch fallback (real git) -------------------------------------------------------------------

# --- enforcement transition record ---------------------------------------------------------------

# --- reduce_conflicts determinism ----------------------------------------------------------------

# --- subprocess scratch-plane legs: real FleetStore + HandoffEngine + digest ----------------------

_PREAMBLE = r"""
import json, os, shutil, subprocess, sys, tempfile
from contextlib import ExitStack
from pathlib import Path
from kaizen_components.fleet import identity, reducers, coordination as co, mirror
from kaizen_components.fleet.store import FleetStore
from kaizen_components.denials import KaizenDenied
from kaizen_components.workspace_allocation import cleanup_test_component, resolve_test_context

GIT = shutil.which("git")

def strict_remove(path):
    cleanup_test_component(resolve_test_context(Path.cwd()), path)

def git(*args):
    result = subprocess.run([GIT, *args], capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"scratch git failed: argv={args!r}; rc={result.returncode}; stdout={result.stdout!r}; stderr={result.stderr!r}")
    return result

def make_repo(resources):
    repo = tempfile.mkdtemp(prefix="kz-m-repo-")
    resources.callback(strict_remove, repo)
    git("init", "-q", "-b", "main", repo)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git("-C", repo, "config", k, v)
    open(os.path.join(repo, "base.txt"), "w").write("base\n")
    git("-C", repo, "add", "-A")
    git("-C", repo, "commit", "-qm", "base")
    return repo

def make_bare(resources):
    hub = tempfile.mkdtemp(prefix="kz-m-hub-")
    resources.callback(strict_remove, hub)
    git("init", "--bare", "-q", "-b", "main", hub)
    return hub

def clone_cfg(resources, hub):
    container = tempfile.mkdtemp(prefix="kz-m-cl-")
    resources.callback(strict_remove, container)
    dst = os.path.join(container, "repo")
    git("clone", "-q", hub, dst)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git("-C", dst, "config", k, v)
    return dst

def head(repo):
    return git("-C", repo, "rev-parse", "HEAD").stdout.strip()

out = None
resources = ExitStack()
try:
    exec(BODY)
    print("RESULT " + json.dumps(out))
except KaizenDenied as e:
    print("RESULT " + json.dumps({"_denied": e.code, "_exit": e.exit_code}))
finally:
    resources.close()
"""

__all__ = tuple(name for name in globals() if not name.startswith('__'))
