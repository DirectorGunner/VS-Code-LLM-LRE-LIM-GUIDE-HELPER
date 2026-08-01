"""Behaviour of the Q12 shard write paths, held constant across two migrations.

The sixteen converted bodies had no function-level regression coverage of any kind: no test in the
suite referenced ``prepare_vector_build``, ``complete_active_update``, ``validate_built_profiles``,
``mark_build_failed``, ``mark_build_interrupted``, or the generation commit paths, and the only
end-to-end promotion coverage lives in the owner-run slow lane. These exercise each body once
against a real funnel service, so a write that binds the wrong parameter order or loses a correlated
count is caught here rather than in a live build.

Written for task 3.7's conversion to ``table_write`` batches; it is the PARITY harness for task
6.2's conversion of those batches to typed mutation operations. Every assertion below is about what
the shard holds afterwards rather than about how the write travelled, which is exactly why it
carried over unchanged — and why a typed operation that dropped a statement would still be caught.
"""

from __future__ import annotations

import unittest
from unittest import mock

from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests.vector_atomicity_cases.support import (
    EPOCH,
    LATER,
    FakeControlDatabase,
    InProcessFunnel,
    seed_build_control,
    seed_payload,
    seed_profile,
)


class ConvertedShardWriteTest(unittest.TestCase):
    """One pass over each converted write path, asserting what it left in the shard."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-vector-writes-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def _control(self, **kwargs: object) -> FakeControlDatabase:
        control = FakeControlDatabase(**kwargs)  # type: ignore[arg-type]
        self.addCleanup(control.close)
        return control

    # --- generation.py --------------------------------------------------

    def test_upsert_file_status_writes_one_status_row(self) -> None:
        from kaizen_components.code_vectors import generation

        source = generation._FileSource(1, "", "main.py", "d" * 64)
        with self.funnel.wired():
            generation._upsert_file_status(
                1, source, token_count=0, state="failed", reason="INVALID_UTF8", checked_at=EPOCH,
            )
        self.assertEqual(
            self.funnel.rows(
                "SELECT profile_key,file_id,state,reason_code FROM code_vector_file_status"),
            [(1, 1, "failed", "INVALID_UTF8")],
        )

    def test_commit_file_vector_stores_payload_status_and_a_derived_count(self) -> None:
        from kaizen_components.code_vectors import generation

        control = self._control()
        seed_profile(self.funnel, "file", 1, "building",
                     profile_sha256="a" * 64, expected=1, committed=0)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        source = generation._FileSource(1, "", "main.py", control.file_sha)
        with mock.patch.object(generation, "read_retry", control.read_retry):
            with self.funnel.wired():
                generation._commit_file_vector(
                    profile_key=1, source=source, vector=[1.0, *([0.0] * 4095)], token_count=4,
                    revision=1, lease_token="lease", checked_at=LATER,
                )
        self.assertEqual(self.funnel.value("SELECT COUNT(*) FROM code_vector_file_f32"), 1)
        self.assertEqual(self.funnel.value("SELECT state FROM code_vector_file_status"), "ready")
        self.assertEqual(
            self.funnel.value("SELECT committed_vector_count FROM code_vector_file_profiles"), 1)
        self.assertEqual(
            self.funnel.value("SELECT heartbeat_at FROM code_vector_build_control"), LATER)
        self.assertEqual(self.funnel.committed_count_drift(), [])

    def test_commit_file_vector_denies_on_a_moved_build_lease(self) -> None:
        from kaizen_components.code_vectors import generation
        from kaizen_components.denials import KaizenDenied

        control = self._control()
        seed_profile(self.funnel, "file", 1, "building",
                     profile_sha256="a" * 64, expected=1, committed=0)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        source = generation._FileSource(1, "", "main.py", control.file_sha)
        with mock.patch.object(generation, "read_retry", control.read_retry):
            with self.funnel.wired():
                with self.assertRaises(KaizenDenied) as raised:
                    generation._commit_file_vector(
                        profile_key=1, source=source, vector=[1.0, *([0.0] * 4095)], token_count=4,
                        revision=1, lease_token="a-different-lease", checked_at=LATER,
                    )
        self.assertEqual(raised.exception.code, "DENIED_Q12_VECTOR_COMMIT_FENCE")
        # The assertion failed, so the batch rolled back and NOTHING the fence guarded was written.
        self.assertEqual(self.funnel.value("SELECT COUNT(*) FROM code_vector_file_f32"), 0)
        self.assertEqual(self.funnel.value("SELECT COUNT(*) FROM code_vector_file_status"), 0)

    def test_commit_line_batch_stores_every_row_and_a_derived_count(self) -> None:
        from kaizen_components.code_vectors import generation

        shas = ("e" * 64, "f" * 64)
        control = self._control(line_shas=shas)
        seed_profile(self.funnel, "line", 1, "building",
                     profile_sha256="b" * 64, expected=2, committed=0)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with mock.patch.object(generation, "read_retry", control.read_retry):
            with self.funnel.wired():
                generation._commit_line_batch(
                    profile_key=1,
                    rows=[(index + 1, sha, [1.0, *([0.0] * 4095)]) for index, sha in enumerate(shas)],
                    revision=1, lease_token="lease", checked_at=LATER,
                )
        self.assertEqual(
            self.funnel.rows("SELECT line_id FROM code_vector_line_f32 ORDER BY line_id"),
            [(1,), (2,)],
        )
        self.assertEqual(
            self.funnel.value("SELECT committed_vector_count FROM code_vector_line_profiles"), 2)
        self.assertEqual(self.funnel.committed_count_drift(), [])

    def test_commit_line_batch_rollback_removes_exactly_its_own_rows(self) -> None:
        from kaizen_components.code_vectors import generation
        from kaizen_components.denials import KaizenDenied

        shas = ("e" * 64, "f" * 64)
        control = self._control(line_shas=shas, bump_before=frozenset({2}))
        seed_profile(self.funnel, "line", 1, "building",
                     profile_sha256="b" * 64, expected=3, committed=1)
        seed_payload(self.funnel, "line", 1, 9)  # an earlier batch's row, not this one's
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with mock.patch.object(generation, "read_retry", control.read_retry):
            with self.funnel.wired():
                with self.assertRaises(KaizenDenied) as raised:
                    generation._commit_line_batch(
                        profile_key=1,
                        rows=[(index + 1, sha, [1.0, *([0.0] * 4095)])
                              for index, sha in enumerate(shas)],
                        revision=1, lease_token="lease", checked_at=LATER,
                    )
        self.assertEqual(raised.exception.code, "DENIED_Q12_INVENTORY_FENCE_CHANGED")
        self.assertEqual(
            self.funnel.rows("SELECT line_id FROM code_vector_line_f32 ORDER BY line_id"), [(9,)])
        self.assertEqual(self.funnel.committed_count_drift(), [])
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "interrupted")

    def test_set_expected_counts_derives_the_ready_file_count_in_sql(self) -> None:
        from kaizen_components.code_vectors import generation

        control = self._control(line_shas=("e" * 64, "f" * 64, "0" * 64))
        seed_profile(self.funnel, "file", 1, "building",
                     profile_sha256="a" * 64, expected=0, committed=0)
        seed_profile(self.funnel, "line", 1, "building",
                     profile_sha256="b" * 64, expected=0, committed=0)
        for file_id, state in ((1, "ready"), (2, "ready"), (3, "blocked_context")):
            self.funnel.execute(
                "INSERT INTO code_vector_file_status "
                "(profile_key,file_id,source_sha256,token_count,context_limit,state,reason_code,"
                "last_checked) VALUES (1,?,?,4,32768,?,?,?)",
                (file_id, "d" * 64, state,
                 None if state == "ready" else "FILE_CONTEXT_LIMIT_EXCEEDED", EPOCH),
            )
        with mock.patch.object(generation, "read_retry", control.read_retry):
            with self.funnel.wired():
                generation._set_expected_counts(1, 1, LATER)
        self.assertEqual(
            self.funnel.value("SELECT expected_vector_count FROM code_vector_file_profiles"), 2)
        self.assertEqual(
            self.funnel.value("SELECT expected_vector_count FROM code_vector_line_profiles"), 3)

    def test_record_local_calibration_accumulates_the_local_sample(self) -> None:
        from kaizen_components.code_vectors import generation

        self.funnel.execute(
            "INSERT INTO code_vector_storage_calibration "
            "(storage_layout_id,storage_type,dimensions,raw_bytes_per_vector,"
            "baseline_sample_vector_count,baseline_allocated_page_bytes,baseline_peak_transient_bytes,"
            "local_sample_vector_count,local_allocated_page_bytes,local_peak_transient_bytes,"
            "calibration_version,last_checked) "
            "VALUES ('qwen-f32-4096-v1','float32',4096,16384,10000,168988672,3944983,5,64,0,1,?)",
            (EPOCH,),
        )
        with self.funnel.wired():
            generation._record_local_calibration(7, 128, LATER)
        self.assertEqual(
            self.funnel.rows(
                "SELECT local_sample_vector_count,local_allocated_page_bytes,last_checked "
                "FROM code_vector_storage_calibration"),
            [(12, 192, LATER)],
        )

    # --- profiles.py ----------------------------------------------------

    def test_mark_build_interrupted_releases_the_lease(self) -> None:
        from kaizen_components.code_vectors import profiles

        seed_build_control(self.funnel, "building", key=1, revision=1)
        with self.funnel.wired():
            profiles.mark_build_interrupted("BOUNDED_RUN_INCOMPLETE")
        self.assertEqual(
            self.funnel.rows(
                "SELECT state,lease_token,last_error_code FROM code_vector_build_control"),
            [("interrupted", None, "BOUNDED_RUN_INCOMPLETE")],
        )

    def test_mark_build_failed_fails_candidates_and_spares_an_active_profile(self) -> None:
        from kaizen_components.code_vectors import profiles

        seed_profile(self.funnel, "file", 1, "building", profile_sha256="a" * 64, committed=0)
        seed_profile(self.funnel, "line", 1, "active", profile_sha256="b" * 64, activated=True)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with self.funnel.wired():
            profiles.mark_build_failed("VECTOR_ELIGIBILITY_BLOCKED")
        self.assertEqual(
            self.funnel.rows("SELECT state,failure_code FROM code_vector_file_profiles"),
            [("failed", "VECTOR_ELIGIBILITY_BLOCKED")],
        )
        self.assertEqual(
            self.funnel.rows("SELECT state,failure_code FROM code_vector_line_profiles"),
            [("active", None)],
        )
        self.assertEqual(self.funnel.value("SELECT state FROM code_vector_build_control"), "failed")

    def test_complete_active_update_stamps_both_scopes_and_returns_to_idle(self) -> None:
        from kaizen_components.code_vectors import profiles

        control = self._control()
        for scope in ("file", "line"):
            seed_profile(self.funnel, scope, 1, "active",
                         profile_sha256=("a" if scope == "file" else "b") * 64, activated=True)
            seed_payload(self.funnel, scope, 1, 1)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with mock.patch.object(profiles, "read_retry", control.read_retry):
            with self.funnel.wired():
                result = profiles.complete_active_update(1, 1, 1)
        self.assertEqual(result["state"], "active")
        for scope in ("file", "line"):
            self.assertEqual(
                self.funnel.rows(
                    f"SELECT state,committed_vector_count,validated_inventory_revision "
                    f"FROM code_vector_{scope}_profiles"),
                [("active", 1, 1)],
            )
        self.assertEqual(self.funnel.value("SELECT state FROM code_vector_build_control"), "idle")

    def test_complete_active_update_denies_when_one_scope_is_short(self) -> None:
        from kaizen_components.code_vectors import profiles
        from kaizen_components.denials import KaizenDenied

        control = self._control()
        for scope in ("file", "line"):
            seed_profile(self.funnel, scope, 1, "active",
                         profile_sha256=("a" if scope == "file" else "b") * 64, activated=True)
        seed_payload(self.funnel, "file", 1, 1)  # the line scope has no payload at all
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with mock.patch.object(profiles, "read_retry", control.read_retry):
            with self.funnel.wired():
                with self.assertRaises(KaizenDenied) as raised:
                    profiles.complete_active_update(1, 1, 1)
        self.assertEqual(raised.exception.code, "DENIED_Q12_VECTOR_COVERAGE_INCOMPLETE")
        # The proven scope must not have been stamped on its own: its validated_at is still the
        # seeded value rather than this run's timestamp.
        self.assertEqual(
            self.funnel.value("SELECT validated_at FROM code_vector_file_profiles"), EPOCH)
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "building")

    def test_validate_built_profiles_readies_both_scopes_with_a_pinned_confirmation(self) -> None:
        from kaizen_components.code_vectors import profiles

        control = self._control()
        hashes = {"file": "a" * 64, "line": "b" * 64}
        for scope in ("file", "line"):
            seed_profile(self.funnel, scope, 1, "building",
                         profile_sha256=hashes[scope], committed=0)
            seed_payload(self.funnel, scope, 1, 1)
        seed_build_control(self.funnel, "building", key=1, revision=1)
        with mock.patch.object(profiles, "read_retry", control.read_retry):
            with self.funnel.wired():
                result = profiles.validate_built_profiles(1, 1, 1)
        self.assertEqual(result["state"], "awaiting_promotion")
        self.assertEqual(
            result["promotion_confirmation_sha256"],
            profiles._sha({"file_profile_sha256": hashes["file"],
                           "line_profile_sha256": hashes["line"], "inventory_revision": 1}),
        )
        for scope in ("file", "line"):
            self.assertEqual(
                self.funnel.rows(
                    f"SELECT state,committed_vector_count FROM code_vector_{scope}_profiles"),
                [("ready", 1)],
            )
        self.assertEqual(
            self.funnel.value("SELECT state FROM code_vector_build_control"), "awaiting_promotion")

    # --- promotion.py ---------------------------------------------------

    def test_promotion_activates_both_scopes_and_prunes_the_previous_pair(self) -> None:
        from kaizen_components.code_vectors.promotion import promote_profiles

        confirmation = self._seed_upgrade_promotion()
        with self.funnel.wired():
            result = promote_profiles(confirmation)
        self.assertEqual(result["state"], "active")
        for scope in ("file", "line"):
            self.assertEqual(
                self.funnel.rows(
                    f"SELECT profile_key,state,committed_vector_count "
                    f"FROM code_vector_{scope}_profiles ORDER BY profile_key"),
                [(1, "retired", 0), (2, "active", 1)],
            )
        self.assertEqual(
            self.funnel.rows("SELECT profile_key FROM code_vector_file_status"), [(2,)])
        self.assertEqual(self.funnel.value("SELECT state FROM code_vector_build_control"), "idle")

    def test_failed_smoke_restores_the_previous_pair_in_one_transaction(self) -> None:
        from kaizen_components import vector_store
        from kaizen_components.code_vectors.promotion import promote_profiles
        from kaizen_components.denials import KaizenDenied

        confirmation = self._seed_upgrade_promotion()
        with self.funnel.wired():
            # Task 6.1 moved the promotion smoke onto the typed ``vector/self-smoke`` operation; the
            # seam this drill breaks is that call, not the retired ``shard_read`` closure.
            with mock.patch.object(vector_store, "self_smoke",
                                   side_effect=RuntimeError("smoke exploded")):
                with self.assertRaises(KaizenDenied) as raised:
                    promote_profiles(confirmation)
        self.assertEqual(raised.exception.code, "DENIED_Q12_PROMOTION_SMOKE_FAILED")
        self.assertTrue(raised.exception.fields["previous_profile_restored"])
        for scope in ("file", "line"):
            self.assertEqual(
                self.funnel.rows(
                    f"SELECT profile_key,state,failure_code "
                    f"FROM code_vector_{scope}_profiles ORDER BY profile_key"),
                [(1, "active", None), (2, "failed", "PROMOTION_SMOKE_FAILED")],
            )
        self.assertEqual(self.funnel.value("SELECT state FROM code_vector_build_control"), "failed")

    def _seed_upgrade_promotion(self) -> str:
        """An active pair plus a validated candidate pair, and the candidate's confirmation hash."""
        from kaizen_components.code_vectors.profiles import _sha

        hashes = {("file", 1): "a" * 64, ("line", 1): "b" * 64,
                  ("file", 2): "c" * 64, ("line", 2): "d" * 64}
        for scope in ("file", "line"):
            for key, state in ((1, "active"), (2, "ready")):
                seed_profile(self.funnel, scope, key, state,
                             profile_sha256=hashes[(scope, key)], activated=state == "active")
                seed_payload(self.funnel, scope, key, key)
                if scope == "file":
                    self.funnel.execute(
                        "INSERT INTO code_vector_file_status "
                        "(profile_key,file_id,source_sha256,token_count,context_limit,state,"
                        "reason_code,last_checked) VALUES (?,?,?,4,32768,'ready',NULL,?)",
                        (key, key, "d" * 64, EPOCH),
                    )
        seed_build_control(self.funnel, "awaiting_promotion", key=2, revision=1)
        return _sha({"file_profile_sha256": hashes[("file", 2)],
                     "line_profile_sha256": hashes[("line", 2)], "inventory_revision": 1})
