"""Policy chokepoint (v8 M3): the default-deny decision seam every lane funnels through.

Two test surfaces (the test_agent_runs.py idiom):
- PURE unit tests construct a PolicyEngine directly (no DB) and exhaust canonicalization, the four
  code INVARIANTS, the DB-rule lattice, stale-epoch, and per-item idempotency.
- DB-BACKED tests subclass IsolatedDBTest: X1 mints protected-path rows and C1/C4 drive approvals
  through the real CLI, while the in-process policy DB functions (store_rule/load_rules/
  load_protected_paths/build_engine_from_db/record_ask/replay_pending) run in a SEPARATE process with
  KAIZEN_REPO_ROOT pinned to the isolated root -- separate-process is the suite idiom for touching the
  isolated DB in-process (turso's Windows file lock; see test_schema._direct_sql).

Exit criteria proven here map 1:1 to the M3 contract; each test's docstring/name names its criterion.
"""

from __future__ import annotations

import json
import ntpath
import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT, IsolatedDBTest

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import policy as P  # noqa: E402

# --- helpers ----------------------------------------------------------------------------------

def act(
    verb: str,
    *,
    targets: tuple[str, ...] = (),
    command: str | None = None,
    engine: str = "codex",
    epoch: int = 1,
    thread: str | None = "t1",
    session: str = "sess",
    cwd: str | None = None,
) -> P.RequestedAction:
    """Construct a RequestedAction fixture and normalize tuple-valued targets and metadata defaults."""
    raw = {"cwd": cwd} if cwd else {}
    return P.RequestedAction(P.Actor(engine, session, epoch, thread), verb, tuple(targets), command, raw)

def engine(protected=(), rules=(), vendor=None, *, mode="ask", workspace=None, designated=()) -> P.PolicyEngine:
    """Construct the EngineCapabilities fixture used by the policy matrix."""
    return P.PolicyEngine(
        list(protected), list(rules), vendor,
        permission_mode=mode, workspace_root=workspace, designated_write_roots=list(designated),
    )

def rule(rule_type, verb, match_kind, pattern, *, engine=None, enabled=True, rid=None):
    """Construct an authority-rule fixture with the supplied effect, kinds, and target constraints."""
    return {
        "id": rid or f"r_{rule_type}_{match_kind}",
        "rule_type": rule_type,
        "verb": verb,
        "match_kind": match_kind,
        "pattern": pattern,
        "engine": engine,
        "enabled": enabled,
    }

# A scratch protected prefix minted only inside tests (drive/UNC/\\?\/WSL spellings all canonicalize
# to this). NEVER a real machine path -- the contract forbids hardcoding one in tracked source.
SCRATCH_PROTECTED = "c:\\kaizen-scratch\\protected"
SCRATCH_PROTECTED_FORMS = [
    "c:\\kaizen-scratch\\protected\\secret.txt",
    "C:/Kaizen-Scratch/Protected/secret.txt",
    "\\\\?\\c:\\kaizen-scratch\\protected\\secret.txt",
    "/mnt/c/kaizen-scratch/protected/secret.txt",
]

# --- pure canonicalization matrix -------------------------------------------------------------

# --- hard-deny suite (non-removable code invariants) ------------------------------------------

# --- shipped protected floor (H2.0) -----------------------------------------------------------

# --- DB-rule lattice (pure engine, rules injected) --------------------------------------------

# --- stale epoch ------------------------------------------------------------------------------

# --- per-item gating + idempotency ------------------------------------------------------------

# --- subagent inheritance + cross-adapter chokepoint stub -------------------------------------

class FakeAdapter:
    """Cross-adapter chokepoint seam (M4/M6 fulfill this): maps a vendor-ish request dict into a
    RequestedAction, then hands it to decide(). This is the ONE place every future adapter converges;
    the mapping here is deliberately minimal (the real vendor translation lands at M4/M6)."""

    def __init__(self, eng: P.PolicyEngine, current_epoch: int) -> None:
        self.engine = eng
        self.current_epoch = current_epoch

    def to_action(self, req: dict) -> P.RequestedAction:
        actor = P.Actor(
            engine=req.get("engine", "codex"),
            session_id=req.get("session_id", "s"),
            epoch=req.get("epoch", self.current_epoch),
            thread_id=req.get("thread_id"),
        )
        return P.RequestedAction(
            actor=actor,
            verb=req["verb"],
            targets=tuple(req.get("targets", ())),
            command=req.get("command"),
            raw=req.get("raw", {}),
        )

    def gate(self, req: dict) -> P.Decision:
        return self.engine.decide(self.to_action(req), self.current_epoch)

# --- permission mode matrix (H2.1) ------------------------------------------------------------

# One canonical workspace + a designated Plan write root under it, plus paths that classify to each
# matrix cell. NEVER a real machine path (scratch-only, per the contract).
WS = "c:\\kaizen-scratch\\ws"
DESIGNATED = "c:\\kaizen-scratch\\ws\\ai\\work"

def mode_engine(mode, *, rules=(), protected=()):
    """A mode-configured engine over the scratch workspace + one designated root."""
    return engine(protected=protected, rules=rules, mode=mode, workspace=WS, designated=[DESIGNATED])

# The eight matrix cells expressed as (label -> action factory). Each classifies to exactly one cell.
def _cell_actions():
    """Return the canonical action set exercised for each engine and permission-mode matrix cell."""
    return {
        "read_in": lambda: act("file_read", targets=(WS + "\\src\\f",)),
        "read_out": lambda: act("file_read", targets=("c:\\kaizen-scratch\\elsewhere\\f",)),
        "write_designated": lambda: act("file_write", targets=(DESIGNATED + "\\out.txt",)),
        "write_workspace": lambda: act("file_write", targets=(WS + "\\src\\out.txt",)),
        "write_out": lambda: act("file_write", targets=("c:\\kaizen-scratch\\elsewhere\\out.txt",)),
        "exec": lambda: act("exec", command="ls -la"),
        "net": lambda: act("net", targets=("https://example.com",)),
        "git": lambda: act("git", targets=("status",)),
    }

# The owner-locked expected result per (mode, cell). Mirrors the plan table verbatim.
_EXPECTED = {
    "plan": {
        "read_in": "allow", "read_out": "ask", "write_designated": "allow",
        "write_workspace": "deny", "write_out": "deny", "exec": "deny", "net": "deny", "git": "deny",
    },
    "ask": {
        "read_in": "allow", "read_out": "ask", "write_designated": "ask",
        "write_workspace": "ask", "write_out": "ask", "exec": "ask", "net": "ask", "git": "ask",
    },
    "agent": {
        "read_in": "allow", "read_out": "ask", "write_designated": "allow",
        "write_workspace": "allow", "write_out": "ask", "exec": "ask", "net": "ask", "git": "ask",
    },
    "full": {
        "read_in": "allow", "read_out": "allow", "write_designated": "allow",
        "write_workspace": "allow", "write_out": "allow", "exec": "allow", "net": "allow", "git": "allow",
    },
}

# --- immutable snapshots (H2.1) ---------------------------------------------------------------

# --- DB-backed tests (IsolatedDBTest) ---------------------------------------------------------

def _run_policy_snippet(root: Path, snippet: str) -> dict:
    """Run a policy snippet in a SEPARATE process with KAIZEN_REPO_ROOT pinned to the isolated root.
    The snippet must ``print(json.dumps(result))`` on the last line. Separate-process is the suite idiom
    for touching the isolated DB in-process (turso Windows lock; cf. test_schema._direct_sql)."""
    prelude = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
        "from kaizen_components.orchestration import policy as P\n"
    )
    env = dict(os.environ)
    env["KAIZEN_REPO_ROOT"] = str(root)
    proc = subprocess.run(
        [sys.executable, "-c", prelude + snippet],
        capture_output=True, text=True, env=env, cwd=str(REPO_ROOT),
    )
    if proc.returncode != 0:
        raise AssertionError(f"policy snippet failed: {proc.stderr or proc.stdout}")
    lines = proc.stdout.strip().splitlines()
    if not lines:
        raise AssertionError(f"policy snippet produced no stdout: {proc.stderr}")
    out = lines[-1]
    return json.loads(out)

__all__ = tuple(name for name in globals() if not name.startswith('__'))
