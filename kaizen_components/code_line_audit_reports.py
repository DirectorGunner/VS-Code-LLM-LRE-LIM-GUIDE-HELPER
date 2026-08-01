"""Owner-facing ARC-043 Markdown reports for Q11."""

from __future__ import annotations

from pathlib import Path

from .code_line_audit_scan import AuditError, AuditedFile, AuditLimits


def _cell(value: object) -> str:
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def line_status(record: AuditedFile, limits: AuditLimits) -> str:
    """Classify one file by code-bearing lines; comments/docstrings do not consume limits."""

    if record.code_line_count >= limits.maximum_lines:
        return "MUST_VIOLATION"
    if record.code_line_count >= limits.target_lines:
        return "SHOULD_FINDING"
    return "WITHIN_TARGET"


def _character_findings(
    records: tuple[AuditedFile, ...],
    limits: AuditLimits,
) -> list[tuple[str, AuditedFile, int, int]]:
    findings: list[tuple[str, AuditedFile, int, int]] = []
    for record in records:
        for line in record.lines:
            if line.blank:
                continue
            if line.character_count > limits.maximum_characters:
                findings.append(("MUST violation", record, line.number, line.character_count))
            elif line.character_count > limits.target_characters:
                findings.append(("SHOULD finding", record, line.number, line.character_count))
    return sorted(
        findings,
        key=lambda item: (
            item[0] != "MUST violation",
            -item[3],
            item[1].devroot_relative_file.casefold(),
            item[2],
        ),
    )


def violations_report(
    records: tuple[AuditedFile, ...],
    limits: AuditLimits,
    *,
    checked_at: str,
    excluded: tuple[str, ...],
) -> str:
    """Render MUST violations and SHOULD findings before compact authority metadata."""

    line_findings = sorted(
        (record for record in records if line_status(record, limits) != "WITHIN_TARGET"),
        key=lambda item: (
            line_status(item, limits) != "MUST_VIOLATION",
            -item.code_line_count,
            item.devroot_relative_file.casefold(),
            item.devroot_relative_file,
        ),
    )
    rows = [
        "# Codebase line-limit audit findings",
        "",
        "## Code-line limits",
        "",
        "| Severity | Code lines | Required | Path | Filename |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for record in line_findings:
        hard = line_status(record, limits) == "MUST_VIOLATION"
        rows.append(
            f"| {'MUST violation' if hard else 'SHOULD finding'} | {record.code_line_count} | "
            f"< {limits.maximum_lines if hard else limits.target_lines} | "
            f"{_cell(record.directory_path or '.')} | {_cell(record.filename)} |"
        )
    if not line_findings:
        rows.append("| None | 0 | — | . | No code files have ARC-043 code-line findings. |")

    character_findings = _character_findings(records, limits)
    rows.extend([
        "",
        "## Physical-line character limits",
        "",
        "| Severity | Characters | Limit | Path | Filename | Line |",
        "| --- | ---: | ---: | --- | --- | ---: |",
    ])
    for severity, record, line_number, count in character_findings:
        limit = limits.maximum_characters if severity == "MUST violation" else limits.target_characters
        rows.append(
            f"| {severity} | {count} | ≤ {limit} | {_cell(record.directory_path or '.')} | "
            f"{_cell(record.filename)} | {line_number} |"
        )
    if not character_findings:
        rows.append("| None | 0 | — | . | No nonblank code-file line has an ARC-043 character finding. | — |")

    rows.extend([
        "",
        "## Audit metadata",
        "",
        f"- Checked: {checked_at}",
        f"- Rule: code-line target `< {limits.target_lines}`; MUST ceiling `< {limits.maximum_lines}`.",
        f"- Physical-line characters: SHOULD `≤ {limits.target_characters}`; MUST `≤ {limits.maximum_characters}`.",
        "- Comments and docstrings are measured but do not consume the code-line target or ceiling.",
        f"- Threshold source: {limits.source}",
        f"- Architecture SHA-256: `{limits.architecture_sha256}`",
        f"- Code files scanned: {len(records)}",
        f"- Code-line findings: {len(line_findings)}",
        f"- Character findings: {len(character_findings)}",
        f"- Always excluded: {', '.join(excluded)}",
        f"- {limits.rule_text or 'ARC-043 numeric values were absent; internal defaults were used.'}",
        "",
    ])
    return "\n".join(rows)


def full_report(records: tuple[AuditedFile, ...], limits: AuditLimits, *, checked_at: str) -> str:
    """Render every audited code file using the exact approved eight-column order."""

    rows = [
        "# All audited code files",
        "",
        f"Checked {checked_at}; code-line target `< {limits.target_lines}`, MUST ceiling `< {limits.maximum_lines}`.",
        "",
        "| path | filename | total_line_count | comment_docstring_line_count | code_line_count | content_sha256 | metrics_version | last_checked |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: | --- |",
    ]
    ordered = sorted(
        records,
        key=lambda item: (-item.code_line_count, item.devroot_relative_file.casefold(), item.devroot_relative_file),
    )
    rows.extend(
        f"| {_cell(record.directory_path or '.')} | {_cell(record.filename)} | {record.total_line_count} | "
        f"{record.comment_docstring_line_count} | {record.code_line_count} | `{record.content_sha256}` | "
        f"{record.metrics_version} | {record.last_checked} |"
        for record in ordered
    )
    if not ordered:
        rows.append("| . | No code files found. | 0 | 0 | 0 | — | 1 | " + checked_at + " |")
    return "\n".join([*rows, ""])


def write_reports(
    workspace: Path,
    records: tuple[AuditedFile, ...],
    limits: AuditLimits,
    *,
    checked_at: str,
    timestamp_stem: str,
    excluded: tuple[str, ...],
) -> dict[str, str]:
    """Write one collision-safe Q11 report directory beneath the workspace AI/work root."""

    output_root = workspace / "AI" / "work"
    try:
        output_root.mkdir(parents=True, exist_ok=True)
        base = f"codebase_linecount_audit_{timestamp_stem}"
        output = next(
            (
                output_root / (base if index == 0 else f"{base}_{index:02d}")
                for index in range(1000)
                if not (output_root / (base if index == 0 else f"{base}_{index:02d}")).exists()
            ),
            None,
        )
        if output is None:
            raise AuditError(f"cannot reserve report directory beneath {output_root}")
        output.mkdir()
        violations = output / "violations.md"
        full = output / "all_code_files.md"
        violations.write_text(
            violations_report(records, limits, checked_at=checked_at, excluded=excluded),
            encoding="utf-8",
            newline="\n",
        )
        full.write_text(full_report(records, limits, checked_at=checked_at), encoding="utf-8", newline="\n")
    except OSError as error:
        raise AuditError(f"cannot write Q11 reports beneath {output_root}: {error}") from error
    return {
        "output_directory": str(output),
        "violations": str(violations),
        "all_code_files": str(full),
    }
