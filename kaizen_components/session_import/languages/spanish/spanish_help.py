# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/session_import."""

PACK = {
'runtime.manage.session_intake.identity.controls': 'proporciona una transcripción cuya identidad de '
                                                    'proveedor no contenga caracteres de control',
 'runtime.manage.session_intake.move.action': 'revisa el conflicto identificado en la evidencia de la '
                                              'campaña antes de volver a intentar el traslado',
 'runtime.manage.session_intake.move.apply_boolean': '{apply} debe ser un valor booleano',
 'runtime.manage.session_intake.move.columns': 'las columnas de origen y destino difieren',
 'runtime.manage.session_intake.move.compaction': 'cambió la resolución de una referencia opcional de '
                                                  'compactación',
 'runtime.manage.session_intake.move.copy': 'la evidencia copiada difiere',
 'runtime.manage.session_intake.move.identity': 'la identidad de origen existe en ambos espacios de '
                                                'almacenamiento',
 'runtime.manage.session_intake.move.membership': 'la pertenencia tiene una fuente o un grupo ausente o '
                                                  'duplicado',
 'runtime.manage.session_intake.move.outside': 'evidencia no seleccionada hace referencia a un elemento '
                                               'principal que se está trasladando',
 'runtime.manage.session_intake.move.preview_changed': 'la vista previa cambió; obtén una nueva',
 'runtime.manage.session_intake.move.preview_required': '{apply} requiere el {preview_digest} devuelto por '
                                                        'una vista previa actual',
 'runtime.manage.session_intake.move.reference': 'una referencia de evidencia cruza o sale del conjunto de '
                                                 'relaciones seleccionado',
 'runtime.manage.session_intake.move.registered': 'el traslado requiere una pertenencia registrada a una '
                                                  'campaña',
 'runtime.manage.session_intake.move.set_changed': 'el conjunto que se va a trasladar difiere de la vista '
                                                   'previa',
 'runtime.manage.session_intake.path.action': 'selecciona una transcripción JSONL con ruta absoluta dentro '
                                              'de los directorios de sesiones del proveedor '
                                              'correspondiente, o una fuente dentro de una raíz declarada',
 'runtime.manage.session_intake.path.provider_state': 'el estado del proveedor está restringido a sus '
                                                      'directorios de transcripciones',
 'runtime.manage.session_intake.path.relative': 'no se admiten rutas de origen relativas',
 'runtime.manage.session_intake.path.required': 'se requiere una ruta de origen absoluta',
 'runtime.manage.session_intake.path.resolve': 'no se puede resolver la ruta de origen o el directorio '
                                               'principal del proveedor',
 'runtime.manage.session_intake.prefix.changed': 'los bytes ya importados cambiaron, por lo que se '
                                                 'sobrescribiría un hecho importado; investiga antes de '
                                                 'importar',
 'runtime.manage.session_intake.prefix.shrank': 'la transcripción es más corta que su prefijo verificado, '
                                                'por lo que se reescribió en lugar de ampliarse; investiga '
                                                'antes de importar',
 'runtime.manage.session_intake.schema.action': 'revisa las dependencias del esquema de importación del '
                                                'proveedor; repara solo un objeto afectado cuya reparación '
                                                'esté aprobada',
 'runtime.manage.session_intake.schema.campaign_columns': 'columnas adicionales de campaña',
 'runtime.manage.session_intake.schema.version': 'la fila de schema_version falta o es incompatible',
 'runtime.manage.session_intake.source.kind': 'selecciona una transcripción del proveedor o un diario de '
                                              'flujo de trabajo, no un registro de historial o de '
                                              'respuestas',
 'runtime.manage.session_intake.storage.action': 'resuelve la identidad de origen duplicada entre el '
                                                 'almacenamiento ordinario y el de campañas antes de '
                                                 'volver a intentar',
 'runtime.manage.session_intake.storage.columns': 'las columnas de almacenamiento del proveedor difieren',
 'runtime.manage.session_intake.storage.native': 'la identidad nativa existe en varias filas de origen',
 'runtime.manage.session_intake.storage.repair': 'repara las columnas declaradas de evidencia de campaña '
                                                 'antes de leer esta fuente',
 'runtime.manage.session_intake.storage.row_id': 'el identificador de la fila de origen existe en ambos '
                                                 'espacios de almacenamiento',
 'runtime.manage.session_intake.transcript.unreadable': 'restaura la transcripción o vuelve a registrarla '
                                                        'en su ruta actual',
 'runtime.manage.session_intake.value.action': 'revisa el campo de origen y proporciona una transcripción '
                                               'con un valor admitido',
 'runtime.manage.session_intake.value.finite': 'número no finito',
 'runtime.manage.session_intake.value.integer': 'entero fuera del rango de SQLite',
 'runtime.manage.session_intake.value.scalar': 'valor de columna no escalar',
 'runtime.manage.session_intake.value.unicode': 'Unicode no válido',
'runtime.manage.session.audit_unavailable': 'restaura el acceso a la base de datos; no se pudo registrar '
                                             'la importación fallida',
 'runtime.manage.session.group_apply_boolean': 'apply debe ser un booleano',
 'runtime.manage.session.group_id_required': 'group_id debe identificar una ejecución de campaña existente',
 'runtime.manage.session.group_member_assigned': 'el miembro ya pertenece a otra ejecución',
 'runtime.manage.session.group_member_duplicate': 'miembro duplicado',
 'runtime.manage.session.group_member_missing': 'la transcripción del miembro no está registrada',
 'runtime.manage.session.group_member_object': 'el miembro debe ser un objeto',
 'runtime.manage.session.group_members_bounded': 'members debe ser una lista no vacía y acotada',
 'runtime.manage.session.group_metadata_changed': 'los metadatos de la ejecución existente difieren',
 'runtime.manage.session.group_path_absolute': 'campaign_path debe ser una identidad de fuente absoluta',
 'runtime.manage.session.group_prefix_changed': 'el prefijo del miembro cambió',
 'runtime.manage.session.group_prefix_invalid': 'el proveedor del miembro o su prefijo verificado no es '
                                                'válido',
 'runtime.manage.session.group_recovery': 'corrige la evidencia de la ejecución de campaña o el prefijo '
                                          'del miembro; previsualiza la agrupación corregida antes de '
                                          'aplicarla',
 'runtime.manage.session.group_source_identity': 'la identidad de la fuente importada no se puede resolver',
 'runtime.manage.session.group_text_invalid': 'falta texto o no es válido',
 'runtime.manage.session.group_unknown': 'el grupo de campaña es desconocido',
 'runtime.manage.session.identity_changed': 'restaura la transcripción registrada; registra una sesión '
                                            'diferente en su propia ruta',
 'runtime.manage.session.identity_missing': 'espera un registro de transcripción completo que contenga la '
                                            'identidad y vuelve a intentar',
 'runtime.manage.session.import_internal_failure': 'inspecciona el fallo del importador o de la base de '
                                                   'datos antes de reintentar; la transacción de '
                                                   'importación se revirtió',
 'runtime.manage.session.import_source_refusal': 'inspecciona la transcripción y resuelve el rechazo de la '
                                                 'fuente informado',
 'runtime.manage.session.provider_mismatch': 'esta transcripción se identifica como {detected}; regístrala '
                                             'con {flag_provider} {detected_2} o indica otro archivo',
 'runtime.manage.session.provider_session_missing': 'registra primero la transcripción; la conciliación '
                                                    'solo lee lo que ya se registró',
 'runtime.manage.session.provider_unknown': 'indica uno de {value} con {flag_provider}',
 'runtime.manage.session.recent_limit': 'proporciona un límite entero positivo de sesiones recientes',
 'runtime.manage.session.reconcile_target': 'indica una sesión en by_session_id, o recorre todas las '
                                            'sesiones registradas con all establecido en true; indicar '
                                            'ambas opciones, o ninguna, no selecciona nada',
 'runtime.manage.session.search_limit': 'proporciona un límite entero positivo de resultados',
 'runtime.manage.session.source_conflict': 'resuelve la identidad de fuente duplicada entre el '
                                           'almacenamiento común y el de campañas antes de conciliar',
 'runtime.manage.session.source_path_required': 'indica el archivo de transcripción en source_path '
                                                'mediante una ruta absoluta'
}
