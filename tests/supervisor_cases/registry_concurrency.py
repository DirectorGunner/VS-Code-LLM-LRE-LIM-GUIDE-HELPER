"""Static test mixins for supervisor."""

from __future__ import annotations

from contextlib import ExitStack

from tests._supervisor_support import (
    OwnershipRegistry,
    OwnershipStateError,
    Path,
    WRITER_MARKER_KEY,
    WorkspaceWriterLease,
    _allocate_supervisor_fixture,
    _runtime_dir,
    hashlib,
    json,
    threading,
)
class OwnershipRegistryAtomicityTestPart1:
    def setUp(self) -> None:
        self.root = _allocate_supervisor_fixture(self, "supervisor_ownership")
        self.path = _runtime_dir(self.root) / "owned_runs.json"
        self.registry = OwnershipRegistry(self.path, workspace_root=self.root)
        self.addCleanup(self.registry.close)

    def test_concurrent_rmw_preserves_unrelated_entries_and_valid_json(self) -> None:
        barrier = threading.Barrier(17)
        errors: list[BaseException] = []

        def record(index: int) -> None:
            try:
                barrier.wait()
                self.registry.record_run(f"ar_{index:02d}", pid=1000 + index, nonce=f"n{index}")
            except BaseException as error:  # noqa: BLE001 -- thread failures must reach the assertion
                errors.append(error)

        threads = [threading.Thread(target=record, args=(index,)) for index in range(16)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(set(self.registry.runs()), {f"ar_{index:02d}" for index in range(16)})
        self.assertIsInstance(json.loads(self.path.read_text(encoding="utf-8")), dict)

        clears = [threading.Thread(target=self.registry.clear_run, args=(f"ar_{index:02d}",))
                  for index in range(0, 16, 2)]
        for thread in clears:
            thread.start()
        for thread in clears:
            thread.join()
        self.assertEqual(set(self.registry.runs()), {f"ar_{index:02d}" for index in range(1, 16, 2)})

    def test_malformed_registry_is_refused_without_overwrite(self) -> None:
        original = "{malformed-json\n"
        self.path.write_text(original, encoding="utf-8")
        with self.assertRaises(OwnershipStateError):
            self.registry.record_run("ar_new", pid=1, nonce="n")
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)

    def test_dead_writer_marker_recovers_but_live_marker_stays_closed(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, denial = first.acquire("ask")
        self.assertIsNone(denial)
        self.assertIsNotNone(claim)
        self.assertIn(WRITER_MARKER_KEY, self.registry.load())

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda pid: pid == 111))
        self.assertTrue(restarted.recovery_required)
        self.assertEqual(restarted.acquire("ask")[1]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")

        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertNotIn(WRITER_MARKER_KEY, self.registry.load())
        recovered, denial = restarted.acquire("ask")
        self.assertIsNone(denial)
        self.assertIsNotNone(recovered)
        self.assertTrue(restarted.release(recovered.claim_id))

    def test_pending_spawn_never_auto_clears_after_owner_death(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("ask")
        self.assertIsNotNone(claim)
        first.begin_spawn(claim.claim_id)

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertTrue(restarted.recovery_required)
        marker = self.registry.writer_marker()
        self.assertIsNotNone(marker)
        self.assertTrue(marker["spawn_pending"])

    def test_tracked_child_must_be_proven_dead_before_restart_clears(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("ask")
        self.assertIsNotNone(claim)
        first.begin_spawn(claim.claim_id)
        first.track_spawned_child(claim.claim_id, 333)

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda pid: pid == 333))
        self.assertTrue(restarted.recovery_required)
        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertIsNone(self.registry.writer_marker())

    @staticmethod
    def _apply_state(pid: int, *, phase: str = "staging", staged: bool = True) -> dict:
        """Build the canonical staged-target recovery journal used by writer-lease reconciliation tests."""
        content = b"final"
        return {
            "phase": phase,
            "staged": [{
                "path": f".target.txt.kaizen-{pid}-0-{'a' * 24}.tmp",
                "sha256": hashlib.sha256(content).hexdigest(),
                "bytes": len(content),
            }] if staged else [],
            "targets": [{
                "path": "target.txt",
                "base_exists": False,
                "base_sha256": None,
                "final_exists": True,
                "final_sha256": hashlib.sha256(content).hexdigest(),
            }],
        }

    def test_apply_journal_accepts_only_monotonic_immutable_phase_graph(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("plan")
        self.assertIsNotNone(claim)
        staging = self._apply_state(111)
        mutating = {**staging, "phase": "mutating"}
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, staging))
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, staging))
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, mutating))
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, mutating))
        (self.root / "target.txt").write_bytes(b"final")
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, None))
        self.assertTrue(lease.release(claim.claim_id))

    def test_deletion_only_journal_allows_zero_staged_in_both_phases(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("plan")
        staging = self._apply_state(111, staged=False)
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, staging))
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, {**staging, "phase": "mutating"}))
        (self.root / "target.txt").write_bytes(b"final")
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, None))

    def test_invalid_transition_retains_last_journal_and_durably_refuses_release(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("plan")
        staging = self._apply_state(111)
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, staging))
        drifted = json.loads(json.dumps(staging))
        drifted["targets"][0]["final_sha256"] = "b" * 64
        self.assertFalse(lease.set_apply_recovery(claim.claim_id, drifted))
        marker = self.registry.writer_marker()
        self.assertEqual(marker["apply_recovery"], staging)
        self.assertTrue(marker["recovery_required"])
        self.assertFalse(lease.release(claim.claim_id))
        self.assertIsNotNone(self.registry.writer_marker())

    def test_journal_clear_requires_phase_exact_targets_and_absent_staging(self) -> None:
        for name, phase, create_stage, create_target in (
            ("staging-temp-present", "staging", True, False),
            ("mutating-target-still-base", "mutating", False, False),
        ):
            with self.subTest(name=name):
                root = self.root / name
                root.mkdir()
                with ExitStack() as resources:
                    registry = OwnershipRegistry(
                        _runtime_dir(root) / "owned_runs.json", workspace_root=root,
                    )
                    resources.callback(registry.close)
                    lease = WorkspaceWriterLease(
                        registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=root,
                    )
                    resources.callback(lease.close)
                    claim, _ = lease.acquire("plan")
                    staging = self._apply_state(111)
                    self.assertTrue(lease.set_apply_recovery(claim.claim_id, staging))
                    state = staging
                    if phase == "mutating":
                        state = {**staging, "phase": "mutating"}
                        self.assertTrue(lease.set_apply_recovery(claim.claim_id, state))
                    if create_stage:
                        (root / state["staged"][0]["path"]).write_bytes(b"final")
                    if create_target:
                        (root / "target.txt").write_bytes(b"final")
                    self.assertFalse(lease.set_apply_recovery(claim.claim_id, None))
                    self.assertEqual(registry.writer_marker()["apply_recovery"], state)
                    self.assertTrue(registry.writer_marker()["recovery_required"])

    def test_direct_mutating_and_wrong_temp_pid_are_rejected_before_filesystem_action(self) -> None:
        for name, state in (
            ("direct-mutating", self._apply_state(111, phase="mutating")),
            ("wrong-pid", self._apply_state(222)),
        ):
            with self.subTest(name=name):
                root = self.root / name
                root.mkdir()
                with ExitStack() as resources:
                    registry = OwnershipRegistry(
                        _runtime_dir(root) / "owned_runs.json", workspace_root=root,
                    )
                    resources.callback(registry.close)
                    lease = WorkspaceWriterLease(
                        registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=root,
                    )
                    resources.callback(lease.close)
                    claim, _ = lease.acquire("plan")
                    self.assertFalse(lease.set_apply_recovery(claim.claim_id, state))
                    self.assertTrue(lease.recovery_required)

    def test_stale_apply_callback_does_not_poison_a_later_claim(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        old, _ = lease.acquire("plan")
        self.assertTrue(lease.release(old.claim_id))
        current, _ = lease.acquire("plan")
        self.assertFalse(lease.set_apply_recovery(old.claim_id, self._apply_state(111)))
        self.assertFalse(lease.recovery_required)
        self.assertEqual(self.registry.writer_marker()["claim_id"], current.claim_id)
        self.assertTrue(lease.release(current.claim_id))

    def test_dead_staging_journal_cleans_only_exact_temp_then_clears(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        state = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, state))
        staged = self.root / state["staged"][0]["path"]
        staged.write_bytes(b"final")
        unrelated = self.root / f".target.txt.kaizen-111-9-{'b' * 24}.tmp"
        unrelated.write_bytes(b"final")

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertFalse(staged.exists())
        self.assertEqual(unrelated.read_bytes(), b"final")
        self.assertIsNone(self.registry.writer_marker())

    def test_dead_mutating_journal_clears_when_all_targets_are_exact_final(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        staging = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, staging))
        self.assertTrue(first.set_apply_recovery(claim.claim_id, {**staging, "phase": "mutating"}))
        (self.root / "target.txt").write_bytes(b"final")

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual((self.root / "target.txt").read_bytes(), b"final")
        self.assertIsNone(self.registry.writer_marker())

    def test_dead_journal_mismatch_stays_closed_and_untouched(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        state = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, state))
        staged = self.root / state["staged"][0]["path"]
        staged.write_bytes(b"wrong")

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual(staged.read_bytes(), b"wrong")
        self.assertIsNotNone(self.registry.writer_marker())

    def test_apply_journal_survives_promotion_and_spawn_tracking(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("ask")
        state = self._apply_state(111)
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, state))
        lease.promote(claim.claim_id, session_id="session-1", agent_run_id="run-1")
        lease.begin_spawn(claim.claim_id)
        lease.track_spawned_child(claim.claim_id, 333)
        marker = self.registry.writer_marker()
        self.assertEqual(marker["apply_recovery"], state)
        self.assertEqual(marker["session_id"], "session-1")
        self.assertEqual(marker["child_pids"], [333])

    def test_dead_mutating_all_base_and_missing_stage_clear_without_target_touch(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        staging = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, staging))
        self.assertTrue(first.set_apply_recovery(claim.claim_id, {**staging, "phase": "mutating"}))

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertFalse((self.root / "target.txt").exists())
        self.assertIsNone(self.registry.writer_marker())

    def test_dead_mixed_base_final_targets_retain_marker_and_all_files(self) -> None:
        final_hash = hashlib.sha256(b"final").hexdigest()
        state = {
            "phase": "staging", "staged": [],
            "targets": [
                {"path": name, "base_exists": False, "base_sha256": None,
                 "final_exists": True, "final_sha256": final_hash}
                for name in ("one.txt", "two.txt")
            ],
        }
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        self.assertTrue(first.set_apply_recovery(claim.claim_id, state))
        self.assertTrue(first.set_apply_recovery(claim.claim_id, {**state, "phase": "mutating"}))
        (self.root / "one.txt").write_bytes(b"final")

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual((self.root / "one.txt").read_bytes(), b"final")
        self.assertFalse((self.root / "two.txt").exists())
        self.assertIsNotNone(self.registry.writer_marker())

    def test_malformed_dead_apply_journal_is_never_cleared(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        marker = self.registry.writer_marker()
        marker["apply_recovery"] = {"phase": "staging", "staged": [], "targets": []}
        self.registry.put_writer_marker(marker)

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual(self.registry.writer_marker()["claim_id"], claim.claim_id)

    def test_apply_journal_with_unrelated_cleanup_paths_is_not_auto_reconciled(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        state = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, state))
        staged = self.root / state["staged"][0]["path"]
        staged.write_bytes(b"final")
        self.assertTrue(first.require_recovery("unrelated uncertainty", cleanup_paths=("other.tmp",)))

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual(staged.read_bytes(), b"final")
        self.assertIsNotNone(self.registry.writer_marker())

    def test_apply_journal_accepts_exact_staged_cleanup_path_subset_on_restart(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        state = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, state))
        staged_path = state["staged"][0]["path"]
        staged = self.root / staged_path
        staged.write_bytes(b"final")
        self.assertTrue(first.require_recovery(
            "staged workspace mutation cleanup could not be proven",
            cleanup_paths=(staged_path,),
        ))

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertFalse(staged.exists())
        self.assertIsNone(self.registry.writer_marker())
