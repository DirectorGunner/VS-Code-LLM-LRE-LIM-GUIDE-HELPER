# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/orchestration."""

PACK = {
    'runtime.orchestration.answer.assistant_message_id_uuid': 'se requiere assistant.message.id o assistant.uuid',
    'runtime.orchestration.answer.assistant_message_model_required': 'se requiere assistant.message.model',
    'runtime.orchestration.answer.assistant_message_object': 'assistant.message debe ser un objeto',
    'runtime.orchestration.answer.assistant_message_usage_object': 'assistant.message.usage debe ser un objeto cuando '
                                                                   'está presente',
    'runtime.orchestration.answer.bounded_runtime_probe_proven': 'el sondeo acotado del entorno de ejecución no ha '
                                                                 'demostrado esta ruta',
    'runtime.orchestration.answer.control_token_daemon_running': 'sin token de control (el demonio no está en '
                                                                 'ejecución)',
    'runtime.orchestration.answer.daemon_reachable': 'demonio no alcanzable: {error}',
    'runtime.orchestration.answer.detected_last_provider_discovery': '{label} se detectó en el último descubrimiento '
                                                                     'de proveedores; el registro de ventana en vivo '
                                                                     'está pendiente.',
    'runtime.orchestration.answer.detected_path': '{label} no se detectó en PATH.',
    'runtime.orchestration.answer.detected_previously_but_visible': '{label} se detectó antes, pero la captura visible '
                                                                    'requiere un registro de ventana en vivo.',
    'runtime.orchestration.answer.detected_start_agent_drive': '{label} está detectado; inicia Agent Kaizen para '
                                                               'dirigirlo.',
    'runtime.orchestration.answer.devroot_managed_runtime_selected': 'No hay seleccionado ningún entorno de ejecución '
                                                                     'de {label} gestionado por DEVROOT.',
    'runtime.orchestration.answer.invalid_base64': 'base64 no válido',
    'runtime.orchestration.answer.local_runtimes_use_governed': 'Los entornos de ejecución locales usan transporte '
                                                                'directo gobernado.',
    'runtime.orchestration.answer.model_exists_known_turn': 'no existe ningún modelo en una ruta JSON conocida de '
                                                            'turn_context',
    'runtime.orchestration.answer.non_empty_text_present': '{field} debe ser texto no vacío cuando está presente',
    'runtime.orchestration.answer.path_match_alone_prove': 'Una coincidencia en PATH por sí sola no demuestra un canal '
                                                           'de captura visible para el proveedor en vivo.',
    'runtime.orchestration.answer.payload_model_collaboration_settings': 'payload.model y settings.model de la '
                                                                         'colaboración difieren',
    'runtime.orchestration.answer.persisted_transformers_model_catalog': 'No hay disponible ningún catálogo persistido '
                                                                         'de modelos Transformers.',
    'runtime.orchestration.answer.process_local_runtimes_use': 'Los entornos de ejecución locales en proceso usan '
                                                               'transporte directo gobernado.',
    'runtime.orchestration.answer.requires_live_window_registration': '{label} requiere un registro de ventana en '
                                                                      'vivo.',
    'runtime.orchestration.answer.selected_start_runtime_needed': '{label} está seleccionado; inicia el entorno de '
                                                                  'ejecución si hace falta y después ejecuta Descubrir '
                                                                  'proveedores.',
    'runtime.orchestration.answer.turn_context_payload_collaboration': 'turn_context.payload.collaboration_mode debe '
                                                                       'ser un objeto cuando está presente',
    'runtime.orchestration.answer.turn_context_payload_collaboration_mode': 'turn_context.payload.collaboration_mode.settings '
                                                                            'debe ser un objeto cuando está presente',
    'runtime.orchestration.answer.turn_context_payload_id': 'se requiere turn_context.payload.turn_id',
    'runtime.orchestration.answer.turn_context_payload_object': 'turn_context.payload debe ser un objeto',
    'runtime.orchestration.answer.visible_capture_requires_live': 'la captura visible de {label} requiere un registro '
                                                                  'de ventana en vivo.',
}
