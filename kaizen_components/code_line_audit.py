"""Compatibility import for the Q11 code-audit command and metric primitives."""

from __future__ import annotations

from .code_audit.command import code_audit
from .code_line_audit_scan import (
    AuditError,
    AuditedFile,
    AuditLimits,
    CodeLine,
    LineMetrics,
    measure_code_file,
    parse_limits,
    project_code_file,
)


code_line_audit = code_audit

__all__ = [
    "AuditError",
    "AuditedFile",
    "AuditLimits",
    "CodeLine",
    "LineMetrics",
    "code_audit",
    "code_line_audit",
    "measure_code_file",
    "parse_limits",
    "project_code_file",
]
