"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

import unittest
from tests._session_drive_support import (
    _DrivenSubprocess,
    _LIVE,
    os,
    unittest,
)
from tests.session_drive.approval_race import (
    ApprovalWaiterRaceTestPart1,
    ConfiguredWorkspaceContinuationTestPart1,
    LegacyContinuationTestPart1,
    ProfileSwitchContinuationTestPart1,
    StartEventsFinalTestPart1,
    StructuredAdapterFailureTestPart1,
)
from tests.session_drive.continuation_rating import (
    BoundedContinuationMetadataTestPart1,
    SessionListCostTestPart1,
    SessionRatingTestPart1,
)
from tests.session_drive.decision_race import (
    AskTimeoutTestPart1,
    DenyTestPart1,
    F5AcceptanceClearRaceTestPart1,
    F5StreamInterruptTestPart1,
    InterruptTestPart1,
    SteerTestPart1,
)
from tests.session_drive.shutdown_turn import (
    ApprovalBrokerBindingProofTestPart1,
    ArgValidationTestPart1,
    CursorPaginationTestPart1,
    EngineGateTestPart1,
    KillTestPart1,
    LongPollDeliveryTestPart1,
    LongPollTimeoutTestPart1,
    LoopbackTokenTestPart1,
    MutationInterceptionProofTestPart1,
    ShutdownOpenTurnTestPart1,
    StartupFailureCompensationTestPart1,
    WorkspaceBindingTestPart1,
)
from tests.session_drive.live_smoke import (
    LiveDrivenSmokeTestPart1,
)
from tests.session_drive.platform_profile import (
    EngineAliasTestPart1,
    FullOptInTestPart1,
    LocalPlatformProfileValidationTestPart1,
    LocalPlatformSessionListProjectionTestPart1,
    ModelConflictTestPart1,
    ProfileHashDiffersTestPart1,
    ProfileUnknownFieldTestPart1,
    ProfileUnsupportedTestPart1,
)
from tests.session_drive.multi_turn import (
    ApproveBeforeParkRaceTestPart1,
    ApproveByCorrelationTestPart1,
    FreeTextApprovalTransportTestPart1,
    MultiTurnLifecycleTestPart1,
)
from tests.session_drive.cancel_isolation import (
    WriterLeaseConcurrencyTestPart1,
)
from tests.session_drive.prune_metadata import (
    SessionListMetadataTestPart1,
    SessionPruneTestPart1,
)
from tests.session_drive.shutdown_idle import (
    ApprovalRestartOrphanTestPart1,
    CapabilitiesDegradedTestPart1,
    CapabilitiesShapeTestPart1,
    DoubleApproveTestPart1,
    DrivenCanonicalGatewayTestPart1,
    DrivenDefaultToolsTestPart1,
    LocalModelCatalogValidationTestPart1,
    LocalModelRequiredTestPart1,
    ProfileStartTestPart1,
    ShutdownIdleSuccessTestPart1,
    VendorModelCatalogValidationTestPart1,
)
from tests.session_drive.writer_lease import (
    AdditiveSessionPreflightTestPart1,
    WriterLeaseConcurrencyTestPart2,
)


  # noqa: F401,F403 - preserve legacy test globals





class ApprovalWaiterRaceTest(ApprovalWaiterRaceTestPart1, unittest.TestCase):
    pass
class StructuredAdapterFailureTest(StructuredAdapterFailureTestPart1, unittest.TestCase):
    pass
class StartEventsFinalTest(StartEventsFinalTestPart1, _DrivenSubprocess):
    pass
class LegacyContinuationTest(LegacyContinuationTestPart1, _DrivenSubprocess):
    'Owner 2026-07-11: no conversation dead-ends. A LEGACY conversation (no stored snapshot -- rows\n    from before continuation shipped) still continues: the resume cuts a FRESH snapshot from current\n    policy and HEALS it onto the C1 (new profile_hash recorded), and the transcript preamble builder\n    renders the durable history for engines whose vendor context is unrecoverable.'
class ProfileSwitchContinuationTest(ProfileSwitchContinuationTestPart1, _DrivenSubprocess):
    pass
class ConfiguredWorkspaceContinuationTest(ConfiguredWorkspaceContinuationTestPart1, _DrivenSubprocess):
    pass
class BoundedContinuationMetadataTest(BoundedContinuationMetadataTestPart1, _DrivenSubprocess):
    pass
class SessionListCostTest(SessionListCostTestPart1, _DrivenSubprocess):
    pass
class SessionRatingTest(SessionRatingTestPart1, _DrivenSubprocess):
    pass
class SessionPruneTest(SessionPruneTestPart1, _DrivenSubprocess):
    pass
class SessionListMetadataTest(SessionListMetadataTestPart1, _DrivenSubprocess):
    pass
class MultiTurnLifecycleTest(MultiTurnLifecycleTestPart1, _DrivenSubprocess):
    pass
class ApproveByCorrelationTest(ApproveByCorrelationTestPart1, _DrivenSubprocess):
    pass
class ApproveBeforeParkRaceTest(ApproveBeforeParkRaceTestPart1, _DrivenSubprocess):
    pass
class FreeTextApprovalTransportTest(FreeTextApprovalTransportTestPart1, _DrivenSubprocess):
    pass
class DenyTest(DenyTestPart1, _DrivenSubprocess):
    pass
class AskTimeoutTest(AskTimeoutTestPart1, _DrivenSubprocess):
    pass
class SteerTest(SteerTestPart1, _DrivenSubprocess):
    pass
class InterruptTest(InterruptTestPart1, _DrivenSubprocess):
    pass
class F5StreamInterruptTest(F5StreamInterruptTestPart1, _DrivenSubprocess):
    'UIX-014/UIX-027/ARC-033/ARC-035: one interrupt stops the active turn promptly through the\n    REAL transport chain (OpenAICompatClient over an in-process scripted SSE socket), partial output\n    persists durably, and the run finalizes canceled -- never as a backend failure.'
class F5AcceptanceClearRaceTest(F5AcceptanceClearRaceTestPart1, _DrivenSubprocess):
    'F5 root cause 2: an interrupt accepted anywhere in the reservation-to-start_turn span cancels\n    that exact turn, and a pre-launch denial rollback settles an accepted interrupt truthfully.'
class KillTest(KillTestPart1, _DrivenSubprocess):
    pass
class CursorPaginationTest(CursorPaginationTestPart1, _DrivenSubprocess):
    pass
class LongPollDeliveryTest(LongPollDeliveryTestPart1, _DrivenSubprocess):
    pass
class LongPollTimeoutTest(LongPollTimeoutTestPart1, _DrivenSubprocess):
    pass
class EngineGateTest(EngineGateTestPart1, _DrivenSubprocess):
    pass
class WorkspaceBindingTest(WorkspaceBindingTestPart1, _DrivenSubprocess):
    pass
class ArgValidationTest(ArgValidationTestPart1, _DrivenSubprocess):
    pass
class StartupFailureCompensationTest(StartupFailureCompensationTestPart1, _DrivenSubprocess):
    pass
class MutationInterceptionProofTest(MutationInterceptionProofTestPart1, _DrivenSubprocess):
    pass
class ApprovalBrokerBindingProofTest(ApprovalBrokerBindingProofTestPart1, _DrivenSubprocess):
    pass
class LoopbackTokenTest(LoopbackTokenTestPart1, _DrivenSubprocess):
    pass
class ShutdownOpenTurnTest(ShutdownOpenTurnTestPart1, _DrivenSubprocess):
    pass
class ShutdownIdleSuccessTest(ShutdownIdleSuccessTestPart1, _DrivenSubprocess):
    'Truthful finalization: a driven conversation whose last turn completed close_ok and is sitting\n    idle at daemon shutdown finalizes success/close_ok (like an explicit session/close), so C7/history\n    read completed -- NOT the misleading canceled/failed a blanket DAEMON_SHUTDOWN produced -- while a\n    mid-turn (open-turn) run keeps the canceled path. The idle-clean leg stays resumable exactly as a\n    closed conversation does.'
class DoubleApproveTest(DoubleApproveTestPart1, _DrivenSubprocess):
    pass
class ApprovalRestartOrphanTest(ApprovalRestartOrphanTestPart1, _DrivenSubprocess):
    pass
class DrivenDefaultToolsTest(DrivenDefaultToolsTestPart1, _DrivenSubprocess):
    pass
class DrivenCanonicalGatewayTest(DrivenCanonicalGatewayTestPart1, _DrivenSubprocess):
    pass
class CapabilitiesShapeTest(CapabilitiesShapeTestPart1, _DrivenSubprocess):
    'Capability descriptors, profile support, and feature-shape contracts exposed by the driven supervisor.'
class CapabilitiesDegradedTest(CapabilitiesDegradedTestPart1, _DrivenSubprocess):
    pass
class ProfileStartTest(ProfileStartTestPart1, _DrivenSubprocess):
    'Session-start profile validation, capability gates, model conflicts, aliases, and snapshot hashing.'
class LocalModelRequiredTest(LocalModelRequiredTestPart1, _DrivenSubprocess):
    pass
class LocalModelCatalogValidationTest(LocalModelCatalogValidationTestPart1, unittest.TestCase):
    pass
class VendorModelCatalogValidationTest(VendorModelCatalogValidationTestPart1, unittest.TestCase):
    pass
class LocalPlatformProfileValidationTest(LocalPlatformProfileValidationTestPart1, unittest.TestCase):
    pass
class LocalPlatformSessionListProjectionTest(LocalPlatformSessionListProjectionTestPart1, _DrivenSubprocess):
    pass
class FullOptInTest(FullOptInTestPart1, _DrivenSubprocess):
    pass
class ProfileUnsupportedTest(ProfileUnsupportedTestPart1, _DrivenSubprocess):
    pass
class ProfileUnknownFieldTest(ProfileUnknownFieldTestPart1, _DrivenSubprocess):
    pass
class ModelConflictTest(ModelConflictTestPart1, _DrivenSubprocess):
    pass
class EngineAliasTest(EngineAliasTestPart1, _DrivenSubprocess):
    pass
class ProfileHashDiffersTest(ProfileHashDiffersTestPart1, _DrivenSubprocess):
    pass
class WriterLeaseConcurrencyTest(WriterLeaseConcurrencyTestPart1, WriterLeaseConcurrencyTestPart2, _DrivenSubprocess):
    'Concurrent writer-claim isolation and non-borrowing across cancellation and replacement turns.'
class AdditiveSessionPreflightTest(AdditiveSessionPreflightTestPart1, _DrivenSubprocess):
    'Additive image/context preflight rollback, stale-artifact, and zero-record atomicity behavior.'
class LiveDrivenSmokeTest(LiveDrivenSmokeTestPart1, unittest.TestCase):
    'Real Ollama-backed turns in an isolated D-drive workspace using the production adapter/tools.'
LiveDrivenSmokeTest = unittest.skipUnless(_LIVE and os.environ.get('KAIZEN_LLM_MODEL') and os.environ.get('KAIZEN_LLM_BASE_URL'), 'live driven smoke -- set KAIZEN_RUN_LIVE=1 + KAIZEN_LLM_MODEL + KAIZEN_LLM_BASE_URL (real Ollama)')(LiveDrivenSmokeTest)




if __name__ == "__main__":
    unittest.main()
