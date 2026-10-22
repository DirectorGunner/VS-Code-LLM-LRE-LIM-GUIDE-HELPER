# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components."""

PACK = {
    'runtime.core.required_action.append_normalized_text_closing': 'añade el texto normalizado antes de cerrar',
    'runtime.core.required_action.attach_existing_session': 'adjúntate a una sesión existente',
    'runtime.core.required_action.basis_carries_rate_card': 'una base {cost_basis} no lleva tarifa',
    'runtime.core.required_action.bind_active_implementation_model': 'vincula una ejecución activa del modelo de '
                                                                     'implementación para esta sesión exacta',
    'runtime.core.required_action.bind_currently_active_model': 'vincula la ejecución de modelo activa en este '
                                                                'momento',
    'runtime.core.required_action.bind_exactly_active_implementation': 'vincula exactamente una ejecución activa '
                                                                       'del modelo de implementación a la sesión '
                                                                       'exacta',
    'runtime.core.required_action.bind_existing_nonblank_model': 'vincula un id de model_execution existente y no '
                                                                 'vacío',
    'runtime.core.required_action.bind_modelexecutionoperation_trusted_tool': 'vincula una '
                                                                              'ModelExecutionOperation en el '
                                                                              'punto de llamada de herramienta '
                                                                              'de confianza; no deserialices '
                                                                              'execution_role desde datos del '
                                                                              'llamador',
    'runtime.core.required_action.choose_exactly_imported_workspace': 'elige exactamente un registro importado o '
                                                                      'del espacio de trabajo para cada conflicto',
    'runtime.core.required_action.choose_exactly_imported_workspace_record': 'elige exactamente un registro '
                                                                             'importado o del espacio de trabajo '
                                                                             'para cada conflicto, o cancela la '
                                                                             'importación',
    'runtime.core.required_action.choose_explicit_import_conflict': 'elige una política explícita de conflictos '
                                                                    'de importación',
    'runtime.core.required_action.commit_destination_effect_reconcile': 'confirma el efecto en el destino, o '
                                                                        'reconcilia la operación interrumpida',
    'runtime.core.required_action.complete_abandon_task_through': 'completa o abandona la tarea con `adapt task '
                                                                  'complete` o `adapt task abandon`, y después '
                                                                  'cierra la sesión',
    'runtime.core.required_action.confirm_overwrite_host_choose': 'confirma la sobrescritura en el anfitrión o '
                                                                  'elige un destino nuevo',
    'runtime.core.required_action.confirm_winners_list_tools': 'confirma el list_tools del ganador y fija su mapa '
                                                               'de herramientas en comfy_mcp._ADAPTERS',
    'runtime.core.required_action.create_bind_current_model': 'crea y vincula la invocación de modelo actual',
    'runtime.core.required_action.create_governed_bindings_through': 'crea vínculos gobernados solo mediante '
                                                                     'session/govern start',
    'runtime.core.required_action.create_least_named_profile': 'crea al menos un Profile con nombre antes de '
                                                               'exportar',
    'runtime.core.required_action.enabled_endpoint_lane_currently': 'ningún endpoint habilitado de este carril '
                                                                    'es alcanzable ahora (todos disparados o '
                                                                    'fallidos); ejecuta `manage model probe`, '
                                                                    'registra otro endpoint o apóyate en el '
                                                                    'backend de variables de entorno',
    'runtime.core.required_action.enter_exact_transfer_passphrase': 'introduce la frase de transferencia exacta o '
                                                                    'selecciona un paquete de Profile de Agent '
                                                                    'Kaizen sin manipular',
    'runtime.core.required_action.enter_time_transfer_passphrase': 'introduce una frase de transferencia de un '
                                                                   'solo uso de al menos 12 caracteres',
    'runtime.core.required_action.funnel_retiring_retry_operation': 'este embudo se está retirando; reintenta la '
                                                                    'operación, que inicia un sucesor que abre '
                                                                    'el fragmento',
    'runtime.core.required_action.inspect_existing_session': 'inspecciona una sesión existente',
    'runtime.core.required_action.inspect_invocation_retry_safely': 'inspecciona la invocación y reintenta con '
                                                                    'seguridad',
    'runtime.core.required_action.inspect_named_record_directly': 'inspecciona directamente el registro nombrado; '
                                                                  'ningún registro se truncó en silencio',
    'runtime.core.required_action.inspect_profile_storage_configuration': 'inspecciona la configuración de '
                                                                          'almacenamiento del Profile y reintenta',
    'runtime.core.required_action.inspect_recorded_turn_replay': 'inspecciona el turno registrado; no repitas la '
                                                                 'solicitud implícitamente',
    'runtime.core.required_action.live_shard_rolled_back': 'el fragmento activo se revirtió y está sirviendo; '
                                                           'reintenta el intercambio una vez que lo que retenía '
                                                           'el reemplazo lo haya liberado',
    'runtime.core.required_action.move_corpus_path_without': 'mueve el corpus a una ruta sin apóstrofo: pyturso '
                                                             '0.6.1 no puede expresarlo en VACUUM INTO',
    'runtime.core.required_action.name_absolute_workspace_root': 'indica un workspace_root absoluto en la carga '
                                                                 '--input_json',
    'runtime.core.required_action.name_action_check_relink': 'indica la acción check, relink o delete en la carga '
                                                             '--input_json',
    'runtime.core.required_action.name_action_field': 'indica una acción en el campo action',
    'runtime.core.required_action.name_candidate_field': 'indica un candidato en el campo candidate',
    'runtime.core.required_action.name_known_candidate': 'indica un candidato conocido',
    'runtime.core.required_action.name_local_target_id': 'indica un target_id local y el model_id exacto en la '
                                                         'carga --input_json',
    'runtime.core.required_action.number_never_invented_metered': 'nunca se inventa un número: el coste medido '
                                                                  'requiere los recuentos de prompt y de '
                                                                  'finalización informados por el proveedor',
    'runtime.core.required_action.omit_model_execution_id': 'omite model_execution_id en el mensaje de usuario '
                                                            'aceptado',
    'runtime.core.required_action.omit_terminal_code_summary': 'omite terminal_code y terminal_summary en un '
                                                               'mensaje completo',
    'runtime.core.required_action.pass_kind_gotcha_learned': 'pasa --kind gotcha|learned|learning',
    'runtime.core.required_action.pass_threshold_between': 'pasa --threshold entre 0 y 1',
    'runtime.core.required_action.pin_embedding_model_failover': 'fija el modelo de incrustación para que la '
                                                                 'conmutación no cruce espacios de modelos',
    'runtime.core.required_action.pip_install_mcp_venv': 'instala con pip "mcp>=1.0,<2" en el venv de kaizen '
                                                         '(dependencia opcional; fijada por debajo de la línea '
                                                         'mayor beta)',
    'runtime.core.required_action.rates_non_negative_numbers': 'las tarifas son números no negativos; la moneda '
                                                               'es un código corto',
    'runtime.core.required_action.record_exact_committed_delivery': 'registra la entrega confirmada exacta antes '
                                                                    'de la finalización correcta',
    'runtime.core.required_action.repair_exact_revision_current': 'repara la relación exacta entre la revisión y '
                                                                  'la cabecera actual',
    'runtime.core.required_action.repair_immutable_execution_machine': 'repara la procedencia inmutable de la '
                                                                       'máquina de ejecución antes de vincular',
    'runtime.core.required_action.repair_purge_row': 'repara o purga la fila',
    'runtime.core.required_action.repair_remove_corrupted_attachment': 'repara o elimina el adjunto dañado antes '
                                                                       'de usarlo como autoridad',
    'runtime.core.required_action.resolve_duplicate_workspace_profile': 'resuelve las identidades de Profile '
                                                                        'duplicadas del espacio de trabajo antes '
                                                                        'de importar este paquete',
    'runtime.core.required_action.resolve_known_lane': 'resuelve un carril conocido',
    'runtime.core.required_action.restart_pagination_first_page': 'reinicia la paginación desde la primera '
                                                                  'página y devuelve un cursor exacto que una '
                                                                  'página anterior haya devuelto',
    'runtime.core.required_action.restore_workspace_database_trusted': 'restaura la base de datos del espacio de '
                                                                       'trabajo desde una copia de confianza o '
                                                                       'restablece explícitamente el estado del '
                                                                       'Profile',
    'runtime.core.required_action.resubmit_action_allowed_list': 'vuelve a enviar con una acción de la lista '
                                                                 'permitida',
    'runtime.core.required_action.resubmit_exact_continuation_cursor': 'vuelve a enviar el continuation_cursor '
                                                                       'exacto devuelto por la página anterior',
    'runtime.core.required_action.resubmit_valid_action': 'vuelve a enviar con una acción válida',
    'runtime.core.required_action.revise_gotcha_resolved_closed': 'revisa el GOTCHA a resuelto cuando el plan '
                                                                  'cerrado lo haya corregido, o indica el plan '
                                                                  'que lo hará',
    'runtime.core.required_action.run_mcp_bakeoff_first': 'ejecuta primero un bakeoff de mcp, o indica un '
                                                          'candidato para forzarlo',
    'runtime.core.required_action.run_verify_database_check': 'ejecuta `verify database check` con integridad '
                                                              'antes de confiar en la instantánea',
    'runtime.core.required_action.run_verify_database_check_integrity': 'ejecuta `verify database check` con '
                                                                        'integridad, verifica la ubicación '
                                                                        'física del modelo seleccionado y '
                                                                        'reintenta',
    'runtime.core.required_action.select_absolute_filesystem_path': 'selecciona una ruta absoluta del sistema de '
                                                                    'archivos',
    'runtime.core.required_action.select_bounded_agent_profile': 'selecciona un paquete de Profile de Agent '
                                                                 'Kaizen acotado',
    'runtime.core.required_action.select_destination_existing_directory': 'selecciona un destino en un directorio '
                                                                          'existente',
    'runtime.core.required_action.select_readable_profile_bundle': 'selecciona un paquete de Profile legible',
    'runtime.core.required_action.select_writable_destination_retry': 'selecciona un destino con permiso de '
                                                                      'escritura y reintenta',
    'runtime.core.required_action.send_bounded_stdin_json': 'envía por stdin un JSON acotado con selection_id, '
                                                            'base_url y executable_sha256',
    'runtime.core.required_action.send_json_object_stdin': 'envía un objeto JSON por stdin',
    'runtime.core.required_action.send_supported_action': 'envía una acción admitida',
    'runtime.core.required_action.send_utf_json_object': 'envía por stdin un objeto JSON UTF-8 que indique '
                                                         'workspace_root',
    'runtime.core.required_action.send_valid_utf_json': 'envía por stdin un objeto JSON UTF-8 válido',
    'runtime.core.required_action.set_embed_model_backend': 'establece KAIZEN_EMBED_MODEL (o '
                                                            'KAIZEN_EMBED_BACKEND=sentence-transformers) para la '
                                                            'detección de duplicados',
    'runtime.core.required_action.split_text_ordered_bounded': 'divide el texto en segmentos ordenados y '
                                                               'acotados',
    'runtime.core.required_action.supply_accepted_user_message': 'proporciona un mensaje de usuario aceptado',
    'runtime.core.required_action.supply_exact_hex': 'proporciona el {field} exacto de 64 caracteres '
                                                     'hexadecimales',
    'runtime.core.required_action.supply_exact_metered_rate': 'proporciona la tarifa medida exacta',
    'runtime.core.required_action.supply_nonblank': 'proporciona un {field} no vacío',
    'runtime.core.required_action.supply_nonempty_text_segment': 'proporciona un segmento de texto no vacío',
    'runtime.core.required_action.telemetry_write_once_rate': 'la telemetría se escribe una sola vez; un cambio '
                                                              'de tarifa nunca altera una fila histórica',
    'runtime.core.required_action.terminalize_invocation_create_distinct': 'termina esta invocación y crea una '
                                                                           'ejecución hija distinta tras la '
                                                                           'recuperación',
    'runtime.core.required_action.trusted_binding_never_points': 'un vínculo de confianza nunca apunta a '
                                                                 'contenido discordante; reconcilia la operación '
                                                                 'interrumpida',
    'runtime.core.required_action.use_shorter_time_transfer': 'usa una frase de transferencia de un solo uso más '
                                                              'corta',
}
