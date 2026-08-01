"""Static test mixins for tool_gateway."""

from __future__ import annotations

from tests._tool_gateway_support import (
    BrokerApprovalResult,
    PROPOSE_CHANGES,
    hashlib,
    mock,
)
class ToolGatewayTestPart4:

    def test_post_apply_exception_is_explicitly_uncertain(self) -> None:
        def audit():
            raise OSError("audit unavailable")

        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=audit,
            ),
            proposal_executor=lambda _value: {"status": "OK"},
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )

        self.assertTrue(result["fatal"])
        self.assertTrue(result["partial_apply"])
        self.assertEqual(result["apply_extent"], "uncertain")
        self.assertEqual(result["mismatches"], [{
            "path": "", "reason": "post_apply_audit_unavailable",
        }])
        self.assertFalse(result["mismatch_evidence_complete"])
        self.assertTrue(result["mismatch_evidence_uncertain"])

    def test_executor_exception_before_mutation_is_never_claimed_complete(self) -> None:
        def explode(_value):
            raise OSError("executor failed before mutation")

        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {"status": "OK", "partial_apply": False, "mismatches": []},
            ),
            proposal_executor=explode,
        ).execute(
            PROPOSE_CHANGES,
            {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )

        self.assertTrue(result["fatal"])
        self.assertTrue(result["partial_apply"])
        self.assertEqual(result["apply_extent"], "uncertain")
        self.assertEqual(result["mismatches"], [{
            "path": "", "reason": "apply_outcome_uncertain",
        }])
        self.assertFalse(result["mismatch_evidence_complete"])
        self.assertTrue(result["mismatch_evidence_uncertain"])

    def test_executor_exception_after_mutation_retains_exact_audit_rows_plus_uncertainty(self) -> None:
        proposal = {"changes": [
            {"kind": "create", "path": "one.txt", "content": "one"},
            {"kind": "create", "path": "two.txt", "content": "two"},
        ]}

        def mutate_then_explode(_value):
            (self.root / "one.txt").write_text("one", encoding="utf-8")
            raise OSError("executor failed after first mutation")

        exact = {
            "path": "two.txt", "reason": "final_state_mismatch",
            "expected_exists": True, "actual_exists": False,
            "expected_sha256": hashlib.sha256(b"two").hexdigest(), "actual_sha256": None,
        }
        result = self.gateway(
            approval_broker=lambda request: BrokerApprovalResult(
                "approved",
                updated_input=request["diff_request"]["updated_input"],
                post_apply=lambda: {
                    "status": "DENIED", "partial_apply": True, "mismatches": [exact],
                },
            ),
            proposal_executor=mutate_then_explode,
        ).execute(PROPOSE_CHANGES, proposal, self.context)

        self.assertTrue(result["fatal"])
        self.assertTrue(result["partial_apply"])
        self.assertEqual(result["apply_extent"], "uncertain")
        self.assertEqual(result["mismatches"], [
            {"path": "", "reason": "apply_outcome_uncertain"}, exact,
        ])
        self.assertFalse(result["mismatch_evidence_complete"])
        self.assertTrue(result["mismatch_evidence_uncertain"])

    def test_approval_timeout_and_transport_are_fatal_but_explicit_deny_is_not(self) -> None:
        proposal = {"changes": [{"kind": "create", "path": "x.txt", "content": "x"}]}
        executor = mock.Mock(side_effect=AssertionError("denied approval must not execute"))
        timeout = self.gateway(
            approval_broker=lambda _request: {
                "decision": "denied", "code": "DENIED_APPROVAL_TIMEOUT", "fatal": True,
            },
            proposal_executor=executor,
        ).execute(PROPOSE_CHANGES, proposal, self.context)
        self.assertTrue(timeout["fatal"])
        self.assertEqual(timeout["code"], "DENIED_APPROVAL_TIMEOUT")

        def broken(_request):
            raise OSError("transport gone")

        transport = self.gateway(
            approval_broker=broken,
            proposal_executor=executor,
        ).execute(PROPOSE_CHANGES, proposal, self.context)
        self.assertTrue(transport["fatal"])
        self.assertEqual(transport["code"], "ERROR_TOOL_APPROVAL_TRANSPORT")
        executor.assert_not_called()

    def test_proposal_count_content_and_duplicate_path_bounds_are_atomic(self) -> None:
        broker = mock.Mock(side_effect=AssertionError("invalid proposal must not broker"))
        gateway = self.gateway(approval_broker=broker)
        duplicate = gateway.execute(
            PROPOSE_CHANGES,
            {"changes": [
                {"kind": "create", "path": "x.txt", "content": "1"},
                {"kind": "modify", "path": "x.txt", "content": "2"},
            ]},
            self.context,
        )
        self.assertEqual(duplicate["code"], "DENIED_TOOL_INPUT_INVALID")
        with mock.patch(
            "kaizen_components.orchestration.tool_gateway_operations.proposals.PROPOSAL_MAX_SIDE_BYTES",
            1,
        ):
            large = gateway.execute(
                PROPOSE_CHANGES,
                {"changes": [{"kind": "create", "path": "large.txt", "content": "xx"}]},
                self.context,
            )
        self.assertEqual(large["code"], "DENIED_TOOL_TOO_LARGE")
        broker.assert_not_called()
