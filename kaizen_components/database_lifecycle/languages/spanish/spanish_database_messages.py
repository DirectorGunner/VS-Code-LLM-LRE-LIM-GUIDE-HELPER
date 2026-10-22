# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish database diagnostics and recovery messages for kaizen_components/database_lifecycle."""

PACK = {'core.manage.database.backup_collision': 'reduce las copias de seguridad existentes para esta marca de '
                                          'tiempo y vuelve a ejecutar `{backup_command}`',
 'core.manage.database.classification': 'inspecciona con `{check_command}`; no escribas hasta que se pueda '
                                        'clasificar el esquema existente',
 'core.manage.database.connect_retry': 'espera la intervención del usuario o vuelve a intentar más tarde; '
                                       'no reescribas el esquema',
 'core.manage.database.create_deliberately': 'ejecuta `{reconcile_command}` para crear una base de datos '
                                             'aquí deliberadamente; si existía una base de datos en esta '
                                             'ruta, considera su ausencia una falla y confirma la raíz del '
                                             'espacio de trabajo y el volumen antes de crear un reemplazo '
                                             'vacío',
 'core.manage.database.divergent': 'un objeto declarado tiene una estructura existente diferente; '
                                   'inspecciona con `{check_command}` y luego repáralo o mígralo antes de '
                                   'escribir',
 'core.manage.database.fence': 'esta sesión pertenece a otro nodo o época; conéctate y aumenta la época '
                               'mediante el control entre máquinas antes de modificarla: un propietario '
                               'desactualizado implica control dividido',
 'core.manage.database.journal_held': 'un diario de reversión junto a esta base de datos debe revertirse '
                                      'antes de que se pueda leer, y otro proceso mantiene abierta la base '
                                      'de datos; detén todos los procesos que la tengan abierta y vuelve a '
                                      'ejecutar',
 'core.manage.database.journal_unrecovered': 'no se pudo revertir un diario de reversión junto a esta base '
                                             'de datos; copia la base de datos y su archivo -journal '
                                             'juntos, como un par, antes de que cualquier otro proceso los '
                                             'abra',
 'core.manage.database.lineage_unknown': 'usa una base de datos vacía o una cuya identidad registrada sea '
                                         'v1',
 'core.manage.database.lineage_unsupported': 'no vuelvas a registrar la identidad ni modifiques esta base '
                                             'de datos; proporciona el linaje compatible exacto',
 'core.manage.database.missing': 'ejecuta `{reconcile_command}` para aplicar los objetos declarados que '
                                 'faltan en el esquema antes de escribir',
 'core.manage.database.read_absent': 'ejecuta `kaizen.py {reconcile_command}` para crear una base de datos '
                                     'aquí deliberadamente. Si existía una base de datos en esta ruta, '
                                     'considera su ausencia una falla y confirma la raíz del espacio de '
                                     'trabajo y el volumen antes de crear un reemplazo vacío',
 'core.manage.database.read_missing': 'ejecuta `kaizen.py {reconcile_command}` para aplicar los objetos '
                                      'declarados que faltan en el esquema y luego vuelve a intentar la '
                                      'lectura',
 'core.manage.database.read_retry': 'espera la intervención del usuario o vuelve a intentar más tarde; no '
                                    'reescribas el esquema',
 'core.manage.database.readable': 'confirma que la base de datos de control existente se pueda leer; no la '
                                  'crees ni la reescribas',
 'core.manage.database.retired_shape': 'esta base de datos es anterior a la estructura de planificación; '
                                       'reconstrúyela desde las fuentes duraderas en lugar de migrarla en '
                                       'el mismo sitio',
 'core.manage.database.snapshot_absent': 'no hay nada que respaldar en esta ruta; confirma la raíz del '
                                         'espacio de trabajo y el volumen antes de crear aquí una base de '
                                         'datos con `{reconcile_command}`',
 'core.manage.database.snapshot_fault': 'resuelve la falla de lectura de la base de datos de origen y '
                                        'vuelve a ejecutar `{backup_command}`',
 'core.manage.database.specification_copy': 'la copia de seguridad de la especificación no superó la '
                                            'verificación',
 'core.manage.database.specification_restore': 'restaura los bytes fijados de la especificación antes de '
                                               'crear la copia de seguridad',
 'core.manage.database.status': 'inspecciona con `{check_command}`; ejecuta `{reconcile_command}` solo '
                                'después de revisar las migraciones necesarias',
 'core.manage.database.status_reason': 'la fila de schema_version falta o es incompatible'}
