"""Explicit formatted consumers under the core.manage.restore.* message keys."""

CORE_MANAGE_RESTORE_FORMAT_KEYS = frozenset({
    'core.manage.restore.apply.confirmation',
    'core.manage.restore.apply.no_rescue',
    'core.manage.restore.apply.stale',
    'core.manage.restore.backup_root.backup_first',
    'core.manage.restore.staging.swap_failed',
    'core.manage.restore.staging.swap_rolled_back',
    'core.manage.restore.verification.manifest_missing',
})
