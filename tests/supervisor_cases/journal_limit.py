"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    OwnershipRegistry,
    OwnershipStateError,
    WorkspaceProposalExecutor,
    WorkspaceWriterLease,
    _runtime_dir,
    hashlib,
    json,
    mock,
    os,
)
class OwnershipRegistryAtomicityTestPart2:

    def test_exact_sixty_four_mib_staged_journal_fits_private_bounds(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("plan")
        parent = "/".join(("😀" * 240, "😁" * 240, "😂" * 240))
        targets = []
        staged = []
        digest = "a" * 64
        for index in range(128):
            name = f"{'😃' * 180}-{index}.txt"
            target = f"{parent}/{name}"
            targets.append({
                "path": target, "base_exists": False, "base_sha256": None,
                "final_exists": True, "final_sha256": digest,
            })
            if index < 8:
                staged.append({
                    "path": f"{parent}/.{name}.kaizen-111-{index}-{'b' * 24}.tmp",
                    "sha256": digest, "bytes": 8 * 1024 * 1024,
                })
        state = {"phase": "staging", "staged": staged, "targets": targets}
        encoded = json.dumps(state, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        self.assertLessEqual(len(encoded), 4 * 1024 * 1024)
        self.assertTrue(lease.set_apply_recovery(claim.claim_id, state))
        self.assertLessEqual(self.path.stat().st_size, 8 * 1024 * 1024)

    def test_one_hundred_twenty_eight_staged_descriptors_over_aggregate_are_refused(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("plan")
        digest = "a" * 64
        targets = []
        staged = []
        for index in range(128):
            target = f"target-{index}.txt"
            targets.append({
                "path": target, "base_exists": False, "base_sha256": None,
                "final_exists": True, "final_sha256": digest,
            })
            staged.append({
                "path": f".target-{index}.txt.kaizen-111-{index}-{'b' * 24}.tmp",
                "sha256": digest, "bytes": 524_289,
            })
        self.assertFalse(lease.set_apply_recovery(claim.claim_id, {
            "phase": "staging", "staged": staged, "targets": targets,
        }))
        self.assertTrue(lease.recovery_required)

    def test_target_recovery_reads_stop_at_aggregate_bound(self) -> None:
        targets = []
        for name in ("one.txt", "two.txt"):
            payload = b"12345"
            (self.root / name).write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            targets.append({
                "path": name, "base_exists": True, "base_sha256": digest,
                "final_exists": True, "final_sha256": digest,
            })
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        self.assertTrue(first.set_apply_recovery(claim.claim_id, {
            "phase": "staging", "staged": [], "targets": targets,
        }))
        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        with mock.patch(
            "kaizen_components.orchestration.writer_lease_lifecycle.acquire_and_release."
            "MAX_APPLY_STAGED_TOTAL_BYTES", 8,
        ):
            self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertIsNotNone(self.registry.writer_marker())

    def test_target_descriptor_cannot_be_absent_in_both_base_and_final(self) -> None:
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = lease.acquire("plan")
        state = self._apply_state(111, staged=False)
        state["targets"][0].update({
            "base_exists": False, "base_sha256": None,
            "final_exists": False, "final_sha256": None,
        })
        self.assertFalse(lease.set_apply_recovery(claim.claim_id, state))
        self.assertTrue(lease.recovery_required)

    def test_missing_stage_that_reappears_before_marker_clear_stays_closed(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("plan")
        state = self._apply_state(111)
        self.assertTrue(first.set_apply_recovery(claim.claim_id, state))
        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        staged_path = state["staged"][0]["path"]
        original = restarted._recovery_file_state
        staged_reads = 0

        def reappear(raw_path: str, *, max_bytes: int = 8 * 1024 * 1024):
            nonlocal staged_reads
            if raw_path == staged_path:
                staged_reads += 1
                if staged_reads == 2:
                    (self.root / staged_path).write_bytes(b"final")
            return original(raw_path, max_bytes=max_bytes)

        with mock.patch.object(restarted, "_recovery_file_state", side_effect=reappear):
            self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual((self.root / staged_path).read_bytes(), b"final")
        self.assertIsNotNone(self.registry.writer_marker())

    def test_oversize_registry_candidate_is_refused_without_overwrite(self) -> None:
        self.registry.record_run("small", pid=1, nonce="n")
        before = self.path.read_bytes()
        with mock.patch(
            "kaizen_components.orchestration.writer_lease_support.MAX_OWNERSHIP_REGISTRY_BYTES", 512,
        ):
            with self.assertRaises(OwnershipStateError):
                self.registry.record_run("large", pid=2, nonce="x" * 1_024)
        self.assertEqual(self.path.read_bytes(), before)

    def test_writer_lease_uses_distinct_shared_authority_for_a_bound_workspace(self) -> None:
        from kaizen_components.orchestration.artifact_cache import ArtifactCache
        from kaizen_components.orchestration.diff_snapshots import DiffSnapshotManager

        other = self.root / "other"
        other.mkdir()
        lease = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=other,
        )
        self.addCleanup(lease.close)
        manager = DiffSnapshotManager(
            other, ArtifactCache(other), workspace_path_authority=lease.workspace_authority,
        )
        self.assertIs(manager._workspace_path_authority, lease.workspace_authority)
        self.assertIsNot(lease.workspace_authority, self.registry.authority)
        with lease.workspace_authority.exclusive():
            claim, denial = lease.acquire("ask")
        self.assertIsNone(denial)
        self.assertEqual(self.registry.writer_marker()["workspace_root"], str(other.resolve()))
        self.assertTrue(lease.release(claim.claim_id))

    def test_writer_marker_workspace_mismatch_stays_closed_and_untouched(self) -> None:
        first_root = self.root / "first-workspace"
        second_root = self.root / "second-workspace"
        first_root.mkdir()
        second_root.mkdir()
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=first_root,
        )
        claim, denial = first.acquire("ask")
        self.assertIsNone(denial)
        marker = self.registry.writer_marker()
        first.close()

        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=second_root,
        )
        self.addCleanup(restarted.close)
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertTrue(restarted.recovery_required)
        self.assertEqual(self.registry.writer_marker(), marker)
        self.assertEqual(restarted.acquire("ask")[1]["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(claim.claim_id, marker["claim_id"])

    def test_legacy_writer_marker_is_accepted_only_when_registry_and_workspace_roots_match(self) -> None:
        first = WorkspaceWriterLease(
            self.registry, pid=111, nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        claim, _ = first.acquire("ask")
        marker = self.registry.writer_marker()
        marker.pop("workspace_root")
        self.registry.put_writer_marker(marker)
        restarted = WorkspaceWriterLease(
            self.registry, pid=222, nonce="second", clock=lambda: "t2", workspace_root=self.root,
        )
        self.assertTrue(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertIsNone(self.registry.writer_marker())
        self.assertEqual(claim.claim_id, marker["claim_id"])

        legacy_owner = WorkspaceWriterLease(
            self.registry, pid=333, nonce="third", clock=lambda: "t3", workspace_root=self.root,
        )
        legacy_claim, _ = legacy_owner.acquire("ask")
        legacy_marker = self.registry.writer_marker()
        legacy_marker.pop("workspace_root")
        self.registry.put_writer_marker(legacy_marker)
        other = self.root / "legacy-other"
        other.mkdir()
        mismatched = WorkspaceWriterLease(
            self.registry, pid=444, nonce="fourth", clock=lambda: "t4", workspace_root=other,
        )
        self.addCleanup(mismatched.close)
        self.assertFalse(mismatched.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertEqual(self.registry.writer_marker(), legacy_marker)
        self.assertEqual(legacy_claim.claim_id, legacy_marker["claim_id"])

    def test_plan_first_write_acquires_claim_before_recovery_factory_snapshot(self) -> None:
        from kaizen_components.orchestration import policy
        from kaizen_components.orchestration.adapters import BrokerApprovalResult
        from kaizen_components.orchestration.session_drive import DrivenSession, WriterClaimBinding
        from kaizen_components.orchestration.supervisor import Supervisor
        from kaizen_components.orchestration.tool_gateway import PROPOSE_CHANGES, ToolContext, ToolGateway
        from kaizen_components.orchestration.proposal_executor import WorkspaceProposalExecutor

        lease = WorkspaceWriterLease(
            self.registry, pid=os.getpid(), nonce="first", clock=lambda: "t1", workspace_root=self.root,
        )
        supervisor = Supervisor.__new__(Supervisor)
        supervisor._writer_lease = lease
        binding = WriterClaimBinding()
        adapter = object()
        session = DrivenSession(
            "session-plan", "run-plan", adapter, "local_llm", 30.0,
            permission_mode="plan", writer_claim_binding=binding,
        )
        snapshot = policy.build_policy_snapshot(
            "local_llm", "plan", str(self.root), [str(self.root / "plan.txt")], [],
            protected_paths=[], vendor_config_paths=[],
        )
        gateway = ToolGateway(
            self.root,
            decide=lambda _action, _epoch: policy.Decision(
                result=policy.ASK, reason="exercise Plan first-write lease", dedupe_key="plan-write",
            ),
            approval_broker=lambda request: BrokerApprovalResult(
                "approved", updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {"status": "OK", "partial_apply": False, "mismatches": []},
            ),
            mutation_guard=lambda action: supervisor._guard_session_mutation(session, snapshot, action),
            proposal_executor=WorkspaceProposalExecutor(self.root),
            recovery_callback_factory=supervisor._writer_apply_recovery_factory(binding),
        )
        self.addCleanup(gateway.close)
        context = ToolContext(policy.Actor("local_llm", "session-plan", 0, "turn-plan"), 0, "tool-plan")

        result = gateway.execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "plan.txt", "content": "governed"}]},
            context,
        )

        self.assertEqual(result["status"], "OK", result)
        self.assertIsNotNone(session.writer_claim_token)
        self.assertEqual(binding.current(), session.writer_claim_token)
        self.assertFalse(lease.apply_recovery_active)
        self.assertTrue(lease.release(session.writer_claim_token))

    def test_executor_crash_journals_reconcile_only_from_exact_whole_request_state(self) -> None:
        cases = ("modify-gap", "rename-mixed", "backup-cleanup", "create-all-base")
        for case in cases:
            with self.subTest(case=case):
                root = self.root / case
                root.mkdir()
                registry = OwnershipRegistry(
                    _runtime_dir(root) / "owned_runs.json", workspace_root=root,
                )
                lease = WorkspaceWriterLease(
                    registry, pid=os.getpid(), nonce="first", clock=lambda: "t1",
                    workspace_root=root,
                )
                claim, denial = lease.acquire("plan")
                self.assertIsNone(denial)
                executor = WorkspaceProposalExecutor(
                    root,
                    recovery_callback=lambda state, token=claim.claim_id: lease.set_apply_recovery(
                        token, state,
                    ),
                    path_authority=registry.authority,
                )
                try:
                    if case == "modify-gap":
                        target = root / "target.txt"
                        target.write_text("base", encoding="utf-8")
                        proposal = {"changes": [
                            {"kind": "modify", "path": "target.txt", "content": "final"},
                        ]}
                        with mock.patch.object(
                            executor, "_promote_staged", side_effect=OSError("injected gap"),
                        ):
                            result = executor.prepare(proposal).apply(proposal)
                        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
                        self.assertFalse(target.exists())
                        expected_reconcile = False
                    elif case == "rename-mixed":
                        source = root / "old.txt"
                        source.write_text("base", encoding="utf-8")
                        proposal = {"changes": [
                            {"kind": "rename", "old_path": "old.txt", "path": "new.txt"},
                        ]}
                        original_unlink = executor._unlink_baseline

                        def fail_source(path, baseline):
                            if path == source:
                                raise OSError("injected mixed rename")
                            return original_unlink(path, baseline)

                        with mock.patch.object(executor, "_unlink_baseline", side_effect=fail_source):
                            result = executor.prepare(proposal).apply(proposal)
                        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
                        self.assertTrue(source.exists())
                        self.assertTrue((root / "new.txt").exists())
                        expected_reconcile = False
                    elif case == "backup-cleanup":
                        target = root / "target.txt"
                        target.write_text("base", encoding="utf-8")
                        proposal = {"changes": [
                            {"kind": "modify", "path": "target.txt", "content": "final"},
                        ]}
                        original_cleanup = executor._cleanup_staged
                        with mock.patch.object(
                            executor,
                            "_cleanup_staged",
                            side_effect=lambda item: False if not item.promote else original_cleanup(item),
                        ):
                            result = executor.prepare(proposal).apply(proposal)
                        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
                        self.assertEqual(target.read_text(encoding="utf-8"), "final")
                        expected_reconcile = True
                    else:
                        proposal = {"changes": [
                            {"kind": "create", "path": "target.txt", "content": "final"},
                        ]}
                        with mock.patch.object(
                            executor, "_promote_staged", side_effect=OSError("injected first promote"),
                        ):
                            result = executor.prepare(proposal).apply(proposal)
                        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
                        self.assertFalse((root / "target.txt").exists())
                        expected_reconcile = True

                    before_paths = sorted(path.name for path in root.rglob("*.kaizen-*.tmp"))
                    self.assertTrue(before_paths)
                    restarted = WorkspaceWriterLease(
                        registry, pid=222, nonce="second", clock=lambda: "t2",
                        workspace_root=root,
                    )
                    self.assertEqual(
                        restarted.reconcile_after_orphan_sweep(lambda _pid: False),
                        expected_reconcile,
                    )
                    if expected_reconcile:
                        self.assertIsNone(registry.writer_marker())
                        self.assertEqual(list(root.rglob("*.kaizen-*.tmp")), [])
                    else:
                        self.assertIsNotNone(registry.writer_marker())
                        self.assertEqual(
                            sorted(path.name for path in root.rglob("*.kaizen-*.tmp")),
                            before_paths,
                        )
                finally:
                    executor.close()
                    registry.close()
