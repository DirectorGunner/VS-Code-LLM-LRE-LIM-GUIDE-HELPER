# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, layout labels and admission guidance for the Reprose campaign CLI."""

PACK = {
    'campaign.arguments': 'argumentos posicionales',
    'campaign.command_metavar': 'COMANDO',
    'campaign.conformance_metavar': 'OPERACIÓN',
    'campaign.description': 'Comandos de campañas de Reprose: reescriben la prosa de la documentación para modelos '
                            'de inferencia y luego la adaptan en una habilidad cuyos nombres de carpetas y archivos '
                            'dicen lo que contiene cada archivo.',
    'campaign.error.action': 'ejecuta {command} {help}, corrige el argumento indicado y vuelve a intentar',
    'campaign.error.conformance.approval': '{approve} necesita {target} y {words}',
    'campaign.error.conformance.flag': '{operation} no admite {flag}',
    'campaign.error.conformance.operation': 'operación desconocida {value}: usa {operations}',
    'campaign.error.message': 'Los argumentos del comando de campaña no son válidos.',
    'campaign.help': 'mostrar esta ayuda y salir',
    'campaign.help.conformance': 'conformar los archivos de la campaña: iniciar la conformidad, mostrar su '
                                 'estado, aprobar el candidato revisado para una raíz de destino o desplegarlo',
    'campaign.help.conformance.operation': '{start} omite las tareas de redacción sin terminar y pone en cola '
                                           'la auditoría; {status} muestra los pasos, los hallazgos, la '
                                           'revisión y el despliegue; {approve} aprueba el candidato revisado '
                                           'para {target} con {words}; {deploy} ejecuta la siguiente tarea de '
                                           'despliegue, o todas con {all}',
    'campaign.help.contract': 'emitir el contrato de redacción, el catálogo de códigos de hallazgos y los '
                              'ejemplos aceptados',
    'campaign.help.integrate': 'integrar un archivo verificado de forma determinista',
    'campaign.help.prepare': 'escribir un paquete exacto de fragmentos de prosa para el ejecutor',
    'campaign.help.purge': 'eliminar de la base de datos de campañas las filas de una campaña terminada; se '
                           'rechaza mientras un controlador de la campaña esté activo o alguna de sus tareas '
                           'no esté terminada ni omitida',
    'campaign.help.repin': 'volver a vincular la campaña con los paquetes del motor en ejecución, conservando '
                           'la aceptación del registro de finalización de cada archivo integrado bajo las '
                           'versiones fijadas que lo produjeron',
    'campaign.help.reprocess': 'inspeccionar un archivo rechazado, dañado, apartado u omitido; {apply} lo '
                               'devuelve a listo y conserva su resultado anterior como un evento',
    'campaign.help.scan': 'preparar cada archivo del manifiesto en modo de solo lectura y enumerar los '
                          'rechazos de paquetes',
    'campaign.help.status': 'mostrar los recuentos de tareas por estado de la partición, sus archivos '
                            'apartados y la etapa de la campaña',
    'campaign.help.verify': 'verificar una entrega exacta de parches del ejecutor',
    'campaign.options': 'opciones',
    'campaign.usage': 'uso:',
'campaign.message.label.patch_submission': 'entrega de parches',
 'campaign.message.label.semantic_review': 'revisión semántica',
 'campaign.message.reprocessing.active_claim': 'no se puede reprocesar un archivo que tiene un trabajador: '
                                               '{rel}',
 'campaign.message.reprocessing.authority_unavailable': 'la autoridad de reprocesamiento no está '
                                                        'disponible: {exc}',
 'campaign.message.reprocessing.completion_required': 'un archivo terminado necesita '
                                                      '{flag_completion_sha256} con el hash de su registro '
                                                      'de finalización actual',
 'campaign.message.reprocessing.fresh_rejection_required': 'reprocesar un archivo terminado requiere un '
                                                           'rechazo nuevo o un registro de finalización no '
                                                           'válido; se rechaza una finalización sin '
                                                           'problemas',
 'campaign.message.reprocessing.manifest_relation_required': 'el reprocesamiento requiere una relación '
                                                             'exacta del manifiesto',
 'campaign.message.reprocessing.nothing_to_return': '{rel} ya espera ser redactado; no hay nada que '
                                                    'reprocesar',
 'campaign.message.reprocessing.record_digest_mismatch': '{flag_completion_sha256} no coincide con el '
                                                         'registro de finalización actual',
 'campaign.message.reprocessing.task_unregistered': 'la base de datos de campañas no tiene ninguna tarea '
                                                    'de redacción para {rel}',
 'campaign.message.submission.input_outside': '{label} debe permanecer dentro de la raíz de la campaña: '
                                              '{resolved}',
 'campaign.message.submission.manifest_relation': 'rel no está en el manifiesto de origen: {canonical}',
 'campaign.message.submission.patch_load': 'no se puede cargar la entrega estricta de parches desde '
                                           '{resolved}: {exc}',
 'campaign.message.submission.patch_order': 'patches debe ser un arreglo ordenado',
 'campaign.message.submission.patch_top_level': 'la entrega de parches debe tener exactamente la clave '
                                                "'patches' en el nivel superior",
 'campaign.message.submission.report_outside': 'el destino del informe está fuera de la raíz de informes: '
                                               '{target}',
 'campaign.message.submission.report_write': 'no se puede escribir el informe {target}: {exc}',
 'campaign.message.submission.review_pass': 'la revisión semántica no es un PASS exacto para esta entrega',
 'campaign.message.submission.review_schema': 'la revisión semántica tiene un esquema inválido',
 'campaign.message.submission.review_unneeded': 'el contenido técnico sin cambios no admite un comprobante '
                                                'de revisión semántica',
 'campaign.message.submission.source_outside': 'el rel de origen está fuera de la raíz de origen '
                                               'configurada: {rel}',
 'campaign.message.submission.source_refused': 'origen rechazado antes de cualquier llamada de autoría, '
                                               '{codes}: {rel}',
 'campaign.message.submission.verifier_authority': 'el verificador determinista devolvió una autoridad de '
                                                   'origen que no coincide',
 'campaign.message.submission.working_outside': 'el destino de trabajo está fuera de la raíz: {target}',
'campaign.validation.completion.array': 'accepted_completions debe ser un arreglo',
 'campaign.validation.completion.boolean': '{flag} de la finalización aceptada debe ser true o false: '
                                           '{kind}',
 'campaign.validation.completion.duplicate': 'el tipo de finalización aceptada está declarado dos veces: '
                                             '{kind}',
 'campaign.validation.completion.fields': 'cada finalización aceptada declara exactamente {required}, y '
                                          'opcionalmente {optional}',
 'campaign.validation.completion.kind': 'el tipo de finalización aceptada debe ser una cadena no vacía '
                                        'distinta de {reserved_kind}',
 'campaign.validation.config.mode': 'authoring_mode de la campaña debe ser "file" o "span"',
 'campaign.validation.config.object': 'la configuración de la campaña debe ser un objeto JSON',
 'campaign.validation.config.refused': 'se rechazó la configuración de la campaña: {error}',
 'campaign.validation.config.skill': 'skill de la campaña debe ser un solo componente de ruta',
 'campaign.validation.config.version': 'schema_version de la configuración de la campaña debe ser 1',
 'campaign.validation.hash.lowercase': '{label} debe ser un SHA-256 en minúsculas',
 'campaign.validation.hash.unreadable': 'no se puede calcular el hash de {path}: {error}',
 'campaign.validation.json.duplicate_key': 'clave JSON duplicada: {json_key}',
 'campaign.validation.json.nonfinite': 'número JSON no finito: {value}',
 'campaign.validation.json.unreadable': 'no se puede cargar JSON estricto desde {path}: {error}',
 'campaign.validation.label.manifest': 'manifiesto de origen',
 'campaign.validation.label.policy': 'política de verificación',
 'campaign.validation.label.source_root': 'raíz de origen',
 'campaign.validation.label.superseded_hash': 'hash sustituido de {name}',
 'campaign.validation.label.working_root': 'raíz de trabajo de {kind}',
 'campaign.validation.manifest.duplicate': 'rel duplicada o coincidente al ignorar mayúsculas en el '
                                           'manifiesto: {rel}',
 'campaign.validation.manifest.empty': 'el manifiesto no contiene filas para {skill}',
 'campaign.validation.manifest.entries': 'el manifiesto de origen debe contener un arreglo entries',
 'campaign.validation.manifest.mismatch': 'el hash del manifiesto de origen no coincide: se esperaba '
                                          '{expected}, se obtuvo {actual}',
 'campaign.validation.path.directory': '{label} debe ser un directorio: {path}',
 'campaign.validation.path.nonempty': 'la ruta de {label} debe ser una cadena no vacía',
 'campaign.validation.path.plain_file': '{label} debe ser un archivo regular: {path}',
 'campaign.validation.path.unavailable': '{label} no está disponible: {path}: {reason}',
 'campaign.validation.pins.array': 'superseded_tool_hashes debe ser un arreglo',
 'campaign.validation.pins.current': 'una entrada de hashes de herramientas sustituidos coincide con los '
                                     'hashes fijados actuales',
 'campaign.validation.pins.duplicate': 'una entrada de hashes de herramientas sustituidos está declarada '
                                       'dos veces',
 'campaign.validation.pins.fields': 'cada entrada de hashes de herramientas sustituidos declara '
                                    'exactamente {fields}',
 'campaign.validation.pins.mismatch': 'el hash de la herramienta {name} no coincide: se esperaba '
                                      '{expected}, se obtuvo {actual}',
 'campaign.validation.policy.mismatch': 'el hash de la política no coincide: se esperaba {expected}, se '
                                        'obtuvo {actual}',
 'campaign.validation.rel.canonical': 'rel no es canónica: {value}',
 'campaign.validation.rel.nonempty': 'rel debe ser una ruta POSIX no vacía',
 'campaign.validation.rel.skill': 'rel debe comenzar con {skill}/',
 'campaign.validation.report.contained': 'report_root debe permanecer dentro de la raíz de trabajo',
 'campaign.validation.report.relative': 'report_root debe ser una ruta relativa no vacía',
 'campaign.validation.roots.absolute': 'cada raíz de trabajo sustituida de {kind} debe ser una cadena de '
                                       'ruta absoluta',
 'campaign.validation.roots.array': 'superseded_working_roots de {kind} debe ser un arreglo',
 'campaign.validation.roots.current': 'una raíz de trabajo sustituida de {kind} coincide con la raíz de '
                                      'trabajo actual',
 'campaign.validation.roots.duplicate': 'una raíz de trabajo sustituida de {kind} está declarada dos '
                                        'veces: {value}',
 'campaign.validation.source.nonempty': 'la ruta raíz de origen debe ser una cadena no vacía',
 'campaign.validation.source.refused': 'se rechazó la raíz de origen ({reason}): {path}',
 'campaign.validation.source.unresolvable': 'no se puede resolver',
 'campaign.validation.verification.rejected': 'el envío no superó la verificación determinista: {codes}',
 'campaign.validation.work.contained': 'working_root debe permanecer dentro de la carpeta de trabajo de la '
                                       'campaña',
 'campaign.validation.work.directory': 'la carpeta de trabajo de la campaña debe ser un directorio: {path}',
 'campaign.validation.work.relative': 'working_root debe ser una ruta relativa no vacía',
 'campaign.validation.work.unavailable': 'la carpeta de trabajo de la campaña no está disponible: {path}: '
                                         '{reason}',
'discovery.operation.inspect_entry': 'inspeccionar la entrada',
 'discovery.operation.open_directory': 'abrir el directorio',
 'discovery.warning.excluded': 'Se excluyó {path}: {operation}: {error}'
}
