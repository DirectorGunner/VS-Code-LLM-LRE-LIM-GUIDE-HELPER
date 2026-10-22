# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/reprose_engine/classification."""

PACK = {
'template.authority.activation.baseline_bytes': 'los bytes de la referencia de contenido existente son '
                                                 'diferentes',
 'template.authority.activation.changed': 'la vista previa de contenido cambió; vuelve a ejecutar '
                                          '{preview_flag} antes de la activación',
 'template.authority.activation.controllers': 'la activación de contenido requiere que ningún controlador '
                                              'esté activo en la partición de la campaña: '
                                              'controladores={owners}; advertencias={warnings}',
 'template.authority.activation.incomplete': 'la vista previa de contenido está incompleta: {errors}',
 'template.authority.activation.snapshot_bytes': 'los bytes de la instantánea existente del catálogo son '
                                                 'diferentes',
 'template.authority.authoring.ambiguous': '{rel}:{line}: políticas de redacción ambiguas {policies}',
 'template.authority.authoring.bound': '{rel}:{line}: {policy}: la unidad de redacción supera '
                                       'max_unit_chars',
 'template.authority.baseline.assignments': 'la referencia no incluye la cobertura de asignación '
                                            'requerida; vuelve a capturarla con las definiciones fijadas',
 'template.authority.baseline.coverage': 'la cobertura de la referencia difiere del manifiesto de la '
                                         'campaña',
 'template.authority.baseline.duplicate': 'relación de origen duplicada en la referencia',
 'template.authority.baseline.engine_changed': 'el motor cambió; se requiere la referencia conservada de '
                                               'asignación del contenido',
 'template.authority.baseline.hash': 'el hash de la referencia de contenido conservada no coincide',
 'template.authority.baseline.identity': 'la identidad del origen de la referencia no está disponible o '
                                         'cambió',
 'template.authority.baseline.migration': 'la campaña necesita la referencia de asignación del contenido '
                                          'capturada antes de la migración del catálogo',
 'template.authority.comparison.fixtures': 'fallaron los casos de prueba de las plantillas de contenido: '
                                           '{failures}',
 'template.authority.label.baseline': 'referencia de contenido',
 'template.authority.label.retained': 'catálogo de contenido conservado',
 'template.authority.label.snapshot': 'instantánea del catálogo de contenido',
 'template.authority.ownership.review': '{rule_id}: se requiere revisión en {start}:{end}: {reason}',
 'template.authority.retained.escape': 'el catálogo conservado sale de la campaña',
 'template.authority.retained.profile': 'el perfil del catálogo conservado no es válido',
 'template.authority.snapshot.escape': 'la instantánea del catálogo de contenido sale de la campaña',
 'template.authority.snapshot.identity': 'la identidad de la instantánea del catálogo de contenido no '
                                         'coincide',
 'template.authority.snapshot.shape': 'la estructura de la instantánea del catálogo de contenido no es '
                                      'válida',
'template.validation.authoring.duplicate_fixture': '{rule_id}: nombre de caso de prueba duplicado',
 'template.validation.authoring.fixture_polarity': '{rule_id}: la autoría requiere casos de prueba '
                                                   'positivos y negativos',
 'template.validation.authoring.instructions_placeholders': '{name}: los marcadores de posición deben '
                                                            'nombrar umbrales del contrato de autoría entre {fields}',
 'template.validation.authoring.markdown': '{presentation_id}: falta el archivo Markdown del catálogo '
                                           '{name}',
 'template.validation.authoring.placeholders': '{name}: los marcadores de posición deben ser exactamente '
                                               '{fields}',
 'template.validation.authoring.presentation': '{rule_id}: falta la presentación',
 'template.validation.authoring.presentation_size': '{name}: presentación vacía o demasiado grande',
 'template.validation.authoring.word_pattern': '{rule_id}: falta el patrón de palabras',
 'template.validation.catalog.case_collision': 'las rutas del catálogo de contenido colisionan al ignorar '
                                               'mayúsculas y minúsculas',
 'template.validation.catalog.common_pack': 'profiles.toml: todos los perfiles requieren el paquete common',
 'template.validation.catalog.definition_missing': 'falta la definición de contenido {definition_id}',
 'template.validation.catalog.directory_missing': 'falta el directorio de plantillas de contenido: {root}',
 'template.validation.catalog.duplicate_definition': '{name}: ID de definición duplicado {definition_id}',
 'template.validation.catalog.duplicate_fixture': '{rule_id}: nombre de caso de prueba duplicado',
 'template.validation.catalog.duplicate_pattern': '{name}: ID de patrón duplicado {pattern_id}',
 'template.validation.catalog.duplicate_rule': '{name}: ID de regla duplicado {rule_id}',
 'template.validation.catalog.fixture_file': '{rule_id}: el archivo del caso de prueba está fuera del '
                                             'catálogo o no está incluido',
 'template.validation.catalog.fixture_input': '{rule_id}: el caso de prueba requiere exactamente uno de '
                                              'input o input_file',
 'template.validation.catalog.fixtures_failed': 'fallaron los casos de prueba de las plantillas de '
                                                'contenido: {failures}',
 'template.validation.catalog.invalid': 'catálogo de contenido inválido: {error}',
 'template.validation.catalog.link_refused': 'no se permiten enlaces de plantillas de contenido: {path}',
 'template.validation.catalog.mandatory_ids': 'profiles.toml: mandatory_rules debe contener IDs de reglas',
 'template.validation.catalog.mandatory_missing': 'profiles.toml: falta una regla de contenido obligatoria',
 'template.validation.catalog.pack_invalid': 'profiles.toml: paquete desconocido o duplicado',
 'template.validation.catalog.path_outside': 'la plantilla de contenido está fuera del catálogo: {path}',
 'template.validation.catalog.pattern_missing': 'falta el patrón de contenido {pattern_id}',
 'template.validation.catalog.profile_invalid': 'profiles.toml: perfil inválido {profile}',
 'template.validation.catalog.profile_schema': 'profiles.toml: esquema de perfiles inválido',
 'template.validation.catalog.unsafe_entry': 'entrada de archivo insegura en el catálogo de contenido',
 'template.validation.catalog.unsafe_path': 'ruta de plantilla insegura: {name}',
 'template.validation.match.balanced': '{rule_id}: los delimitadores balanceados deben ser distintos',
 'template.validation.match.capture': '{rule_id}: captura desconocida {capture_name}',
 'template.validation.match.children': '{rule_id}: {kind} tiene una cantidad de elementos secundarios '
                                       'inválida',
 'template.validation.match.delimited_range': '{rule_id}: rango delimitado sin cierre o que supera el '
                                              'límite en {start}',
 'template.validation.match.delimiters': '{rule_id}: se requieren delimitadores explícitos de apertura y '
                                         'cierre',
 'template.validation.match.empty': '{rule_id}: una expresión de pertenencia no debe coincidir con una '
                                    'entrada vacía',
 'template.validation.match.exclusive_pattern': '{rule_id}: se requiere exactamente uno de pattern o '
                                                'pattern_ref',
 'template.validation.match.fields': '{rule_id}: los campos no se aplican a {kind}: {fields}',
 'template.validation.match.literals': '{rule_id}: se requieren valores literales no vacíos',
 'template.validation.match.owned_range': '{rule_id}: la coincidencia de pertenencia falta o está vacía',
 'template.validation.match.pattern': '{rule_id}: se requiere pattern o un pattern_ref conocido',
 'template.validation.match.repeated_capture': '{rule_id}: la captura de pertenencia falta o está vacía',
 'template.validation.match.unit_bound': '{rule_id}: la unidad de coincidencia supera el límite de '
                                         'caracteres configurado',
 'template.validation.regex.execution': '{rule_id}: la ejecución del patrón superó su límite',
 'template.validation.regex.flags': 'las opciones del patrón de contenido no son compatibles',
 'template.validation.regex.input': '{rule_id}: la entrada del patrón supera 2000000 caracteres',
 'template.validation.regex.invalid': 'patrón de contenido inválido: {error}',
 'template.validation.regex.substitution': '{rule_id}: la sustitución superó su límite',
 'template.validation.regex.substitution_input': '{rule_id}: la entrada de la sustitución supera su límite',
 'template.validation.schema.bounds': '{location}: valor fuera de los límites',
 'template.validation.schema.depth': '{location}: el anidamiento de definiciones supera 24',
 'template.validation.schema.enum': '{location}: se esperaba uno de {values}',
 'template.validation.schema.items': '{location}: cantidad de elementos inválida',
 'template.validation.schema.length': '{location}: longitud de cadena inválida',
 'template.validation.schema.required': '{location}: faltan los campos {fields}',
 'template.validation.schema.type': '{location}: se esperaba {expected}',
 'template.validation.schema.unknown': '{location}.{field}: campo desconocido'
}
