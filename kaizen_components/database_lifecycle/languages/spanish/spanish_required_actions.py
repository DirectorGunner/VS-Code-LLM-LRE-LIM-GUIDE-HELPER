# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/database_lifecycle."""

PACK = {
    'runtime.database_lifecycle.required_action.declared_object_shape_engine': 'un objeto declarado tiene una '
                                                                               'forma que este motor no declaró; '
                                                                               'repáralo o mígralo, porque '
                                                                               'volver a sellar registraría una '
                                                                               'forma que esta base de datos no '
                                                                               'tiene',
    'runtime.database_lifecycle.required_action.repair_record_plane_integrity': 'repara los fallos de integridad '
                                                                                'del plano de registros antes de '
                                                                                'volver a sellar el esquema '
                                                                                'aditivo; el plano de vectores '
                                                                                'derivado no condiciona este '
                                                                                'sello',
    'runtime.database_lifecycle.required_action.run_manage_database_reconcile': 'ejecuta `manage database '
                                                                                'reconcile` para inicializar '
                                                                                'primero la base de datos',
    'runtime.database_lifecycle.required_action.use_typed_session_turns': 'usa turnos de sesión tipados, '
                                                                          'ejecuciones de modelo, aprobaciones o '
                                                                          'puntos de control de programa; los '
                                                                          'eventos genéricos de agente no se '
                                                                          'reemplazan',
    'runtime.database_lifecycle.required_action.version_migration_change_additive': 'esto es un cambio de '
                                                                                    'versión o migración, no una '
                                                                                    'deriva aditiva; migra el '
                                                                                    'esquema en lugar de volver '
                                                                                    'a sellarlo',
}
