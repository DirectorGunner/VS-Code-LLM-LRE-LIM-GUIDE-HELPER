"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests.remote_dispatch.support import (
    GIT,
    IsolatedDBTest,
    _KzdbSubprocess,
    _StoreCase,
    _SupSubprocess,
    unittest,
)
from tests.remote_dispatch.lifecycle_steer import (
    ApplyTestPart1,
    AttachSessionTestPart1,
    CompletePayloadRedactionTestPart1,
    D7CliTestPart1,
    DecideApprovalTestPart1,
    DispatchUnleasedTestPart1,
    IllegalTransitionTestPart1,
    LifecycleHappyPathTestPart1,
    NotTargetTestPart1,
    ReducerDeterminismTestPart1,
    SupervisorSteerTestPart1,
)
from tests.remote_dispatch.cancel_planes import (
    SupervisorApproveTestPart1,
    SupervisorAttachTestPart1,
    SupervisorCancelTestPart1,
    SupervisorDispatchPollTestPart1,
    TwoPlaneDispatchLabTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class LifecycleHappyPathTest(LifecycleHappyPathTestPart1, _StoreCase):
    pass
class DispatchUnleasedTest(DispatchUnleasedTestPart1, _StoreCase):
    pass
class NotTargetTest(NotTargetTestPart1, _StoreCase):
    pass
class IllegalTransitionTest(IllegalTransitionTestPart1, _StoreCase):
    pass
class ReducerDeterminismTest(ReducerDeterminismTestPart1, unittest.TestCase):
    'Pure reducer: terminal-wins + shuffle determinism (no DB, no store).'
class CompletePayloadRedactionTest(CompletePayloadRedactionTestPart1, _StoreCase):
    pass
class ApplyTest(ApplyTestPart1, _StoreCase):
    pass
ApplyTest = unittest.skipIf(GIT is None, 'git not available')(ApplyTest)
class AttachSessionTest(AttachSessionTestPart1, _KzdbSubprocess):
    pass
class DecideApprovalTest(DecideApprovalTestPart1, _KzdbSubprocess):
    pass
class D7CliTest(D7CliTestPart1, IsolatedDBTest):
    'D7 through the real CLI (IsolatedDBTest). Satisfies op-coverage (self.kz("D7", ...)); the engine\n    semantics are proven in the in-process legs above.'
class SupervisorSteerTest(SupervisorSteerTestPart1, _SupSubprocess):
    pass
class SupervisorCancelTest(SupervisorCancelTestPart1, _SupSubprocess):
    pass
class SupervisorApproveTest(SupervisorApproveTestPart1, _SupSubprocess):
    pass
class SupervisorAttachTest(SupervisorAttachTestPart1, _SupSubprocess):
    pass
class SupervisorDispatchPollTest(SupervisorDispatchPollTestPart1, _SupSubprocess):
    pass
class TwoPlaneDispatchLabTest(TwoPlaneDispatchLabTestPart1, _KzdbSubprocess):
    (
        'EXIT (plan §5.3 M14): "a second scratch node runs a dispatched refactor; the laptop approves over\n'
        '    the ledger". SINGLE-MACHINE two-plane lab per the owner\'s LOCKED decision (no second physical\n'
        '    machine, no real tailnet): plane A (dispatcher/laptop) + plane B (target/worker) are two node\n'
        '    identities against ONE shared fleet.db file, opened SEQUENTIALLY in one process. The shared-file\n'
        '    two-identity form STANDS IN for the synced two-plane form (the coord ledger is the sync-server\n'
        '    stand-in); we do NOT run a tursodb server in unittest. The dispatcher\'s C4 approval that gates the\n'
        '    apply is seeded in this test\'s scratch kaizen.db (the laptop\'s local approval).'
    )
TwoPlaneDispatchLabTest = unittest.skipIf(GIT is None, 'git not available')(TwoPlaneDispatchLabTest)




if __name__ == "__main__":
    unittest.main()
