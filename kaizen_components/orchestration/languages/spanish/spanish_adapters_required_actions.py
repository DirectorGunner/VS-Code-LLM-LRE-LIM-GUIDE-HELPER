# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/orchestration/adapters."""

PACK = {
    'runtime.orchestration.adapters.required_action.another_live_controller_owns': 'otro controlador en vivo es '
                                                                                   'dueño de este hilo',
    'runtime.orchestration.adapters.required_action.another_live_controller_owns_thread': 'otro controlador en '
                                                                                          'vivo es dueño de este '
                                                                                          'hilo; no lo reanudes',
    'runtime.orchestration.adapters.required_action.bind_daemon_writer_lease': 'vincula el arrendamiento de '
                                                                               'escritor del demonio antes de '
                                                                               'mutar',
    'runtime.orchestration.adapters.required_action.bind_exact_local_provider': 'vincula el destino exacto del '
                                                                                'proveedor local antes de '
                                                                                'capturar',
    'runtime.orchestration.adapters.required_action.bind_exact_ollama_llama': 'vincula un destino y un '
                                                                              'transporte exactos de Ollama o '
                                                                              'llama.cpp',
    'runtime.orchestration.adapters.required_action.bind_valid_session_id': 'vincula un id de sesión de Kaizen '
                                                                            'válido',
    'runtime.orchestration.adapters.required_action.capture_supported_exact_local': 'captura una ocurrencia '
                                                                                    'exacta admitida del cable '
                                                                                    'local',
    'runtime.orchestration.adapters.required_action.choose_model_advertised_list': 'elige un modelo anunciado '
                                                                                   'por model/list',
    'runtime.orchestration.adapters.required_action.choose_permission_mode_admitted': 'elige un modo de permisos '
                                                                                      'admitido por la puerta de '
                                                                                      'contención en vivo',
    'runtime.orchestration.adapters.required_action.choose_permission_mode_admitted_measured': 'elige un modo de '
                                                                                               'permisos '
                                                                                               'admitido por los '
                                                                                               'controles '
                                                                                               'medidos de Codex',
    'runtime.orchestration.adapters.required_action.choose_reasoning_effort_advertised': 'elige un esfuerzo de '
                                                                                         'razonamiento anunciado '
                                                                                         'por model/list',
    'runtime.orchestration.adapters.required_action.clear_reasoning_effort_claude': 'quita el esfuerzo de '
                                                                                    'razonamiento para este '
                                                                                    'transporte de la CLI de '
                                                                                    'Claude',
    'runtime.orchestration.adapters.required_action.closed_adapter_starts_turns': 'un adaptador cerrado no '
                                                                                  'inicia turnos; construye un '
                                                                                  'adaptador nuevo',
    'runtime.orchestration.adapters.required_action.closed_local_llm_adapter': 'un adaptador de LLM local '
                                                                               'cerrado no se puede reabrir; '
                                                                               'construye un adaptador nuevo',
    'runtime.orchestration.adapters.required_action.codex_auth_mode_subscription': 'auth_mode de Codex debe ser '
                                                                                   'subscription o api-key',
    'runtime.orchestration.adapters.required_action.codex_full_unavailable_because': 'Codex Full no está '
                                                                                     'disponible porque '
                                                                                     'danger-full-access no puede '
                                                                                     'preservar el suelo de '
                                                                                     'invariantes; elige plan, '
                                                                                     'ask o agent',
    'runtime.orchestration.adapters.required_action.codex_harness_driven_runtime': 'el entorno de ejecución de '
                                                                                   'Codex dirigido por el arnés '
                                                                                   'debe estar dentro de una '
                                                                                   'raíz de datos fuera de la '
                                                                                   'unidad del sistema',
    'runtime.orchestration.adapters.required_action.codex_home_runtime_base': 'la base de ejecución de '
                                                                              'CODEX_HOME debe permanecer dentro '
                                                                              'de la carpeta runtime de la raíz '
                                                                              'de datos',
    'runtime.orchestration.adapters.required_action.command_exec_refused_policy': 'command/exec rechazado por el '
                                                                                  'punto de control de la '
                                                                                  'política',
    'runtime.orchestration.adapters.required_action.configure_text_backend_llm': 'configura un backend de texto '
                                                                                 '(KAIZEN_LLM_MODEL o '
                                                                                 'KAIZEN_TEXT_BACKEND='
                                                                                 'transformers) para ejecutar el '
                                                                                 'bucle de orquestación del LLM '
                                                                                 'local, o inyecta un '
                                                                                 'chat_provider explícito',
    'runtime.orchestration.adapters.required_action.configure_update_codex_sandbox': 'configura o actualiza el '
                                                                                     'sandbox de Codex antes de '
                                                                                     'dirigir una sesión',
    'runtime.orchestration.adapters.required_action.construct_adapter_exact_ollama': 'construye el adaptador con '
                                                                                     'un par exacto de destino y '
                                                                                     'transporte de Ollama o '
                                                                                     'llama.cpp',
    'runtime.orchestration.adapters.required_action.construct_local_provider_complete': 'construye el proveedor '
                                                                                        'local a partir de un '
                                                                                        'vínculo completo '
                                                                                        'propiedad del demonio',
    'runtime.orchestration.adapters.required_action.contain_exactly_non_empty': '{variable} debe contener '
                                                                                'exactamente una línea de token '
                                                                                'no vacía',
    'runtime.orchestration.adapters.required_action.create_private_codex_runtime': 'crea el entorno de ejecución '
                                                                                   'privado de Codex antes de '
                                                                                   'lanzar app-server',
    'runtime.orchestration.adapters.required_action.drive_codex_plan_ask': 'dirige Codex en plan o ask; un turno '
                                                                           'con capacidad de mutación requiere '
                                                                           'un sandbox medido y listo',
    'runtime.orchestration.adapters.required_action.interrupt_kill_active_codex': 'interrumpe o mata el turno '
                                                                                  'activo de Codex antes de '
                                                                                  'cerrar',
    'runtime.orchestration.adapters.required_action.interrupt_kill_active_turn': 'interrumpe o mata el turno '
                                                                                 'activo antes de cerrar la '
                                                                                 'sesión',
    'runtime.orchestration.adapters.required_action.interrupt_turn_active': 'interrumpe mientras un turno esté '
                                                                            'activo',
    'runtime.orchestration.adapters.required_action.killed_adapter_starts_turns': 'un adaptador matado no inicia '
                                                                                  'turnos; construye un '
                                                                                  'adaptador nuevo',
    'runtime.orchestration.adapters.required_action.local_llm_sessions_resumable': 'las sesiones de LLM local no '
                                                                                   'se pueden reanudar; inicia '
                                                                                   'una sesión nueva',
    'runtime.orchestration.adapters.required_action.local_llm_turn_flight': 'no hay ningún turno de LLM local en '
                                                                            'curso que dirigir',
    'runtime.orchestration.adapters.required_action.model_cwd_sandbox_changes': 'los cambios de modelo, cwd o '
                                                                                'sandbox necesitan un nuevo '
                                                                                'turn/start, no steer',
    'runtime.orchestration.adapters.required_action.open_codex_app_server': 'abre el canal app-server de Codex '
                                                                            'antes de reanudar un hilo',
    'runtime.orchestration.adapters.required_action.open_codex_immutable_policysnapshot': 'abre Codex con su '
                                                                                          'PolicySnapshot de '
                                                                                          'codex inmutable',
    'runtime.orchestration.adapters.required_action.pass_explicit_restrictive_sandboxpolicy': 'pasa un '
                                                                                              'sandboxPolicy '
                                                                                              'restrictivo '
                                                                                              'explícito '
                                                                                              '(read-only|'
                                                                                              'workspace-write); '
                                                                                              'danger-full-access '
                                                                                              'se rechaza',
    'runtime.orchestration.adapters.required_action.profile_object': 'profile debe ser un objeto',
    'runtime.orchestration.adapters.required_action.provide_immutable_workspace_policy': 'proporciona la raíz '
                                                                                         'inmutable de la '
                                                                                         'política del espacio '
                                                                                         'de trabajo',
    'runtime.orchestration.adapters.required_action.provide_readable_regular_utf': 'proporciona un archivo de '
                                                                                   'token UTF-8 regular y '
                                                                                   'legible en {variable} '
                                                                                   '(máximo 16 KiB)',
    'runtime.orchestration.adapters.required_action.reconcile_workspace_writer_state': 'reconcilia el estado del '
                                                                                       'escritor del espacio de '
                                                                                       'trabajo antes de '
                                                                                       'reintentar la mutación',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_stderr': 'reduce el tamaño del evento de '
                                                                               'stderr de la CLI de Claude',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_stderr_output': 'reduce el tamaño de la '
                                                                                      'salida de stderr de la '
                                                                                      'CLI de Claude',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_stream': 'reduce el tamaño del evento '
                                                                               'stream-json de la CLI de Claude',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_turn': 'reduce el tamaño de la salida del '
                                                                             'turno de la CLI de Claude',
    'runtime.orchestration.adapters.required_action.refresh_model_capabilities_select': 'actualiza las '
                                                                                        'capacidades del modelo '
                                                                                        'y selecciona de nuevo '
                                                                                        'el modelo exacto',
    'runtime.orchestration.adapters.required_action.repair_canonical_tool_schema': 'repara el contrato canónico '
                                                                                   'del esquema de herramientas '
                                                                                   'de Kaizen antes de '
                                                                                   'reintentar',
    'runtime.orchestration.adapters.required_action.repair_claude_cli_stderr': 'repara la captura de stderr de '
                                                                               'la CLI de Claude',
    'runtime.orchestration.adapters.required_action.repair_claude_cli_stderr_termination': 'repara la '
                                                                                           'terminación de '
                                                                                           'stderr de la CLI de '
                                                                                           'Claude',
    'runtime.orchestration.adapters.required_action.repair_claude_cli_stdio': 'repara la propiedad de stdio de '
                                                                              'la CLI de Claude',
    'runtime.orchestration.adapters.required_action.repair_codex_app_server': 'repara el intercambio de '
                                                                              'capacidades y seguridad del '
                                                                              'app-server de Codex antes de '
                                                                              'reintentar',
    'runtime.orchestration.adapters.required_action.repair_codex_owned_child': 'repara la limpieza de procesos '
                                                                               'hijos propiedad de Codex antes '
                                                                               'del descubrimiento',
    'runtime.orchestration.adapters.required_action.repair_duplicate_claude_terminal': 'repara la salida '
                                                                                       'duplicada del resultado '
                                                                                       'terminal de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_content': 'repara la salida '
                                                                                      'malformada del bloque de '
                                                                                      'contenido de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_content_delta': 'repara la salida '
                                                                                            'malformada del '
                                                                                            'delta de contenido '
                                                                                            'de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_effective': 'repara los metadatos '
                                                                                        'malformados del modelo '
                                                                                        'efectivo de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_reasoning': 'repara la salida '
                                                                                        'malformada del delta de '
                                                                                        'razonamiento de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_stream': 'repara la salida '
                                                                                     'stream-json malformada de '
                                                                                     'Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_stream_event': 'repara la salida '
                                                                                           'stream_event '
                                                                                           'malformada de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_terminal': 'repara la salida '
                                                                                       'malformada del resultado '
                                                                                       'terminal de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_text': 'repara la salida malformada '
                                                                                   'del delta de texto de Claude',
    'runtime.orchestration.adapters.required_action.repair_malformed_codex_app': 'repara la salida malformada '
                                                                                 'del app-server de Codex',
    'runtime.orchestration.adapters.required_action.repair_malformed_thread_resume': 'repara la respuesta '
                                                                                     'malformada de '
                                                                                     'thread/resume',
    'runtime.orchestration.adapters.required_action.repair_provider_neutral_tool': 'repara la pasarela de '
                                                                                   'herramientas neutral al '
                                                                                   'proveedor antes de abrir '
                                                                                   'esta conversación',
    'runtime.orchestration.adapters.required_action.repair_turso_provider_capture': 'repara el registrador de '
                                                                                    'capturas del proveedor '
                                                                                    'Turso antes de reintentar',
    'runtime.orchestration.adapters.required_action.restart_claude_conversation_matching': 'reinicia la '
                                                                                           'conversación de '
                                                                                           'Claude con una '
                                                                                           'identidad de sesión '
                                                                                           'coincidente',
    'runtime.orchestration.adapters.required_action.sandboxpolicy_type_read_workspace': 'sandboxPolicy.type debe '
                                                                                        'ser read-only o '
                                                                                        'workspace-write',
    'runtime.orchestration.adapters.required_action.seed_history_seeds_fresh': 'seed_history solo siembra un '
                                                                               'adaptador nuevo antes de su '
                                                                               'primer turno',
    'runtime.orchestration.adapters.required_action.select_exact_provider_advertised': 'selecciona un modelo de '
                                                                                       'Claude exacto anunciado '
                                                                                       'por el proveedor',
    'runtime.orchestration.adapters.required_action.select_installed_claude_subscription': 'selecciona el inicio '
                                                                                           'de sesión de la '
                                                                                           'suscripción de '
                                                                                           'Claude instalada',
    'runtime.orchestration.adapters.required_action.select_model_exact_backend': 'selecciona un modelo cuyos '
                                                                                 'indicadores exactos de backend '
                                                                                 'incluyan completion',
    'runtime.orchestration.adapters.required_action.select_model_exact_backend_flags': 'selecciona un modelo '
                                                                                       'cuyos indicadores '
                                                                                       'exactos de backend '
                                                                                       'incluyan vision',
    'runtime.orchestration.adapters.required_action.select_plan_ask_agent': 'selecciona el modo de permisos '
                                                                            'plan, ask o agent',
    'runtime.orchestration.adapters.required_action.select_thinking_capable_model': 'selecciona un modelo con '
                                                                                    'capacidad de razonamiento u '
                                                                                    'omite el esfuerzo de '
                                                                                    'razonamiento',
    'runtime.orchestration.adapters.required_action.set_owner_protected_utf': 'establece {variable} en un '
                                                                              'archivo de token UTF-8 protegido '
                                                                              'por el propietario',
    'runtime.orchestration.adapters.required_action.start_new_conversation_local': 'inicia una conversación '
                                                                                   'nueva cuando cambie el '
                                                                                   'destino del proveedor local',
    'runtime.orchestration.adapters.required_action.start_new_conversation_selected': 'inicia una conversación '
                                                                                      'nueva cuando cambien las '
                                                                                      'capacidades del modelo '
                                                                                      'seleccionado',
    'runtime.orchestration.adapters.required_action.start_new_conversation_selecting': 'inicia una conversación '
                                                                                       'nueva tras seleccionar '
                                                                                       'el id de modelo exacto '
                                                                                       'del proveedor',
    'runtime.orchestration.adapters.required_action.start_new_conversation_vendor': 'inicia una conversación '
                                                                                    'nueva con el modelo '
                                                                                    'efectivo del fabricante',
    'runtime.orchestration.adapters.required_action.start_new_conversation_vendor_effective': 'inicia una '
                                                                                              'conversación '
                                                                                              'nueva con el '
                                                                                              'esfuerzo de '
                                                                                              'razonamiento '
                                                                                              'efectivo del '
                                                                                              'fabricante',
    'runtime.orchestration.adapters.required_action.start_thread_turn': 'start_thread antes de start_turn',
    'runtime.orchestration.adapters.required_action.steer_turn_active': 'dirige mientras un turno esté activo',
    'runtime.orchestration.adapters.required_action.stop_unproven_simulated_subagent': 'detente tras un '
                                                                                       'desmontaje no demostrado '
                                                                                       'del subagente simulado',
    'runtime.orchestration.adapters.required_action.supply_absolute_supervisor_validated': 'proporciona el '
                                                                                           'ejecutable absoluto '
                                                                                           'de Claude validado '
                                                                                           'por el supervisor',
    'runtime.orchestration.adapters.required_action.supply_supervisor_validated_claude': 'proporciona un '
                                                                                         'ejecutable de Claude '
                                                                                         'validado por el '
                                                                                         'supervisor',
    'runtime.orchestration.adapters.required_action.thread_interrupt': 'no hay ningún hilo que interrumpir',
    'runtime.orchestration.adapters.required_action.thread_shellcommand_unsandboxed_full': 'thread/shellCommand '
                                                                                           'es acceso completo '
                                                                                           'sin sandbox y nunca '
                                                                                           'se expone',
    'runtime.orchestration.adapters.required_action.upgrade_codex_app_server': 'actualiza Codex a una '
                                                                               'compilación de app-server que '
                                                                               'exponga la superficie completa '
                                                                               'de métodos de dirección',
    'runtime.orchestration.adapters.required_action.upgrade_codex_build_sandboxpolicy': 'actualiza Codex a una '
                                                                                        'compilación cuyo '
                                                                                        'SandboxPolicy admita '
                                                                                        'lecturas acotadas fuera '
                                                                                        'del espacio de trabajo '
                                                                                        '(readOnly.access + '
                                                                                        'workspaceWrite.'
                                                                                        'readOnlyAccess)',
    'runtime.orchestration.adapters.required_action.upgrade_codex_cli_adapter': 'actualiza codex-cli a >= '
                                                                                '0.130.0; el adaptador es de '
                                                                                'solo observación',
    'runtime.orchestration.adapters.required_action.upgrade_codex_supported_app': 'actualiza Codex al suelo de '
                                                                                  'versión admitido del '
                                                                                  'app-server',
    'runtime.orchestration.adapters.required_action.use_fresh_claude_cli': 'usa un adaptador nuevo de la CLI de '
                                                                           'Claude',
    'runtime.orchestration.adapters.required_action.use_observe_mode_governed': 'usa el modo Observe o un '
                                                                                'transporte de proveedor '
                                                                                'gobernado para el control de '
                                                                                'herramientas y aprobaciones',
    'runtime.orchestration.adapters.required_action.use_png_jpeg_webp': 'usa una imagen PNG, JPEG, WebP o GIF de '
                                                                        'no más de 4 MiB',
}
