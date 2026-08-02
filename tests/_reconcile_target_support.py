"""Offline resilience + cross-machine orphan recovery (v8 M15, plan §B.6, deps M10b+M12).

Layered like the fleet suite (test_mirror / test_remote_dispatch conventions):

1. **In-process, DB-free FakeStore over the REAL reducers** (the bulk). ``reconcile.py`` takes an
   injected store + git_runner, so a lightweight ``FakeStore`` (an in-memory coord_event list feeding
   the real :mod:`fleet.reducers` and :mod:`fleet.coordination.current_leases`) exercises iso-scope
   discovery, offline_status, overlap detection, auto-adopt, and the orphan sweep with ZERO DB and ZERO
   network. The FakeStore has NO kaizen.db access at all, so a sweep completing over it is the structural
   proof that the survivor never needs a dead node's kaizen.db (the §3.2 boundary).
2. **In-process scratch FleetStore + REAL git** (publish + a couple of ledger legs). A temp fleet.db +
   an injected node identity (the test_remote_dispatch idiom) with a real ``git`` runner bound to SCRATCH
   repos exercises the policy-gated publish (push + ls-remote confirm to a scratch bare hub).
3. **Subprocess scratch-plane** (IsolatedDBTest for the D9 CLI; a real in-process Supervisor for the
   loopback) -- a fresh KAIZEN_REPO_ROOT per test so no real AI/db is touched.

OWNER DECISION D7 (locked): SINGLE-MACHINE labs only -- "multi-node" is multiple node-identity dicts over
a scratch store (the established stand-in); no second physical machine, no live sync server in unittest.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests._harness import REPO_ROOT, IsolatedDBTest, kaizen  # noqa: E402

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.fleet import coordination, reconcile, reducers  # noqa: E402
from kaizen_components.fleet.store import FleetStore  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    TestRunContext,
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
)

GIT = shutil.which("git")

_OLD = "2026-07-09T00:00:00+00:00"       # ancient heartbeat
_NOW = "2026-07-09T12:00:00+00:00"       # 12h later -> far past any threshold
_EVENT_BASE = datetime(2026, 7, 9, tzinfo=timezone.utc)

def _event_time(sequence: int) -> str:
    """Return a valid monotonic ISO timestamp for an arbitrary synthetic event sequence."""
    return (_EVENT_BASE + timedelta(seconds=sequence)).isoformat(timespec="seconds")

def _git_checked(*args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    """Run one bounded scratch Git command and fail at the command that broke fixture setup."""
    result = subprocess.run([GIT, *args], cwd=cwd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise AssertionError(f"scratch git failed: argv={args!r}; rc={result.returncode}; stdout={result.stdout!r}; stderr={result.stderr!r}")
    return result


def _test_resources(test: unittest.TestCase) -> tuple[TestRunContext, ExitStack]:
    context = getattr(test, "_reconcile_test_context", None)
    resources = getattr(test, "_reconcile_test_resources", None)
    if context is not None and resources is not None:
        return context, resources
    context = resolve_test_context(REPO_ROOT)
    if context.outer:
        test.addCleanup(cleanup_test_context, context)
    resources = ExitStack()
    test.addCleanup(resources.close)
    test._reconcile_test_context = context
    test._reconcile_test_resources = resources
    return context, resources


def _owned_test_directory(test: unittest.TestCase, category: str, prefix: str) -> Path:
    context, resources = _test_resources(test)
    directory = allocate_test_component(context, category, prefix)
    resources.callback(cleanup_test_component, context, directory)
    return directory


def _init_scratch_repo(test: unittest.TestCase, prefix: str, *, branch: str | None = None) -> str:
    """Create, configure, and commit one auto-cleaned scratch repository, optionally adding a branch."""
    repo = _owned_test_directory(test, "repositories", prefix)
    _git_checked("init", "-q", "-b", "main", os.fspath(repo))
    for key, value in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git_checked("-C", os.fspath(repo), "config", key, value)
    Path(repo, "a.txt").write_text("one\n", encoding="utf-8")
    _git_checked("-C", os.fspath(repo), "add", "-A")
    _git_checked("-C", os.fspath(repo), "commit", "-qm", "init")
    if branch:
        _git_checked("-C", os.fspath(repo), "branch", branch)
    return os.fspath(repo)


def _clone_bare_hub(test: unittest.TestCase, repo: str, prefix: str) -> str:
    container = _owned_test_directory(test, "repositories", prefix)
    hub = container / "hub.git"
    _git_checked("clone", "--bare", "-q", repo, os.fspath(hub))
    return os.fspath(hub)


def _missing_bare_hub(test: unittest.TestCase, prefix: str) -> str:
    container = _owned_test_directory(test, "repositories", prefix)
    return os.fspath(container / "no-such-bare")

# --- a fleet.db-only fake store: an in-memory coord ledger + remote_dispatches over the REAL reducers

class FakeStore:
    """A minimal FleetStore stand-in for reconcile.py: records appended coord_events in a list and reads
    them back so the real reducers / coordination.current_leases run over them. NO DB, NO network, NO
    kaizen.db. ``append_coord_event`` validates (kind x marker) against the registry so a bad pair fails
    here exactly as in the store. ``pull_and_reduce`` is a monkeypatchable no-op (an injected raiser
    simulates an unreachable hub). NO ``_read_all`` -> reconcile's sweep must work off reduced state
    alone (the structural kaizen.db-free proof)."""

    def __init__(self, node_id: str = "nSurvivor0001", *, synced: bool = False) -> None:
        self._node_id = node_id
        self._events: list[dict] = []
        self._seq = 0
        self.hub_attached = synced
        # A minimal in-memory model of fleet.db's remote_dispatches (SHARED/synced coordination state --
        # NOT kaizen.db). dispatch_remote.cancel_dispatch reads/updates this row; the kaizen.db boundary
        # is about a DEAD NODE's agent_runs (a DIFFERENT, un-synced DB), never this fleet.db table.
        self._dispatch_rows: dict[str, dict] = {}
        self.reads: list[str] = []  # every _read_all SQL, so a test can assert no kaizen.db table is touched

    @property
    def node_id(self) -> str:
        return self._node_id

    def pull_and_reduce(self, limit=None):  # noqa: ANN001, ARG002 -- monkeypatched per test
        return {"status": "OK", "pull": {"synced": self.hub_attached}}

    # --- minimal fleet.db remote_dispatches shim (only what dispatch_remote needs) ----------------
    def _read_all(self, sql, params=()):  # noqa: ANN001
        self.reads.append(sql)
        if "FROM remote_dispatches WHERE id" in sql:
            row = self._dispatch_rows.get(params[0])
            if row is None:
                return []
            return [(row["id"], row["created_at"], row["target_node_id"], row["required_leases_json"], row["status"], row["payload_json"])]
        if "FROM nodes" in sql:
            # No nodes table in this fleet.db-only fake -> the sweep falls back to the reduced heartbeat.
            return []
        raise AssertionError(f"unexpected _read_all: {sql}")

    def _write(self, operation):  # noqa: ANN001
        """Minimal fleet write shim supporting the dispatch-cancellation status update used by reconciliation."""
        class _Conn:
            def __init__(self, outer):
                self.outer = outer

            def execute(self, sql, params=()):  # noqa: ANN001
                if sql.startswith("UPDATE remote_dispatches SET status"):
                    self.outer._dispatch_rows[params[1]]["status"] = params[0]
                    return self
                raise AssertionError(f"unexpected _write execute: {sql}")

        return operation(_Conn(self))

    def seed_dispatch(self, dispatch_id: str, *, target_node: str, scope_key: str, status: str = "requested") -> None:
        """Seed a fleet.db remote_dispatches row + its dispatch/requested coord_event so a non-terminal
        dispatch targeting a (soon-stale) node exists for the sweep to cancel."""
        self._dispatch_rows[dispatch_id] = {
            "id": dispatch_id, "created_at": _OLD, "target_node_id": target_node,
            "required_leases_json": json.dumps([scope_key]), "status": status,
            "payload_json": json.dumps({"task": "t", "scope_key": scope_key}),
        }
        self.inject("dispatch", "requested", node_id=self._node_id, scope_key=scope_key,
                    payload={"dispatch_id": dispatch_id, "target_node": target_node}, created_at=_OLD)

    def append_coord_event(self, event_kind, marker, *, summary, scope_key=None, epoch=None, payload=None, project_id=None, source_event_id=None):  # noqa: ANN001
        from kaizen_components.schemas.registry import COORD_EVENT_KIND_MARKERS

        assert event_kind in COORD_EVENT_KIND_MARKERS and marker in COORD_EVENT_KIND_MARKERS[event_kind], (
            f"unregistered coord pair ({event_kind}, {marker})"
        )
        self._seq += 1
        eid = f"ce_{self._seq:04d}_{self._node_id[-6:]}"
        created = _event_time(self._seq)
        row = {
            "id": eid, "created_at": created, "node_id": self._node_id, "project_id": project_id,
            "event_kind": event_kind, "marker": marker, "scope_key": scope_key, "epoch": epoch,
            "payload": payload if isinstance(payload, dict) else None,
        }
        self._events.append(row)
        return {"status": "OK", "id": eid, "event_kind": event_kind, "marker": marker}

    def coord_events(self) -> list[dict]:
        return list(self._events)

    # --- test injection helpers (bypass the append clock so timestamps are controllable) ---------
    def inject(self, event_kind, marker, *, scope_key=None, epoch=None, payload=None, node_id=None, created_at=None):  # noqa: ANN001
        """Append a raw event with a caller-chosen node_id/created_at (to seed ANOTHER node's events or a
        specific heartbeat age) -- straight into the list, no validation clock."""
        self._seq += 1
        eid = f"inj_{self._seq:04d}"
        row = {
            "id": eid, "created_at": created_at or _event_time(self._seq),
            "node_id": node_id or self._node_id, "project_id": None,
            "event_kind": event_kind, "marker": marker, "scope_key": scope_key, "epoch": epoch,
            "payload": payload if isinstance(payload, dict) else None,
        }
        self._events.append(row)
        return eid

    def events_of(self, kind, marker=None):
        return [e for e in self._events if e["event_kind"] == kind and (marker is None or e["marker"] == marker)]

def _iso_sentinel(node_id: str) -> str:
    return f"iso:{node_id[-6:]}"

def _heartbeat_at(store: FakeStore, node_id: str, ts: str) -> None:
    """Seed a node registration + a heartbeat/point at ``ts`` for ``node_id`` so reduce_nodes gives it a
    last_heartbeat (and it is not 'unknown')."""
    store.inject("node", "registered", node_id=node_id, payload={"role": "worker", "tailnet_name": "n"}, created_at="2026-07-09T00:00:00+00:00")
    store.inject("heartbeat", "point", node_id=node_id, payload={"ts": ts}, created_at=ts)

def _grant_to(store: FakeStore, scope_key: str, holder: str, *, grantor: str, epoch: int = 1, seq: int = 1) -> None:
    """Seed a coordinator/granted (so ``grantor`` is the coordinator at ``epoch``) + a lease/granted so
    ``holder`` is the reduced active holder of ``scope_key`` (no expiry: a far-future expires_at)."""
    store.inject("coordinator", "granted", node_id=grantor, epoch=epoch, payload={"mode": "roaming"})
    store.inject(
        "lease", "granted", node_id=grantor, scope_key=scope_key, epoch=epoch,
        payload={"grant_seq": seq, "holder": holder, "mode": "authoritative", "ttl_s": 900, "expires_at": "2099-01-01T00:00:00+00:00"},
    )

def _iso_hold(store: FakeStore, scope_key: str, *, epoch: int = 5) -> None:
    """Seed THIS node's iso claim + iso lease on ``scope_key`` (both carry this node's iso_sentinel)."""
    sentinel = _iso_sentinel(store.node_id)
    store.inject("coordinator", "granted", node_id=store.node_id, epoch=epoch, payload={"mode": "roaming", "iso": True, "iso_sentinel": sentinel})
    store.inject(
        "lease", "granted", node_id=store.node_id, scope_key=scope_key, epoch=epoch,
        payload={"grant_seq": 1, "holder": store.node_id, "mode": "advisory", "ttl_s": 900, "expires_at": "2099-01-01T00:00:00+00:00", "iso": True, "iso_sentinel": sentinel},
    )

# --- iso naming + scope discovery ----------------------------------------------------------------

# --- offline_status ------------------------------------------------------------------------------

# --- reconcile: pull-failure truthful stop -------------------------------------------------------

# --- reconcile: AUTO-ADOPT (no overlap) ----------------------------------------------------------

# --- reconcile: OVERLAP -> DENIED_ISO_CONFLICT (surface, never merge) ----------------------------

# --- reconcile: PUBLISH (policy-gated) -----------------------------------------------------------

# --- sweep: stale node reclamation ---------------------------------------------------------------

# --- sweep over a REAL scratch FleetStore (nodes-table last_heartbeat leg) ------------------------

class _StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _owned_test_directory(self, "databases", "reconcile-store-")

    def store(self, node_id: str, *, db_path: Path | None = None) -> FleetStore:
        s = FleetStore(db_path=db_path or (self.root / "fleet.db"), node={"node_id": node_id, "created_at": "2026-01-01T00:00:00+00:00"})
        _test_resources(self)[1].callback(s.close)
        # This fixture owns only scratch fleet.db; watermark integration has separate isolated tests.
        s._record_watermark = lambda _project_id, _epoch: None  # type: ignore[method-assign]
        return s

# --- D9 via the real CLI (op-coverage sees D9) ---------------------------------------------------

_ACTIVE = {"KAIZEN_DIST_MODE": "active"}
_OBSERVE = {"KAIZEN_DIST_MODE": "observe"}

# --- supervisor loopback (scratch plane subprocess) ----------------------------------------------

_SUP_PREAMBLE = r"""
import json, os
from contextlib import ExitStack
from pathlib import Path
from kaizen_components import db
from kaizen_components.orchestration.supervisor import Supervisor as SupervisorType
from kaizen_components.denials import KaizenDenied

resources = ExitStack()

def Supervisor(*args, **kwargs):
    root = Path(os.environ['KAIZEN_REPO_ROOT'])
    kwargs.setdefault('repo_root', root)
    kwargs.setdefault('workspace_root', root)
    supervisor = SupervisorType(*args, **kwargs)
    resources.callback(supervisor.shutdown)
    return supervisor

out = None
try:
    exec(BODY)
except KaizenDenied as e:
    out = {"_denied": e.code, "_exit": e.exit_code}
finally:
    resources.close()
print("RESULT " + json.dumps(out))
"""

class _SupSubprocess(unittest.TestCase):
    """Drives a REAL in-process Supervisor pinned to a fresh scratch KAIZEN_REPO_ROOT in a subprocess
    (test_remote_dispatch convention). Distribution is on so the daemon holds a fleet.db handle."""

    def setUp(self) -> None:
        self.root = _owned_test_directory(self, "databases", "reconcile-supervisor-")
        self.assertEqual(kaizen(self.root, "K1")[0], 0)

    def drive(self, body: str, *, env: dict | None = None) -> dict:
        script = "BODY = " + repr(body) + "\n" + _SUP_PREAMBLE
        context = _test_resources(self)[0]
        full_env = test_child_environment(context, base=os.environ)
        full_env["KAIZEN_REPO_ROOT"] = str(self.root)
        full_env["KAIZEN_DIST_MODE"] = "observe"
        if env:
            full_env.update(env)
        proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=str(REPO_ROOT), env=full_env)
        self.assertEqual(
            proc.returncode,
            0,
            f"scratch supervisor exited {proc.returncode}; stdout={proc.stdout!r}; stderr={proc.stderr!r}",
        )
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                return json.loads(line[len("RESULT "):])
        self.fail(f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

__all__ = tuple(name for name in globals() if not name.startswith('__'))
