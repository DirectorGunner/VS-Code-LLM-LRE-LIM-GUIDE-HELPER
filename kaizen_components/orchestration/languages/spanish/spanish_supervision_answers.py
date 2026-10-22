# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/orchestration/supervision."""

PACK = {
    'runtime.orchestration.supervision.answer.claude_code_detected_path': 'Claude Code no se detectó en PATH para esta '
                                                                          'ventana del demonio.',
    'runtime.orchestration.supervision.answer.detected_but_attributable_model': '{label} está detectado, pero no hay '
                                                                                'disponible ningún catálogo de modelos '
                                                                                'atribuible.',
    'runtime.orchestration.supervision.answer.detected_daemon_window': '{label} no se detectó para esta ventana del '
                                                                       'demonio.',
    'runtime.orchestration.supervision.answer.devroot_managed_local_runtime': 'No hay seleccionado ningún entorno de '
                                                                              'ejecución local gestionado por DEVROOT.',
    'runtime.orchestration.supervision.answer.exact_model_discovery_failed': 'el descubrimiento exacto de modelos de '
                                                                             '{label} falló.',
    'runtime.orchestration.supervision.answer.independent_provider_ui_capture': '{label} no tiene ningún canal '
                                                                                'independiente de captura de la '
                                                                                'interfaz del proveedor.',
    'runtime.orchestration.supervision.answer.launch_status_stop_proof': 'las pruebas de lanzamiento, estado y parada '
                                                                         'deben preceder a la autoridad de '
                                                                         'relanzamiento',
    'runtime.orchestration.supervision.answer.legacy_generic_session_lifecycle': 'los flujos de eventos genéricos '
                                                                                 'heredados de sesión y ciclo de vida '
                                                                                 'y el historial o la captura de '
                                                                                 'cargas brutas de modelo y proveedor '
                                                                                 'se retiraron sin reemplazo',
    'runtime.orchestration.supervision.answer.local_model': 'Modelo local',
    'runtime.orchestration.supervision.answer.local_runtimes_use_governed': 'Los entornos de ejecución locales usan '
                                                                            'transporte directo gobernado.',
    'runtime.orchestration.supervision.answer.model_catalog_unavailable_check': 'El catálogo de modelos no está '
                                                                                'disponible; comprueba la '
                                                                                'configuración de plataforma propiedad '
                                                                                'del demonio y actualiza las '
                                                                                'capacidades.',
    'runtime.orchestration.supervision.answer.model_discovery_pending_refresh': 'El descubrimiento de modelos está '
                                                                                'pendiente; actualiza las capacidades '
                                                                                'cuando el demonio se conecte.',
    'runtime.orchestration.supervision.answer.platform_configuration_invalid_repair': 'La configuración de plataforma '
                                                                                      'no es válida; repara el '
                                                                                      'endpoint propiedad del demonio '
                                                                                      'y actualiza las capacidades.',
    'runtime.orchestration.supervision.answer.process_local_runtimes_use': 'Los entornos de ejecución locales en '
                                                                           'proceso usan transporte directo gobernado.',
    'runtime.orchestration.supervision.answer.runner_configured': 'ningún ejecutor configurado',
    'runtime.orchestration.supervision.answer.runner_error': 'error del ejecutor: {name}',
    'runtime.orchestration.supervision.answer.runtime_selected': 'No hay seleccionado ningún entorno de ejecución de '
                                                                 '{label}.',
    'runtime.orchestration.supervision.answer.selected_model_discovery_pending': '{label} está seleccionado; el '
                                                                                 'descubrimiento de modelos está '
                                                                                 'pendiente.',
    'runtime.orchestration.supervision.answer.transport_detected_prompt_preflight': 'el transporte de {label} está '
                                                                                    'detectado; la comprobación previa '
                                                                                    'sin prompt resuelve su modelo '
                                                                                    'efectivo.',
    'runtime.orchestration.supervision.answer.transport_exact_model_catalog': 'el transporte y el catálogo exacto de '
                                                                              'modelos de {label} están detectados.',
    'runtime.orchestration.supervision.answer.validated_local_transformers_catalog': 'No hay disponible ningún '
                                                                                     'catálogo local validado de '
                                                                                     'Transformers.',
}
