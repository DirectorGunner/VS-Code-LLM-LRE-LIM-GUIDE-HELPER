"""Focused contracts for the standalone filesystem-only aggregate auditor."""

from __future__ import annotations

import hashlib
import json
import unittest
from copy import deepcopy
from pathlib import Path

from tests import workspace_code_audit as audit
from tests._fixture_isolation import temp_test_root
from kaizen_components.workspace_allocation import cleanup_test_context, resolve_test_context


class WorkspaceCodeAuditTest(unittest.TestCase):
    @staticmethod
    def finding_contract(
        severity: str = "MUST",
        disposition: str | None = None,
    ) -> tuple[dict[str, object], list[dict[str, object]]]:
        finding = audit.make_finding(
            "file-name-length",
            "ARC-060",
            severity,
            "sample.py",
            None,
            65,
            64,
            "code file name is 65; MUST limit is 64",
            "a" * 64,
        )
        serialized = audit._finding_json(finding)
        violations: list[dict[str, object]] = []
        should_findings: list[dict[str, object]] = []
        if severity == "MUST":
            violations.append(serialized)
        else:
            should_findings.append({**serialized, "owner_disposition": disposition})
        status = "FAIL" if severity == "MUST" else "PASS"
        summary: dict[str, object] = {
            "architecture_sha256": "b" * 64,
            "audit_subject": audit.AUDIT_SUBJECT,
            "checked_at": "2026-08-01T00:00:00.000000Z",
            "file_count": 1,
            "inventory_sha256": "c" * 64,
            "ledger_sha256": "d" * 64,
            "must_violation_count": 1 if severity == "MUST" else 0,
            "schema_version": audit.SCHEMA_VERSION,
            "should_finding_count": 1 if severity == "SHOULD" else 0,
            "status": status,
            "token_error": None,
            "violations": violations,
            "should_findings": should_findings,
        }
        row: dict[str, object] = {
            "applicable_test_lane": "core",
            "blank_lines": 0,
            "code_lines": 1,
            "comment_lines": 0,
            "finding_ids": [finding.finding_id],
            "language": "python",
            "maximum_line_length": 1,
            "naming_path_depth_result": {
                "finding_ids": [finding.finding_id],
                "status": "FAIL" if severity == "MUST" else "REVIEW",
            },
            "relative_path": "sample.py",
            "role": "source",
            "sha256": "a" * 64,
            "status": "FAIL" if severity == "MUST" else "REVIEW",
            "syntax_static_result": {"finding_ids": [], "status": "PASS"},
            "token_result": {"count": 1, "error": None, "status": "PASS"},
        }
        return summary, [row]

    def test_inventory_hash_is_order_sensitive_and_canonical(self) -> None:
        pairs = (("a.py", "0" * 64), ("b.py", "f" * 64))
        expected = hashlib.sha256(
            (f"a.py\t{'0' * 64}\nb.py\t{'f' * 64}").encode("utf-8")
        ).hexdigest()
        self.assertEqual(audit._inventory_hash(pairs), expected)
        self.assertNotEqual(audit._inventory_hash(tuple(reversed(pairs))), expected)

    def test_atomic_write_replaces_complete_file_without_pending_residue(self) -> None:
        with temp_test_root("workspace_code_audit") as root:
            target = root / "result.json"
            target.write_text("old", encoding="utf-8")
            audit._atomic_write(target, "new\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "new\n")
            self.assertFalse(target.with_name(target.name + ".pending").exists())

    def test_invalid_json_produces_a_must_syntax_finding(self) -> None:
        with temp_test_root("workspace_code_audit") as root:
            target = root / "invalid.json"
            target.write_text("{", encoding="utf-8")
            finding = audit._syntax_finding(
                target,
                hashlib.sha256(target.read_bytes()).hexdigest(),
            )
            self.assertIsNotNone(finding)
            self.assertEqual(finding.severity, "MUST")
            self.assertEqual(finding.finding_type, "syntax-static")

    def test_output_directory_requires_exact_allocated_subject(self) -> None:
        context = resolve_test_context(audit.REPOSITORY_ROOT)
        output = context.root / audit.AUDIT_SUBJECT
        output.mkdir()
        try:
            self.assertEqual(audit._validate_output_directory(output), output.resolve(strict=True))
            nested = output / "nested"
            nested.mkdir()
            try:
                with self.assertRaisesRegex(audit.AuditRunError, "must be AI/work"):
                    audit._validate_output_directory(nested)
            finally:
                nested.rmdir()
        finally:
            output.rmdir()
            if context.outer:
                cleanup_test_context(context)

    def test_summary_json_shape_uses_canonical_ascii(self) -> None:
        value = {"z": "é", "a": 1}
        self.assertEqual(audit._canonical_json(value), json.dumps(
            value,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ))

    def test_finding_contract_accepts_exact_must_and_disposed_should_states(self) -> None:
        must_summary, must_rows = self.finding_contract()
        audit._validate_finding_contract(must_summary, must_rows)
        should_summary, should_rows = self.finding_contract("SHOULD", "owner accepts this bounded SHOULD")
        audit._validate_finding_contract(should_summary, should_rows)

    def test_finding_contract_rejects_summary_and_ledger_tampering(self) -> None:
        summary, rows = self.finding_contract()
        cases: list[tuple[str, dict[str, object], list[dict[str, object]], str]] = []

        wrong_id = deepcopy(summary)
        wrong_id["violations"][0]["finding_id"] = "0" * 64  # type: ignore[index]
        cases.append(("finding-id", wrong_id, deepcopy(rows), "finding ID"))

        wrong_count = deepcopy(summary)
        wrong_count["must_violation_count"] = 0
        cases.append(("count", wrong_count, deepcopy(rows), "MUST count"))

        boolean_count = deepcopy(summary)
        boolean_count["must_violation_count"] = True
        cases.append(("boolean-count", boolean_count, deepcopy(rows), "must_violation_count is invalid"))

        wrong_subject = deepcopy(summary)
        wrong_subject["audit_subject"] = "another_subject"
        cases.append(("subject", wrong_subject, deepcopy(rows), "summary subject"))

        wrong_status = deepcopy(summary)
        wrong_status["status"] = "PASS"
        cases.append(("summary-status", wrong_status, deepcopy(rows), "summary status"))

        missing_ledger_id = deepcopy(rows)
        missing_ledger_id[0]["finding_ids"] = []
        cases.append(("ledger-link", deepcopy(summary), missing_ledger_id, "ledger finding IDs"))

        wrong_row_status = deepcopy(rows)
        wrong_row_status[0]["status"] = "PASS"
        cases.append(("ledger-status", deepcopy(summary), wrong_row_status, "ledger status"))

        for label, candidate_summary, candidate_rows, message in cases:
            with self.subTest(label=label), self.assertRaisesRegex(audit.AuditRunError, message):
                audit._validate_finding_contract(candidate_summary, candidate_rows)

    def test_finding_contract_allows_undisposed_should_for_pass(self) -> None:
        summary, rows = self.finding_contract("SHOULD", None)
        audit._validate_finding_contract(summary, rows)
        summary, rows = self.finding_contract("SHOULD", "   ")
        with self.assertRaisesRegex(audit.AuditRunError, "owner disposition"):
            audit._validate_finding_contract(summary, rows)


if __name__ == "__main__":
    unittest.main()
