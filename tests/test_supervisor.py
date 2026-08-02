"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._supervisor_support import (
    _DrivenSubprocess,
    unittest,
)
from tests.supervisor_cases.capability_boot import (
    ProgressiveCapabilityBootTestPart1,
)
from tests.supervisor_cases.snapshot import (
    CapabilitySnapshotTestPart1,
)
from tests.supervisor_cases.claude_failures import (
    ProgressiveCapabilityBootTestPart2,
)
from tests.supervisor_cases.registry_concurrency import (
    OwnershipRegistryAtomicityTestPart1,
)
from tests.supervisor_cases.journal_limit import (
    OwnershipRegistryAtomicityTestPart2,
)
from tests.supervisor_cases.engine_registration import (
    EngineRegistrationTestPart1,
    LocalPlatformBackendTestPart1,
)
from tests.supervisor_cases.keepalive import (
    OnDemandEngineKeepaliveRegistryTestPart1,
    OnDemandEngineParentWatchTestPart1,
    OnDemandEngineShutdownHardExitTestPart1,
    OnDemandEngineSupervisorKeepaliveTestPart1,
)
from tests.supervisor_cases.ownership_registry import (
    BoundedResponseProducerTestPart1,
    ConfiguredMasterLifecycleTestPart1,
    CrashSweepTestPart1,
    DrivenShutdownRecoveryTestPart1,
    OwnershipRegistryAtomicityTestPart3,
)
from tests.supervisor_cases.progress_feed import (
    ProgressiveCapabilityBootTestPart3,
    StatusFeedRingTestPart1,
)
from tests.supervisor_cases.session_cli import (
    AuditOutputModeTestPart1,
    ClaudeContinuationAuthorityTestPart1,
    DrivenIdleOrphanSweepTestPart1,
    SessionCliHelpTestPart1,
)
from tests.supervisor_cases.instance_auth import (
    Cp1252RegressionTestPart1,
    EnvCompositionTestPart1,
    LoopbackAuthTestPart1,
    SingleInstanceTestPart1,
    StatusClientTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class OwnershipRegistryAtomicityTest(OwnershipRegistryAtomicityTestPart1, OwnershipRegistryAtomicityTestPart2, OwnershipRegistryAtomicityTestPart3, unittest.TestCase):
    'Atomic registry RMW, writer-claim lifecycle, and exact crash-recovery invariants.'
class BoundedResponseProducerTest(BoundedResponseProducerTestPart1, unittest.TestCase):
    'Events responses preserve gapless cursors while respecting the loopback line-byte ceiling.'
class DrivenShutdownRecoveryTest(DrivenShutdownRecoveryTestPart1, unittest.TestCase):
    'Unproved driven termination remains owned and visible until a later retry proves cleanup.'
class CrashSweepTest(CrashSweepTestPart1, unittest.TestCase):
    'Exit criterion (1): crash/restart => truthful finalize. Open a T5 run recording a\n    fake dead pid+nonce, boot the sweep, assert T8 canceled with dangling spans closed.'
class ConfiguredMasterLifecycleTest(ConfiguredMasterLifecycleTestPart1, _DrivenSubprocess):
    'A configured-master conversation echoes its bound workspace and releases both root handles.'
class SingleInstanceTest(SingleInstanceTestPart1, unittest.TestCase):
    'Exit criterion (3): a second `daemon run` refuses via pidfile+nonce while the\n    first is live. Simulated by writing a pidfile naming THIS live process, then booting.'
class StatusClientTest(StatusClientTestPart1, unittest.TestCase):
    pass
class Cp1252RegressionTest(Cp1252RegressionTestPart1, unittest.TestCase):
    'Exit criterion (4) / GOTCHA g_20260708084954: a non-ASCII --json emit under a\n    forced cp1252 stdout must exit 0 with clean JSON. Drive kaizen.py in a subprocess\n    with PYTHONIOENCODING=cp1252 and push a non-ASCII payload through a T6 event.'
class EnvCompositionTest(EnvCompositionTestPart1, unittest.TestCase):
    'Exit criterion (5): the supervisor spawns a child that echoes its env; ANTHROPIC_*\n    absent even when set in the parent, and PYTHONUTF8=1 present.'
class LoopbackAuthTest(LoopbackAuthTestPart1, unittest.TestCase):
    'Exit criterion (6): wrong/missing token rejected on the loopback channel.'
class ProgressiveCapabilityBootTest(ProgressiveCapabilityBootTestPart1, ProgressiveCapabilityBootTestPart2, ProgressiveCapabilityBootTestPart3, unittest.TestCase):
    'Local-first boot and explicit vendor discovery remain responsive and fail closed.'
class StatusFeedRingTest(StatusFeedRingTestPart1, unittest.TestCase):
    'UIX-035 status feed: the bounded progress ring, seq monotonicity, the status_payload since-filter,\n    the snapshot-write bracket, and the deterministic driven-turn scope brackets.'
class CapabilitySnapshotTest(CapabilitySnapshotTestPart1, unittest.TestCase):
    'ARC-039/040/041 capability snapshot write path, instant snapshot serving, background diff/TTL,\n    concurrent probing, and the phantom-run surface marker.'
class LocalPlatformBackendTest(LocalPlatformBackendTestPart1, unittest.TestCase):
    'Hermetic catalog, immutable binding, and public wire coverage for both local platforms.'
class EngineRegistrationTest(EngineRegistrationTestPart1, unittest.TestCase):
    "M8 (§D deferral insurance): the UI's engine selector enumerates lanes from ADAPTER REGISTRATION.\n    The list is DISCOVERED from orchestration/adapters, and the claude lane is absent until M-CLAUDE\n    actually lands an adapter (the UI greys it out)."
class SessionCliHelpTest(SessionCliHelpTestPart1, unittest.TestCase):
    pass
class DrivenIdleOrphanSweepTest(DrivenIdleOrphanSweepTestPart1, _DrivenSubprocess):
    (
        'Sweep truthfulness + conversation continuation (owner decision 2026-07-10): a driven leg whose\n'
        '    daemon dies is force-finalized to EXACTLY ONE canceled T8 and stays replayable read-only -- but the\n'
        '    CONVERSATION is a durable asset: session/turn on the orphaned LATEST leg rehydrates a NEW linked T5\n'
        '    under the same open C1, seeded from durable chat events and deciding from the ORIGINAL stored\n'
        '    snapshot. Closed/killed conversations stay terminal (the resume marker gates on the sweep summary).'
    )
class ClaudeContinuationAuthorityTest(ClaudeContinuationAuthorityTestPart1, unittest.TestCase):
    pass
class AuditOutputModeTest(AuditOutputModeTestPart1, unittest.TestCase):
    pass
class OnDemandEngineKeepaliveRegistryTest(OnDemandEngineKeepaliveRegistryTestPart1, unittest.TestCase):
    'P1R keepalive registry + exit-rule logic (D21): refcount, linger, same-window replacement.\n\n    These exercise the exact ``KeepaliveRegistry``/``EngineExitPolicy`` code the loopback serve loop and the\n    parent-watch heartbeat consume, using injected closers and a fake monotonic clock so the 15s linger,\n    refcount transitions, and same-window replacement are deterministic and hermetic (no process, no socket,\n    no DB, no wall-clock wait).\n    '
class OnDemandEngineSupervisorKeepaliveTest(OnDemandEngineSupervisorKeepaliveTestPart1, unittest.TestCase):
    (
        "P1R keepalive wired through a real Supervisor's serve-loop callbacks + owner provenance (D21).\n\n"
        "    Uses the supervisor's own ``_keepalive_register``/``_keepalive_deregister``/``_handle_engine_keepalive``\n"
        "    (the exact callables the loopback serve loop invokes) with an injected closer, so the registry,\n"
        "    same-window replacement, and reply shape are proven against real supervisor state without a live socket\n"
        "    (Windows named-pipe client timing is out of scope here; the transport wiring is proven elsewhere).\n"
        "    "
    )
class OnDemandEngineParentWatchTest(OnDemandEngineParentWatchTestPart1, unittest.TestCase):
    'P1R parent-watch subprocess contract (D21): stdin-EOF quiesce + owner provenance + no-self-exit.\n\n    Every subprocess spawn has a bounded timeout (never unbounded per the doc-example GOTCHA). The daemon\n    boots on a fresh isolated data plane, so no network, vendor, or shared state is touched.\n    '
class OnDemandEngineShutdownHardExitTest(OnDemandEngineShutdownHardExitTestPart1, unittest.TestCase):
    (
        'fix daemon-lifecycle: a stuck graceful shutdown must be escaped by the bounded hard-exit watchdog.\n\n'
        '    ``_shutdown_with_hard_exit_fallback`` runs graceful ``shutdown`` under a daemon watchdog thread that\n'
        '    ``os._exit(0)``s if teardown does not complete within the budget. Because ``os._exit`` kills the whole\n'
        '    interpreter, the wedged case is exercised in a SUBPROCESS with a tiny budget and a shutdown patched to\n'
        '    block forever; the clean case is verified in-process (the watchdog must NEVER fire on a fast shutdown).\n'
        '    '
    )




if __name__ == "__main__":
    unittest.main()
