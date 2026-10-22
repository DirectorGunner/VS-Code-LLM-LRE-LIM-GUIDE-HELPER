# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, denial and recovery sentences for kaizen_components."""

PACK = {'deny.delegation_conversion_integrity': 'inspeccione las filas de delegación y el comprobante de '
                                         'conversión; restaure la evidencia verificada antes de reintentar',
 'deny.delegation_evidence_referenced': 'conserve el comprobante de conversión mientras existan paquetes '
                                        'convertidos',
'runtime.manage.adapters.model.id_missing': 'verifica el id con `{command_manage_model_search}`',
 'runtime.manage.adapters.model.lane_allowed': 'cada carril debe ser uno de {lanes}',
 'runtime.manage.adapters.model.lanes_required': 'indica una lista {field_lanes} no vacía, un subconjunto '
                                                 'de {lanes}',
 'runtime.manage.adapters.model.limit': '{field_limit} debe ser un entero no negativo',
 'runtime.manage.adapters.model.model_required': 'vuelve a enviar la solicitud con el "{field_model}" que '
                                                 'ofrece el punto de conexión en el archivo '
                                                 '{flag_input_json}',
 'runtime.manage.adapters.model.priority': '{field_priority} debe ser un entero no negativo (los valores '
                                           'menores se prueban primero)',
 'runtime.manage.adapters.model.required_fields': 'vuelve a enviar la solicitud con "{field_base_url}", '
                                                  '"{field_lanes}" y "{field_model}" en el archivo '
                                                  '{flag_input_json}',
'runtime.savmi.boundary.declared_roots': 'coloca el archivo dentro de una de las raíces declaradas y '
                                          'vuelve a enviar la solicitud',
 'runtime.savmi.boundary.field_characters': 'vuelve a enviar un valor más breve para {field}, de '
                                            'hasta {limit} caracteres',
 'runtime.savmi.boundary.field_split': 'divide el contenido en {chunks} entradas hijas',
 'runtime.savmi.boundary.field_words': 'vuelve a enviar un valor más breve para {field}, de menos de '
                                       '{limit} palabras',
 'runtime.savmi.boundary.file_missing': 'proporciona la ruta de un archivo existente',
 'runtime.savmi.boundary.file_utf8': 'vuelve a codificar el archivo como UTF-8 y envía nuevamente la '
                                     'solicitud',
 'runtime.savmi.boundary.initialize_kaizen': 'ejecuta kaizen.py gestionar proyectos inicializar desde una '
                                             'carpeta de proyecto dentro de DEVROOT; KAIZEN es la carpeta '
                                             'propia de Kaizen',
 'runtime.savmi.boundary.optional_id': 'proporciona {name} como identificador no vacío u omítelo',
 'runtime.savmi.boundary.path_required': 'indica path en la carga de {flag_input_json}',
 'runtime.savmi.boundary.project_busy': 'cierra todas las sesiones y terminales abiertas en {data_root}; '
                                        'luego ejecuta cualquier comando de kaizen.py desde {project}',
 'runtime.savmi.boundary.project_folder_missing': 'restaura la carpeta del proyecto {project} dentro de '
                                                  'DEVROOT y vuelve a ejecutar el comando; los registros de '
                                                  '{data_root} se conservan',
 'runtime.savmi.boundary.project_folders_missing': 'ejecuta kaizen.py gestionar proyectos inicializar desde '
                                                   'la misma carpeta para restaurar {missing} y vuelve a '
                                                   'ejecutar el comando',
 'runtime.savmi.boundary.project_mismatch': 'si {project} es la carpeta de este proyecto, ejecuta kaizen.py '
                                            'gestionar proyectos inicializar desde ella para vincularla con '
                                            '{data_root} y vuelve a ejecutar el comando',
 'runtime.savmi.boundary.project_outside': 'ejecuta kaizen.py desde KAIZEN, desde una carpeta de proyecto '
                                           'dentro de DEVROOT o desde la carpeta de Kaizen de ese proyecto '
                                           'dentro de DEVROOT/PROJECTS',
 'runtime.savmi.boundary.project_uninitialized': 'ejecuta kaizen.py gestionar proyectos inicializar una vez '
                                                 'desde {project} y vuelve a ejecutar el comando',
 'runtime.savmi.boundary.project_unregistered': 'ninguna entrada del registro nombra {data_root}, por lo que '
                                                'Kaizen no la toca; ejecuta kaizen.py desde KAIZEN, desde '
                                                'una carpeta de proyecto dentro de DEVROOT o desde una '
                                                'carpeta de Kaizen registrada',
 'runtime.savmi.boundary.promotion_id': 'indica {name} en la carga de {flag_input_json}: {what}',
 'runtime.savmi.boundary.registry_unavailable': 'ejecuta kaizen.py gestionar base_de_datos conciliar desde '
                                                'KAIZEN y vuelve a ejecutar el comando',
 'runtime.savmi.boundary.relative_volume': 'mantén el archivo en el volumen que contiene la raíz de la '
                                           'herramienta',
 'runtime.savmi.boundary.required_text': 'proporciona un valor no vacío para {name}',
 'runtime.savmi.boundary.schema_projects': 'ejecuta kaizen.py gestionar base_de_datos esquema --proyectos '
                                           'desde KAIZEN; un proyecto responde solo por sí mismo',
 'runtime.savmi.boundary.summary_required': 'vuelve a enviar la solicitud con un resumen breve',
 'runtime.savmi.boundary.variable_unresolved': 'asigna a {variable} una carpeta existente y vuelve a '
                                               'ejecutar el comando',
 'runtime.savmi.configuration.boolean': 'true o false para',
 'runtime.savmi.configuration.byte_bound': '{actual} bytes supera el límite de {limit} bytes del '
                                           'analizador',
 'runtime.savmi.configuration.declare': 'declara {expected} `{setting}` en {filename}',
 'runtime.savmi.configuration.invalid_key': 'configuration.toml contiene una clave no válida',
 'runtime.savmi.configuration.nonempty': 'una cadena no vacía para',
 'runtime.savmi.configuration.positive': 'un entero positivo para',
 'runtime.savmi.configuration.count': 'un entero no negativo para',
 'runtime.savmi.configuration.reduce': 'reduce {filename} por debajo del límite del analizador',
 'runtime.savmi.configuration.regular_file': '{filename} debe ser un archivo normal, no un enlace a uno',
 'runtime.savmi.configuration.scalar': 'asigna un valor escalar a cada entrada de {filename}',
 'runtime.savmi.configuration.symlink': 'la ruta declarada es un enlace simbólico',
 'runtime.savmi.configuration.unsupported_scalar': 'el valor de {prefix} en configuration.toml no es un '
                                                   'escalar admitido',
 'runtime.savmi.configuration.unsupported_type': 'el valor de {prefix} en configuration.toml tiene un tipo '
                                                 'no admitido',
 'runtime.savmi.configuration.utf8': 'corrige {filename} para que sea TOML válido codificado en UTF-8',
 'runtime.savmi.model_roots.asset_missing': 'coloca el archivo del modelo dentro de una de las raíces '
                                            'declaradas o declara la raíz que lo contiene',
 'runtime.savmi.model_roots.asset_path': 'indica el archivo del modelo mediante una ruta relativa a una '
                                         'raíz de modelos',
 'runtime.savmi.model_roots.gap': 'establece {variable} o renumera las declaraciones posteriores para que '
                                  'la secuencia sea continua desde 1',
 'runtime.savmi.model_roots.missing': 'crea ese directorio o asigna a {variable} uno que ya exista',
 'runtime.savmi.model_roots.not_directory': 'asigna a {variable} un directorio en lugar de un archivo',
 'runtime.savmi.model_roots.numbering': 'numera las raíces de modelos desde 1 en decimal simple; cambia el '
                                        'nombre de {variable} al siguiente {prefix}<n> disponible',
 'runtime.savmi.model_roots.undeclared': 'establece {variable} como el directorio que contiene los '
                                         'archivos de modelos locales; no hay una ubicación predeterminada',
 'runtime.savmi.path_errors.folder_outside': 'la carpeta está fuera de la raíz de datos del proyecto: '
                                             '{folder}',
 'runtime.savmi.path_errors.stale_root': 'KAIZEN o DEVROOT cambió después de importar '
                                         'kaizen_components.paths: el entorno declara {declared}, pero '
                                         'este proceso resolvió {resolved}. Todas las escrituras irían a '
                                         'la raíz de datos resuelta. Establece ambas variables antes de '
                                         'importar o ejecuta un subproceso iniciado en la carpeta del '
                                         'proyecto.',
 'runtime.savmi.redaction.string_required': 'el texto debe ser una cadena',
 'runtime.savmi.text_errors.string_required': 'el texto debe ser una cadena',
 'runtime.neutral.delegation_conversion.input_fingerprint': 'la huella de entrada del comprobante de '
                                                            'conversión difiere',
 'runtime.neutral.delegation_conversion.original_content': 'el contenido original del comprobante de '
                                                           'conversión no supera la verificación',
 'runtime.neutral.delegation_conversion.output_fingerprint': 'la huella de salida del comprobante de '
                                                             'conversión difiere',
 'runtime.neutral.delegation_conversion.output_mapping': 'la correspondencia de salida del comprobante de '
                                                         'conversión difiere',
 'runtime.neutral.delegation_conversion.receipt_digest': 'el resumen criptográfico del comprobante de '
                                                         'conversión difiere',
 'runtime.neutral.delegation_conversion.receipt_identity': 'la identidad del comprobante de conversión '
                                                           'difiere',
 'runtime.neutral.delegation_conversion.receipt_ids': 'los identificadores del comprobante de conversión no '
                                                      'son únicos y ordenados',
 'runtime.neutral.delegation_conversion.receipt_malformed': 'el comprobante de conversión tiene un formato '
                                                            'incorrecto',
 'runtime.neutral.delegation_conversion.receipt_shape': 'las filas del comprobante de conversión tienen una '
                                                        'estructura inesperada',
 'runtime.neutral.intake.hash': 'falló el vector de prueba del hash canónico',
 'runtime.neutral.json.duplicate': 'clave JSON duplicada: {value}',
 'runtime.neutral.json.nonfinite': 'número no finito: {value}',
 'runtime.neutral.plan_revision_archive.original': 'la entrada del archivo de revisiones de planes no '
                                                   'supera la verificación',
 'runtime.neutral.plan_revision_archive.receipt': 'el comprobante de archivo de revisiones de planes no '
                                                  'supera la verificación',
 'runtime.neutral.plan_revision_archive.referenced': 'el historial conservado del plan todavía requiere '
                                                     'este comprobante de archivo',
 'runtime.neutral.plan_revision_archive.repair': 'inspecciona el archivo de revisiones de planes y '
                                                 'restaura evidencia de recuperación verificada antes de '
                                                 'reintentar',
 'runtime.neutral.plan_revision_archive.retain': 'conserva el comprobante de archivo mientras exista algún '
                                                 'plan o revisión archivados',
 'runtime.neutral.redaction.action': 'elimina los secretos y las rutas personales; guarda un hash o una '
                                     'referencia a un fragmento o bloqueo de fuente en lugar del contenido '
                                     'sin procesar',
'runtime.savmi.planning.goal_missing': 'indica un objetivo existente; `{command_scope_goal_search}` '
                                        'enumera los objetivos',
 'runtime.savmi.planning.goal_required_text': 'proporciona valores no vacíos para title, summary y '
                                              'goal_text',
 'runtime.savmi.planning.goal_stale': 'lee la revisión actual del objetivo con '
                                      '`{command_scope_goal_return}` y vuelve a enviar la solicitud',
 'runtime.savmi.planning.goal_work_duplicate': 'enumera una sola vez cada registro que integra el trabajo '
                                               'del objetivo',
 'runtime.savmi.planning.goal_work_list': 'enumera los ids de registros existentes de plan, programa e '
                                          'investigación; `{command_scope_plan_search}` y '
                                          '`{command_scope_program_search}` los enumeran',
 'runtime.savmi.planning.group_program_abandoned': 'revisa el programa abandonado antes de crear un plan '
                                                   'en su grupo',
 'runtime.savmi.planning.group_program_exists': 'un grupo de planes contiene un programa; modifícalo con '
                                                '`{command_scope_program_revise} {flag_id} {value}`',
 'runtime.savmi.planning.list_cursor': 'usa el next_cursor exacto que devolvió esta acción de listado',
 'runtime.savmi.planning.list_cursor_stale': 'el orden de las tareas del plan cambió desde esta página; vuelve a '
                                             'listar desde la primera página',
 'runtime.savmi.planning.program_stale': 'lee la revisión actual del programa con '
                                         '`{command_scope_program_return}` y vuelve a enviar la solicitud',
 'runtime.savmi.planning.search_cursor': 'usa el next_cursor exacto que devolvió esta acción de búsqueda',
'runtime.savmi.records.annotation_authority': 'la memoria informa; nunca decide: consulta el registro '
                                               'actual para conocer los hechos',
 'runtime.savmi.records.annotation_code_order': 'localidad de las notas: línea exacta, luego mismo archivo '
                                                'y luego mismo directorio',
 'runtime.savmi.records.annotation_code_position': 'indica una ruta relativa a la raíz de trabajo, '
                                                   'opcionalmente con :line',
 'runtime.savmi.records.annotation_code_range': 'un rango de líneas corresponde a un destino de código',
 'runtime.savmi.records.annotation_deduplicated': 'las anotaciones entregadas en el eje de trabajo no se '
                                                  'repiten en el eje de código',
 'runtime.savmi.records.annotation_existing_file': 'indica un archivo que exista en la carpeta del '
                                                   'proyecto',
 'runtime.savmi.records.annotation_family_owner': 'cada familia escribe notas de su propia capa',
 'runtime.savmi.records.annotation_lexical_only': 'no hay vectores de anotaciones; los resultados son solo '
                                                  'léxicos',
 'runtime.savmi.records.annotation_line_action': 'indica line_start y line_end juntos como enteros, con 1 '
                                                 'menor o igual que line_start y line_start menor o igual '
                                                 'que line_end, únicamente para un destino de código',
 'runtime.savmi.records.annotation_line_bounds': 'las líneas {line_start}-{line_end} exceden las {count} '
                                                 'líneas del archivo',
 'runtime.savmi.records.annotation_line_integer': '{name} debe ser un entero',
 'runtime.savmi.records.annotation_line_order': 'line_start es al menos 1 y line_end es mayor o igual que '
                                                'line_start',
 'runtime.savmi.records.annotation_line_pair': 'line_start y line_end se indican juntos',
 'runtime.savmi.records.annotation_missing_level': 'no se puede derivar un registro de {level} desde esta '
                                                   'posición',
 'runtime.savmi.records.annotation_proximity_id': 'indica en {flag_id} el ID de una tarea (t_), un plan '
                                                  '(p_) o un objetivo (g_) existente para recuperar por '
                                                  'proximidad',
 'runtime.savmi.records.annotation_replace_target': 'reemplaza una anotación existente del mismo destino',
 'runtime.savmi.records.annotation_table_unavailable': 'la doctrina nombra este tipo de registro, pero su '
                                                       'tabla aún no está implementada; agrega la '
                                                       'anotación cuando exista el registro '
                                                       'correspondiente',
 'runtime.savmi.records.annotation_target_absent': 'la ruta no existe en el árbol',
 'runtime.savmi.records.annotation_target_action': 'indica el archivo mediante una ruta relativa a la '
                                                   'carpeta del proyecto',
 'runtime.savmi.records.annotation_target_relative': 'el destino debe ser una ruta relativa a la carpeta del '
                                                     'proyecto',
 'runtime.savmi.records.annotation_work_order': 'proximidad: tarea, luego plan y luego objetivo; los más '
                                                'recientes primero dentro de cada nivel',
 'runtime.savmi.records.learned_trace': 'rastrea una lección promovida desde un registro de aprendizaje',
 'runtime.savmi.records.narrative_gotcha': 'PRECAUCIÓN: {value}',
 'runtime.savmi.records.narrative_learned': 'LECCIÓN: {summary}',
 'runtime.savmi.records.narrative_learning': 'APRENDIZAJE: {value}',
 'runtime.savmi.records.record_id': 'indica el registro con {flag_id}',
 'runtime.savmi.records.task_query': 'vuelve a enviar la solicitud con {flag_query}',
 'runtime.savmi.records.task_title': 'indica title en los datos de {flag_input_json}',
'runtime.adapt.delegation.binding_invalid': 'el vínculo de la especificación no es válido',
 'runtime.adapt.delegation.body_limit': 'reduce el cuerpo inmediato de la delegación mediante divulgación '
                                        'progresiva; conserva completos los archivos condicionales',
 'runtime.adapt.delegation.changed_selection': 'inspecciona el destino o la especificación que cambió y '
                                               'prepara una solicitud nueva con sus revisiones actuales',
 'runtime.adapt.delegation.finite_metadata': 'proporciona valores de metadatos JSON finitos',
 'runtime.adapt.delegation.index_invalid': 'el índice de la especificación no es válido',
 'runtime.adapt.delegation.manifest_selection': 'selecciona únicamente tareas del manifiesto actual del '
                                                'plan seleccionado',
 'runtime.adapt.delegation.packet_missing': 'indica un paquete de delegación existente; '
                                            '{command_adapt_delegation_search} enumera los ids de paquetes',
 'runtime.adapt.delegation.payload_object': 'proporciona payload_json como un objeto JSON',
 'runtime.adapt.delegation.plan_changed': 'inspecciona la revisión seleccionada del plan y vuelve a '
                                          'preparar la solicitud',
 'runtime.adapt.delegation.program_manifest': 'inspecciona el manifiesto actual del programa antes de '
                                              'preparar la solicitud',
 'runtime.adapt.delegation.program_order': 'inspecciona el orden actual de los miembros del programa antes '
                                           'de preparar la solicitud',
 'runtime.adapt.delegation.program_revision': 'inspecciona la revisión actual del programa antes de '
                                              'preparar la solicitud',
 'runtime.adapt.delegation.request_anchor': 'proporciona {flag_id} con el id del paquete de solicitud de '
                                            'delegación',
 'runtime.adapt.delegation.request_generated': 'restaura el objeto de delegación generado de la solicitud '
                                               'antes de aceptar resultados',
 'runtime.adapt.delegation.request_hash': 'inspecciona y restaura los bytes registrados de la solicitud '
                                          'antes de aceptar resultados',
 'runtime.adapt.delegation.request_object': 'restaura el objeto de datos de la solicitud antes de aceptar '
                                            'resultados',
 'runtime.adapt.delegation.request_payload': 'inspecciona los datos de la solicitud antes de aceptar '
                                             'resultados',
 'runtime.adapt.delegation.reserved_fields': 'quita los campos de delegación generados de payload_json; '
                                             'selecciona tareas únicamente mediante task_ids en el nivel '
                                             'superior',
 'runtime.adapt.delegation.search_status': 'usa unanswered o answered, u omite status para incluir los '
                                           'resultados',
 'runtime.adapt.delegation.specification_required': 'establece el diseño acordado con el usuario y vincula '
                                                    'su design_spec_path mediante alcance plan revisar o '
                                                    'alcance investigación revisar',
 'runtime.adapt.delegation.subset_anchor': 'usa task_ids únicamente con un id de plan o investigación',
 'runtime.adapt.delegation.target_required': 'indica un programa, plan, registro de investigación o tarea '
                                             'existente',
 'runtime.adapt.delegation.task_integrity': 'inspecciona el manifiesto de tareas del plan y las revisiones '
                                            'actuales de tareas a las que hace referencia antes de '
                                            'preparar la solicitud',
 'runtime.adapt.delegation.task_plan': 'restaura el plan al que pertenece la tarea antes de preparar la '
                                       'solicitud',
 'runtime.adapt.delegation.task_selection': 'proporciona task_ids como una lista no vacía y sin duplicados '
                                            'de ids de tareas vinculadas a un id de plan o investigación',
 'runtime.improve.blocker_evaluation.binding': 'consulta el bloqueo abierto y usa su evento y revisión de '
                                               'tarea exactos; toda evaluación seleccionada o anterior '
                                               'debe pertenecer a ese bloqueo',
 'runtime.improve.blocker_evaluation.evidence': 'cita cada archivo de evidencia por su ruta en el '
                                                'repositorio con el sha256 que tiene ahora',
 'runtime.improve.blocker_evaluation.integrity': 'restaura la evaluación inmutable exacta y su vínculo de '
                                                 'resolución a partir de evidencia verificada',
 'runtime.improve.blocker_evaluation.record_missing': 'selecciona una evaluación de bloqueo existente',
 'runtime.improve.blocker_evaluation.references': 'proporciona entre 1 y 64 referencias exactas y únicas '
                                                  'con path no vacío y sha256 en minúsculas; '
                                                  'cada elemento debe resolverse como un archivo diferente',
 'runtime.improve.blocker_evaluation.required': 'registra la investigación e indica evaluation_id al '
                                                'resolver esta falla terminal',
 'runtime.improve.blocker_evaluation.subject': 'restaura los bytes del elemento evaluado o registra una '
                                               'evaluación nueva del elemento actual',
 'runtime.savmi.citation.edition_commit': 'un commit',
 'runtime.savmi.citation.edition_or': ' o ',
 'runtime.savmi.citation.edition_timestamp': 'una marca de tiempo ISO',
 'runtime.savmi.citation.empty': 'la cita está vacía',
 'runtime.savmi.citation.line_range': 'el rango de líneas no es válido',
 'runtime.savmi.citation.path': 'el documento debe indicarse mediante una ruta',
 'runtime.savmi.citation.shape': 'se esperaba path[:line[-line]] [@edition] [#pincite], donde la edición '
                                 'es {names}',
 'runtime.savmi.citation.short_lone': 'no se admite una forma abreviada para una cita aislada',
 'runtime.savmi.citation.short_prior': 'una forma abreviada requiere una cita anterior en la misma '
                                       'secuencia',
 'runtime.savmi.list.and': ' y ',
 'runtime.savmi.planning.contiguous_order': 'numera {field} de 1 a {value}, en el orden de la lista',
 'runtime.savmi.planning.cursor_exact': 'usa el next_cursor exacto que devolvió esta acción de listado',
 'runtime.savmi.planning.goal_split': 'proporciona objetivos secuenciales con alcances separados; la '
                                      'herramienta no truncará ni dividirá el texto',
 'runtime.savmi.planning.object_required': 'envía un único objeto JSON',
 'runtime.savmi.planning.payload_file': 'proporciona los datos de la acción mediante un archivo UTF-8 en '
                                        '{flag_input_json}',
 'runtime.savmi.planning.positive_integer': 'proporciona {field} como un entero positivo',
 'runtime.savmi.planning.purge_ids': 'indica los ids de {what} que se eliminarán como una lista no vacía '
                                     'de ids',
 'runtime.savmi.planning.receipt_incomplete': 'inspecciona el destino registrado; este comprobante no '
                                              'contiene una respuesta completa',
 'runtime.savmi.planning.request_id_conflict': 'usa un request_id nuevo; este ya registró una solicitud '
                                               'diferente',
 'runtime.savmi.planning.request_id_length': 'usa un request_id de no más de 200 caracteres',
 'runtime.savmi.planning.required_fields': 'proporciona valores no vacíos para {fields}',
 'runtime.savmi.planning.strict_object': 'proporciona un único objeto JSON estricto',
 'runtime.savmi.planning.text_required': 'proporciona un valor no vacío para {field}',
 'runtime.savmi.planning.text_type': 'proporciona {field} como una cadena de texto',
 'runtime.savmi.planning.unknown_fields': 'quita los campos desconocidos; {flag_help} del comando final '
                                          'enumera todos los campos que acepta',
 'runtime.savmi.usage.help': 'ejecuta {help} y vuelve a enviar la solicitud',
 'runtime.scope.plan.executor': 'establece executor como owner, model o either, o null si no está asignado',
 'runtime.scope.plan.group_type': 'proporciona plan_group_id como una cadena de texto no vacía, o null',
 'runtime.scope.plan.record_type': 'este registro es de tipo {plan_type}; usa los verbos del área '
                                   '`{plan_type_2}` para operarlo',
 'runtime.scope.plan.record_unknown': 'indica un registro de plan o investigación existente; '
                                      '`{command_scope_plan_search}` y `{command_scope_research_search}` '
                                      'los enumeran',
 'runtime.scope.plan.required_fields': 'proporciona valores no vacíos para {fields}',
 'runtime.scope.program.group_required': 'proporciona plan_group_id como una cadena de texto no vacía; un '
                                         'programa ordena los registros de plan e investigación de un '
                                         'grupo',
 'runtime.scope.program.member_duplicate': 'enumera cada plan miembro una sola vez; '
                                           '`{command_scope_program_reorder}` cambia el orden de los '
                                           'miembros',
 'runtime.scope.program.member_revision': 'fija una revisión de un plan o una investigación del grupo del '
                                          'programa; `{command_scope_plan_return}` muestra las revisiones '
                                          'y el grupo de un plan',
 'runtime.scope.program.members_shape': 'members debe ser una lista de objetos; cada uno debe indicar '
                                        'plan_id y plan_revision_id',
 'runtime.scope.program.record_unknown': 'indica un programa existente; `{command_scope_program_search}` '
                                         'enumera los programas',
 'runtime.scope.program.required_fields': 'proporciona valores no vacíos para {fields}',
'runtime.manage.session_intake.controllers': 'valores no admitidos de kaizen_agent_sessions.controller: '
                                              '{values}',
'runtime.manage.session.check_state': 'indica uno de {value} con {flag_in_state}',
 'runtime.manage.session.ids_limit': 'indica como máximo {MAX_SESSION_IDS} ids de sesión en una lectura',
 'runtime.manage.session.ids_required': 'indica al menos un id de sesión con {flag_by_session_id}',
 'runtime.manage.session.search_state': 'indica uno de {value} con {flag_status}',
 'runtime.manage.session.search_text': 'indica el texto que se buscará con {flag_query}',
 'runtime.manage.session.timeline_target': 'indica la sesión que se reconstruirá con {flag_by_session_id}',
'runtime.manage.vector_selection.missing_snapshot': 'la instantánea de transformers '
                                                     '{model}/snapshots/{revision} no es un directorio '
                                                     'dentro de una raíz de modelos declarada'
,
 'runtime.scope.plan.doctrine_ids_required': (
    'proporciona ids_doctrinales con al menos un identificador visible de una regla o definición publicada, '
    'como KAI-001; `{command_manage_rules_search}` y `{command_manage_definitions_search}` permiten '
    'encontrarlos. Un plan o registro de investigación necesita al menos uno; la lista puede ampliarse '
    'mediante una revisión antes de implementar el registro'),
 'runtime.scope.plan.doctrine_ids_shape': (
    'proporciona ids_doctrinales como una matriz de identificadores no vacíos: identificadores visibles como '
    'KAI-001, o permanentes con {flag_permids}'),
 'runtime.scope.plan.doctrine_id_unknown': (
    'indica una regla o definición publicada; {id} no coincide con ninguna y no se admite un borrador que '
    'nunca se haya publicado. `{command_manage_rules_search}` y `{command_manage_definitions_search}` '
    'enumeran los elementos publicados'),
 'runtime.scope.plan.doctrine_ids_channel': (
    'proporciona la lista mediante {flag_doctrine_ids} o mediante ids_doctrinales en el archivo '
    '{flag_input_json}, pero no por ambos medios; elimina uno y vuelve a enviar la solicitud')}
