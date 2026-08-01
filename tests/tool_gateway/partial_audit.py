"""Static test mixins for tool_gateway."""

from __future__ import annotations

from tests._tool_gateway_support import (
    BrokerApprovalResult,
    PROPOSE_CHANGES,
    ToolGateway,
    WorkspaceProposalExecutor,
    _decision,
    mock,
    policy,
)
class ToolGatewayTestPart3:

    def test_independent_partial_audit_dominates_executor_false(self) -> None:
        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "DENIED",
                    "partial_apply": True,
                    "mismatches": [{"path": "partial.txt", "reason": "final_state_mismatch"}],
                },
            ),
            proposal_executor=lambda _proposal: {
                "status": "DENIED",
                "code": "DENIED_APPROVAL_STALE_RERUN_REQUIRED",
                "partial_apply": False,
                "mismatches": [],
            },
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "partial.txt", "content": "x"}]},
            self.context,
        )

        self.assertTrue(result["partial_apply"])
        self.assertEqual(result["apply_extent"], "partial")
        self.assertEqual(result["mismatches"][0]["path"], "partial.txt")

    def test_complete_post_apply_extent_does_not_fabricate_partial_for_recovery_denial(self) -> None:
        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "OK", "apply_extent": "complete",
                    "partial_apply": False, "mismatches": [],
                },
            ),
            proposal_executor=lambda _proposal: {
                "status": "DENIED",
                "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                "partial_apply": False,
                "mismatches": [],
            },
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "complete.txt", "content": "x"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(result["apply_extent"], "complete")
        self.assertFalse(result["partial_apply"])

    def test_authoritative_none_or_complete_extent_overrides_prepared_executor_partial_claim(self) -> None:
        class Prepared:
            baselines = ()

            @staticmethod
            def apply(_approved):
                return {
                    "status": "DENIED",
                    "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    "partial_apply": True,
                    "mismatches": [],
                }

        class Executor:
            @staticmethod
            def prepare(_proposal):
                return Prepared()

        for extent, status in (("none", "DENIED"), ("complete", "OK")):
            with self.subTest(extent=extent):
                result = self.gateway(
                    approval_broker=lambda request, value=extent, audit_status=status: BrokerApprovalResult(
                        "approved",
                        updated_input=request["diff_request"]["updated_input"],
                        post_apply=lambda: {
                            "status": audit_status, "apply_extent": value,
                            "partial_apply": False, "mismatches": [],
                        },
                    ),
                    proposal_executor=Executor(),
                ).execute(
                    PROPOSE_CHANGES,
                    {"changes": [{"kind": "create", "path": "exact.txt", "content": "x"}]},
                    self.context,
                )

                self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
                self.assertEqual(result["apply_extent"], extent)
                self.assertFalse(result["partial_apply"])

    def test_prepared_executor_cleanup_uncertainty_does_not_override_complete_audit_extent(self) -> None:
        class Prepared:
            baselines = ()

            @staticmethod
            def apply(_approved):
                return {
                    "status": "DENIED",
                    "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    "partial_apply": False,
                    "mismatches": [{"path": "", "reason": "staged_cleanup_unproven"}],
                }

        class Executor:
            @staticmethod
            def prepare(_proposal):
                return Prepared()

        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "OK", "apply_extent": "complete",
                    "partial_apply": False, "mismatches": [],
                },
            ),
            proposal_executor=Executor(),
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "uncertain.txt", "content": "x"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self.assertEqual(result["apply_extent"], "complete")
        self.assertFalse(result["partial_apply"])
        self.assertTrue(result["mismatch_evidence_uncertain"])

    def test_revision_two_nested_content_rebinds_to_exact_approved_base_and_applies(self) -> None:
        target = self.root / "rebased.txt"
        target.write_text("a\nold\nz\n", encoding="utf-8")
        executor = WorkspaceProposalExecutor(self.root, recovery_callback=lambda _state: True)
        audit = mock.Mock(side_effect=lambda: {
            "status": "OK" if target.read_text(encoding="utf-8") == "external\na\nnew\nz\n" else "DENIED",
            "partial_apply": False,
            "mismatches": [],
        })

        def broker(request):
            target.write_text("external\na\nold\nz\n", encoding="utf-8")
            approved = {
                "summary": request["diff_request"]["updated_input"]["summary"],
                "changes": [{
                    "kind": "modify", "path": "rebased.txt", "content": "external\na\nnew\nz\n",
                }],
            }
            contract = self.proposal_baselines(approved)
            return BrokerApprovalResult(
                "approved",
                updated_input=approved,
                post_apply=audit,
                approval_revision=2,
                snapshot_set_sha256="a" * 64,
                approved_bases=contract,
            )

        result = self.gateway(
            approval_broker=broker,
            proposal_executor=executor,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "modify", "path": "rebased.txt", "content": "a\nnew\nz\n"}]},
            self.context,
        )

        self.assertEqual(result["status"], "OK", result)
        self.assertEqual(target.read_text(encoding="utf-8"), "external\na\nnew\nz\n")
        audit.assert_called_once_with()

    def test_revision_two_rejects_every_non_content_structural_change_and_audits(self) -> None:
        first = self.root / "first.txt"
        second = self.root / "second.txt"
        proposal = {
            "summary": "same structure",
            "changes": [
                {"kind": "modify", "path": "first.txt", "content": "new-first"},
                {"kind": "modify", "path": "second.txt", "content": "new-second"},
            ],
        }
        cases = {
            "summary": {**proposal, "summary": "changed summary"},
            "reordered": {**proposal, "changes": list(reversed(proposal["changes"]))},
            "missing": {**proposal, "changes": proposal["changes"][:1]},
            "path": {**proposal, "changes": [
                {"kind": "modify", "path": "third.txt", "content": "new-first"},
                proposal["changes"][1],
            ]},
            "kind": {**proposal, "changes": [
                {"kind": "create", "path": "first.txt", "content": "new-first"},
                proposal["changes"][1],
            ]},
            "extra_key": {**proposal, "changes": [
                {**proposal["changes"][0], "old_path": "old.txt"},
                proposal["changes"][1],
            ]},
        }
        for name, approved in cases.items():
            with self.subTest(name=name):
                first.write_text("old-first", encoding="utf-8")
                second.write_text("old-second", encoding="utf-8")
                audit = mock.Mock(return_value={"status": "OK", "partial_apply": False, "mismatches": []})
                result = self.gateway(
                    approval_broker=lambda _request, value=approved, callback=audit: BrokerApprovalResult(
                        "approved",
                        updated_input=value,
                        post_apply=callback,
                        approval_revision=2,
                    ),
                    proposal_executor=WorkspaceProposalExecutor(self.root),
                ).execute(PROPOSE_CHANGES, proposal, self.context)
                self.assertEqual(result["code"], "DENIED_APPROVAL_BODY_INVALID", result)
                self.assertTrue(result["fatal"])
                self.assertFalse(result["partial_apply"])
                self.assertEqual(first.read_text(encoding="utf-8"), "old-first")
                self.assertEqual(second.read_text(encoding="utf-8"), "old-second")
                audit.assert_called_once_with()

    def test_approved_base_change_before_reprepare_is_denied_without_apply(self) -> None:
        target = self.root / "base-race.txt"
        target.write_text("approved-base", encoding="utf-8")
        executor = WorkspaceProposalExecutor(self.root)
        audit = mock.Mock(return_value={
            "status": "DENIED", "partial_apply": False,
            "mismatches": [{"path": "base-race.txt", "reason": "not_applied"}],
        })

        def broker(request):
            approved = request["diff_request"]["updated_input"]
            contract = self.proposal_baselines(approved)
            target.write_text("changed-after-validation", encoding="utf-8")
            return BrokerApprovalResult(
                "approved",
                updated_input=approved,
                post_apply=audit,
                approval_revision=1,
                snapshot_set_sha256="b" * 64,
                approved_bases=contract,
            )

        result = self.gateway(
            approval_broker=broker,
            proposal_executor=executor,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "modify", "path": "base-race.txt", "content": "proposed"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED", result)
        self.assertFalse(result["partial_apply"])
        self.assertEqual(target.read_text(encoding="utf-8"), "changed-after-validation")
        audit.assert_called_once_with()

    def test_approved_base_change_after_reprepare_is_caught_by_executor_rehash(self) -> None:
        target = self.root / "late-race.txt"
        target.write_text("approved-base", encoding="utf-8")

        class RacingExecutor(WorkspaceProposalExecutor):
            def __init__(self, root: Path) -> None:
                super().__init__(root)
                self.calls = 0

            def prepare(self, value):
                self.calls += 1
                prepared = super().prepare(value)
                if self.calls != 2:
                    return prepared

                class RacePrepared:
                    baselines = prepared.baselines

                    @staticmethod
                    def apply(approved):
                        target.write_text("changed-after-reprepare", encoding="utf-8")
                        return prepared.apply(approved)

                return RacePrepared()

        executor = RacingExecutor(self.root)
        audit = mock.Mock(return_value={
            "status": "DENIED", "partial_apply": False,
            "mismatches": [{"path": "late-race.txt", "reason": "not_applied"}],
        })

        def broker(request):
            approved = request["diff_request"]["updated_input"]
            return BrokerApprovalResult(
                "approved",
                updated_input=approved,
                post_apply=audit,
                approval_revision=1,
                snapshot_set_sha256="c" * 64,
                approved_bases=self.proposal_baselines(approved),
            )

        result = self.gateway(
            approval_broker=broker,
            proposal_executor=executor,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "modify", "path": "late-race.txt", "content": "proposed"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED", result)
        self.assertFalse(result["partial_apply"])
        self.assertEqual(target.read_text(encoding="utf-8"), "changed-after-reprepare")
        audit.assert_called_once_with()

    def test_proposal_policy_deny_never_reaches_broker(self) -> None:
        broker = mock.Mock(side_effect=AssertionError("must not broker"))

        def decide(_action, _epoch):
            return _decision(policy.DENY, invariant_id="INV_PROTECTED_PATH")

        result = ToolGateway(self.root, decide=decide, approval_broker=broker).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(result["code"], "INV_PROTECTED_PATH")
        broker.assert_not_called()

    def test_proposal_without_authoritative_executor_fails_before_broker_or_mutation(self) -> None:
        target = self.root / "stale.txt"
        target.write_text("before", encoding="utf-8")
        broker = mock.Mock(side_effect=AssertionError("missing executor must not broker"))

        result = self.gateway(policy.ASK, approval_broker=broker).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "modify", "path": "stale.txt", "content": "after"}]},
            self.context,
        )

        self.assertEqual(result["code"], "DENIED_TOOL_UNSUPPORTED")
        self.assertTrue(result["fatal"])
        self.assertEqual(target.read_text(encoding="utf-8"), "before")
        broker.assert_not_called()

    def test_proposal_revalidates_broker_updated_input_before_executor(self) -> None:
        executor = mock.Mock(side_effect=AssertionError("must not execute"))
        result = self.gateway(
            approval_broker=lambda _request: BrokerApprovalResult(
                "approved",
                updated_input={"changes": [{"kind": "create", "path": "other.txt", "content": "x"}]},
                post_apply=lambda: {"status": "OK"},
            ),
            proposal_executor=executor,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "expected.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(result["code"], "DENIED_APPROVAL_BODY_INVALID")
        self.assertTrue(result["fatal"])
        executor.assert_not_called()

    def test_partial_apply_audit_is_fatal(self) -> None:
        mismatches = [{
            "path": "x.txt", "expected_exists": True, "actual_exists": False,
            "expected_sha256": "a" * 64, "actual_sha256": None,
        }]
        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {"status": "DENIED", "partial_apply": True, "mismatches": mismatches},
            ),
            proposal_executor=lambda _value: {"status": "OK"},
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(result["code"], "DENIED_APPROVAL_STALE_RERUN_REQUIRED")
        self.assertTrue(result["fatal"])
        self.assertTrue(result["partial_apply"])
        self.assertEqual(result["apply_extent"], "partial")
        self.assertEqual(result["mismatches"], [{**mismatches[0], "reason": "final_state_mismatch"}])
        self.assertEqual(result["mismatch_count"], 1)
        self.assertTrue(result["mismatch_evidence_complete"])
        self.assertFalse(result["mismatch_evidence_uncertain"])
