# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/orchestration."""

PACK = {
    'runtime.orchestration.required_action.active_broker_managed_approval': 'solo se puede aceptar la aprobación '
                                                                            'activa gestionada por el agente '
                                                                            'intermediario',
    'runtime.orchestration.required_action.agent_run_id_required': 'agent_run_id es obligatorio',
    'runtime.orchestration.required_action.apply_existing_file_proposals': 'aplica las propuestas sobre archivos '
                                                                           'existentes en el plano de espacio '
                                                                           'de trabajo Windows admitido',
    'runtime.orchestration.required_action.attach_exact_current_revision': 'adjunta la revisión actual exacta de '
                                                                           'una tarea propiedad de un plan',
    'runtime.orchestration.required_action.attach_tasks_current_revision': 'adjunta la revisión actual de la '
                                                                           'tarea mientras la tarea esté lista',
    'runtime.orchestration.required_action.bind_authoritative_daemon_diff': 'vincula el ejecutor de diferencias '
                                                                            'autoritativo del demonio antes de '
                                                                            'proponer cambios',
    'runtime.orchestration.required_action.bind_exact_current_writer': 'vincula la reclamación de escritor '
                                                                       'actual exacta antes de aplicar en el '
                                                                       'espacio de trabajo',
    'runtime.orchestration.required_action.bounded_nonempty_text': '{field} debe ser texto acotado y no vacío',
    'runtime.orchestration.required_action.broker_managed_driven_approval': 'aquí solo se puede resolver una '
                                                                            'aprobación dirigida gestionada por '
                                                                            'el agente intermediario',
    'runtime.orchestration.required_action.broker_managed_driven_approval_time': 'aquí solo puede expirar una '
                                                                                 'aprobación dirigida gestionada '
                                                                                 'por el agente intermediario',
    'runtime.orchestration.required_action.check_approval_id': 'comprueba el id de la aprobación',
    'runtime.orchestration.required_action.choose_action_permitted_frozen': 'elige una acción permitida por la '
                                                                            'política de sesión congelada',
    'runtime.orchestration.required_action.client_request_id_already': 'este id de solicitud de cliente ya '
                                                                       'registró una solicitud distinta; envía '
                                                                       'el mensaje cambiado con un '
                                                                       'client_request_id nuevo',
    'runtime.orchestration.required_action.compare_candidates_read_write': 'los candidatos de compare deben ser '
                                                                           'de solo lectura; se rechaza un '
                                                                           'carril con capacidad de escritura '
                                                                           '(compare es una agregación de solo '
                                                                           'lectura)',
    'runtime.orchestration.required_action.complete_abandon_task_through': 'completa o abandona la tarea con '
                                                                           '`adapt task complete` o `adapt task '
                                                                           'abandon` antes de cerrar la sesión',
    'runtime.orchestration.required_action.confirm_metadata': 'confirm_metadata',
    'runtime.orchestration.required_action.conversation_already_governed_task': 'esta conversación ya tiene un '
                                                                                'adjunto de tarea gobernada',
    'runtime.orchestration.required_action.conversation_governing_task': 'esta conversación no tiene tarea '
                                                                         'gobernante',
    'runtime.orchestration.required_action.create_exactly_active_implementation': 'crea exactamente una '
                                                                                  'ejecución activa del modelo '
                                                                                  'de implementación antes de '
                                                                                  'cada turno gobernado',
    'runtime.orchestration.required_action.decision_approve_deny': 'decision debe ser approve|deny',
    'runtime.orchestration.required_action.delegate_planner_read_executor': 'el planificador delegado debe ser '
                                                                            'de solo lectura; solo el ejecutor '
                                                                            'recibe alcance de escritura',
    'runtime.orchestration.required_action.display_text_utf_larger': 'display_text debe ser texto UTF-8 de no '
                                                                     'más de 1 MiB',
    'runtime.orchestration.required_action.event_contain_provider_v1': 'event debe contener solo los campos de '
                                                                       'provider-event-v1',
    'runtime.orchestration.required_action.gap_events_use_capture': 'los eventos de hueco usan capture_gap; '
                                                                    'todos los demás usan displayed_to_user',
    'runtime.orchestration.required_action.git_worktree_add_failed': 'git worktree add falló; inspecciona stderr',
    'runtime.orchestration.required_action.govern_close_needs_live': 'govern close necesita una conversación en '
                                                                     'vivo',
    'runtime.orchestration.required_action.govern_live_driven_conversation': 'gobierna una conversación dirigida '
                                                                             'en vivo',
    'runtime.orchestration.required_action.govern_status_needs_live': 'govern status necesita una conversación '
                                                                      'en vivo',
    'runtime.orchestration.required_action.link_execution_through_owning': 'enlaza una ejecución a través de su '
                                                                           'turno propietario y un turno a '
                                                                           'través de su sesión',
    'runtime.orchestration.required_action.name_tasks_current_revision': 'indica la revisión actual de la tarea, '
                                                                         'crea su ejecución del modelo de '
                                                                         'implementación y después proporciona '
                                                                         'los tres ids exactos',
    'runtime.orchestration.required_action.name_workspace_root_bounded': 'indica workspace_root como una ruta '
                                                                         'absoluta acotada y no vacía',
    'runtime.orchestration.required_action.omit_denial_code_approving': 'omite denial_code al aprobar',
    'runtime.orchestration.required_action.open_session_daemon_start': 'abre primero la sesión con `kaizen.py '
                                                                       'daemon session start`',
    'runtime.orchestration.required_action.policy_snapshot_bounded_canonical': 'policy_snapshot debe ser un '
                                                                               'objeto JSON canónico acotado',
    'runtime.orchestration.required_action.policy_snapshot_client_features': 'client_features de policy_snapshot '
                                                                             'debe contener solo indicadores '
                                                                             'booleanos',
    'runtime.orchestration.required_action.policy_snapshot_match_run': 'policy_snapshot debe coincidir con el '
                                                                       'hash del perfil de ejecución y los '
                                                                       'metadatos admitidos',
    'runtime.orchestration.required_action.policy_snapshot_valid_immutable': 'policy_snapshot debe ser una '
                                                                             'captura de política válida e '
                                                                             'inmutable',
    'runtime.orchestration.required_action.provide_action_agent_run': 'proporciona solo action, agent_run_id, '
                                                                      'task_revision_id y model_execution_id',
    'runtime.orchestration.required_action.provide_action_agent_run_id': 'proporciona solo action y '
                                                                         'agent_run_id; la evidencia y las '
                                                                         'transiciones de la tarea pertenecen a '
                                                                         'los verbos adapt task',
    'runtime.orchestration.required_action.read_lanes_adapter_carry': 'el adaptador de un carril de solo lectura '
                                                                      'no debe llevar ninguna herramienta '
                                                                      'file_write, exec, spawn, git ni net; '
                                                                      'construye el adaptador con un conjunto '
                                                                      'de herramientas de solo lectura',
    'runtime.orchestration.required_action.receipts_cover_session_start': 'los recibos cubren solo '
                                                                          'session/start y session/turn',
    'runtime.orchestration.required_action.refresh_preview': 'refresh_preview',
    'runtime.orchestration.required_action.reject_boundary_without_provider': 'rechaza el límite sin entrega del '
                                                                              'proveedor',
    'runtime.orchestration.required_action.reject_transfer': 'rechaza la transferencia',
    'runtime.orchestration.required_action.reject_workflow_projection_rebuild': 'rechaza la proyección del flujo '
                                                                                'de trabajo y reconstrúyela a '
                                                                                'partir de los metadatos de '
                                                                                'entrada y salida del modelo '
                                                                                'confirmados',
    'runtime.orchestration.required_action.remove_secrets_policy_path': 'elimina los secretos; los campos de '
                                                                        'ruta de la política pueden quedar '
                                                                        'exactos',
    'runtime.orchestration.required_action.repair_governed_attachment_name': 'repara el adjunto gobernado para '
                                                                             'que indique una revisión de tarea '
                                                                             'exacta',
    'runtime.orchestration.required_action.request_already_durable_progress': 'esta solicitud ya es durable y '
                                                                              'está en curso; reanuda la sesión '
                                                                              'y el turno devueltos en lugar de '
                                                                              'volver a enviarla',
    'runtime.orchestration.required_action.request_already_opened_provider': 'esta solicitud ya abrió un proceso '
                                                                             'hijo del proveedor y no se ha '
                                                                             'asentado; espéralo en lugar de '
                                                                             'volver a enviarla',
    'runtime.orchestration.required_action.request_opened_external_effect': 'esta solicitud abrió un efecto '
                                                                            'externo que nunca confirmó un '
                                                                            'registro y se ha reconciliado; '
                                                                            'envíala de nuevo con un '
                                                                            'client_request_id nuevo',
    'runtime.orchestration.required_action.rerun_turn': 'rerun_turn',
    'runtime.orchestration.required_action.resend_daemons_control_token': 'reenvía con el token de control del '
                                                                          'demonio',
    'runtime.orchestration.required_action.respect_rejection_choose_another': 'respeta el rechazo y elige otra '
                                                                              'acción',
    'runtime.orchestration.required_action.retry_current_workspace_writer': 'reintenta cuando el escritor actual '
                                                                            'del espacio de trabajo libere',
    'runtime.orchestration.required_action.return_session_turn_optional': 'devuelve la sesión, el turno y, '
                                                                          'opcionalmente, la identidad exacta '
                                                                          'de la ejecución de modelo',
    'runtime.orchestration.required_action.run_verify_database_check': 'ejecuta `verify database check` con '
                                                                       'integridad antes de confiar en la '
                                                                       'instantánea de capacidades persistida',
    'runtime.orchestration.required_action.set_to_one_of': 'establece {field} en uno de: {allowed}',
    'runtime.orchestration.required_action.settle_receipt_accepted_terminal': 'asienta un recibo como aceptado o '
                                                                              'terminal',
    'runtime.orchestration.required_action.shorten_group_writer_names': 'acorta los nombres de grupo y escritor '
                                                                        'o la ruta del repositorio; la ruta del '
                                                                        'árbol de trabajo supera el presupuesto '
                                                                        'MAX_PATH (comprobado antes de cualquier '
                                                                        'llamada a git)',
    'runtime.orchestration.required_action.source_sequence_nonnegative_integer': 'source_sequence debe ser un '
                                                                                 'entero no negativo cuando '
                                                                                 'está presente',
    'runtime.orchestration.required_action.stop_finish_running_turn': 'detén o termina el turno en curso antes '
                                                                      'de cerrar la tarea',
    'runtime.orchestration.required_action.stop_turn_because_approved': 'detén este turno porque las bases '
                                                                        'aprobadas cambiaron antes de aplicar',
    'runtime.orchestration.required_action.stop_turn_governed_process': 'detén este turno; se solicitó la '
                                                                        'cancelación del proceso gobernado',
    'runtime.orchestration.required_action.stop_turn_inspect_exact': 'detén este turno; inspecciona las '
                                                                     'discordancias exactas de la aplicación '
                                                                     'parcial y vuelve a ejecutar',
    'runtime.orchestration.required_action.stop_turn_inspect_isolated': 'detén este turno e inspecciona la '
                                                                        'ejecución aislada de expresiones '
                                                                        'regulares',
    'runtime.orchestration.required_action.stop_turn_inspect_process': 'detén este turno e inspecciona la '
                                                                       'propiedad del proceso',
    'runtime.orchestration.required_action.stop_turn_inspect_process_output': 'detén este turno e inspecciona el '
                                                                              'manejo de la salida del proceso',
    'runtime.orchestration.required_action.stop_turn_inspect_tool': 'detén este turno e inspecciona la pasarela '
                                                                    'de herramientas de Kaizen',
    'runtime.orchestration.required_action.stop_turn_isolated_regex': 'detén este turno; no se demostró la '
                                                                      'terminación de la expresión regular '
                                                                      'aislada',
    'runtime.orchestration.required_action.stop_turn_process_timed': 'detén este turno; el proceso agotó el '
                                                                     'tiempo o no se demostró su terminación',
    'runtime.orchestration.required_action.stop_turn_rebuild_approval': 'detén este turno y reconstruye la vista '
                                                                        'previa de la aprobación',
    'runtime.orchestration.required_action.stop_turn_refresh_approval': 'detén este turno y actualiza el estado '
                                                                        'de la aprobación',
    'runtime.orchestration.required_action.stop_turn_repair_negotiated': 'detén este turno y repara el ejecutor '
                                                                         'de propuestas negociadas',
    'runtime.orchestration.required_action.stop_turn_repair_policy': 'detén este turno y repara la unión de '
                                                                     'decisión de política',
    'runtime.orchestration.required_action.stop_turn_tool_cancellation': 'detén este turno; se solicitó la '
                                                                         'cancelación de la herramienta',
    'runtime.orchestration.required_action.supply_finite_json_compatible': 'proporciona un sobre de SDK finito y '
                                                                           'compatible con JSON',
    'runtime.orchestration.required_action.transport_id_provider_match': 'transport_id y provider deben '
                                                                         'coincidir con una superficie de '
                                                                         'proveedor admitida',
    'runtime.orchestration.required_action.type_provider_event_v1': 'type debe ser provider-event-v1',
    'runtime.orchestration.required_action.use_adapt_task_complete': 'usa `adapt task complete` o `adapt task '
                                                                     'abandon` para esta tarea y después cierra '
                                                                     'la sesión',
    'runtime.orchestration.required_action.use_advertised_tool': 'usa una herramienta de Kaizen anunciada',
    'runtime.orchestration.required_action.use_literal_mode_simpler': 'usa el modo literal o una expresión '
                                                                      'regular acotada más simple',
    'runtime.orchestration.required_action.use_supported_capture_kind': 'usa un capture_kind admitido',
    'runtime.orchestration.required_action.workflow_revision_recording_retired': 'el registro de revisiones del '
                                                                                 'flujo de trabajo se retiró con '
                                                                                 'el plano de entrada y salida '
                                                                                 'del modelo',
}
