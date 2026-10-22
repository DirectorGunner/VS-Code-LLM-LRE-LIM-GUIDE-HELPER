"""Explicit formatted consumers under the runtime.neutral.* runtime message keys."""

NEUTRAL_FORMAT_KEYS = frozenset({
    'runtime.neutral.delegation_conversion.input_fingerprint',
    'runtime.neutral.delegation_conversion.original_content',
    'runtime.neutral.delegation_conversion.output_fingerprint',
    'runtime.neutral.delegation_conversion.output_mapping',
    'runtime.neutral.delegation_conversion.receipt_digest',
    'runtime.neutral.delegation_conversion.receipt_identity',
    'runtime.neutral.delegation_conversion.receipt_ids',
    'runtime.neutral.delegation_conversion.receipt_malformed',
    'runtime.neutral.delegation_conversion.receipt_shape',
    'runtime.neutral.intake.hash',
    'runtime.neutral.json.duplicate',
    'runtime.neutral.json.nonfinite',
    'runtime.neutral.plan_revision_archive.original',
    'runtime.neutral.plan_revision_archive.receipt',
    'runtime.neutral.plan_revision_archive.referenced',
    'runtime.neutral.plan_revision_archive.repair',
    'runtime.neutral.plan_revision_archive.retain',
})
