"""Resolve the audit's numeric limits from configuration.toml, fail-closed."""

from __future__ import annotations

import hashlib

from kaizen_components import message_display as display

from kaizen_components.language_text import word
from types import MappingProxyType
from typing import Any, Mapping

from kaizen_components import configuration_settings
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.verify.code_line_audit_scan import AuditLimits


# Each declared key and the ``AuditLimits`` field it fills. The key is the operator's name for the
# value and the field is the auditor's; nothing else about a limit is recorded, because the rule
# that bounds it is stated in doctrine and the number it is bounded to is stated in the file.
AUDIT_SETTING_FIELDS: Mapping[str, str] = MappingProxyType(
    {
        "code_file.target_code_line_count": "target_lines",
        "code_file.hard_code_line_count": "maximum_lines",
        "code_file.target_comment_docstring_line_count": "target_comment_docstring_lines",
        "code_file.hard_comment_docstring_line_count": "maximum_comment_docstring_lines",
        "code_file.target_line_code_points": "target_characters",
        "code_file.hard_line_code_points": "maximum_characters",
        "code_file.fixed_audit_token_limit": "audit_token_limit",
        "code_path.name.target_code_points": "target_name_code_points",
        "code_path.name.hard_code_points": "maximum_name_code_points",
        "code_path.relative.target_code_points": "target_path_code_points",
        "code_path.relative.hard_code_points": "maximum_path_code_points",
        "code_path.depth.target_levels": "target_path_depth",
        "code_path.depth.hard_levels": "maximum_path_depth",
    }
)
AUDIT_SETTING_KEYS = tuple(AUDIT_SETTING_FIELDS)

# A target is reported without failing the audit, so it says something only while it sits below the
# bound whose breach does fail it. At or above that bound the target can never fire on its own and
# the softer half of the pair silently stops existing.
_ORDERED_PAIRS = (
    ("target_lines", "maximum_lines"),
    ("target_comment_docstring_lines", "maximum_comment_docstring_lines"),
    ("target_characters", "maximum_characters"),
    ("target_name_code_points", "maximum_name_code_points"),
    ("target_path_code_points", "maximum_path_code_points"),
    ("target_path_depth", "maximum_path_depth"),
)


def _invalid(reason: str | display.Message) -> AuditError:
    message = display.text('core.verify.audit_errors.limits.source', filename=display.capture(configuration_settings.FILENAME), reason=display.capture(reason))
    return display.attach(AuditError(
        message.canonical,
        required_action=(
            word('operation.verify.audit.limits_declaration', FILENAME=configuration_settings.FILENAME)
        ),
    ), message)


def audit_limits_from_values(
    declared: Mapping[str, Any], source_sha256: str
) -> AuditLimits:
    """Validate one complete set of declared values and build the audit's immutable limits."""

    limits: dict[str, int] = {}
    evidence: list[str] = []
    for key, field in AUDIT_SETTING_FIELDS.items():
        value = declared.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise _invalid(display.text('core.verify.audit_errors.limits.positive', setting=display.capture(key), value=display.capture(value, conversion='r')))
        limits[field] = value
        evidence.append(f"{key}={value}")

    for target, maximum in _ORDERED_PAIRS:
        if limits[target] >= limits[maximum]:
            raise _invalid(display.text('core.verify.audit_errors.limits.order', target=display.capture(target), maximum=display.capture(maximum)))

    return AuditLimits(
        source=configuration_settings.FILENAME,
        declared_values="; ".join(evidence),
        source_sha256=source_sha256,
        **limits,
    )


def load_audit_limits() -> AuditLimits:
    """Read all thirteen limits from one read, so no two can come from different bytes; the
    fingerprint is of that read's bytes, which for a project with its own file are both files."""

    read = configuration_settings.document()
    declared = read.values
    configuration_settings.integers(*AUDIT_SETTING_KEYS, leaf="code audit", values=declared)
    return audit_limits_from_values(declared, hashlib.sha256(read.raw).hexdigest())


__all__ = [
    "AUDIT_SETTING_FIELDS",
    "AUDIT_SETTING_KEYS",
    "audit_limits_from_values",
    "load_audit_limits",
]
