# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/orchestration/supervision."""

PACK = {
'daemon.availability.pending': 'La detección de capacidades está pendiente; ejecute Actualizar capacidades después de que se conecte el servicio.',
    'daemon.availability.discovery_failed': 'Falló la detección de capacidades de {label}; revise el registro de etapas del servicio y vuelva a ejecutar Actualizar capacidades.',
'daemon.request.attach_fields': '{command} requiere session_id, expected_owning_node, expected_node_epoch',
 'daemon.request.attach_fleet': '{command} requiere que la distribución esté activada (un ID de nodo de '
                                'flota)',
 'daemon.request.client_request_id_invalid': 'client_request_id debe contener entre 1 y 128 caracteres '
                                             'ASCII válidos para un ID',
 'daemon.request.close_run_required': 'session/close requiere un agent_run_id',
 'daemon.request.fleet_unavailable': 'la distribución está desactivada o no se pudo abrir fleet.db en este '
                                     'demonio',
 'daemon.request.list_controller_invalid': 'controller debe ser {kaizen} o {external} cuando se especifica',
 'daemon.request.list_limit_invalid': 'limit debe ser un entero entre 1 y 1000 cuando se especifica',
 'daemon.request.orchestrate_fields': '{command} requiere {scope} y {task}',
 'daemon.request.references_invalid': 'corrija o quite la referencia inválida antes de reintentar',
 'daemon.request.title_invalid': 'omita title o envíe el título canónico de la primera consigna calculado '
                                 'por el demonio',
 'daemon.request.turn_prompt_required': 'session/turn requiere una consigna no vacía',
 'daemon.request.turn_run_required': 'session/turn requiere un agent_run_id',
'daemon.session_remedy.adapter_start': 'el adaptador no pudo iniciarse',
 'daemon.session_remedy.broker_repair': 'repare el intermediario de aprobaciones del adaptador de '
                                        'producción antes de reintentar',
 'daemon.session_remedy.claude_turn_limit': 'max_turns de Claude debe ser un entero entre 1 y {limit}',
 'daemon.session_remedy.close_busy': 'use {interrupt} o {kill} sobre el turno activo antes de cerrar',
 'daemon.session_remedy.close_failed': 'el cierre del adaptador falló; inicie una conversación nueva',
 'daemon.session_remedy.codex_turn_limit': 'las conversaciones de Codex no aceptan la opción max_turns de '
                                           'Claude y de los modelos locales',
 'daemon.session_remedy.context_reduce': 'reduzca la consigna o el contexto gobernado actual antes de '
                                         'reintentar',
 'daemon.session_remedy.context_retry': 'reintente sin referencias inválidas a adjuntos o al contexto',
 'daemon.session_remedy.engine_required': 'session/start requiere un motor',
 'daemon.session_remedy.interception_repair': 'repare la interceptación de modificaciones del adaptador de '
                                              'producción antes de reintentar',
 'daemon.session_remedy.latest_run': 'actualice el historial de la conversación y seleccione su ejecución '
                                     'dirigida más reciente',
 'daemon.session_remedy.model_capabilities': 'inicie una conversación nueva después de actualizar las '
                                             'capacidades exactas del modelo',
 'daemon.session_remedy.not_live': 'inicie o reanude la conversación con session/start en este demonio',
 'daemon.session_remedy.profile_object': 'profile debe ser un objeto JSON',
 'daemon.session_remedy.prompt_required': 'session/start requiere una consigna',
 'daemon.session_remedy.record_repair': 'repare el sistema de registros de sesiones antes de reintentar',
 'daemon.session_remedy.resume_failed': 'la conversación no pudo reanudarse; inicie una conversación nueva',
 'daemon.session_remedy.run_record_repair': 'repare el sistema de registros de ejecuciones de agentes '
                                            'antes de reintentar',
 'daemon.session_remedy.snapshot_repair': 'repare o restaure la instantánea de políticas de la sesión '
                                          'antes de continuar',
 'daemon.session_remedy.snapshot_required': 'reinicie la conversación con una instantánea de políticas '
                                            'inmutable y válida',
 'daemon.session_remedy.start_failed': 'la sesión dirigida no pudo iniciarse; la ejecución se finalizó con '
                                       'estado de error',
 'daemon.session_remedy.target_model': 'actualice las capacidades e inicie una conversación nueva con un '
                                       'modelo exacto de este destino',
 'daemon.session_remedy.target_platform': 'el destino local seleccionado y profile.platform deben '
                                          'identificar el mismo entorno de ejecución',
 'daemon.session_remedy.target_profile': 'inicie una conversación nueva con un perfil compatible con este '
                                         'destino exacto',
 'daemon.session_remedy.transport_changed': 'inicie una conversación nueva después de que cambie el '
                                            'transporte del proveedor',
 'daemon.session_remedy.turn_failed': 'el turno aceptado no pudo iniciarse; inicie una conversación nueva',
 'daemon.session_remedy.vendor_resume_failed': 'la conversación no pudo volver a conectarse a su sesión '
                                               'del proveedor; inicie una conversación nueva',
 'daemon.session_remedy.workspace_unattested': 'reinicie esta conversación sin instantánea previa '
                                               'únicamente desde el demonio de su espacio de trabajo de '
                                               'origen',
'daemon.profile.binding_restart': 'inicie una conversación nueva para establecer una vinculación '
                                   'inmutable con el punto de conexión',
 'daemon.profile.catalog_reconcile': 'inicie una conversación nueva después de reconciliar el catálogo de '
                                     'modelos locales',
 'daemon.profile.claude_auth_identity': 'Claude usa únicamente la identidad de suscripción existente '
                                        'administrada por el proveedor',
 'daemon.profile.claude_auth_required': 'complete el flujo externo de autenticación de la suscripción '
                                        'administrado por el proveedor',
 'daemon.profile.claude_target': 'seleccione en session/capabilities un destino de proveedor de Claude '
                                 'Code que permita iniciar conversaciones',
 'daemon.profile.completion_required': 'actualice las capacidades exactas del modelo o seleccione uno '
                                       'capaz de completar texto',
 'daemon.profile.effort_advertised': 'seleccione un esfuerzo de razonamiento informado para el modelo '
                                     'seleccionado',
 'daemon.profile.effort_string': 'reasoning_effort debe ser un valor de texto informado por el proveedor',
 'daemon.profile.endpoint_restore': 'restaure el punto de conexión aceptado que administra el demonio o '
                                    'inicie una conversación nueva',
 'daemon.profile.engine_availability': 'resuelva el problema de disponibilidad del motor indicado por '
                                       'session/capabilities',
 'daemon.profile.engine_refresh': 'actualice session/capabilities y seleccione un motor disponible',
 'daemon.profile.engine_registered': 'seleccione un motor registrado en session/capabilities',
 'daemon.profile.engine_unsafe': 'el motor no permite iniciar conversaciones de forma segura',
 'daemon.profile.full_confirmation': 'El modo {full} requiere una confirmación nueva que nunca se '
                                     'persiste: vuelva a enviar con full_opt_in true',
 'daemon.profile.local_auth_invalid': 'auth_mode de local_llm debe ser {none}',
 'daemon.profile.local_model_refresh': 'actualice el catálogo de la plataforma seleccionada y seleccione '
                                       'un ID exacto de los devueltos',
 'daemon.profile.local_model_required': 'seleccione un modelo exacto de los devueltos para la plataforma '
                                        'local seleccionada',
 'daemon.profile.local_model_restart': 'inicie una conversación nueva con un modelo exacto de los '
                                       'informados',
 'daemon.profile.local_platform_restart': 'inicie una conversación nueva con una plataforma local '
                                          'informada',
 'daemon.profile.model_conflict': 'indique el modelo mediante profile.model o mediante el campo model de '
                                  'nivel superior; no use ambos con valores distintos',
 'daemon.profile.model_invalid': 'model debe ser un único ID exacto de modelo, no vacío y sin espacios al '
                                 'principio ni al final',
 'daemon.profile.model_location': 'busque una ubicación válida, vuelva a descargar el modelo o elimine su '
                                  'registro persistido del catálogo',
 'daemon.profile.model_restore': 'restaure el modelo exacto en el punto de conexión aceptado o inicie una '
                                 'conversación nueva',
 'daemon.profile.permission_advertised': 'seleccione únicamente un modo de permisos informado por '
                                         'session/capabilities',
 'daemon.profile.permission_invalid': 'permission_mode debe ser {plan}|{ask}|{agent}|{full}',
 'daemon.profile.platform_exact': 'seleccione un ID exacto de plataforma devuelto por session/capabilities',
 'daemon.profile.platform_refresh': 'actualice las capacidades y seleccione una plataforma local exacta de '
                                    'las informadas',
 'daemon.profile.platform_repair': 'repare la configuración de la plataforma administrada por el demonio y '
                                   'reintente',
 'daemon.profile.platform_repair_refresh': 'repare la configuración de la plataforma administrada por el '
                                           'demonio, actualice las capacidades y reintente',
 'daemon.profile.platform_unsupported': 'profile.platform solo se admite para local_llm',
 'daemon.profile.profile_fields': 'profile acepta únicamente '
                                  'model|platform|reasoning_effort|permission_mode|auth_mode',
 'daemon.profile.profile_model_invalid': 'profile.model debe ser un único ID exacto de modelo, no vacío y '
                                         'sin espacios al principio ni al final',
 'daemon.profile.profile_object': 'profile debe ser un objeto JSON {model?, platform?, reasoning_effort?, '
                                  'permission_mode?, auth_mode?}',
 'daemon.profile.prompt_invalid': 'prompt debe ser una cadena de texto no vacía',
 'daemon.profile.timeout_invalid': 'approval_timeout debe ser un número finito > 0 cuando se especifica',
 'daemon.profile.transformers_repair': 'repare el entorno de ejecución de Transformers instalado y '
                                       'reintente',
 'daemon.profile.turns_invalid': 'max_turns debe ser un entero >= 1 cuando se especifica',
 'daemon.profile.vendor_auth_invalid': 'auth_mode del proveedor debe ser {subscription}|{api_key} y estar '
                                       'informado por session/capabilities',
 'daemon.profile.vendor_model_refresh': 'actualice el catálogo de modelos del proveedor y seleccione un ID '
                                        'exacto de los devueltos',
 'daemon.profile.vendor_model_required': 'seleccione un modelo devuelto por session/capabilities',
 'daemon.profile.workspace_invalid': 'workspace_root debe ser un único directorio existente con ruta '
                                     'absoluta canónica',
 'daemon.profile.workspace_mismatch': 'use el workspace_root verificado por este demonio o inicie un '
                                      'demonio vinculado al espacio de trabajo solicitado',
 'daemon.profile.workspace_required': 'actualice session/capabilities y vuelva a enviar el workspace_root '
                                      'verificado que devuelve'
}
