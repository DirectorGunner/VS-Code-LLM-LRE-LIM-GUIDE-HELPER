"""Exact consistency validation for aggregate workspace audit artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kaizen_components.code_audit.checks import AuditFinding, make_finding


AUDIT_SUBJECT = "workspace_test_isolation"
SCHEMA_VERSION = 1
SCRIPT_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
PATH_FINDINGS = frozenset({
    "directory-name-length",
    "file-name-length",
    "positional-name",
    "repository-path-depth",
    "repository-path-length",
})
_SUMMARY_FIELDS = frozenset({
    "architecture_sha256",
    "audit_subject",
    "checked_at",
    "file_count",
    "inventory_sha256",
    "ledger_sha256",
    "must_violation_count",
    "schema_version",
    "should_finding_count",
    "status",
    "token_error",
    "violations",
    "should_findings",
})
_FINDING_FIELDS = frozenset({
    "arc_id",
    "content_identity",
    "finding_id",
    "finding_type",
    "limit",
    "line",
    "message",
    "observed",
    "path",
    "severity",
})


class AuditRunError(RuntimeError):
    """The aggregate audit could not produce or validate a complete result."""


def finding_applies_to_file(finding: AuditFinding, relative: str) -> bool:
    return finding.path == relative or (
        finding.finding_type in {"directory-name-length", "positional-name"}
        and relative.startswith(finding.path.rstrip("/") + "/")
    )


def _summary_finding(
    raw: Any,
    *,
    severity: str,
    owner_disposition: bool,
) -> tuple[AuditFinding, str | None]:
    """Validate one finding and recompute its stable ID from its identity fields."""

    if not isinstance(raw, dict):
        raise AuditRunError("audit summary contains a malformed finding")
    expected_fields = _FINDING_FIELDS | (
        {"owner_disposition"} if owner_disposition else set()
    )
    if set(raw) != expected_fields:
        raise AuditRunError("audit summary finding fields are invalid")
    text_fields = (
        "arc_id",
        "content_identity",
        "finding_id",
        "finding_type",
        "message",
        "path",
        "severity",
    )
    if any(not isinstance(raw.get(field), str) or not raw[field] for field in text_fields):
        raise AuditRunError("audit summary finding text fields are invalid")
    if raw["severity"] != severity:
        raise AuditRunError(
            f"audit summary {severity} collection contains another severity"
        )
    line = raw["line"]
    if line is not None and (
        isinstance(line, bool) or not isinstance(line, int) or line < 1
    ):
        raise AuditRunError("audit summary finding line is invalid")
    for field in ("observed", "limit"):
        value = raw[field]
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, str))
        ):
            raise AuditRunError(f"audit summary finding {field} is invalid")
    finding = make_finding(
        raw["finding_type"],
        raw["arc_id"],
        raw["severity"],
        raw["path"],
        line,
        raw["observed"],
        raw["limit"],
        raw["message"],
        raw["content_identity"],
    )
    if raw["finding_id"] != finding.finding_id:
        raise AuditRunError(
            "audit summary finding ID does not match its identity fields"
        )
    disposition = raw.get("owner_disposition")
    if disposition is not None and (
        not isinstance(disposition, str) or not disposition.strip()
    ):
        raise AuditRunError(
            "audit SHOULD finding owner disposition must be null or non-empty text"
        )
    return finding, disposition


def _result_contract(
    raw: Any,
    *,
    expected_ids: list[str],
    expected_status: str,
    label: str,
) -> None:
    if not isinstance(raw, dict) or set(raw) != {"finding_ids", "status"}:
        raise AuditRunError(f"audit ledger {label} result fields are invalid")
    if raw["finding_ids"] != expected_ids or raw["status"] != expected_status:
        raise AuditRunError(
            f"audit ledger {label} result disagrees with the summary findings"
        )


def _exact_count(summary: dict[str, Any], field: str, expected: int) -> None:
    value = summary.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AuditRunError(f"audit summary {field} is invalid")
    if value != expected:
        label = "MUST count" if field == "must_violation_count" else "SHOULD count"
        raise AuditRunError(f"audit summary {label} disagrees with its findings")


def validate_finding_contract(
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
) -> None:
    """Prove findings, ledger projections, optional dispositions, counts, and statuses agree."""

    if set(summary) != _SUMMARY_FIELDS:
        raise AuditRunError("audit summary fields are invalid")
    if summary.get("audit_subject") != AUDIT_SUBJECT:
        raise AuditRunError("audit summary subject is invalid")
    if summary.get("schema_version") != SCHEMA_VERSION:
        raise AuditRunError("audit summary schema is invalid")
    _exact_count(summary, "file_count", len(rows))
    violations = summary.get("violations")
    should_findings = summary.get("should_findings")
    if not isinstance(violations, list) or not isinstance(should_findings, list):
        raise AuditRunError("audit summary finding collections must be lists")
    parsed: list[AuditFinding] = []
    for raw in violations:
        finding, _ = _summary_finding(
            raw,
            severity="MUST",
            owner_disposition=False,
        )
        parsed.append(finding)
    for raw in should_findings:
        finding, _ = _summary_finding(
            raw,
            severity="SHOULD",
            owner_disposition=True,
        )
        parsed.append(finding)
    identifiers = [finding.finding_id for finding in parsed]
    if len(identifiers) != len(set(identifiers)):
        raise AuditRunError("audit summary contains duplicate finding IDs")
    ordered = sorted(
        parsed,
        key=lambda item: (
            item.severity,
            item.finding_type,
            item.path.casefold(),
            item.path,
            item.line or 0,
            item.finding_id,
        ),
    )
    if identifiers != [finding.finding_id for finding in ordered]:
        raise AuditRunError("audit summary finding order is not canonical")
    must_count = sum(finding.severity == "MUST" for finding in parsed)
    should_count = sum(finding.severity == "SHOULD" for finding in parsed)
    _exact_count(summary, "must_violation_count", must_count)
    _exact_count(summary, "should_finding_count", should_count)
    token_error = summary.get("token_error")
    if token_error is not None and (
        not isinstance(token_error, str) or not token_error.strip()
    ):
        raise AuditRunError("audit summary token error is invalid")
    expected_summary_status = (
        "ERROR"
        if token_error
        else "FAIL"
        if must_count
        else "PASS"
    )
    if summary.get("status") != expected_summary_status:
        raise AuditRunError(
            "audit summary status disagrees with findings and dispositions"
        )

    referenced: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise AuditRunError("audit ledger row is not an object")
        relative = row.get("relative_path")
        if not isinstance(relative, str) or not relative:
            raise AuditRunError("audit ledger relative path is invalid")
        applicable = [
            finding
            for finding in parsed
            if finding_applies_to_file(finding, relative)
        ]
        expected_ids = [finding.finding_id for finding in applicable]
        if row.get("finding_ids") != expected_ids:
            raise AuditRunError(
                f"audit ledger finding IDs disagree with summary: {relative}"
            )
        referenced.update(expected_ids)
        has_must = any(finding.severity == "MUST" for finding in applicable)
        has_should = any(finding.severity == "SHOULD" for finding in applicable)
        expected_row_status = (
            "ERROR"
            if token_error
            else "FAIL"
            if has_must
            else "REVIEW"
            if has_should
            else "PASS"
        )
        if row.get("status") != expected_row_status:
            raise AuditRunError(
                f"audit ledger status disagrees with findings: {relative}"
            )
        naming = [
            finding
            for finding in applicable
            if finding.finding_type in PATH_FINDINGS
        ]
        naming_status = (
            "FAIL"
            if any(finding.severity == "MUST" for finding in naming)
            else "REVIEW"
            if naming
            else "PASS"
        )
        _result_contract(
            row.get("naming_path_depth_result"),
            expected_ids=[finding.finding_id for finding in naming],
            expected_status=naming_status,
            label="naming/path/depth",
        )
        static = [
            finding
            for finding in applicable
            if finding.finding_type in {"module-independence", "syntax-static"}
        ]
        suffix = Path(relative).suffix.casefold()
        static_applicable = suffix in SCRIPT_SUFFIXES or suffix in {
            ".py",
            ".pyi",
            ".pyw",
            ".json",
            ".toml",
            ".xml",
        }
        _result_contract(
            row.get("syntax_static_result"),
            expected_ids=[finding.finding_id for finding in static],
            expected_status=(
                "FAIL"
                if static
                else "PASS"
                if static_applicable
                else "INAPPLICABLE"
            ),
            label="syntax/static",
        )
        token = row.get("token_result")
        if not isinstance(token, dict) or set(token) != {"count", "error", "status"}:
            raise AuditRunError("audit ledger token result fields are invalid")
        if token_error:
            if token != {"count": None, "error": token_error, "status": "ERROR"}:
                raise AuditRunError(
                    f"audit ledger token error disagrees with summary: {relative}"
                )
        elif (
            token.get("status") != "PASS"
            or token.get("error") is not None
            or isinstance(token.get("count"), bool)
            or not isinstance(token.get("count"), int)
            or token["count"] < 0
        ):
            raise AuditRunError(
                f"audit ledger token result is invalid: {relative}"
            )
    if referenced != set(identifiers):
        raise AuditRunError(
            "audit summary contains findings that are absent from the ledger"
        )
