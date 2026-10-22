# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Operational runtime guidance owned by manage."""

PACK = {'operation.manage.configuration.record_unknown': 'vuelve a enviar un ID de generación de '
                                                  '`{command_manage_configuration_search}` o una clave de '
                                                  'configuración declarada en configuration.toml',
 'operation.manage.harness.empty': 'el registro está vacío; ejecuta `kaizen.py '
                                   '{command_manage_harness_reconcile}` para detectar y registrar los entornos de '
                                   'agente conocidos',
 'operation.manage.harness.id_required': 'proporciona {flag_id} con un ID de entorno de agente, por ejemplo, '
                                         '{flag_id} codex',
 'operation.manage.harness.unknown': 'proporciona un ID de entorno de agente registrado, o ejecuta primero '
                                     '`kaizen.py {command_manage_harness_reconcile}`',
 'operation.manage.report.filter_kind': '{field} filtra únicamente el tipo {_FILTERED_KIND}',
 'operation.manage.report.kind': 'usa uno de estos valores: {value}',
 'operation.manage.report.kind_filter': 'selecciona un tipo de informe generado u omite {flag_kind} para listar '
                                        'todos los informes generados',
 'operation.manage.report.record_unknown': 'selecciona un ID de informe generado de '
                                           '{command_manage_report_search}',
 'operation.manage.report.speculation': 'desarrolla hipótesis y propuestas de cambio mediante '
                                        '{command_improve_retrospective_create}',
 'operation.manage.report.topic_query': 'proporciona query para un informe de tipo topic'}
