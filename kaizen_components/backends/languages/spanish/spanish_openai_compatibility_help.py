# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/backends/openai_compatibility."""

PACK = {
'core.manage.backend_messages.reasoning.limit': 'el razonamiento supera 1 MiB',
 'core.manage.backend_messages.reasoning.type': 'el razonamiento debe ser un único campo de texto',
 'core.manage.backend_messages.response.action': 'el endpoint respondió, pero el formato no es compatible '
                                                 'con OpenAI; revise la URL y el modelo',
 'core.manage.backend_messages.response.choices': 'no se admiten varias alternativas de respuesta',
 'core.manage.backend_messages.response.json': 'la respuesta no era JSON en UTF-8',
 'core.manage.backend_messages.response.limit': 'el cuerpo de la respuesta supera 32 MiB',
 'core.manage.backend_messages.response.model': 'inicie una conversación nueva después de seleccionar el '
                                                'identificador exacto del modelo del proveedor',
 'core.manage.backend_messages.response.object': 'la respuesta no es un objeto',
'core.manage.provider.http_failure': 'verifica el nombre del modelo y el punto de conexión (consulta '
                                      'setup/OLLAMA.md)',
 'core.manage.provider.unavailable': 'inicia el servidor del modelo (consulta setup/OLLAMA.md) o establece '
                                     'KAIZEN_EMBED_BASE_URL / KAIZEN_LLM_BASE_URL'
}
