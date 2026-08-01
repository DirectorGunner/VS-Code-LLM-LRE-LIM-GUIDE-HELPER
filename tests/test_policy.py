"""Static compatibility tests backed by purpose-named mixins."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
for _import_root in (_REPO_ROOT, _REPO_ROOT / "tests"):
    if str(_import_root) not in _sys.path:
        _sys.path.insert(0, str(_import_root))

import unittest
from tests._policy_target_support import (
    IsolatedDBTest,
    unittest,
)
from tests.policy_cases.canonical_epoch import (
    CanonicalizationTestPart1,
    HardDenyTestPart1,
    RuleLatticeTestPart1,
    ShippedProtectedFloorTestPart1,
    StaleEpochTestPart1,
)
from tests.policy_cases.approval_replay import (
    ApprovalPersistReplayTestPart1,
    AuthorityRuleStoreTestPart1,
    ChokepointStubTestPart1,
    FullModeHonorsExplicitRulesTestPart1,
    GatingIdempotencyTestPart1,
    ModeCeilingTestPart1,
    ModeMatrixTestPart1,
    PolicySnapshotTestPart1,
    ProtectedPathLoaderTestPart1,
)
from tests.policy_cases.boot_wiring import (
    SnapshotSerializationTestPart1,
    SupervisorBootWiringTestPart1,
)


  # noqa: F401,F403 - preserve legacy test globals





class CanonicalizationTest(CanonicalizationTestPart1, unittest.TestCase):
    pass
class HardDenyTest(HardDenyTestPart1, unittest.TestCase):
    pass
class ShippedProtectedFloorTest(ShippedProtectedFloorTestPart1, unittest.TestCase):
    'H2.0: OS-critical roots + per-user startup/profile files ship as a protected floor merged into\n    EVERY engine at construction, so a fresh install with no operator X1 rows still hard-denies them\n    above any DB rule. The floor stays narrow -- it must NOT catch generic user/temp scratch dirs.'
class RuleLatticeTest(RuleLatticeTestPart1, unittest.TestCase):
    pass
class StaleEpochTest(StaleEpochTestPart1, unittest.TestCase):
    pass
class GatingIdempotencyTest(GatingIdempotencyTestPart1, unittest.TestCase):
    pass
class ChokepointStubTest(ChokepointStubTestPart1, unittest.TestCase):
    pass
class ModeMatrixTest(ModeMatrixTestPart1, unittest.TestCase):
    'Every mode x every cell decides exactly as the owner-locked matrix says, with NO explicit DB rule\n    present (so the pure mode default/ceiling is what is measured).'
class ModeCeilingTest(ModeCeilingTestPart1, unittest.TestCase):
    'A mode CEILING (a DENY cell) is a hard deny an explicit DB allow can NOT widen; a mode DEFAULT\n    (Allow/Ask cell) yields only when no explicit rule matched.'
class FullModeHonorsExplicitRulesTest(FullModeHonorsExplicitRulesTestPart1, unittest.TestCase):
    'Full mode allows by default but STILL honors code invariants AND explicit owner deny AND explicit\n    owner ask -- an explicit ask must still ask in full.'
class PolicySnapshotTest(PolicySnapshotTestPart1, unittest.TestCase):
    'Immutable per-session snapshots: two snapshots (plan vs full) decide the same action differently\n    with zero cross-leakage; mutating the source rules list AFTER snapshot build does not change snapshot\n    decisions; profile_hash is stable across construction order and changes when any input changes.'
class ProtectedPathLoaderTest(ProtectedPathLoaderTestPart1, IsolatedDBTest):
    "Exit criterion: load_protected_paths reads active trigger='protected-path' X1 rows, canonicalized;\n    build_engine_from_db denies a write under one. Protected paths are LOADED, never hardcoded."
class AuthorityRuleStoreTest(AuthorityRuleStoreTestPart1, IsolatedDBTest):
    'store_rule persists + load_rules loads; a garbage row is skipped-and-counted, never raised.'
class ApprovalPersistReplayTest(ApprovalPersistReplayTestPart1, IsolatedDBTest):
    "Exit criterion: an ask persists ONE open C4 approval; a duplicate ask keeps one row; a fresh\n    engine's replay_pending() surfaces it; after C4 approve it is no longer pending."
class SupervisorBootWiringTest(SupervisorBootWiringTestPart1, unittest.TestCase):
    'Exit criterion: Supervisor.boot() builds the policy engine and reports policy_loaded + counts.\n    Drives the real CLI daemon boot (the --exit-after-boot seam) with an X1 protected-path row present,\n    then asserts the in-process boot summary reports policy_loaded with the loaded prefix counted.'
class SnapshotSerializationTest(SnapshotSerializationTestPart1, unittest.TestCase):
    'Conversation continuation (2026-07-10): a stored snapshot must rehydrate VERBATIM -- equality,\n    hash identity, and decisions all survive the JSON round-trip (no live re-canonicalization).'




if __name__ == "__main__":
    unittest.main()
