"""A killed funnel must never leave the code-vector shard half-written (plan task 3.7, D-02).

Each drill arms one named statement boundary inside the funnel, runs a real production write path
through it, tears the connection down the way a killed process would, and then asserts the two K1
profile-payload legs the partial write used to break:

* ``active_scope_pair`` — ``integrity.py:292-299``, inside invariant
  ``verification_code_profile_payloads`` (``integrity.py:314``).
* ``committed_count`` — ``integrity.py:252-253``, same invariant, and carrying no state guard, so
  every interrupted build used to raise it.

The legs are asserted directly rather than through ``scan_code_vector_shard_invariants`` because
that scan resolves the LIVE corpus registry and control database; the predicates are restated here
against the drill's own shard, with the citation above naming what each one stands for.
"""

from __future__ import annotations

import unittest
from unittest import mock

from tests._crash_seams import SimulatedCrash
from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests.vector_atomicity_cases.support import (
    EPOCH,
    FakeControlDatabase,
    InProcessFunnel,
    seed_awaiting_promotion,
    seed_build_control,
    seed_profile,
)

_FILE_PROFILE_WRITE = "UPDATE CODE_VECTOR_FILE_PROFILES"
_LINE_PROFILE_WRITE = "UPDATE CODE_VECTOR_LINE_PROFILES"


class ShardWriteAtomicityDrills(unittest.TestCase):
    """Crash drills over the Q12 shard write paths."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-vector-atomicity-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def _commit_file_vector(self, control: FakeControlDatabase) -> None:
        from kaizen_components.code_vectors import generation

        source = generation._FileSource(1, "", "main.py", control.file_sha)
        with mock.patch.object(generation, "read_retry", control.read_retry):
            with self.funnel.wired():
                generation._commit_file_vector(
                    profile_key=1,
                    source=source,
                    vector=[1.0, *([0.0] * 4095)],
                    token_count=4,
                    revision=1,
                    lease_token="lease",
                    checked_at=EPOCH,
                )

    def _building_file_profile(self, control: FakeControlDatabase) -> None:
        seed_profile(self.funnel, "file", 1, "building",
                     profile_sha256="a" * 64, expected=1, committed=0)
        seed_build_control(self.funnel, "building", key=1, revision=1)

    def test_kill_mid_promotion_leaves_no_torn_active_scope_pair(self) -> None:
        from kaizen_components.code_vectors.promotion import promote_profiles

        confirmation = seed_awaiting_promotion(self.funnel, revision=1)
        boundary = self.funnel.kill_at(
            boundary="promotion/line-activation", match=_LINE_PROFILE_WRITE,
        )
        with self.funnel.wired():
            with self.assertRaises(SimulatedCrash):
                promote_profiles(confirmation)
        self.assertTrue(boundary.tripped, "the promotion boundary was never reached")
        self.funnel.crash_and_reopen()

        counts = self.funnel.active_counts()
        self.assertEqual(
            counts[0], counts[1],
            f"active_scope_pair torn across scopes after a killed promotion: {counts}",
        )
        self.assertEqual(self.funnel.committed_count_drift(), [])

    def test_kill_mid_file_vector_commit_leaves_no_committed_count_drift(self) -> None:
        control = FakeControlDatabase()
        self.addCleanup(control.close)
        self._building_file_profile(control)
        boundary = self.funnel.kill_at(
            boundary="generation/commit-count", match=_FILE_PROFILE_WRITE,
        )
        with self.assertRaises(SimulatedCrash):
            self._commit_file_vector(control)
        self.assertTrue(boundary.tripped, "the commit boundary was never reached")
        self.funnel.crash_and_reopen()

        self.assertEqual(
            self.funnel.committed_count_drift(), [],
            "a killed vector commit left committed_vector_count disagreeing with its payload",
        )

    def test_kill_mid_inventory_rollback_leaves_no_committed_count_drift(self) -> None:
        # The inventory revision moves between the commit and the post-commit fence read, which is
        # what drives _commit_file_vector into its compensating rollback leg.
        control = FakeControlDatabase(bump_before=frozenset({2}))
        self.addCleanup(control.close)
        self._building_file_profile(control)
        boundary = self.funnel.kill_at(
            boundary="generation/rollback-count", after=2, match=_FILE_PROFILE_WRITE,
        )
        with self.assertRaises(SimulatedCrash):
            self._commit_file_vector(control)
        self.assertTrue(boundary.tripped, "the rollback boundary was never reached")
        self.funnel.crash_and_reopen()

        self.assertEqual(
            self.funnel.committed_count_drift(), [],
            "a killed inventory rollback left committed_vector_count disagreeing with its payload",
        )
