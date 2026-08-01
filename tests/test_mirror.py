"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests._mirror_target_support import (
    GIT,
    _TmpBase,
    unittest,
)
from tests._mirror_fetch_fallback_cases import (
    EnforcementTransitionTestPart1,
    FetchFallbackTestPart1,
    HandoffToAcquireExitCriterionTestPart1,
    ReduceConflictsTestPart1,
)
from tests.mirror_cases.naming_fan_in import (
    AcquireScopeTestPart1,
    AheadBehindTestPart1,
    FanInTestPart1,
    MergeConflictTestPart1,
    NamingTestPart1,
    TransportGuardTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class NamingTest(NamingTestPart1, unittest.TestCase):
    pass
class TransportGuardTest(TransportGuardTestPart1, _TmpBase):
    pass
class AheadBehindTest(AheadBehindTestPart1, _TmpBase):
    pass
AheadBehindTest = unittest.skipUnless(GIT, 'git binary required')(AheadBehindTest)
class AcquireScopeTest(AcquireScopeTestPart1, _TmpBase):
    pass
AcquireScopeTest = unittest.skipUnless(GIT, 'git binary required')(AcquireScopeTest)
class MergeConflictTest(MergeConflictTestPart1, _TmpBase):
    pass
MergeConflictTest = unittest.skipUnless(GIT, 'git binary required')(MergeConflictTest)
class FanInTest(FanInTestPart1, _TmpBase):
    pass
FanInTest = unittest.skipUnless(GIT, 'git binary required')(FanInTest)
class FetchFallbackTest(FetchFallbackTestPart1, _TmpBase):
    pass
FetchFallbackTest = unittest.skipUnless(GIT, 'git binary required')(FetchFallbackTest)
class EnforcementTransitionTest(EnforcementTransitionTestPart1, unittest.TestCase):
    pass
class ReduceConflictsTest(ReduceConflictsTestPart1, unittest.TestCase):
    pass
class HandoffToAcquireExitCriterionTest(HandoffToAcquireExitCriterionTestPart1, unittest.TestCase):
    'EXIT CRITERION "node hands off with no silent divergence" end-to-end: HandoffEngine push→confirm\n    on clone A, then acquire_scope on clone B. Runs in a scratch KAIZEN_REPO_ROOT so no real AI/db is\n    touched (one FleetStore for the lab ledger; the two \'nodes\' are the two clones).'
HandoffToAcquireExitCriterionTest = unittest.skipUnless(GIT, 'git binary required')(HandoffToAcquireExitCriterionTest)




if __name__ == "__main__":
    unittest.main()
