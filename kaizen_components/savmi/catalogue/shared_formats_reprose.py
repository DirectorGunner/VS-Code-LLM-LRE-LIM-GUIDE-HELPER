"""Explicit formatted consumers under the reprose.* message keys."""

SHARED_REPROSE_FORMAT_KEYS = frozenset({
    'reprose.settings.action',
    'reprose.settings.error',
    'reprose.settings.requirement.boolean',
    'reprose.settings.requirement.configuration',
    'reprose.settings.requirement.declared',
    'reprose.settings.requirement.enabled',
    'reprose.settings.requirement.integer_minimum',
    'reprose.settings.requirement.integer_range',
    'reprose.settings.requirement.provider',
    'reprose.settings.requirement.seconds',
    'reprose.settings.requirement.stale',
    'reprose.settings.requirement.string',
    'reprose.settings.requirement.table',
    'reprose.settings.requirement.unsupported',
    'reprose.settings.runner',
    'reprose.settings.workers',
})
