# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish skill core for kaizen_components/skill_context_management."""

PACK = {'core.manage.skills.integrity.context': 'el hash del contenido del contexto no coincide para {name}',
 'core.manage.skills.integrity.counts': 'los recuentos de la instantánea no coinciden con las filas '
                                        'dependientes',
 'core.manage.skills.integrity.hosts': 'hosts_json no es válido',
 'core.manage.skills.integrity.inventory': 'el hash del inventario de la instantánea no coincide con las '
                                           'filas dependientes',
 'core.manage.skills.integrity.plan_hash': 'el hash del plan o del inventario de la instantánea no es '
                                           'válido',
 'core.manage.skills.integrity.publication': 'el estado de publicación de {name} no es válido o pertenece '
                                             'a una versión anterior',
 'core.manage.skills.integrity.snapshot': 'el hash del contenido de la instantánea no coincide',
 'core.manage.skills.integrity.surface': 'el hash del contenido de la superficie no coincide para '
                                         '{context_id}/{host}',
 'core.manage.skills.inventory.discovery': 'vuelve a ejecutar el descubrimiento de paquetes',
 'core.manage.skills.inventory.entrypoint': 'vuelve a ejecutar el descubrimiento de paquetes; SKILL.md '
                                            'debe ser el punto de entrada en la raíz del paquete',
 'core.manage.skills.inventory.hash': 'vuelve a ejecutar el descubrimiento y la validación de paquetes',
 'core.manage.skills.inventory.host': 'indica {host} como {codex}, {claude} o {both} en el contenido de '
                                      '{input_json}',
 'core.manage.skills.inventory.names': 'corrige los nombres de directorio de paquetes duplicados o '
                                       'inseguros antes de sincronizar',
 'core.manage.skills.inventory.orphan_object': 'vuelve a ejecutar el descubrimiento de paquetes; cada '
                                               'superficie huérfana debe ser un objeto',
 'core.manage.skills.inventory.orphan_shape': 'corrige los diagnósticos de superficies huérfanas mal '
                                              'formados o duplicados y vuelve a intentar',
 'core.manage.skills.inventory.orphans_list': 'vuelve a ejecutar el descubrimiento de paquetes; '
                                              'orphan_surfaces debe ser una lista',
 'core.manage.skills.inventory.path': 'vuelve a validar con una ruta de habilidad relativa al almacén',
 'core.manage.skills.inventory.publication': 'vuelve a ejecutar el descubrimiento de paquetes con '
                                             'metadatos de publicación validados y no sensibles',
 'core.manage.skills.inventory.retry': 'corrige la exploración del inventario de habilidades y vuelve a '
                                       'intentar',
 'core.manage.skills.inventory.scan': 'corrige la falla de exploración y vuelve a ejecutar el '
                                      'descubrimiento de paquetes con el esquema compatible',
 'core.manage.skills.inventory.skill_object': 'vuelve a ejecutar el descubrimiento de paquetes; cada '
                                              'registro de habilidad debe ser un objeto',
 'core.manage.skills.inventory.store': 'configura DEVSKILLS o indica {store_root} en el contenido de '
                                       '{input_json}, apuntando a la raíz de la biblioteca de habilidades',
 'core.manage.skills.planning.columns': 'ejecuta `{manage} {database} {reconcile}` para instalar las '
                                        'tablas y columnas adicionales de contexto de habilidades del '
                                        'esquema v1',
 'core.manage.skills.planning.database': 'ejecuta `{manage} {database} {reconcile}` antes de consultar el '
                                         'contexto de habilidades',
 'core.manage.skills.planning.integrity': 'inspecciona la integridad de la base de datos y vuelve a '
                                          'aplicar un plan de `kaizen.py {manage} {skills} {reconcile}` '
                                          'recién revisado',
 'core.manage.skills.planning.schema': 'inspecciona con `{verify} {database} {check}` e inicializa o '
                                       'repara el esquema v1 con `{manage} {database} {reconcile}`',
 'core.manage.skills.planning.surfaces': 'elimina o concilia explícitamente las superficies de habilidades '
                                         'inseguras de los hosts con el almacén autoritativo'}
