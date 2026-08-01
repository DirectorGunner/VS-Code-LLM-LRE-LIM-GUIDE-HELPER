"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._hooked_governor_support import (
    unittest,
)
from tests.hooked_governor.install_decisions import (
    HookDecisionRecordingTestPart1,
    HooksInstallerTestPart1,
    RegistryDisjointnessTestPart1,
)
from tests.hooked_governor.pre_tool_mapping import (
    FailClosedModeTestPart1,
    ObservePassiveTestPart1,
    PreToolUseMappingTestPart1,
    UserPromptSubmitGuardTestPart1,
)
from tests.hooked_governor.shim_relocation import (
    HooksRelocationTestPart1,
    ShimFailClosedTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class PreToolUseMappingTest(PreToolUseMappingTestPart1, unittest.TestCase):
    pass
class FailClosedModeTest(FailClosedModeTestPart1, unittest.TestCase):
    pass
class ObservePassiveTest(ObservePassiveTestPart1, unittest.TestCase):
    'H0 exit criterion: hooked-observe NEVER emits allow/ask/deny/block JSON to Claude. Every LIVE\n    decision is computed (decision label retained on the outcome) but rendered as an EMPTY body + exit 0.\n    On the wire an observe deny, ask, allow, and block are indistinguishable (all empty).'
class UserPromptSubmitGuardTest(UserPromptSubmitGuardTestPart1, unittest.TestCase):
    pass
class ShimFailClosedTest(ShimFailClosedTestPart1, unittest.TestCase):
    'A provider hook that errors fails OPEN, so the shim must fail-closed ITSELF. Run the shim as a real\n    subprocess with NO daemon up + an isolated repo root (so send_control returns a clean not-running\n    payload) and assert every exact-byte delivery is rejected before an unrecorded provider action.'
class HooksRelocationTest(HooksRelocationTestPart1, unittest.TestCase):
    pass
class HooksInstallerTest(HooksInstallerTestPart1, unittest.TestCase):
    "Idempotent validate-and-skip-warm + the git-tracked refusal. Drives the real Supervisor's\n    hooks/* handlers directly (in-process; no backgrounded daemon)."
class RegistryDisjointnessTest(RegistryDisjointnessTestPart1, unittest.TestCase):
    'The M5b registry delta: the newly-registered Claude/OTEL kinds must not collide with the fleet\n    COORD matrix, and the still-reserved names must remain disjoint too (test_fleet_core.py:379 keeps the\n    reserved<->coord half; this adds the live<->coord reverse the declaration mandates).'
class HookDecisionRecordingTest(HookDecisionRecordingTestPart1, unittest.TestCase):
    "_hooks_decide best-effort legacy ledger recording: one neutral Claude-hook T5 run per foreign session,\n    one hook_event 'point' per decide, run reuse across calls, and a hard guarantee that a ledger failure\n    leaves the returned decision byte-identical."




if __name__ == "__main__":
    unittest.main()
