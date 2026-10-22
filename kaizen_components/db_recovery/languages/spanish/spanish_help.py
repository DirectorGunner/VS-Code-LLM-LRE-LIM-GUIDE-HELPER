# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/db_recovery."""

PACK = {
'core.manage.restore_display.bytes': 'los bytes instalados no son los bytes que se verificaron',
 'core.manage.restore_display.cutover': 'no se pudo deshacer el cambio: {code}',
 'core.manage.restore_display.integrity': 'integrity_check de SQLite no devolvió ok',
 'core.manage.restore_display.invalid': 'la base de datos restaurada no superó la validación',
 'core.manage.restore_display.missing': 'no hay una base de datos en la ruta donde la restauración la '
                                        'instaló',
 'core.manage.restore_display.no_rescue': '{reason}; no había una copia de rescate disponible para '
                                          'restaurar',
 'core.manage.restore_display.rescue_failed': '{reason}; la restauración de la copia de rescate falló con '
                                              '{code}',
 'core.manage.restore_display.rescue_invalid': '{reason}; la copia de rescate restaurada no superó la '
                                               'validación',
 'core.manage.restore_display.schema': 'el esquema de control restaurado es {classification}',
 'core.manage.restore_display.specification.action': 'restaura desde una copia de seguridad de '
                                                     'especificaciones completa y verificada, y conserva '
                                                     'los bytes de destino en conflicto',
 'core.manage.restore_display.specification.changed': 'la especificación cambió antes de la instalación',
 'core.manage.restore_display.specification.cleanup_failed': 'la limpieza de la carpeta propia no eliminó '
                                                             'su directorio',
 'core.manage.restore_display.specification.cleanup_outside': 'la ruta de limpieza está fuera de la raíz '
                                                              'que le pertenece',
 'core.manage.restore_display.specification.cleanup_reparse': 'la ruta de limpieza contiene una entrada de '
                                                              'redirección',
 'core.manage.restore_display.specification.installed': 'la especificación instalada difiere',
'core.manage.restore.apply.blocked': 'resuelve todos los bloqueos indicados, vuelve a generar el plan y '
                                      'confirma el nuevo hash',
 'core.manage.restore.apply.confirmation': 'ejecuta primero `{command_restore}` con {field_action} '
                                           '{choice_plan} y devuelve su plan_sha256 como '
                                           '{field_confirm_plan}',
 'core.manage.restore.apply.no_rescue': 'existe una base de datos de control en el destino y no se pudo '
                                        'obtener una copia para revertir los cambios, por lo que esta '
                                        'restauración sería irreversible. Corrige el error que informa el '
                                        'rescate y vuelve a generar el plan, o establece '
                                        '{field_accept_missing_rescue}=true en la carga de '
                                        '{flag_input_json} para reemplazar la base de datos activa '
                                        'sabiendo que no habrá una copia a la cual volver',
 'core.manage.restore.apply.rolled_back': 'la base de datos anterior a la restauración volvió a su '
                                          'ubicación y fue validada; investiga los archivos conservados '
                                          'antes de volver a restaurar desde esta copia de seguridad',
 'core.manage.restore.apply.staging_invalid': 'la copia de seguridad preparada no coincide con lo que '
                                              'verificó el plan; la base de datos de destino permanece '
                                              'intacta. Vuelve a generar el plan e investiga la copia de '
                                              'seguridad antes de reintentar',
 'core.manage.restore.apply.stale': 'algo cambió desde que se generó el plan; vuelve a ejecutar '
                                    '`{command_restore}` con {field_action} {choice_plan}, lee el '
                                    'resultado y confirma el hash que ahora informa',
 'core.manage.restore.backup_root.backup_first': 'ejecuta `{command_backup}` y restaura desde el '
                                                 'directorio que informe',
 'core.manage.restore.backup_root.escape': 'restaura solo desde un directorio dentro de la raíz de copias '
                                           'de seguridad del espacio de trabajo',
 'core.manage.restore.backup_root.missing': 'lista la raíz de copias de seguridad e indica un directorio '
                                            'que exista',
 'core.manage.restore.backup_root.reparse': 'indica el directorio real de la copia de seguridad; un enlace '
                                            'puede cambiar de destino entre la planificación y la '
                                            'aplicación',
 'core.manage.restore.backup_root.required': 'indica el directorio de la copia de seguridad desde la cual '
                                             'restaurar',
 'core.manage.restore.backup_root.root_absent': 'este espacio de trabajo no tiene una raíz de copias de '
                                                'seguridad; primero crea una copia',
 'core.manage.restore.backup_root.root_itself': 'indica un directorio de copia de seguridad dentro de la '
                                                'raíz, no la propia raíz',
 'core.manage.restore.planning.control_absent': 'el manifiesto no enumera ninguna base de datos de control',
 'core.manage.restore.planning.manifest_control': 'restaura desde una copia de seguridad cuyo manifiesto '
                                                  'identifique su base de datos de control',
 'core.manage.restore.rescue.terminal': 'detén aquí la recuperación automática. Todos los archivos '
                                        'indicados se conservan exactamente como quedaron; copia el '
                                        'conjunto completo a otra ubicación antes de cualquier intento '
                                        'adicional y luego restaura manualmente desde la copia de rescate '
                                        'o desde otra copia de seguridad',
 'core.manage.restore.staging.directory': 'crea el directorio de datos del espacio de trabajo o restaura '
                                          'en la raíz correcta',
 'core.manage.restore.staging.swap_failed': 'cierra todos los procesos que mantienen abierta esta base de '
                                            'datos y vuelve a ejecutar `{command_restore}` con '
                                            '{field_action} {choice_plan}; un reemplazo fallido nunca se '
                                            'reintenta automáticamente',
 'core.manage.restore.staging.swap_rolled_back': 'cierra todos los procesos que mantienen abierta esta '
                                                 'base de datos y vuelve a ejecutar `{command_restore}` '
                                                 'con {field_action} {choice_plan}; un reemplazo fallido '
                                                 'nunca se reintenta automáticamente',
 'core.manage.restore.staging.target_reparse': 'el destino es un enlace y podría cambiar entre la '
                                               'planificación y la aplicación; restaura en la ruta real de '
                                               'la base de datos',
 'core.manage.restore.staging.unwind_failed': 'el original permanece intacto bajo el nombre reservado; '
                                              'devuélvelo manualmente cuando nada mantenga abierto el '
                                              'destino y no elimines nada hasta haberlo hecho',
 'core.manage.restore.verification.manifest_changed': 'el manifiesto no coincide con su propio hash; '
                                                      'conserva esta copia de seguridad como evidencia y '
                                                      'restaura desde otra',
 'core.manage.restore.verification.manifest_missing': 'restaura solo desde un directorio creado por '
                                                      '`{command_backup}`',
 'core.manage.restore.verification.manifest_parse': 'restaura desde una copia de seguridad cuyo manifiesto '
                                                    'pueda analizarse',
 'core.manage.restore.verification.manifest_shape': 'restaura solo desde una copia de seguridad con un '
                                                    'manifiesto verificado por hash que incluya un '
                                                    'inventario de archivos; sin ese inventario no se '
                                                    'puede verificar',
 'core.manage.restore.verification.manifest_unhashed': 'un manifiesto sin un hash separado no es '
                                                       'confiable; usa una copia de seguridad tomada con '
                                                       'el motor actual',
 'core.manage.restore.verification.schema_newer': 'esta copia de seguridad fue creada por un motor más '
                                                  'reciente; actualiza el motor antes de restaurar y nunca '
                                                  'restaures una base de datos en un motor anterior para '
                                                  'reducir su versión',
'runtime.manage.database.restore_action': 'la acción de restauración debe ser plan o apply',
 'runtime.manage.database.restore_sequence': 'vuelve a enviar la solicitud con la acción plan y luego usa '
                                             'apply con el hash del plan'
}
