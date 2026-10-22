# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/orchestration/supervision."""

PACK = {
    'runtime.orchestration.supervision.required_action.action_claim_transfer_release': 'action debe ser '
                                                                                       'claim|transfer|release',
    'runtime.orchestration.supervision.required_action.action_push_pull_apply': 'action debe ser '
                                                                                'push|pull|apply en el tramo del '
                                                                                'demonio',
    'runtime.orchestration.supervision.required_action.action_reconcile_sweep_status': 'action debe ser '
                                                                                       'reconcile|sweep|status',
    'runtime.orchestration.supervision.required_action.action_request_accept_start': 'action debe ser '
                                                                                     'request|accept|start|'
                                                                                     'complete|fail|cancel|'
                                                                                     'apply|list',
    'runtime.orchestration.supervision.required_action.action_request_grant_renew': 'action debe ser '
                                                                                    'request|grant|renew|'
                                                                                    'release|handoff',
    'runtime.orchestration.supervision.required_action.adapter_could_prove_governed': 'el adaptador no pudo '
                                                                                      'demostrar una escritura '
                                                                                      'gobernada de Plan en una '
                                                                                      'raíz designada',
    'runtime.orchestration.supervision.required_action.adapter_rejected_steer_inspect': 'el adaptador rechazó la '
                                                                                        'dirección; inspecciona '
                                                                                        'session/events',
    'runtime.orchestration.supervision.required_action.approval_session_correlation_id': 'no hay aprobación '
                                                                                         'para esta sesión y '
                                                                                         'correlation_id (puede '
                                                                                         'que aún no esté '
                                                                                         'persistida; reintenta)',
    'runtime.orchestration.supervision.required_action.approve_needs_approval_id': 'approve necesita '
                                                                                   'approval_id, o '
                                                                                   'correlation_id+session_id',
    'runtime.orchestration.supervision.required_action.approve_needs_decision_deny': 'approve necesita una '
                                                                                     'decisión (approve|deny) y '
                                                                                     'approval_id, o '
                                                                                     'correlation_id+session_id',
    'runtime.orchestration.supervision.required_action.arm_observe_surface_prompt': 'arma Observe para esta '
                                                                                    'superficie y pregunta en la '
                                                                                    'interfaz del proveedor',
    'runtime.orchestration.supervision.required_action.audit_output_revision_selection': 'la selección de '
                                                                                         'revisión de la salida '
                                                                                         'de auditoría se '
                                                                                         'retiró; aprueba o '
                                                                                         'deniega la tarjeta '
                                                                                         'pendiente tal cual',
    'runtime.orchestration.supervision.required_action.cancel_needs_agent_run': 'cancel necesita un agent_run_id',
    'runtime.orchestration.supervision.required_action.close_live_conversation_pruning': 'cierra la conversación '
                                                                                         'en vivo antes de '
                                                                                         'podarla',
    'runtime.orchestration.supervision.required_action.continuation_contain_exact_session': 'continuation debe '
                                                                                            'contener solo las '
                                                                                            'cadenas exactas '
                                                                                            'session_id y '
                                                                                            'agent_run_id',
    'runtime.orchestration.supervision.required_action.continuation_identifiers_non_empty': 'los '
                                                                                            'identificadores de '
                                                                                            'continuation deben '
                                                                                            'ser cadenas exactas '
                                                                                            'no vacías',
    'runtime.orchestration.supervision.required_action.distribution_off_fleet_db': 'la distribución está '
                                                                                   'apagada o fleet.db no se '
                                                                                   'pudo abrir en este demonio',
    'runtime.orchestration.supervision.required_action.external_observations_read': 'las observaciones externas '
                                                                                    'son de solo lectura',
    'runtime.orchestration.supervision.required_action.finish_close_current_turn': 'termina o cierra el turno '
                                                                                   'actual antes de cambiar su '
                                                                                   'perfil de proveedor',
    'runtime.orchestration.supervision.required_action.fleet_field': 'envía de nuevo la operación de flota con '
                                                                     'su campo de texto {field}',
    'runtime.orchestration.supervision.required_action.interrupt_accepted_turn_running': 'interrupt se acepta '
                                                                                         'solo mientras un turno '
                                                                                         'está en ejecución',
    'runtime.orchestration.supervision.required_action.launch_through_model_mediated': 'lanza mediante la '
                                                                                       'herramienta Workflow '
                                                                                       'mediada por el modelo',
    'runtime.orchestration.supervision.required_action.live_probe_stop_capability': 'la capacidad de parada de '
                                                                                    'sondeo en vivo se retiró '
                                                                                    'con el plano de entrada y '
                                                                                    'salida del modelo',
    'runtime.orchestration.supervision.required_action.name_scan_mode_explicitly': 'indica el modo de escaneo '
                                                                                   'explícitamente: '
                                                                                   'startup-safe deja en paz el '
                                                                                   'fragmento del corpus, '
                                                                                   'operator-full lo alcanza; '
                                                                                   'el modo nunca se asume',
    'runtime.orchestration.supervision.required_action.open_turn_recording_messages': 'abre un turno antes de '
                                                                                      'registrar sus mensajes',
    'runtime.orchestration.supervision.required_action.plan_writes_require_canonical': 'las escrituras de Plan '
                                                                                       'requieren destinos '
                                                                                       'canónicos dentro de las '
                                                                                       'raíces designadas',
    'runtime.orchestration.supervision.required_action.provide_action_start_status': 'proporciona action '
                                                                                     'start|status|close',
    'runtime.orchestration.supervision.required_action.provide_active_agent_run': 'proporciona el agent_run_id '
                                                                                  'activo',
    'runtime.orchestration.supervision.required_action.provide_agent_run_id': 'proporciona agent_run_id y action',
    'runtime.orchestration.supervision.required_action.provide_exact_historical_session': 'proporciona el '
                                                                                          'session_id histórico '
                                                                                          'exacto',
    'runtime.orchestration.supervision.required_action.provide_exact_nonempty_recorded': 'proporciona el id de '
                                                                                         'revisión registrado '
                                                                                         'exacto y no vacío',
    'runtime.orchestration.supervision.required_action.provide_exactly_session_id': 'proporciona exactamente '
                                                                                    'session_id',
    'runtime.orchestration.supervision.required_action.provide_exactly_session_id_rating': 'proporciona '
                                                                                           'exactamente '
                                                                                           'session_id y rating',
    'runtime.orchestration.supervision.required_action.provide_window_id_optional': 'proporciona solo window_id '
                                                                                    'y, opcionalmente, '
                                                                                    'runtime_registrations',
    'runtime.orchestration.supervision.required_action.provider_target_id_exact': 'provider_target_id debe ser '
                                                                                  'un id exacto de '
                                                                                  'session/capabilities',
    'runtime.orchestration.supervision.required_action.rating_poor_acceptable_excellent': 'rating debe ser '
                                                                                          'poor|acceptable|'
                                                                                          'excellent|null',
    'runtime.orchestration.supervision.required_action.raw_provider_model_payload': 'los planos de carga bruta '
                                                                                    'del proveedor y del modelo '
                                                                                    'se retiraron; usa turnos de '
                                                                                    'sesión tipados, mensajes y '
                                                                                    'ejecuciones de modelo, o la '
                                                                                    'importación de sesión '
                                                                                    'normalizada',
    'runtime.orchestration.supervision.required_action.record_messages_live_explicitly': 'registra mensajes para '
                                                                                         'una sesión en vivo o '
                                                                                         'nombrada '
                                                                                         'explícitamente',
    'runtime.orchestration.supervision.required_action.refresh_active_workflow_conversation': 'actualiza la '
                                                                                              'conversación '
                                                                                              'activa del flujo '
                                                                                              'de trabajo',
    'runtime.orchestration.supervision.required_action.refresh_approval_retry_exact': 'actualiza la aprobación y '
                                                                                      'reintenta con su sesión y '
                                                                                      'ejecución exactas',
    'runtime.orchestration.supervision.required_action.refresh_boolean': 'refresh debe ser un booleano',
    'runtime.orchestration.supervision.required_action.refresh_capabilities_select_available': 'actualiza las '
                                                                                               'capacidades y '
                                                                                               'selecciona un '
                                                                                               'destino de '
                                                                                               'proveedor '
                                                                                               'disponible',
    'runtime.orchestration.supervision.required_action.refresh_capabilities_use_engine': 'actualiza las '
                                                                                         'capacidades y usa un '
                                                                                         'motor con soporte de '
                                                                                         'imágenes',
    'runtime.orchestration.supervision.required_action.refresh_committed_audit_request': 'actualiza la solicitud '
                                                                                         'de auditoría '
                                                                                         'confirmada',
    'runtime.orchestration.supervision.required_action.refresh_conversation_history_select': 'actualiza el '
                                                                                             'historial de la '
                                                                                             'conversación y '
                                                                                             'selecciona su '
                                                                                             'última ejecución '
                                                                                             'dirigida',
    'runtime.orchestration.supervision.required_action.refresh_owned_workflow_list': 'actualiza la lista de '
                                                                                     'flujos de trabajo propios',
    'runtime.orchestration.supervision.required_action.refresh_preview': 'refresh_preview',
    'runtime.orchestration.supervision.required_action.register_each_extension_transport': 'registra cada '
                                                                                           'transporte de la '
                                                                                           'extensión como '
                                                                                           'máximo una vez por '
                                                                                           'ventana',
    'runtime.orchestration.supervision.required_action.remove_invalid_image_retry': 'elimina la imagen no válida '
                                                                                    'y reintenta el turno',
    'runtime.orchestration.supervision.required_action.repair_bounded_discovery_proof': 'repara el registrador '
                                                                                        'de pruebas de '
                                                                                        'descubrimiento acotado',
    'runtime.orchestration.supervision.required_action.repair_invalid_permission_mode': 'repara el modo de '
                                                                                        'permisos no válido '
                                                                                        'antes de adquirir un '
                                                                                        'arrendamiento de '
                                                                                        'escritor',
    'runtime.orchestration.supervision.required_action.repair_proven_provider_control': 'repara la ruta de '
                                                                                        'control del proveedor '
                                                                                        'demostrada',
    'runtime.orchestration.supervision.required_action.request_already_produced_durable': 'esta solicitud ya '
                                                                                          'produjo su efecto '
                                                                                          'durable; reanuda el '
                                                                                          'turno devuelto',
    'runtime.orchestration.supervision.required_action.rerun_action_live_conversation': 'vuelve a ejecutar la '
                                                                                        'acción en la '
                                                                                        'conversación en vivo',
    'runtime.orchestration.supervision.required_action.rerun_turn': 'rerun_turn',
    'runtime.orchestration.supervision.required_action.restart_daemon_retrying_turn': 'reinicia el demonio antes '
                                                                                      'de reintentar el turno',
    'runtime.orchestration.supervision.required_action.restart_provider_runtime_retrying': 'reinicia el entorno '
                                                                                           'de ejecución del '
                                                                                           'proveedor antes de '
                                                                                           'reintentar el turno',
    'runtime.orchestration.supervision.required_action.restore_database_health_retrying': 'restaura la salud de '
                                                                                          'la base de datos '
                                                                                          'antes de reintentar '
                                                                                          'la poda de la '
                                                                                          'conversación',
    'runtime.orchestration.supervision.required_action.restore_database_health_retrying_rating': 'restaura la '
                                                                                                 'salud de la '
                                                                                                 'base de datos '
                                                                                                 'antes de '
                                                                                                 'reintentar el '
                                                                                                 'cambio de '
                                                                                                 'valoración',
    'runtime.orchestration.supervision.required_action.retry_approval_id': 'reintenta con approval_id',
    'runtime.orchestration.supervision.required_action.retry_approval_id_agent': 'reintenta con approval_id o '
                                                                                 'agent_run_id',
    'runtime.orchestration.supervision.required_action.runtime_registrations_contain_most': ''
                                                                                            'runtime_registrations '
                                                                                            'debe contener como '
                                                                                            'máximo cuatro '
                                                                                            'objetos de registro '
                                                                                            'exactos',
    'runtime.orchestration.supervision.required_action.select_active_claude_conversation': 'selecciona una '
                                                                                           'conversación activa '
                                                                                           'de Claude',
    'runtime.orchestration.supervision.required_action.select_advertised_workflow_route': 'selecciona una ruta '
                                                                                          'de flujo de trabajo '
                                                                                          'anunciada',
    'runtime.orchestration.supervision.required_action.select_bounded_pinned_version': 'selecciona una raíz de '
                                                                                       'transcripciones acotada '
                                                                                       'de versión fijada',
    'runtime.orchestration.supervision.required_action.select_existing_durable_thread': 'selecciona un hilo '
                                                                                        'durable existente',
    'runtime.orchestration.supervision.required_action.select_explicit_read_transcript': 'selecciona una raíz '
                                                                                         'de transcripciones '
                                                                                         'explícita de solo '
                                                                                         'lectura',
    'runtime.orchestration.supervision.required_action.select_provider_target_engine': 'selecciona un destino '
                                                                                       'de proveedor cuyo '
                                                                                       'engine_id coincida con '
                                                                                       'el motor solicitado',
    'runtime.orchestration.supervision.required_action.select_revision_approving_pending': 'selecciona una '
                                                                                           'revisión solo '
                                                                                           'mientras apruebas su '
                                                                                           'tarjeta pendiente de '
                                                                                           'salida de auditoría',
    'runtime.orchestration.supervision.required_action.session_id_non_empty': 'session_id debe ser una cadena no '
                                                                              'vacía de como máximo {max_bytes} '
                                                                              'bytes UTF-8',
    'runtime.orchestration.supervision.required_action.session_id_trimmed_non': 'session_id debe ser una cadena '
                                                                                'recortada y no vacía de como '
                                                                                'máximo {max_bytes} bytes UTF-8',
    'runtime.orchestration.supervision.required_action.session_interrupt_needs_agent': 'session/interrupt '
                                                                                       'necesita un agent_run_id',
    'runtime.orchestration.supervision.required_action.session_kill_needs_agent': 'session/kill necesita un '
                                                                                  'agent_run_id',
    'runtime.orchestration.supervision.required_action.session_steer_needs_agent': 'session/steer necesita un '
                                                                                   'agent_run_id y una '
                                                                                   'instrucción',
    'runtime.orchestration.supervision.required_action.start_new_conversation': 'inicia una conversación nueva',
    'runtime.orchestration.supervision.required_action.start_new_conversation_relaunch': 'inicia una '
                                                                                         'conversación nueva '
                                                                                         'cuando el turno de '
                                                                                         'relanzamiento falle '
                                                                                         'antes de usar el '
                                                                                         'proveedor',
    'runtime.orchestration.supervision.required_action.start_new_conversation_staged': 'inicia una conversación '
                                                                                       'nueva cuando el '
                                                                                       'relanzamiento preparado '
                                                                                       'falle antes de usar el '
                                                                                       'proveedor',
    'runtime.orchestration.supervision.required_action.start_new_conversation_vendor': 'inicia una conversación '
                                                                                       'nueva con el perfil '
                                                                                       'efectivo del fabricante',
    'runtime.orchestration.supervision.required_action.steer_accepted_turn_running': 'steer se acepta solo '
                                                                                     'mientras un turno está en '
                                                                                     'ejecución',
    'runtime.orchestration.supervision.required_action.steer_needs_instruction': 'steer necesita una '
                                                                                 'instrucción',
    'runtime.orchestration.supervision.required_action.steer_needs_session_id': 'steer necesita un session_id o '
                                                                                'un agent_run_id',
    'runtime.orchestration.supervision.required_action.submit_exact_non_empty': 'envía respuestas exactas y no '
                                                                                'vacías para cada pregunta de '
                                                                                'texto libre',
    'runtime.orchestration.supervision.required_action.such_live_run_node': 'no existe esa ejecución en vivo en '
                                                                            'este nodo',
    'runtime.orchestration.supervision.required_action.use_advertised_discovery_fields': 'usa solo los campos de '
                                                                                         'descubrimiento '
                                                                                         'anunciados',
    'runtime.orchestration.supervision.required_action.use_exact_fields_selected': 'usa solo los campos exactos '
                                                                                   'del control de flujo de '
                                                                                   'trabajo seleccionado',
    'runtime.orchestration.supervision.required_action.use_normalized_session_import': 'usa la importación de '
                                                                                       'sesión normalizada; el '
                                                                                       'plano de captura se '
                                                                                       'retiró',
    'runtime.orchestration.supervision.required_action.use_status_ping_shutdown': 'usa status|ping|shutdown|'
                                                                                  'engine/keepalive|fleet/*|'
                                                                                  'steer|cancel|approve|attach|'
                                                                                  'dispatch/poll|orchestrate|'
                                                                                  'session/*|workflow/*|'
                                                                                  'integrity/recheck',
    'runtime.orchestration.supervision.required_action.use_typed_session_turns': 'usa turnos y mensajes de '
                                                                                 'sesión tipados, ejecuciones '
                                                                                 'de modelo, aprobaciones o '
                                                                                 'puntos de control de programa '
                                                                                 'para los hechos retenidos '
                                                                                 'admitidos',
    'runtime.orchestration.supervision.required_action.use_workflow_discover_explicit': 'usa workflow/discover '
                                                                                        'con una raíz explícita',
    'runtime.orchestration.supervision.required_action.use_workflow_revise_immutable': 'usa workflow/revise con '
                                                                                       'un linaje de fuente '
                                                                                       'inmutable',
    'runtime.orchestration.supervision.required_action.wait_active_turn_become': 'espera a que el turno activo '
                                                                                 'quede inactivo',
    'runtime.orchestration.supervision.required_action.workflow_relaunch_recorded_source': 'el relanzamiento de '
                                                                                           'flujos de trabajo '
                                                                                           'desde fuente '
                                                                                           'registrada se retiró '
                                                                                           'con el plano de '
                                                                                           'entrada y salida del '
                                                                                           'modelo',
    'runtime.orchestration.supervision.required_action.workflow_revision_recording_retired': 'el registro de '
                                                                                             'revisiones de '
                                                                                             'flujos de trabajo '
                                                                                             'se retiró con el '
                                                                                             'plano de entrada y '
                                                                                             'salida del modelo; '
                                                                                             'la refactorización '
                                                                                             'SAVMI es dueña de '
                                                                                             'su reemplazo '
                                                                                             'tipado',
}
