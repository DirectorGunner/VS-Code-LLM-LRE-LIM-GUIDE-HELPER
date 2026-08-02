"""Standalone filesystem-only authored-code audit and ledger verifier."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tomllib
import xml.etree.ElementTree as element_tree
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from kaizen_components.code_audit.checks import AuditFinding, evaluate_record, make_finding
from kaizen_components.code_audit.classification import classify_file
from kaizen_components.code_audit.tokens import AuditTokenizer, TokenizerUnavailable
from kaizen_components.code_audit.typescript import compiler_findings
from kaizen_components.code_line_audit_scan import audit_file, discover_code_files, parse_limits
from kaizen_components.workspace_allocation import parse_run_id
from tests.workspace_audit_validation import (
    AUDIT_SUBJECT,
    PATH_FINDINGS,
    SCHEMA_VERSION,
    SCRIPT_SUFFIXES,
    AuditRunError,
    finding_applies_to_file as _applies_to_file,
    validate_finding_contract as _validate_finding_contract,
)


LEDGER_NAME = "code_audit.jsonl"
SUMMARY_NAME = "code_audit_violations.json"


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def _validate_output_directory(raw: Path) -> Path:
    work_root = (REPOSITORY_ROOT / "AI" / "work").resolve(strict=True)
    output = raw.resolve(strict=True)
    if not output.is_dir() or _is_link(output):
        raise AuditRunError(f"audit output must be an existing plain directory: {raw}")
    try:
        relative = output.relative_to(work_root)
    except ValueError as error:
        raise AuditRunError("audit output must be beneath AI/work") from error
    if len(relative.parts) != 2 or relative.parts[1] != AUDIT_SUBJECT:
        raise AuditRunError(
            f"audit output must be AI/work/<run-id>/{AUDIT_SUBJECT}"
        )
    parse_run_id(relative.parts[0])
    current = work_root
    for part in relative.parts:
        current = current / part
        if _is_link(current):
            raise AuditRunError(f"audit output crosses a link or junction: {current}")
    return output


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _inventory_hash(pairs: Iterable[tuple[str, str]]) -> str:
    payload = "\n".join(f"{path}\t{digest}" for path, digest in pairs)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _language(path: Path) -> str:
    names = {
        "dockerfile": "dockerfile",
        "jenkinsfile": "jenkins",
        "makefile": "make",
    }
    suffixes = {
        ".bat": "batch",
        ".c": "c",
        ".cjs": "javascript",
        ".cmd": "batch",
        ".cpp": "cpp",
        ".css": "css",
        ".h": "c-header",
        ".hpp": "cpp-header",
        ".html": "html",
        ".ini": "ini",
        ".js": "javascript",
        ".json": "json",
        ".jsx": "javascript",
        ".mjs": "javascript",
        ".ps1": "powershell",
        ".psd1": "powershell-data",
        ".psm1": "powershell",
        ".py": "python",
        ".pyi": "python",
        ".sh": "shell",
        ".sql": "sql",
        ".toml": "toml",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".xml": "xml",
        ".yaml": "yaml",
        ".yml": "yaml",
    }
    return names.get(path.name.casefold(), suffixes.get(path.suffix.casefold(), "other"))


def _lane(path: Path) -> str:
    relative = path.relative_to(REPOSITORY_ROOT)
    if relative.parts[0] == "extension":
        return "extension"
    if relative.parts[0] == "setup" or path.suffix.casefold() in {".bat", ".cmd", ".ps1", ".psm1", ".sh"}:
        return "platform"
    if relative.parts[0] == "tests" and len(relative.parts) == 2 and path.stem.startswith("test_"):
        try:
            from tests.lane_manifest import lane_modules

            owners = [
                lane
                for lane in ("core", "platform", "slow", "live", "extension")
                if path.stem in {selector.split(".", 1)[0] for selector in lane_modules(lane)}
            ]
        except (ImportError, KeyError, RuntimeError):
            owners = []
        return owners[0] if len(owners) == 1 else "unclassified"
    return "core"


def _syntax_finding(path: Path, content_hash: str) -> AuditFinding | None:
    relative = path.relative_to(REPOSITORY_ROOT).as_posix()
    suffix = path.suffix.casefold()
    try:
        text = path.read_text(encoding="utf-8")
        if suffix == ".json":
            json.loads(text)
        elif suffix == ".toml":
            tomllib.loads(text)
        elif suffix == ".xml":
            element_tree.fromstring(text)
        else:
            return None
    except (OSError, UnicodeError, json.JSONDecodeError, tomllib.TOMLDecodeError, element_tree.ParseError) as error:
        return make_finding(
            "syntax-static",
            "ARC-059",
            "MUST",
            relative,
            None,
            "parse-failed",
            None,
            f"authored configuration cannot be parsed: {error}",
            content_hash,
        )
    return None


def _finding_json(finding: AuditFinding) -> dict[str, Any]:
    return {
        "arc_id": finding.arc_id,
        "content_identity": finding.content_identity,
        "finding_id": finding.finding_id,
        "finding_type": finding.finding_type,
        "limit": finding.limit,
        "line": finding.line,
        "message": finding.message,
        "observed": finding.observed,
        "path": finding.path,
        "severity": finding.severity,
    }


def _atomic_write(path: Path, payload: str) -> None:
    pending = path.with_name(path.name + ".pending")
    try:
        with pending.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(pending, path)
    except BaseException:
        if pending.exists():
            pending.unlink()
        raise


def _generate(output: Path) -> dict[str, Any]:
    output = _validate_output_directory(output)
    checked_at = datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    limits = parse_limits(REPOSITORY_ROOT / "docs" / "ARCHITECTURE_main.html")
    paths = discover_code_files(REPOSITORY_ROOT)
    records = tuple(audit_file(path, devroot=REPOSITORY_ROOT, checked_at=checked_at) for path in paths)
    tokenizer = AuditTokenizer(REPOSITORY_ROOT.parent)
    token_counts: dict[str, int] = {}
    token_error: str | None = None
    for record in records:
        relative = record.absolute_path.relative_to(REPOSITORY_ROOT).as_posix()
        try:
            token_counts[relative] = tokenizer.count_file(record.absolute_path)
        except TokenizerUnavailable as error:
            token_error = str(error)
            break
    if token_error is not None:
        token_counts.clear()

    by_id: dict[str, AuditFinding] = {}
    if token_error is None:
        for record in records:
            relative = record.absolute_path.relative_to(REPOSITORY_ROOT).as_posix()
            for finding in evaluate_record(
                record,
                workspace=REPOSITORY_ROOT,
                limits=limits,
                token_count=token_counts[relative],
            ):
                by_id.setdefault(finding.finding_id, finding)
        for finding in compiler_findings(records, workspace=REPOSITORY_ROOT):
            by_id.setdefault(finding.finding_id, finding)
    for record in records:
        finding = _syntax_finding(record.absolute_path, record.content_sha256)
        if finding is not None:
            by_id.setdefault(finding.finding_id, finding)

    findings = tuple(sorted(
        by_id.values(),
        key=lambda item: (
            item.severity,
            item.finding_type,
            item.path.casefold(),
            item.path,
            item.line or 0,
            item.finding_id,
        ),
    ))
    pairs = tuple(
        (record.absolute_path.relative_to(REPOSITORY_ROOT).as_posix(), record.content_sha256)
        for record in records
    )
    inventory_sha256 = _inventory_hash(pairs)
    rows: list[dict[str, Any]] = []
    for record in records:
        relative = record.absolute_path.relative_to(REPOSITORY_ROOT).as_posix()
        own_findings = tuple(finding for finding in findings if _applies_to_file(finding, relative))
        must = any(finding.severity == "MUST" for finding in own_findings)
        should = any(finding.severity == "SHOULD" for finding in own_findings)
        static = tuple(
            finding.finding_id
            for finding in own_findings
            if finding.finding_type in {"module-independence", "syntax-static"}
        )
        naming = tuple(
            finding.finding_id
            for finding in own_findings
            if finding.finding_type in PATH_FINDINGS
        )
        static_applicable = (
            record.absolute_path.suffix.casefold() in SCRIPT_SUFFIXES
            or record.absolute_path.suffix.casefold() in {".py", ".pyi", ".pyw", ".json", ".toml", ".xml"}
        )
        rows.append({
            "applicable_test_lane": _lane(record.absolute_path),
            "blank_lines": record.total_line_count - record.code_line_count - record.comment_docstring_line_count,
            "code_lines": record.code_line_count,
            "comment_lines": record.comment_docstring_line_count,
            "finding_ids": [finding.finding_id for finding in own_findings],
            "language": _language(record.absolute_path),
            "maximum_line_length": max((line.character_count for line in record.lines), default=0),
            "naming_path_depth_result": {
                "finding_ids": list(naming),
                "status": "FAIL" if any(finding.finding_id in naming and finding.severity == "MUST" for finding in own_findings)
                else "REVIEW" if naming else "PASS",
            },
            "relative_path": relative,
            "role": classify_file(record.absolute_path, REPOSITORY_ROOT).role,
            "sha256": record.content_sha256,
            "status": "ERROR" if token_error else "FAIL" if must else "REVIEW" if should else "PASS",
            "syntax_static_result": {
                "finding_ids": list(static),
                "status": "FAIL" if static else "PASS" if static_applicable else "INAPPLICABLE",
            },
            "token_result": {
                "count": token_counts.get(relative),
                "error": token_error,
                "status": "ERROR" if token_error else "PASS",
            },
        })

    current_paths = discover_code_files(REPOSITORY_ROOT)
    current_pairs = tuple(
        (
            path.relative_to(REPOSITORY_ROOT).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in current_paths
    )
    if current_pairs != pairs:
        raise AuditRunError("authored-code inventory changed during the audit; rerun required")

    severity_counts = Counter(finding.severity for finding in findings)
    status = (
        "ERROR"
        if token_error
        else "FAIL"
        if severity_counts["MUST"]
        else "PASS"
    )
    summary = {
        "architecture_sha256": limits.architecture_sha256,
        "audit_subject": AUDIT_SUBJECT,
        "checked_at": checked_at,
        "file_count": len(rows),
        "inventory_sha256": inventory_sha256,
        "ledger_sha256": hashlib.sha256(
            ("\n".join(_canonical_json(row) for row in rows) + "\n").encode("utf-8")
        ).hexdigest(),
        "must_violation_count": severity_counts["MUST"],
        "schema_version": SCHEMA_VERSION,
        "should_finding_count": severity_counts["SHOULD"],
        "status": status,
        "token_error": token_error,
        "violations": [_finding_json(finding) for finding in findings if finding.severity == "MUST"],
        "should_findings": [
            {**_finding_json(finding), "owner_disposition": None}
            for finding in findings
            if finding.severity == "SHOULD"
        ],
    }
    ledger = "\n".join(_canonical_json(row) for row in rows) + "\n"
    _atomic_write(output / LEDGER_NAME, ledger)
    _atomic_write(output / SUMMARY_NAME, json.dumps(summary, ensure_ascii=True, indent=2, sort_keys=True) + "\n")
    return summary


def _check(output: Path) -> dict[str, Any]:
    output = _validate_output_directory(output)
    ledger_path = output / LEDGER_NAME
    summary_path = output / SUMMARY_NAME
    try:
        ledger_bytes = ledger_path.read_bytes()
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        rows = [json.loads(line) for line in ledger_bytes.decode("utf-8").splitlines()]
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise AuditRunError(f"audit artifacts cannot be read: {error}") from error
    if not isinstance(summary, dict) or summary.get("schema_version") != SCHEMA_VERSION:
        raise AuditRunError("audit summary schema is invalid")
    current_architecture_sha256 = parse_limits(
        REPOSITORY_ROOT / "docs" / "ARCHITECTURE_main.html"
    ).architecture_sha256
    if summary.get("architecture_sha256") != current_architecture_sha256:
        raise AuditRunError("architecture contract changed after the audit; rerun required")
    if summary.get("ledger_sha256") != hashlib.sha256(ledger_bytes).hexdigest():
        raise AuditRunError("audit ledger hash does not match its summary")
    if summary.get("file_count") != len(rows):
        raise AuditRunError("audit ledger row count does not match its summary")
    _validate_finding_contract(summary, rows)
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        relative = row.get("relative_path")
        expected = row.get("sha256")
        if not isinstance(relative, str) or not isinstance(expected, str) or relative in seen:
            raise AuditRunError("audit ledger contains an invalid or duplicate path")
        seen.add(relative)
        path = REPOSITORY_ROOT / Path(relative)
        try:
            observed = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as error:
            raise AuditRunError(f"audited file is missing or unreadable: {relative}: {error}") from error
        if observed != expected:
            raise AuditRunError(f"audited file changed after inventory: {relative}")
        pairs.append((relative, expected))
    discovered = tuple(path.relative_to(REPOSITORY_ROOT).as_posix() for path in discover_code_files(REPOSITORY_ROOT))
    if tuple(sorted(seen, key=lambda item: (item.casefold(), item))) != discovered:
        raise AuditRunError("current authored-code inventory differs from the ledger")
    if summary.get("inventory_sha256") != _inventory_hash(pairs):
        raise AuditRunError("audit inventory hash does not match its ledger")
    return {
        "file_count": len(rows),
        "inventory_sha256": summary["inventory_sha256"],
        "status": summary.get("status"),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output-dir", type=Path, help="existing AI/work/<run-id>/workspace_test_isolation")
    action.add_argument("--check", type=Path, metavar="OUTPUT_DIR", help="verify an existing aggregate audit")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        result = _check(arguments.check) if arguments.check else _generate(arguments.output_dir)
    except (AuditRunError, OSError, ValueError) as error:
        print(_canonical_json({"status": "ERROR", "error": str(error)}))
        return 2
    print(_canonical_json(result))
    return 0 if result.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
