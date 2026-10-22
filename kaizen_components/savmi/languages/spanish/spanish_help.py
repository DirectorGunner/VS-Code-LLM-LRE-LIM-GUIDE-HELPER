# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, denial and recovery sentences for kaizen_components/savmi."""

PACK = {
 "request.duplicate_field": "indique cada campo una sola vez con su nombre canónico o traducido; elimine el duplicado y vuelva a enviar la solicitud",
 "request.example_value": "su valor",
 "request.channel_conflict": "envíe todos los datos mediante --asignar o --entrada_json; quite el otro canal de entrada y vuelva a enviar la solicitud",
 "request.batch_conflict": "envíe cada solicitud como una línea del archivo de --lote; quite --id, --entrada_json y --asignar y vuelva a enviar la solicitud",
 "request.set_pair": "cada --asignar recibe campo=valor con un nombre de campo no vacío; consulte --ayuda para ver los campos admitidos y vuelva a enviar la solicitud",
 "request.set_duplicate": "indique cada campo de --asignar una sola vez; elimine el duplicado y vuelva a enviar la solicitud",
 'deny.area_required': 'indique un área antes de cualquier opción: kaizen.py {family} <área> <verbo>',
 'deny.confusable': 'se rechazan las identidades Unicode visualmente confundibles',
 'deny.flag_no_value': '{flag} no acepta un valor',
 'deny.flag_value_double_dash': 'para pasar un valor que comienza con --, utilice {flag}=<valor>',
 'deny.help_placement': 'coloque {flag_help} inmediatamente después de los selectores: kaizen.py {family} '
                        '{area} {verb} {flag_help}',
 'deny.json_invalid': 'vuelva a enviar JSON estricto y válido en UTF-8 mediante {flag_input_json}',
 'deny.language_pack_unknown': 'declare una carpeta de idioma existente, como english, en '
                               'cli.language_pack de configuration.toml',
 'deny.prefix': 'un prefijo nunca es una abreviatura',
 'deny.selectors_exact': 'los selectores coinciden por nombre sin distinguir mayúsculas de minúsculas; '
                         'ejecute `{help_command}` y vuelva a enviar la solicitud',
 'deny.unexpected_error': 'informe este error estructurado para su diagnóstico',
 'deny.verb_required': 'indique un verbo antes de cualquier opción: kaizen.py {family} {area} <verbo>',
 'error.language_pack_invalid': 'El paquete de idioma seleccionado contiene una declaración inválida.',
 'help.area_verbs': 'verbos de {area}: {verbs}',
 'help.areas_heading': 'Áreas y verbos actuales de {family}:',
 'help.deferred': 'aplazado: cada invocación responde DENIED_DEFERRED_SURFACE hasta que el propietario '
                  'habilite esta interfaz',
 'help.definitions': 'Consulte docs/DEFINITIONS.md',
 'help.details_verb': 'Detalles: kaizen.py {family} {area} <verbo> --ayuda',
 'help.example': 'ejemplo: {example}',
 'help.families_heading': 'Familias:',
 'help.family_areas_heading': 'Áreas actuales de las familias de la CLI:',
 'help.flags_heading': 'Opciones:',
 'help.framework': 'Marco: docs/KAIZEN_SYSTEM.md',
 'help.hierarchy': 'La ayuda es jerárquica y ofrece detalle progresivo: kaizen.py <familia> --ayuda, '
                   'kaizen.py <familia> <área> --ayuda,\n'
                   'kaizen.py <familia> <área> <verbo> --ayuda.',
 'help.input_body': 'cuerpo de {flag_input_json}: un objeto JSON.',
 'help.input_empty': 'cuerpo de {flag_input_json}: un objeto JSON; no se lee ningún campo.',
 'help.optional_heading': 'opcionales:',
 'help.required_heading': 'obligatorios:',
 'help.usage_area': 'uso: kaizen.py {family} {area} <verbo> [opciones específicas del comando]',
 'help.usage_family': 'uso: kaizen.py {family} <área> <verbo> [opciones específicas del comando]',
 'help.usage_leaf': 'uso: kaizen.py {family} {area} {verb} [opciones]',
 'help.usage_root': 'uso: kaizen.py <familia> <área> <verbo> [opciones específicas del comando]',
 'help.verbs_heading': 'Verbos:',
 'identifier.annotation': 'ann_...',
 'identifier.blocker': 'blk_...',
 'identifier.goal': 'g_...',
 'identifier.gotcha': 'got_...',
 'identifier.none': '',
 'identifier.plan': 'p_...',
 'identifier.program': 'prg_...',
 'identifier.research': 'p_...',
 'identifier.skill': '<nombre-de-habilidad>',
 'identifier.source': 's_...',
 'identifier.task': 't_...',
 'language_pack.action.collision': 'Asigne escrituras diferentes a las claves indicadas dentro del dominio '
                                   'de comandos informado, incluida la opción de ayuda; tenga en cuenta el '
                                   'respaldo en inglés sin traducir al elegir el reemplazo.',
 'language_pack.action.duplicate_key': 'Conserve exactamente una declaración de la clave indicada entre '
                                       'los mapas PARTS de los componentes de este idioma y vuelva a '
                                       'intentar.',
 'language_pack.action.key_type': 'Utilice claves canónicas de texto de la referencia en inglés en la '
                                  'entrada de PARTS indicada y vuelva a intentar.',
 'language_pack.action.mapping': 'Reemplace la entrada de PARTS indicada por un mapa de claves canónicas '
                                 'de texto a cadenas traducidas y vuelva a intentar.',
 'language_pack.action.missing_key': 'Restaure la clave de referencia indicada mediante el mapa de '
                                     'respaldo en inglés antes de publicar el paquete de idioma.',
 'language_pack.action.name': 'Asigne a cli.language_pack un nombre de paquete como english o spanish, con '
                              'una letra minúscula seguida de letras minúsculas, dígitos o guiones bajos.',
 'language_pack.action.parts': 'Corrija el paquete del componente indicado para que exporte PARTS = '
                               '(PACK,) o una tupla de sus mapas de texto y vuelva a intentar.',
 'language_pack.action.template': 'Reproduzca exactamente los nombres de los marcadores de la clave en '
                                  'inglés indicada, como {family}; conserve las llaves literales '
                                  'duplicándolas solo en las plantillas con formato. Los ejemplos de ayuda '
                                  'sin formato siguen siendo literales.',
 'language_pack.action.token': 'Utilice una letra seguida de letras, marcas combinantes, números, guiones '
                               'bajos o guiones; conserve el prefijo de uno o dos guiones de la opción '
                               'canónica y omita espacios, signos de igualdad y separadores de ruta.',
 'language_pack.action.unknown_key': 'Corrija la clave indicada para que coincida con su clave canónica en '
                                     'la referencia en inglés; agregue el nuevo texto del producto a la '
                                     'declaración de referencia antes de traducirlo.',
 'language_pack.action.value_type': 'Reemplace el valor de la clave indicada por texto traducido; mantenga '
                                    'los valores numéricos y las colecciones fuera del mapa de texto.',
 'language_pack.reason.collision': 'Dos tokens de comando admitidos tienen la misma escritura después de '
                                   'la normalización Unicode y la comparación sin distinción de '
                                   'mayúsculas.',
 'language_pack.reason.duplicate_key': 'La traducción declara la misma clave canónica más de una vez.',
 'language_pack.reason.key_type': 'Una clave de traducción no es una cadena de texto.',
 'language_pack.reason.mapping': 'Una entrada de PARTS no es un mapa.',
 'language_pack.reason.missing_key': 'Al mapa de idioma resuelto le falta una clave de la referencia en '
                                     'inglés.',
 'language_pack.reason.name': 'El nombre del paquete de idioma no es un identificador ASCII en minúsculas.',
 'language_pack.reason.parts': 'El paquete debe exportar PARTS como una tupla de mapas de texto.',
 'language_pack.reason.template': 'Una traducción con formato no conserva los marcadores con nombre de la '
                                  'plantilla en inglés.',
 'language_pack.reason.token': 'Un selector ejecutable o una opción tiene una sintaxis de token '
                               'inutilizable.',
 'language_pack.reason.unknown_key': 'La traducción declara una clave que no figura en la referencia en '
                                     'inglés.',
 'language_pack.reason.value_type': 'Un valor de traducción no es una cadena de texto.',
 'remedy.resubmit': 'ejecute `kaizen.py {family} {area} {verb} {flag_help}` y vuelva a enviar la solicitud',
'runtime.savmi.batch.empty': 'escriba al menos una línea de solicitud en el archivo del lote y vuelva a '
                              'enviarlo',
 'runtime.savmi.batch.lines_invalid': 'corrija cada línea indicada y vuelva a enviar el lote; no se aplicó '
                                      'ninguna línea',
 'runtime.savmi.batch.line_json': 'no es un único objeto JSON estricto: {reason}',
 'runtime.savmi.batch.line_id': 'no indica {field}',
 'runtime.savmi.batch.line_fields': 'contiene campos que esta solicitud no admite: {fields}',
 'runtime.savmi.batch.line_required': 'le faltan campos obligatorios: {fields}',
 'runtime.savmi.batch.done': '{written} escritas y {unchanged} sin cambios, de {lines} líneas',
 'runtime.savmi.batch.stopped': '{written} escritas y {unchanged} sin cambios, rechazada en la línea {line}, '
                                '{not_attempted} sin intentar',
 'runtime.savmi.batch.stopped_action': 'las líneas anteriores a la línea {line} ya están escritas; corrija la '
                                       'línea {line} como indica su rechazo y envíela junto con las líneas sin '
                                       'intentar en un lote nuevo',
'runtime.savmi.request.field_required': 'proporciona un valor no vacío para {field} en {flag_input_json}',
 'runtime.savmi.request.id_required': 'vuelve a enviar la solicitud con {flag_id} <id del registro>',
 'runtime.savmi.request.limit_positive': 'vuelve a enviar la solicitud con un entero positivo en '
                                         '{flag_limit}',
 'runtime.savmi.request.unknown_fields': 'quita los campos desconocidos y vuelve a enviar la solicitud',
 'runtime.savmi.service.deferred': 'este comando requiere una decisión registrada del propietario; no hay '
                                   'una ruta alternativa',
 'runtime.savmi.service.no_records': 'esta área no expone registros por ID; usa sus comandos de acción',
'core.shared_residual.annotation_layer': 'cada familia escribe en su propia capa; use `{command_layer} '
                                          '{area}` para registrar una anotación de {annotation_layer}',
 'core.shared_residual.annotation_search': 'la consulta léxica {query} no se puede combinar con una '
                                           'posición; use {identity} y/o {match} para recuperar por '
                                           'posición',
 'core.shared_residual.filter_report': 'esta lectura devuelve un informe en lugar de una lista de filas; '
                                       'quite las opciones de filtro'
}
