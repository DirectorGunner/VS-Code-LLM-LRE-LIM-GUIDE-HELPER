"""Single import surface for the code audit command and its metric primitives."""

from __future__ import annotations

from kaizen_components.verify.code_audit.command import code_audit
from kaizen_components.verify.code_audit.settings import AUDIT_SETTING_FIELDS
from kaizen_components.verify.code_audit.settings import AUDIT_SETTING_KEYS
from kaizen_components.verify.code_audit.settings import audit_limits_from_values
from kaizen_components.verify.code_audit.settings import load_audit_limits
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditLimits
from kaizen_components.verify.code_line_audit_scan import CodeLine
from kaizen_components.verify.code_line_audit_scan import LineMetrics
from kaizen_components.verify.code_line_audit_scan import measure_code_file
from kaizen_components.verify.code_line_audit_scan import project_code_file


code_line_audit = code_audit

__all__ = [
    "AuditError",
    "AuditedFile",
    "AuditLimits",
    "AUDIT_SETTING_FIELDS",
    "AUDIT_SETTING_KEYS",
    "CodeLine",
    "LineMetrics",
    "code_audit",
    "code_line_audit",
    "audit_limits_from_values",
    "load_audit_limits",
    "measure_code_file",
    "project_code_file",
]
