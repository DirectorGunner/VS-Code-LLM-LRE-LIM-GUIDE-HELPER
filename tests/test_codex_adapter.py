"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._codex_adapter_support import (
    unittest,
)
from tests.codex_adapter.credential_hooks import (
    H23CapabilityProbeTestPart1,
    H23CredentialTestPart1,
    H23HookShimTestPart1,
    H23PerModeBoundaryTestPart1,
)
from tests.codex_adapter.conversation import (
    H23ApprovalFamiliesTestPart1,
    H23FailureAndProfileTestPart1,
    H23LogicalConversationTestPart1,
)
from tests.codex_adapter.side_channel_capture import (
    ProviderResultCaptureTestPart1,
    SideChannelMatrixTestPart1,
    StdoutPristineTestPart1,
    TerminalOnKillTestPart1,
    UnknownServerRequestTestPart1,
    MeasuredContainmentTestPart1,
)
from tests.codex_adapter.version_lease import (
    ApprovalInterceptionTestPart1,
    InterruptTestPart1,
    MethodSurfaceTestPart1,
    SecondControllerTestPart1,
    VersionGateTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class VersionGateTest(VersionGateTestPart1, unittest.TestCase):
    'Handshake + version floor. @0.130.0 orchestrates; @0.129.0 => observe-only and every orchestrate\n    verb refuses DENIED_CODEX_VERSION while observe APIs still work.'
class MethodSurfaceTest(MethodSurfaceTestPart1, unittest.TestCase):
    'assert_required_methods: a fixture surface with every required method passes; a missing one\n    raises CodexCapabilityError. Unit-tested against a fixture dict (never the live dump).'
class ApprovalInterceptionTest(ApprovalInterceptionTestPart1, unittest.TestCase):
    'Per-item approval interception, approve AND deny. Also: a policy deny (git push in the approval\n    params) => denied with invariant_id INV_GIT_PUSH.'
class InterruptTest(InterruptTestPart1, unittest.TestCase):
    'interrupt-hang scenario: interrupt(turn) => recorder shows the turn close_canceled AND a\n    synthesized close for the still-open child item span; adapter returns to idle (P-B 2e caveat).'
class SecondControllerTest(SecondControllerTestPart1, unittest.TestCase):
    'Second-controller lease (P-B 2c: no server-side lock; the orchestrator arbitrates). A lease file\n    naming a LIVE pid + FOREIGN nonce => resume refuses DENIED_THREAD_LEASED; a DEAD pid => reclaims.'
class SideChannelMatrixTest(SideChannelMatrixTestPart1, unittest.TestCase):
    'Side-channel deny/wrap matrix: exec_wrapped requires an explicit restrictive sandboxPolicy;\n    the fake echoes the received policy (never the user default); a git-push through exec_wrapped is\n    denied BEFORE any RPC; thread/shellCommand is unreachable (no adapter API + structural grep).'
class MeasuredContainmentTest(MeasuredContainmentTestPart1, unittest.TestCase):
    'ARC-065: capabilities() and the session-start recorder event carry the MEASURED sandbox_mode, which\n    reads unmeasured until the readiness probe runs and carries the probe result after -- never an os.name label.'
class UnknownServerRequestTest(UnknownServerRequestTestPart1, unittest.TestCase):
    'An unknown server->client request gets a safe (error) reply + a recorded event, and the reader\n    thread survives to drive the rest of the turn to completion.'
class StdoutPristineTest(StdoutPristineTestPart1, unittest.TestCase):
    "The adapter never prints to stdout: capture process stdout during a full fake turn and assert it\n    stayed empty (a future adapter hands the child's stdout straight through, §A.3)."
class TerminalOnKillTest(TerminalOnKillTestPart1, unittest.TestCase):
    'Every exit path emits a terminal event (§A.3): kill() mid-turn synthesizes close_canceled for the\n    open turn + child item spans and reaps the OWNED child.'
class ProviderResultCaptureTest(ProviderResultCaptureTestPart1, unittest.TestCase):
    pass
class H23LogicalConversationTest(H23LogicalConversationTestPart1, unittest.TestCase):
    'One app-server connection/thread survives turns; run_turn rendezvous captures final text/id.'
class H23ApprovalFamiliesTest(H23ApprovalFamiliesTestPart1, unittest.TestCase):
    'Every installed request family uses the policy callback and emits its vendor-native reply.'
class H23FailureAndProfileTest(H23FailureAndProfileTestPart1, unittest.TestCase):
    pass
class H23CredentialTest(H23CredentialTestPart1, unittest.TestCase):
    pass
class H23CapabilityProbeTest(H23CapabilityProbeTestPart1, unittest.TestCase):
    pass
class H23PerModeBoundaryTest(H23PerModeBoundaryTestPart1, unittest.TestCase):
    "The per-mode sandbox/approval-policy boundary (plan v3 PINNED Codex 2026-07-10). Asserts the EXACT\n    vendor flag values _boundary_for_mode builds, that full is refused before any spawn, and -- at the\n    integration seam -- that a driven fake turn per mode carries the mode-mapped thread sandbox +\n    approvalPolicy (the fake echoes both on thread/start; the adapter's _boundary is the sent payload)."
class H23HookShimTest(H23HookShimTestPart1, unittest.TestCase):
    pass




if __name__ == "__main__":
    unittest.main()
