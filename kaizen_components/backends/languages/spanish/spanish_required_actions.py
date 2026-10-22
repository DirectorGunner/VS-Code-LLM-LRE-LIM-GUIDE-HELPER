# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/backends."""

PACK = {
    'runtime.backends.required_action.batch_size_positive_integer': 'batch_size debe ser un entero positivo',
    'runtime.backends.required_action.check_model_name_first': 'comprueba el nombre del modelo; el primer uso lo '
                                                               'descarga de HuggingFace (establece DEVMODELS1, '
                                                               'consulta setup/PYTORCH.md)',
    'runtime.backends.required_action.check_model_name_sentence': 'comprueba el nombre del modelo y que '
                                                                  'sentence-transformers admita ModernBERT; el '
                                                                  'primer uso descarga los pesos (establece '
                                                                  'DEVMODELS1, consulta setup/PYTORCH.md)',
    'runtime.backends.required_action.check_ollama_endpoint_model': 'comprueba el endpoint y el modelo de Ollama',
    'runtime.backends.required_action.configure_exact_local_platform': 'configura un endpoint exacto de la '
                                                                       'plataforma local',
    'runtime.backends.required_action.configure_http_endpoint_ending': 'configura un endpoint http(s) que termine '
                                                                       'en /v1 sin userinfo, consulta ni '
                                                                       'fragmento',
    'runtime.backends.required_action.configure_valid_endpoint_port': 'configura un puerto de endpoint válido',
    'runtime.backends.required_action.embedding_backend_returned_mismatched': 'el backend de incrustación '
                                                                              'devolvió un recuento de vectores '
                                                                              'discordante',
    'runtime.backends.required_action.endpoint_answered_but_openai': 'el endpoint respondió, pero no con la lista '
                                                                     'de modelos compatible con OpenAI; comprueba '
                                                                     'la URL',
    'runtime.backends.required_action.install_opt_extra_pip': 'instala el extra opcional: pip install -r '
                                                              'requirements-pytorch.txt (consulta '
                                                              'setup/PYTORCH.md)',
    'runtime.backends.required_action.max_tokens_positive_integer': 'max_tokens debe ser un entero positivo',
    'runtime.backends.required_action.reconcile_select_exact_physical': 'reconcilia y selecciona una instantánea '
                                                                        'física exacta del modelo local',
    'runtime.backends.required_action.reduce_batch_check_configured': 'reduce el lote o comprueba el dispositivo '
                                                                      'y el modelo configurados',
    'runtime.backends.required_action.restore_daemon_owned_local': 'restaura la configuración del endpoint local '
                                                                   'propiedad del demonio',
    'runtime.backends.required_action.restore_exact_persisted_local': 'restaura la instantánea local persistida '
                                                                      'exacta y comprueba el presupuesto de VRAM',
    'runtime.backends.required_action.restore_relink_exact_physical': 'restaura o vuelve a enlazar la instantánea '
                                                                      'física exacta del modelo local',
    'runtime.backends.required_action.select_exact_non_empty': 'selecciona un id de modelo exacto y no vacío',
    'runtime.backends.required_action.start_ollama_setup_run': 'inicia Ollama (consulta setup/OLLAMA.md) y '
                                                               'ejecuta `ollama pull {model}`',
}
