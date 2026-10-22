"""Explicit formatted consumers under the core.manage.restore_display.* message keys."""

CORE_MANAGE_RESTORE_DISPLAY_FORMAT_KEYS = frozenset({
    'core.manage.restore_display.bytes',
    'core.manage.restore_display.cutover',
    'core.manage.restore_display.integrity',
    'core.manage.restore_display.invalid',
    'core.manage.restore_display.missing',
    'core.manage.restore_display.no_rescue',
    'core.manage.restore_display.rescue_failed',
    'core.manage.restore_display.rescue_invalid',
    'core.manage.restore_display.schema',
    'core.manage.restore_display.specification.action',
    'core.manage.restore_display.specification.changed',
    'core.manage.restore_display.specification.cleanup_failed',
    'core.manage.restore_display.specification.cleanup_outside',
    'core.manage.restore_display.specification.cleanup_reparse',
    'core.manage.restore_display.specification.installed',
})
