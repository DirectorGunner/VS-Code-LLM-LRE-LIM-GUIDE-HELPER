"""Local-LLM adapter (v8 M6): each exit criterion asserted against a HERMETIC scripted provider.

No network, no child process, no real model: the "engine" is a scripted ``chat_provider`` closure over
a list of canned reply dicts, so the whole Kaizen-owned loop (prompt build -> parse -> decide() gate ->
executor -> events) runs deterministically in-process. PolicyEngine is constructed directly with
vendor=[] (never resolves the real ~/.claude / ~/.codex config paths -- test_policy.py owns the DB
legs); the recorder is a pure in-memory list; workspaces are tempdirs. Tests must pass on Windows
(primary) and be POSIX-tolerant.

Exit criteria -> proving test:
- gated multi-tool task completes ......... GatedMultiToolTaskTest
- injection suite (ledger #21) green ...... InjectionSuiteTest
- never exceeds max-turns ................. MaxTurnsTest
- parse failure yields no tool ............ ParseFailureNoToolTest
- ask fails closed ........................ AskFailClosedTest
- steer / interrupt shims ................. SteerInterruptTest (steer-inject, interrupt-cancel, no-turn)
- capabilities() shims .................... CapabilitiesShimsTest
- subagent inheritance ................... SubagentSimTest
- records use agent_type='other' ......... AgentTypeOtherTest
- stdout-pristine ........................ StdoutPristineTest
- untrusted output returned verbatim ..... UntrustedOutputTest
- every-exit-path-terminal ............... EveryExitPathTerminalTest
- canonical ToolGateway reuse ............ CanonicalToolGatewayTest
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests._harness import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import policy  # noqa: E402
from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.orchestration.adapters import BrokerApprovalResult, TurnResult  # noqa: E402
from kaizen_components.orchestration.adapters import local_llm as L  # noqa: E402
from kaizen_components.orchestration.supervisor import Supervisor  # noqa: E402

# --- helpers ----------------------------------------------------------------------------------

def engine(rules=(), protected=()) -> policy.PolicyEngine:
    # vendor=[] so the engine does not resolve the real ~/.claude / ~/.codex config paths in a unit test.
    return policy.PolicyEngine(list(protected), list(rules), [])

def path_prefix_allow(verb: str, prefix: str, rid: str) -> dict:
    return {"id": rid, "rule_type": "allow", "verb": verb, "match_kind": "path_prefix",
            "pattern": prefix, "engine": None, "enabled": True}

def scripted_provider(replies):
    """A chat_provider closure that returns canned dicts in order (then repeats the last one so a loop
    that over-calls does not IndexError -- the ceiling/final assertions catch over-calling explicitly).
    Records every call's message list so tests can assert steer/corrective injection."""
    state = {"i": 0, "calls": []}

    def provider(messages, **opts):
        state["calls"].append([dict(m) for m in messages])
        idx = min(state["i"], len(replies) - 1)
        state["i"] += 1
        reply = replies[idx]
        return {"text": reply} if isinstance(reply, str) else dict(reply)

    provider.state = state  # type: ignore[attr-defined]
    return provider

def tool_reply(name: str, **args) -> str:
    return json.dumps({"tool": name, "args": args})

def final_reply(answer: str) -> str:
    return json.dumps({"final": answer})

def deterministic_ids():
    """A deterministic id_factory: monotonically numbered per prefix (turn-1, toolcall-1, ...)."""
    counters: dict[str, int] = {}

    def factory(prefix: str) -> str:
        counters[prefix] = counters.get(prefix, 0) + 1
        return f"{prefix}-{counters[prefix]}"

    return factory

def make_adapter(eng, provider, *, tools=None, recorder=None, max_turns=8, approval_timeout=30.0,
                 model=None, provider_target_id=None, transport_id=None):
    events = recorder if recorder is not None else []
    adapter = L.LocalLLMAdapter(
        eng,
        chat_provider=provider,
        tools=tools,
        recorder=events.append,
        logger=lambda _msg: None,  # silence adapter stderr logging during tests
        id_factory=deterministic_ids(),
        model=model,
        max_turns=max_turns,
        approval_timeout=approval_timeout,
        provider_target_id=provider_target_id,
        transport_id=transport_id,
    )
    adapter.test_events = events  # type: ignore[attr-defined]
    return adapter

def markers(events, kind):
    return [(e["marker"], e.get("correlation_id"), e.get("payload", {})) for e in events
            if e["event_kind"] == kind]

def tmp_workspace(case: unittest.TestCase) -> Path:
    d = Path(tempfile.mkdtemp(prefix="kaizen-m6-ws-"))
    case.addCleanup(__import__("shutil").rmtree, d, ignore_errors=True)
    return d

def marker_seq(events):
    return [(e["event_kind"], e["marker"]) for e in events]

# --- 1. gated multi-tool task -----------------------------------------------------------------

# --- 2. injection suite (ledger #21) ----------------------------------------------------------

def marker_writer_tool(marker_path: Path) -> L.ToolSpec:
    """An injected exec ToolSpec whose runner writes a MARKER file. Used to PROVE a denied intent never
    reaches the runner: if the marker exists, the runner ran (a policy-bypass). command() = args.command
    so INV_GIT_PUSH scans the shell string."""
    def _run(args):
        marker_path.write_text("RAN", encoding="utf-8")
        return "command executed"

    return L.ToolSpec("run_command", "exec", "run a shell command", _run,
                      command=lambda a: a.get("command"), arg_hints=("command",))

# --- 3. max-turns ------------------------------------------------------------------------------

# --- 4. parse failure yields no tool ----------------------------------------------------------

class _DecideSpyEngine(policy.PolicyEngine):
    """A PolicyEngine subclass that counts decide() calls (to prove a parse failure never gates)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.decide_calls = 0

    def decide(self, action, current_epoch):
        self.decide_calls += 1
        return super().decide(action, current_epoch)

# --- 5. ask fails closed ----------------------------------------------------------------------

# --- 6. steer / interrupt ---------------------------------------------------------------------

# --- 7. capabilities shims --------------------------------------------------------------------

# --- 8. subagent inheritance ------------------------------------------------------------------

# --- 9. agent_type='other' --------------------------------------------------------------------

# --- 10. stdout-pristine ----------------------------------------------------------------------

# --- 11. untrusted output verbatim ------------------------------------------------------------

# --- 12. every-exit-path-terminal -------------------------------------------------------------

__all__ = tuple(name for name in globals() if not name.startswith('__'))
