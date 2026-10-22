"""Explicit formatted consumers under the core.* message keys."""

SHARED_CORE_FORMAT_KEYS = frozenset({
    'core.manage.database.backup_collision',
    'core.manage.database.classification',
    'core.manage.database.create_deliberately',
    'core.manage.database.divergent',
    'core.manage.database.missing',
    'core.manage.database.read_absent',
    'core.manage.database.read_missing',
    'core.manage.database.snapshot_absent',
    'core.manage.database.snapshot_fault',
    'core.manage.database.specification_copy',
    'core.manage.database.status',
    'core.manage.database.status_reason',
})
