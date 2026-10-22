# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish engine diagnostics and recovery messages for kaizen_components/reprose_engine."""

PACK = {'engine.action.choose': 'indica exactamente una acción entre: {actions}',
 'engine.action.multiple': 'se indicaron {count} opciones de acción: {selected}',
 'engine.action.none': 'no se indicó ninguna opción de acción',
 'engine.action.one': 'se ejecuta una acción por comando y {described}',
 'engine.campaign.create_form': '{flag_create_campaign} <nombre de campaña>',
 'engine.campaign.created': 'campaña {campaign_id} creada: archivos de campaña en {folder}, trabajo en '
                            '{work} ({markdown_files} archivos Markdown, modo {authoring_mode})',
 'engine.campaign.delete_failed': 'la campaña {identifier} no se eliminó por completo: {exc}',
 'engine.campaign.delete_retry': 'inspecciona {folder} y la base de datos de campañas; luego vuelve a '
                                 'enviar {flag_delete_campaign} {identifier}',
 'engine.campaign.deleted': 'campaña {identifier} eliminada: se quitó {folder} ({files} archivos); {work} '
                            'y los documentos fuente permanecen',
 'engine.campaign.existing_action': 'indica {flag} <el archivo campaign.json de una campaña existente o '
                                    'cualquiera de sus carpetas>; {flag_list_campaigns} enumera las '
                                    'campañas conocidas',
 'engine.campaign.folder_action': 'indica {flag} <campaign.json, o una carpeta en '
                                  'generation/reprose/campaigns/<campaign ID>/ o work/<campaign ID>/, o '
                                  'dentro de ellas>; {flag_list_campaigns} enumera las campañas conocidas',
 'engine.campaign.folder_retry': 'resuelve la carpeta informada y vuelve a enviar la solicitud',
 'engine.campaign.input_action': 'indica {flag_input_dir} <directorio de documentos> y vuelve a enviar la '
                                 'solicitud',
 'engine.campaign.input_not_directory': 'la entrada no es un directorio: {path}',
 'engine.campaign.input_outside': 'el directorio de entrada está fuera de todas las raíces declaradas: '
                                  '{path}',
 'engine.campaign.input_readable_action': 'indica como {flag_input_dir} un directorio existente y legible',
 'engine.campaign.input_required': '{flag_create_campaign} requiere {flag_input_dir}',
 'engine.campaign.input_root_action': 'indica como {flag_input_dir} un directorio de documentos bajo '
                                      'DEVROOT o la raíz del proyecto seleccionado',
 'engine.campaign.input_unavailable': 'el directorio de entrada no está disponible: {path}: {detail}',
 'engine.campaign.kept': 'se conservó la campaña {identifier}: la respuesta no fue {affirmative}',
 'engine.campaign.live': '{live} controlador(es) activo(s) trabajan en la campaña {identifier}',
 'engine.campaign.missing': 'no se encontró el archivo de campaña: {value}',
 'engine.campaign.mode_action': 'indica {flag_mode} {mode_file} para redactar documentos completos, '
                                '{flag_mode} {mode_span} para redactar en modo {mode_span} y conservar el '
                                'trabajo entre interrupciones, u omítelo para usar {mode_file}',
 'engine.campaign.mode_invalid': '{flag_mode} debe ser {mode_file} o {mode_span}, no {mode_raw!r}',
 'engine.campaign.name_action': 'indica {form} con un nombre de 3 a 4 sustantivos ASCII en minúsculas '
                                'unidos por guiones bajos, de hasta 35 caracteres',
 'engine.campaign.registered_action': 'indica {flag} con un ID de campaña que muestre '
                                      '{flag_list_campaigns}',
 'engine.campaign.rename_failed': 'la base de datos de campañas no registró el nombre nuevo: {exc}',
 'engine.campaign.rename_form': '{flag_rename_campaign} <ID de campaña> <nombre de campaña>',
 'engine.campaign.renamed': 'la campaña {identifier} se renombró a {name}; su ID, carpetas y archivos no '
                            'cambiaron',
 'engine.campaign.shards_action': 'indica {flag_shards} <cantidad de carpetas de partición>, u omítelo '
                                  'para usar una sola carpeta de campaña',
 'engine.campaign.shards_invalid': '{flag_shards} debe ser un entero positivo, no {shards_raw!r}',
 'engine.campaign.source_inside': 'la campaña {identifier} lee sus documentos fuente desde dentro de '
                                  '{folder}',
 'engine.campaign.source_move_action': 'mueve los documentos fuente fuera de la carpeta de archivos de '
                                       'campaña antes de eliminarla',
 'engine.campaign.stop_before_delete': 'detenlos con {flag_shutdown} o {flag_stop} en {work}; luego vuelve '
                                       'a enviar {flag_delete_campaign} {identifier}',
 'engine.campaign.unregistered': 'ninguna campaña registrada tiene el ID {identifier!r}',
 'engine.common.none': 'ninguno',
 'engine.common.or': ' o ',
 'engine.common.retry_action': 'corrige la condición informada y vuelve a enviar la solicitud',
 'engine.common.unknown_outcome': 'resultado desconocido',
 'engine.companion.allowed': 'usa {flag} solo con {owners}',
 'engine.companion.dry_run': '{flag_dry_run} acompaña a {flag_campaign} o {flag_recover_launches}, no a '
                             '{action}',
 'engine.companion.dry_run_action': 'quita {flag_dry_run} o selecciona {flag_campaign} o '
                                    '{flag_recover_launches}',
 'engine.companion.limit': '{flag_limit} acompaña a {flag_list_campaigns} o {flag_search_campaigns}, no a '
                           '{action}',
 'engine.companion.limit_action': 'quita {flag_limit} o cambia la acción a un listado',
 'engine.companion.not_allowed': '{flag} no acompaña a {action}',
 'engine.companion.switch_action': 'quita {flag} o cambia la acción a {owner_flag}',
 'engine.companion.wrong_action': '{flag} acompaña a {owner_flag}, no a {action}',
 'engine.launch.authority_action': 'corrige el problema de configuración de campaña informado antes de '
                                   'iniciar',
 'engine.launch.background_action': 'agrega {flag_background} para iniciar varios controladores, u omite '
                                    '{flag_controllers} para usar un controlador en primer plano',
 'engine.launch.background_required': '{flag_controllers} requiere {flag_background}',
 'engine.launch.budget_action': '{rejoin}, o ajusta reprose_engine.max_total_workers en configuration.toml',
 'engine.launch.campaign_command': '-m kaizen_components.reprose_engine.campaign.campaign_commands '
                                   '{flag_campaign} "{campaign}"',
 'engine.launch.child_admission': 'cada proceso hijo se incorpora a la base de datos de campañas dentro '
                                  'del límite de trabajadores',
 'engine.launch.completed': 'el controlador {controller_id} terminó: {stop_reason} después de '
                            '{files_claimed} reclamación(es), {files_completed} completada(s); campaña en '
                            '{campaign_completed}/{campaign_total}',
 'engine.launch.count_action': 'indica {flag} como entero positivo dentro de los límites configurados, u '
                               'omítelo',
 'engine.launch.count_invalid': '{flag} debe ser un entero positivo, no {raw!r}',
 'engine.launch.fewer_workers': 'vuelve a incorporarte con {flag_workers} {free} o menos',
 'engine.launch.harness_action': 'indica {flag_provider} codex o {flag_provider} claude, o ejecuta desde '
                                 'un arnés compatible',
 'engine.launch.harness_unknown': 'no se detectó un arnés compatible para este controlador de Reprose',
 'engine.launch.lane_budget': 'el límite de trabajadores rechazó {requested} trabajador(es): hay {free} de '
                              '{budget} libres; titulares: {holders}',
 'engine.launch.not_attempted': 'no se intentó',
 'engine.launch.preview': 'vista previa de {controllers} controlador(es) de {provider}; no se inició '
                          'ningún controlador y la base de datos de campañas no cambió',
 'engine.launch.provider_action': 'indica {flag_provider} codex o {flag_provider} claude, u omítelo para '
                                  'detectar el arnés que realiza la invocación',
 'engine.launch.provider_invalid': 'proveedor no compatible: {explicit!r}',
 'engine.launch.readiness_pending': 'pendiente en cada proceso hijo antes de iniciar el ejecutor',
 'engine.launch.retry_action': 'inspecciona el error de inicio y la evidencia de recuperación conservada; '
                               'resuélvelo antes de reintentar',
 'engine.launch.started': 'se iniciaron {controllers} proceso(s) de controladores de {provider}; '
                          'inspecciona los registros devueltos para ver la admisión y el progreso',
 'engine.launch.wait_for_lanes': 'espera a que los controladores activos terminen y liberen sus '
                                 'trabajadores, o detén o apaga un controlador que los ocupe',
 'engine.listing.incomplete': 'Descubrimiento de campañas incompleto: {warning}',
 'engine.listing.missing': '  [no encontrado]',
 'engine.listing.prompt': '-- {shown}/{total} -- N siguiente, Q salir: ',
 'engine.listing.row': '{id}  nombre={name}  habilidad={skill}  etapa={stage}  tareas={done}/{total} '
                       'terminadas ({ready} listas, {claimed} reclamadas, {set_aside} apartadas, {skipped} '
                       'omitidas)  {campaign_folder}  {work_folder}{marker}',
 'engine.listing.summary': 'se muestran {shown} de {total} campañas',
 'engine.listing.units': '    unidades {accepted} aceptadas, {flagged} marcadas, {set_aside} apartadas; {pass_two} '
                         'archivos en la segunda pasada',
 'engine.listing.unregistered': '  [no registrada]',
 'engine.recovery.checked': 'comprobado sin cambios',
 'engine.recovery.completed': 'la recuperación de inicio fue correcta; se retiraron {receipts} diario(s) '
                              'con comprobantes; no se inició trabajo',
 'engine.recovery.preview': 'la comprobación de recuperación de inicio fue correcta; no se cambiaron '
                            'archivos ni se inició trabajo',
 'engine.recovery.reconciled_before_launch': 'conciliado antes del inicio',
 'engine.recovery.reconciled_without_launch': 'conciliado sin iniciar',
 'engine.recovery.retry_action': 'inspecciona la evidencia de inicio conservada y resuelve la condición '
                                 'informada antes de reintentar',
 'engine.stop.leases_released': '; se terminaron {released} fila(s) de controladores',
 'engine.stop.none_live': 'no hay controladores activos en {root}; no hay nada que apagar',
 'engine.stop.none_recorded': 'la base de datos de campañas no tiene ninguna fila de controlador sin '
                              'terminar para {root}; no hay nada que detener',
 'engine.stop.shutdown_requested': 'se solicitó el apagado de {count} controlador(es) activo(s) en {root}; '
                                   'cada uno termina sus archivos en curso y luego se detiene; vuelve a '
                                   'incorporarte con {flag_campaign} para continuar',
 'engine.stop.terminated': 'se terminaron {terminated} de {total} árbol(es) de procesos de controladores '
                           'en {root}; los archivos que tenían sus trabajadores vuelven a listo a medida '
                           'que termina cada fila de controlador o caducan sus concesiones',
 'engine.templates.activate_command': 'kaizen.py {command} {flag_activate_templates} "{config}" '
                                      '{flag_preview_sha256} {preview_sha256}{suffix} {flag_output_json}',
 'engine.templates.authority': 'catálogo actual del repositorio',
 'engine.templates.baseline_suffix': ' {flag_baseline_report} "{baseline}"',
 'engine.templates.catalogue_suffix': ' {flag_catalog_sha256} {digest}',
 'engine.templates.fixture_action': 'corrige el caso de prueba de plantilla indicado y vuelve a ejecutar '
                                    '{flag_validate_templates}',
 'engine.templates.preview_required': '{flag_activate_templates} requiere {flag_preview_sha256} de una '
                                      'vista previa completa',
 'engine.templates.preview_retry': 'resuelve los errores de origen o de referencia informados y repite '
                                   '{flag_preview_templates}',
 'engine.templates.rel_invalid': '{flag_rel} debe indicar una entrada del manifiesto de origen',
 'engine.templates.rel_required': '{flag_explain_content} requiere {flag_rel} <ruta relativa al '
                                  'manifiesto>',
 'engine.templates.resolve_action': 'resuelve la condición indicada de definición de contenido o campaña; '
                                    'usa {flag_validate_templates} y {flag_preview_templates} antes de '
                                    'activar',
 'engine.terminal.blocked': 'inspecciona last_result conservado; las reclamaciones se detuvieron tras '
                            'fallas repetidas del entorno, así que corrige la condición del ejecutor o del '
                            'equipo que informa y vuelve a incorporarte',
 'engine.terminal.cleanup_unproven': 'inspecciona cleanup_problem y demuestra que los procesos '
                                     'descendientes del controlador se detuvieron antes de volver a '
                                     'incorporarte',
 'engine.terminal.controller_paused': 'inspecciona la decisión conservada del controlador de IA y resuelve '
                                      'su motivo antes de volver a incorporarte',
 'engine.terminal.controller_stopped': 'inspecciona la solicitud conservada de detención del controlador '
                                       'antes de volver a incorporarte',
 'engine.terminal.controller_unavailable': 'inspecciona el fallo conservado del controlador de IA, corrige '
                                           'el acceso al proveedor o la configuración y vuelve a '
                                           'incorporarte',
 'engine.terminal.default_action': 'inspecciona los hallazgos conservados del controlador, corrige la '
                                   'condición informada y vuelve a incorporarte',
 'engine.terminal.end_unrecorded': 'inspecciona controller_end y work_stop_reason; la fila del controlador '
                                   'que no terminó conserva sus trabajadores hasta que su latido caduque, '
                                   'y luego vuelve a incorporarte',
 'engine.terminal.file_limit': 'inspecciona los hallazgos conservados de archivos fallidos; la ejecución '
                               'acotada terminó sin reintentarlos',
 'engine.terminal.heartbeat_failed': 'inspecciona heartbeat_problem; la fila del controlador no pudo '
                                     'renovarse o ya había terminado, así que corrige la condición de la '
                                     'base de datos de campañas antes de volver a incorporarte',
 'engine.terminal.interrupted': 'inspecciona el resultado conservado del controlador y reanuda con '
                                '{flag_campaign} cuando esté listo',
 'engine.terminal.run_failed': 'inspecciona error y last_result conservados, corrige la condición '
                               'informada y vuelve a incorporarte',
 'engine.terminal.runner_missing': 'restaura el archivo del ejecutor integrado informado antes de volver a '
                                   'incorporarte',
 'engine.terminal.set_aside': 'solo quedan archivos apartados tras dos rechazos; inspecciona sus '
                              'hallazgos, corrige la causa y devuelve cada archivo ejecutando el '
                              'intérprete del proyecto con {commands} {command_reprocess} {flag_rel} '
                              '<archivo> {flag_apply} antes de volver a incorporarte',
 'engine.terminal.stopped': 'el controlador de Reprose se detuvo: {reason}',
 'engine.terminal.tool_hash_drift': 'ejecuta preview_command conservado para revisar el cambio de hash de '
                                    'herramienta y vuelve a fijar la campaña antes de volver a '
                                    'incorporarte',
 'engine.terminal.unregistered': 'la base de datos de campañas no tiene ninguna fila para esta campaña; '
                                 'incorpórate a una campaña que {flag_list_campaigns} muestre sin la marca '
                                 'de no registrada',
 'engine.terminal.upkeep_failed': 'inspecciona upkeep_problem; las reclamaciones se detuvieron antes de '
                                  'que empezara otro archivo, así que corrige la condición informada y '
                                  'vuelve a incorporarte'}
