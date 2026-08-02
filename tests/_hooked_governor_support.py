"""Hooked governor + hook shim + hooks installer (v8 M-CLAUDE / M5b): each contract asserted hermetically.

NO real ``claude`` is invoked and NO network egress happens. The governor decision logic
(``orchestration.hooked``) is driven with an in-process :class:`policy.PolicyEngine` (no DB -- test_policy.py
owns the DB legs) and synthetic hook payloads shaped exactly as the recorded payload probe. The shim
(``kaizen_components/orchestration/claude_hook_shim.py``) is run as a REAL subprocess with NO daemon up, proving it
fails CLOSED itself when the provider hook executable is missing or errors. The installer is exercised through a real :class:`Supervisor` against a
throwaway git repo, proving idempotent validate-and-skip-warm + the git-tracked refusal.

Contract -> proving test:
- PreToolUse allow/deny/ask mapping ....... PreToolUseMappingTest
- strict fail-closed on unreachable ....... FailClosedModeTest
- observe pass-through .................... FailClosedModeTest
- UserPromptSubmit @-ref block ............ UserPromptSubmitGuardTest
- shim fail-closed (real subprocess) ...... ShimFailClosedTest
- lifecycle shim rejects unrecorded delivery .. ShimFailClosedTest
- installer idempotent + tracked-refuse ... HooksInstallerTest
- registry disjointness (both directions) . RegistryDisjointnessTest
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests._harness import REPO_ROOT
from tests._fixture_isolation import inherited_test_root

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.orchestration import claude_hook_shim, hooked, policy  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    allocate_test_component,
    cleanup_test_component,
    resolve_test_context,
)

SHIM = str(REPO_ROOT / "kaizen_components" / "orchestration" / "claude_hook_shim.py")

# --- helpers ----------------------------------------------------------------------------------

def engine(protected=(), rules=()) -> policy.PolicyEngine:
    # vendor=[] so no real ~/.claude / ~/.codex path is resolved in a unit test.
    return policy.PolicyEngine(list(protected), list(rules), [])

def decide_via(eng: policy.PolicyEngine, epoch: int = 0):
    return lambda action: eng.decide(action, current_epoch=epoch)

def pretool_payload(tool_name: str, tool_input: dict, *, cwd: str = "C:/w", tid: str = "t1") -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "session_id": "sess-1",
        "tool_use_id": tid,
        "permission_mode": "default",
        "transcript_path": "C:/w/.transcript.jsonl",
        "cwd": cwd,
    }

def prompt_payload(prompt: str, *, cwd: str = "C:/w") -> dict:
    return {
        "hook_event_name": "UserPromptSubmit",
        "prompt": prompt,
        "session_id": "sess-1",
        "permission_mode": "default",
        "transcript_path": "C:/w/.transcript.jsonl",
        "cwd": cwd,
    }

# The shipped path is shim -> daemon _hooks_decide -> output renderers. These in-process runners are
# test-only composition helpers for the pure action/guard primitives; they intentionally do not ship.
class _TestDaemonUnreachable(Exception):
    pass

def _test_unreachable(event: str, *, strict: bool, reason: str):
    return hooked.fail_closed_output(event, reason=reason) if strict else hooked.passthrough_output(event)

def _test_run_pretooluse(payload, *, mode, decide_fn, engine_name="claude", epoch=0):
    strict = mode == hooked.MODE_STRICT
    action = hooked.action_from_pretooluse(payload, engine=engine_name, epoch=epoch)
    try:
        decision = decide_fn(action)
    except _TestDaemonUnreachable:
        return _test_unreachable(hooked.PRE_TOOL_USE, strict=strict, reason="policy daemon unreachable")
    except Exception as error:  # noqa: BLE001 -- test composition mirrors the shim's fail policy
        return _test_unreachable(hooked.PRE_TOOL_USE, strict=strict, reason=type(error).__name__)
    return hooked.pretooluse_output(decision, strict=strict)

def _test_run_userpromptsubmit(payload, *, mode, engine=None, engine_fn=None):
    strict = mode == hooked.MODE_STRICT
    try:
        resolved = engine if engine is not None else (engine_fn() if engine_fn is not None else None)
    except _TestDaemonUnreachable:
        return _test_unreachable(hooked.USER_PROMPT_SUBMIT, strict=strict, reason="policy daemon unreachable")
    except Exception as error:  # noqa: BLE001 -- test composition mirrors the shim's fail policy
        return _test_unreachable(hooked.USER_PROMPT_SUBMIT, strict=strict, reason=type(error).__name__)
    if resolved is None:
        return _test_unreachable(hooked.USER_PROMPT_SUBMIT, strict=strict, reason="no policy engine")
    block, reason = hooked.guard_prompt(
        str(payload.get("prompt") or ""), engine=resolved, cwd=str(payload.get("cwd") or "") or None,
    )
    return hooked.userpromptsubmit_output(block=block, reason=reason, strict=strict)

# Preserve existing test call sites while keeping the production module free of test-only runners.
hooked.DaemonUnreachable = _TestDaemonUnreachable
hooked.run_pretooluse = _test_run_pretooluse
hooked.run_userpromptsubmit = _test_run_userpromptsubmit

# --- PreToolUse allow/deny/ask ----------------------------------------------------------------

# --- strict fail-closed / observe pass-through ------------------------------------------------

# --- UserPromptSubmit @-ref guard -------------------------------------------------------------

# --- shim fail-closed (real subprocess, no daemon) --------------------------------------------

# --- relocation safety (in-process, no Git or daemon) -----------------------------------------

# --- installer (real Supervisor against a throwaway git repo) ---------------------------------

# --- registry disjointness (both directions) --------------------------------------------------

# --- _hooks_decide ledger recording (real DB via isolated subprocess) -------------------------
# The Supervisor writes the REAL ledger through the frozen-at-import db.DB_PATH, so these tests drive it
# in a SUBPROCESS with KAIZEN_REPO_ROOT pinned to a throwaway root (the established test_supervisor.py
# idiom) -- the project's AI/db is never touched. The driver constructs a bare Supervisor (no boot: no
# single-instance claim / loopback), injects an in-process PolicyEngine, runs the caller's BODY (which
# calls _hooks_decide and sets `out`), then appends ledger counts so every test asserts on them.

_RECORDER_PREAMBLE = (
    "import json\n"
    "from pathlib import Path\n"
    "from kaizen_components import db\n"
    "from kaizen_components.orchestration import policy\n"
    "from kaizen_components.orchestration.supervisor import Supervisor\n"
    "def make_engine(protected=(), rules=()):\n"
    "    return policy.PolicyEngine(list(protected), list(rules), [])\n"
    "sup = Supervisor(repo_root=Path(ROOT))\n"
    "out = {}\n"
    "try:\n"
    "    exec(BODY)\n"
    "finally:\n"
    "    sup.shutdown()\n"
    "runs = db.fetch_all(\"SELECT id, agent_type, surface FROM agent_runs\")\n"
    "hook_pts = db.fetch_all(\n"
    "    \"SELECT agent_run_id, code, correlation_id FROM agent_events \"\n"
    "    \"WHERE event_kind = 'hook_event' AND marker = 'point'\")\n"
    "out['runs'] = [{'id': r[0], 'agent_type': r[1], 'surface': r[2]} for r in runs]\n"
    "out['hook_points'] = [{'run': r[0], 'code': r[1], 'corr': r[2]} for r in hook_pts]\n"
    "print('RESULT ' + json.dumps(out))\n"
)

def _run_recorder(root: Path, body: str) -> dict:
    """Run a recorder driver in a subprocess pinned to ``root``; return the parsed RESULT payload."""
    script = "ROOT = " + repr(str(root)) + "\nBODY = " + repr(body) + "\n" + _RECORDER_PREAMBLE
    env = dict(os.environ)
    env["KAIZEN_REPO_ROOT"] = str(root)
    proc = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=env,
        cwd=str(REPO_ROOT), timeout=120,
    )
    line = next((ln for ln in (proc.stdout or "").splitlines() if ln.startswith("RESULT ")), None)
    assert line is not None, f"no RESULT; stdout={proc.stdout!r} stderr={proc.stderr[-800:]!r}"
    return json.loads(line[len("RESULT "):])

def _allocate_fixture(test: unittest.TestCase, category: str) -> Path:
    """Allocate one deterministic component beneath the inherited outer test run."""
    inherited_test_root()
    context = resolve_test_context(REPO_ROOT)
    if context.outer:
        raise RuntimeError("hook fixtures require an inherited test context")
    root = allocate_test_component(context, category)
    test.addCleanup(cleanup_test_component, context, root)
    return root

__all__ = tuple(name for name in globals() if not name.startswith('__'))
