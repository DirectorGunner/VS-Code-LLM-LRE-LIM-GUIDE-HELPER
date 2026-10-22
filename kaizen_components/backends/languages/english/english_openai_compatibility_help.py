# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/backends/openai_compatibility."""

PACK = {
'core.manage.backend_messages.reasoning.limit': 'reasoning exceeds 1 MiB',
 'core.manage.backend_messages.reasoning.type': 'reasoning must be one text field',
 'core.manage.backend_messages.response.action': 'the endpoint responded but not with the '
                                                 'OpenAI-compatible shape; check the URL and model',
 'core.manage.backend_messages.response.choices': 'multiple choices are unsupported',
 'core.manage.backend_messages.response.json': 'response was not UTF-8 JSON',
 'core.manage.backend_messages.response.limit': 'response body exceeds 32 MiB',
 'core.manage.backend_messages.response.model': "start a new conversation after selecting the provider's "
                                                'exact model id',
 'core.manage.backend_messages.response.object': 'non-object response',
'core.manage.provider.http_failure': 'check the model name + endpoint (see setup/OLLAMA.md)',
 'core.manage.provider.unavailable': 'start the model server (see setup/OLLAMA.md) or set '
                                     'KAIZEN_EMBED_BASE_URL / KAIZEN_LLM_BASE_URL'
}
