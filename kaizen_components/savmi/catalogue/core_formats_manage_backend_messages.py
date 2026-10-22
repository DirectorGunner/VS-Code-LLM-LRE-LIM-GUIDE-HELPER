"""Explicit formatted consumers under the core.manage.backend_messages.* message keys."""

CORE_MANAGE_BACKEND_MESSAGES_FORMAT_KEYS = frozenset({
    'core.manage.backend_messages.reasoning.limit',
    'core.manage.backend_messages.reasoning.type',
    'core.manage.backend_messages.response.action',
    'core.manage.backend_messages.response.choices',
    'core.manage.backend_messages.response.json',
    'core.manage.backend_messages.response.limit',
    'core.manage.backend_messages.response.model',
    'core.manage.backend_messages.response.object',
    'core.manage.backend_messages.transformers.extra',
    'core.manage.backend_messages.transformers.input',
    'core.manage.backend_messages.transformers.model',
})
