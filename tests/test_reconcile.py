"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests._reconcile_target_support import (
    GIT,
    IsolatedDBTest,
    _StoreCase,
    _SupSubprocess,
    unittest,
)
from tests.reconcile_cases.branch_publish import (
    IsoBranchTestPart1,
    MyIsoScopesTestPart1,
    OfflineStatusTestPart1,
    OverlapRankBlindRegressionTestPart1,
    PublishIsoBranchesUnitTestPart1,
    PublishScopeKeyDerivationRegressionTestPart1,
    ReconcileAutoAdoptTestPart1,
    ReconcileIdempotencyRegressionTestPart1,
    ReconcileOverlapTestPart1,
    ReconcileOverlapTreeUntouchedTestPart1,
    ReconcilePublishTestPart1,
    ReconcilePullFailureTestPart1,
)
from tests.reconcile_cases.loopback import (
    SupervisorReconcileLoopbackTestPart1,
)
from tests.reconcile_cases.stale_nodes import (
    D9CliTestPart1,
    IsoShippedFlowTestPart1,
    IsolatedRoleFallbackTestPart1,
    SweepFalseOrphanGuardTestPart1,
    SweepIdempotentTestPart1,
    SweepKaizenDbBoundaryTestPart1,
    SweepRealStoreTestPart1,
    SweepStaleCoordinatorTestPart1,
    SweepStaleNodeTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class IsoBranchTest(IsoBranchTestPart1, unittest.TestCase):
    pass
class MyIsoScopesTest(MyIsoScopesTestPart1, unittest.TestCase):
    pass
class OfflineStatusTest(OfflineStatusTestPart1, unittest.TestCase):
    pass
class ReconcilePullFailureTest(ReconcilePullFailureTestPart1, unittest.TestCase):
    pass
class ReconcileAutoAdoptTest(ReconcileAutoAdoptTestPart1, unittest.TestCase):
    pass
class ReconcileOverlapTest(ReconcileOverlapTestPart1, unittest.TestCase):
    pass
class OverlapRankBlindRegressionTest(OverlapRankBlindRegressionTestPart1, unittest.TestCase):
    "M15 audit F1: _detect_overlap must be RANK-BLIND for other-node grants minted during-or-after the\n    iso era. Leg (a) (reduced winner) alone misses every case where the iso grant OUT-RANKS the other\n    side -- the iso epoch is minted at local-max+1, so it usually does -- and reconcile would silently\n    adopt over another node's work."
class ReconcileOverlapTreeUntouchedTest(ReconcileOverlapTreeUntouchedTestPart1, unittest.TestCase):
    pass
ReconcileOverlapTreeUntouchedTest = unittest.skipIf(GIT is None, 'git not available')(ReconcileOverlapTreeUntouchedTest)
class ReconcilePublishTest(ReconcilePublishTestPart1, unittest.TestCase):
    'The reconcile-level publish legs run against a LIVE hub (a bare clone of repo, so the fetch leg --\n    which runs BEFORE publish -- succeeds). The push_failed / skipped-branch branches are covered at the\n    _publish_iso_branches unit level below (a dead hub blocks at fetch, so it cannot reach publish\n    through reconcile()).'
ReconcilePublishTest = unittest.skipIf(GIT is None, 'git not available')(ReconcilePublishTest)
class ReconcileIdempotencyRegressionTest(ReconcileIdempotencyRegressionTestPart1, unittest.TestCase):
    pass
class PublishScopeKeyDerivationRegressionTest(PublishScopeKeyDerivationRegressionTestPart1, ReconcilePublishTest):
    pass
PublishScopeKeyDerivationRegressionTest = unittest.skipIf(GIT is None, 'git not available')(PublishScopeKeyDerivationRegressionTest)
class PublishIsoBranchesUnitTest(PublishIsoBranchesUnitTestPart1, unittest.TestCase):
    '_publish_iso_branches directly (the would_publish/push_failed/skip logic the reconcile publish leg\n    delegates to).'
PublishIsoBranchesUnitTest = unittest.skipIf(GIT is None, 'git not available')(PublishIsoBranchesUnitTest)
class SweepStaleNodeTest(SweepStaleNodeTestPart1, unittest.TestCase):
    pass
class SweepFalseOrphanGuardTest(SweepFalseOrphanGuardTestPart1, unittest.TestCase):
    '§9 row 10: a transient disconnect (age < threshold, or inside the skew margin) must NOT be swept.'
class SweepIdempotentTest(SweepIdempotentTestPart1, unittest.TestCase):
    pass
class SweepStaleCoordinatorTest(SweepStaleCoordinatorTestPart1, unittest.TestCase):
    pass
class SweepKaizenDbBoundaryTest(SweepKaizenDbBoundaryTestPart1, unittest.TestCase):
    pass
class SweepRealStoreTest(SweepRealStoreTestPart1, _StoreCase):
    pass
class IsoShippedFlowTest(IsoShippedFlowTestPart1, _StoreCase):
    'M15 audit F2: the SHIPPED D4 {"iso": true} claim -> D5 self-grant flow must PRODUCE the iso-marked\n    scope-keyed events reconcile discovers. Pre-fix, only coordinator events (no scope_key) carried the\n    sentinel, so production D9 could never find an iso scope.'
class IsolatedRoleFallbackTest(IsolatedRoleFallbackTestPart1, _StoreCase):
    'M15 audit F3: §B.3 "isolated node ASSUMES role under an iso: epoch sentinel" / v8 "isolated\n    fallback". Pre-fix, a contested-roaming claim returned RECORDED without granting, so a node\n    partitioned away from the coordinator could never mint fresh iso scopes (grant_lease ⇒\n    DENIED_NOT_COORDINATOR). Verified-isolated ⇒ assume; reachable hub ⇒ DENIED_NOT_ISOLATED; pinned ⇒\n    DENIED_COORD_DIVERGED even isolated.'
class D9CliTest(D9CliTestPart1, IsolatedDBTest):
    'D9 through the real CLI (IsolatedDBTest). Satisfies op-coverage (self.kz("D9", ...)); the engine\n    semantics are proven in the in-process legs above.'
class SupervisorReconcileLoopbackTest(SupervisorReconcileLoopbackTestPart1, _SupSubprocess):
    pass




if __name__ == "__main__":
    unittest.main()
