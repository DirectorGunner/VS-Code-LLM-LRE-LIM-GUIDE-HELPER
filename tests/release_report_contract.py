"""Exact schema and status validation for retained release reports."""

from __future__ import annotations

import re
from typing import Any, Mapping


def validate_report_contract(report: Mapping[str, Any]) -> None:
    from tests import release_validation as driver

    raw_checks = report.get("checks")
    if not isinstance(raw_checks, list):
        raise driver.ReleaseValidationError("release report checks must be a list")
    check_ids = [item.get("check_id") for item in raw_checks if isinstance(item, dict)]
    if len(check_ids) != len(raw_checks) or len(set(check_ids)) != len(check_ids):
        raise driver.ReleaseValidationError(
            "release report contains duplicate or malformed check IDs"
        )
    if tuple(check_ids) != driver.EXPECTED_CHECK_IDS:
        raise driver.ReleaseValidationError("release report check inventory or order is not exact")
    checks: dict[str, Any] = {}
    exact_fields = {
        "check_id",
        "command",
        "disposition",
        "exit_code",
        "output_tail",
        "stderr_sha256",
        "stdout_sha256",
        "status",
    }
    for raw in raw_checks:
        if set(raw) != exact_fields:
            raise driver.ReleaseValidationError(
                f"release check fields are invalid: {raw.get('check_id')}"
            )
        command = raw.get("command")
        status = raw.get("status")
        disposition = raw.get("disposition")
        exit_code = raw.get("exit_code")
        if not isinstance(command, list) or any(
            not isinstance(value, str) for value in command
        ):
            raise driver.ReleaseValidationError(
                f"release check command is invalid: {raw['check_id']}"
            )
        if status not in driver.STATUSES:
            raise driver.ReleaseValidationError(
                f"release check status is invalid: {raw['check_id']}"
            )
        if status in {"NOT_RUN", "INAPPLICABLE"} and (
            not isinstance(disposition, str) or not disposition.strip()
        ):
            raise driver.ReleaseValidationError(
                f"{status} check lacks a disposition: {raw['check_id']}"
            )
        if status == "PASS" and exit_code != 0:
            raise driver.ReleaseValidationError(
                f"PASS check has inconsistent exit status: {raw['check_id']}"
            )
        if status == "FAIL" and (
            not isinstance(exit_code, int) or isinstance(exit_code, bool) or exit_code == 0
        ):
            raise driver.ReleaseValidationError(
                f"FAIL check has inconsistent exit status: {raw['check_id']}"
            )
        if status in {"ERROR", "INAPPLICABLE"} and exit_code is not None:
            raise driver.ReleaseValidationError(
                f"{status} check has inconsistent exit status: {raw['check_id']}"
            )
        if status == "NOT_RUN" and exit_code is not None and (
            not isinstance(exit_code, int)
            or isinstance(exit_code, bool)
            or exit_code != 0
        ):
            raise driver.ReleaseValidationError(
                f"NOT_RUN check has inconsistent exit status: {raw['check_id']}"
            )
        if not isinstance(raw.get("output_tail"), str):
            raise driver.ReleaseValidationError(
                f"release check output tail is invalid: {raw['check_id']}"
            )
        for field in ("stdout_sha256", "stderr_sha256"):
            digest = raw.get(field)
            if digest is not None and (
                not isinstance(digest, str)
                or re.fullmatch(r"[0-9a-f]{64}", digest) is None
            ):
                raise driver.ReleaseValidationError(
                    f"release check digest is invalid: {raw['check_id']}.{field}"
                )
        checks[raw["check_id"]] = driver.Check(
            raw["check_id"],
            status,
            tuple(command),
            exit_code,
            raw.get("stdout_sha256"),
            raw.get("stderr_sha256"),
            raw["output_tail"],
            disposition,
        )

    raw_gates = report.get("gates")
    if not isinstance(raw_gates, list):
        raise driver.ReleaseValidationError("release report gates must be a list")
    gate_ids = [item.get("gate_id") for item in raw_gates if isinstance(item, dict)]
    if len(gate_ids) != len(raw_gates) or len(set(gate_ids)) != len(gate_ids):
        raise driver.ReleaseValidationError(
            "release report contains duplicate or malformed gate IDs"
        )
    if tuple(gate_ids) != tuple(driver.GATE_DESCRIPTIONS):
        raise driver.ReleaseValidationError("release report gate inventory or order is not exact")
    expected_gates = {gate["gate_id"]: gate for gate in driver._gates(checks)}
    for raw in raw_gates:
        gate_id = raw["gate_id"]
        expected = expected_gates[gate_id]
        if raw != expected:
            raise driver.ReleaseValidationError(
                f"release gate evidence, status, or disposition is inconsistent: {gate_id}"
            )
        if raw["status"] in {"NOT_RUN", "INAPPLICABLE"} and not raw.get("disposition"):
            raise driver.ReleaseValidationError(
                f"{raw['status']} gate lacks a disposition: {gate_id}"
            )
    expected_status = (
        "PASS"
        if all(gate["status"] in {"PASS", "INAPPLICABLE"} for gate in raw_gates)
        else "FAIL"
    )
    if report.get("status") != expected_status:
        raise driver.ReleaseValidationError(
            "release report overall status is inconsistent with its gates"
        )


__all__ = ["validate_report_contract"]
