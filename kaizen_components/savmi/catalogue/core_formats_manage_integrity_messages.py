"""Explicit formatted consumers under the core.manage.integrity_messages.* message keys."""

CORE_MANAGE_INTEGRITY_MESSAGES_FORMAT_KEYS = frozenset({
    'core.manage.integrity_messages.attributes.path',
    'core.manage.integrity_messages.attributes.region',
    'core.manage.integrity_messages.design.source',
    'core.manage.integrity_messages.hash.authored_type',
    'core.manage.integrity_messages.hash.checksum',
    'core.manage.integrity_messages.hash.json_type',
    'core.manage.integrity_messages.hash.object_type',
    'core.manage.integrity_messages.origin.chain',
    'core.manage.integrity_messages.ownership.human',
    'core.manage.integrity_messages.ownership.metadata',
    'core.manage.integrity_messages.ownership.output',
    'core.manage.integrity_messages.ownership.stage',
    'core.manage.integrity_messages.ownership.stale',
    'core.manage.integrity_messages.sync.action',
    'core.manage.integrity_messages.sync.fields',
    'core.manage.integrity_messages.sync.original',
    'core.manage.integrity_messages.sync.request',
})
