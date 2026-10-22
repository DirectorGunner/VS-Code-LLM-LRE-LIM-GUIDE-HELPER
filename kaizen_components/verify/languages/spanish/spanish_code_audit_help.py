# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/verify/code_audit."""

PACK = {
'core.verify.audit_errors.devroot.missing': 'DEVROOT {path} no está disponible',
 'core.verify.audit_errors.devroot.undeclared': 'DEVROOT no está declarado',
 'core.verify.audit_errors.inventory.ambiguous': 'reubicación ambigua de contenido para SHA-256 {hash}; '
                                                 'indique cada movimiento como "origen=destino" en {field} '
                                                 'de los datos de entrada',
 'core.verify.audit_errors.inventory.collision': 'la auditoría contiene una colisión de rutas al '
                                                 'normalizar mayúsculas y minúsculas entre plataformas',
 'core.verify.audit_errors.inventory.directory_moves': 'las correspondencias de reubicación de directorios '
                                                       'no son uno a uno',
 'core.verify.audit_errors.inventory.unmatched': 'las eliminaciones y adiciones simultáneas sin '
                                                 'correspondencia podrían ser archivos movidos y editados; '
                                                 'indique cada movimiento como "origen=destino" en {field} '
                                                 'de los datos de entrada, o pase una lista {field} vacía '
                                                 'para registrarlos como eliminaciones y adiciones',
 'core.verify.audit_errors.kind.directory': 'directorio',
 'core.verify.audit_errors.kind.file': 'archivo',
 'core.verify.audit_errors.limits.order': '{target} debe ser menor que {maximum}',
 'core.verify.audit_errors.limits.positive': '{setting} tiene el valor {value}, que no es un número entero '
                                             'positivo',
 'core.verify.audit_errors.limits.source': '{filename} no puede proporcionar los límites de la auditoría: '
                                           '{reason}',
 'core.verify.audit_errors.path.portable': 'nombre de {kind} no portable: {name}',
 'core.verify.audit_errors.relocation.conflict': 'reubicación incompatible para {path}',
 'core.verify.audit_errors.relocation.destination': 'varias reubicaciones apuntan a {path}',
 'core.verify.audit_errors.relocation.pair': 'reubicación no válida {value}; se esperaba ORIGEN=DESTINO',
 'core.verify.audit_errors.relocation.path': 'ruta de reubicación no válida: {path}',
 'core.verify.audit_errors.run.running_row': 'la finalización de la auditoría no actualizó exactamente una '
                                             'fila en ejecución',
 'core.verify.audit_errors.scan.link': 'el destino de la auditoría es un enlace o una unión: {path}',
 'core.verify.audit_errors.scan.missing': 'el destino de la auditoría no existe: {path}',
 'core.verify.audit_errors.scan.outside': 'el destino de la auditoría está fuera del espacio de trabajo: '
                                          '{path}',
 'core.verify.audit_errors.scan.read': 'no se puede auditar {path} dentro del espacio de trabajo '
                                       '{workspace}: {error}',
 'core.verify.audit_errors.scan.traversal': 'recorrido incompleto del repositorio: {errors}',
 'core.verify.audit_errors.scan.workspace': 'la raíz del espacio de trabajo debe ser un directorio real: '
                                            '{path}',
 'core.verify.audit_errors.tokenizer.asset': 'el tokenizador fijo de auditoría no está disponible: ninguna '
                                             'raíz de modelos declarada contiene {path}',
 'core.verify.audit_errors.tokenizer.file': 'el tokenizador fijo de auditoría falló para {path}: {error}',
 'core.verify.audit_errors.tokenizer.hash': 'el hash del tokenizador fijo de auditoría no coincide: se '
                                            'esperaba {expected} y se observó {observed}',
 'core.verify.audit_errors.tokenizer.load': 'no se pudo cargar el tokenizador fijo de auditoría: {error}',
 'core.verify.audit_errors.tokenizer.read': 'el tokenizador fijo de auditoría no está disponible: {path}: '
                                            '{error}',
 'core.verify.audit_errors.tokenizer.size': 'el tamaño del tokenizador fijo de auditoría no coincide: se '
                                            'esperaba {expected} y se observó {observed}',
 'core.verify.audit_errors.tokenizer.text': 'el tokenizador fijo de auditoría falló con la entrada de '
                                            'texto: {error}',
 'core.verify.audit_errors.tokenizer.utf8': 'el archivo de código no se puede leer como UTF-8: {path}: '
                                            '{error}',
 'core.verify.audit_errors.workspace.directory': 'la raíz del código fuente no es un directorio: {path}',
 'core.verify.audit_errors.workspace.missing': 'la raíz del código fuente no está disponible: {path}',
'core.verify.code_classification.data': '{folder}/ siempre se excluye',
 'core.verify.code_classification.dependency': '{folder}/ siempre se excluye',
 'core.verify.code_classification.documentation': 'se excluyen los archivos de gobernanza y documentación',
 'core.verify.code_classification.generated': 'se excluyen los artefactos generados de bloqueo y datos',
 'core.verify.code_classification.html': 'se excluye el HTML de documentación',
 'core.verify.code_classification.link': 'se excluyen enlaces y uniones',
 'core.verify.code_classification.self_ignored': '{folder}/ ignora todo su contenido en su propio .gitignore',
 'core.verify.code_classification.unreadable': 'no se pudo inspeccionar el archivo: {error}',
 'core.verify.code_classification.unsupported': 'la función del archivo no corresponde a código de autoría',
'core.verify.reviewer_errors.configuration.audit_keys': 'configuration.toml [code_audit] contiene claves '
                                                         'desconocidas para el revisor',
 'core.verify.reviewer_errors.configuration.empty': 'configuration.toml no declara datos que pueda leer el '
                                                    'revisor de nombres de archivo',
 'core.verify.reviewer_errors.configuration.review_keys': 'configuration.toml [code_audit.filename_review] '
                                                          'contiene claves desconocidas',
 'core.verify.reviewer_errors.configuration.version': 'configuration.toml schema_version debe ser '
                                                      'exactamente 1',
 'core.verify.reviewer_errors.model.string': 'configuration.toml el modelo del revisor de nombres de '
                                             'archivo debe ser una cadena no vacía',
 'core.verify.reviewer_errors.prompt.limit': 'configuration.toml filename_gen_prompt debe contener '
                                             '{prompt_field}',
 'core.verify.reviewer_errors.prompt.source': 'configuration.toml filename_gen_prompt debe contener '
                                              '<source> exactamente una vez',
 'core.verify.reviewer_errors.prompt.string': 'configuration.toml filename_gen_prompt debe ser una cadena '
                                              'no vacía',
 'core.verify.reviewer_errors.runtime.allowed': 'configuration.toml [code_audit.filename_review] runtime '
                                                'debe ser uno de {runtimes}',
 'core.verify.reviewer_errors.runtime.process': 'configuration.toml [code_audit.filename_review] el '
                                                'entorno {runtime} ejecuta un modelo de chat en el mismo '
                                                'proceso, fuera de los límites del revisor',
 'core.verify.reviewer_errors.url.loopback': 'configuration.toml [code_audit.filename_review] base_url '
                                             'debe ser una URL HTTP de conexión local',
 'core.verify.reviewer_errors.url.profile': 'configuration.toml [code_audit.filename_review] no admite '
                                            'base_url con el entorno llama_cpp, cuya dirección de servidor '
                                            'pertenece al perfil activo',
'operation.verify.audit.action_help': 'ejecuta `kaizen.py {command_verify_audit} {flag_help}`; las '
                                       'acciones del ciclo de vida de vectores pertenecen a '
                                       '`{command_manage_vector}`',
 'operation.verify.audit.action_unknown': 'la acción de auditoría de código {action!r} no está '
                                          'implementada',
 'operation.verify.audit.active': 'espera a que termine la auditoría activa o detén su terminal visible',
 'operation.verify.audit.authored_target': 'selecciona un archivo de código fuente escrito en el proyecto '
                                           'o una carpeta que contenga ese código',
 'operation.verify.audit.default_action': 'indica un archivo o una carpeta dentro de la raíz del espacio '
                                          'de trabajo',
 'operation.verify.audit.devroot_boundary': 'indica un dev_root dentro de $DEVROOT, u omítelo para usar '
                                            'DEVROOT, y vuelve a ejecutar',
 'operation.verify.audit.devroot_location': 'establece DEVROOT en la carpeta que contiene el entorno '
                                            'compartido de Python y los servidores de modelos',
 'operation.verify.audit.devroot_required': 'declara DEVROOT, la carpeta que contiene el entorno '
                                            'compartido de Python y los servidores de modelos, y vuelve a '
                                            'ejecutar',
 'operation.verify.audit.finding_limit': 'proporciona {flag_limit} entre 1 y {MAX_FINDING_LIMIT}',
 'operation.verify.audit.finding_offset': 'proporciona un --offset no negativo',
 'operation.verify.audit.finding_severity': 'proporciona --severity MUST o SHOULD',
 'operation.verify.audit.incomplete': 'corrige el problema indicado de límites de la auditoría o del '
                                      'entorno de ejecución y vuelve a ejecutar '
                                      '`{command_verify_audit_lint}` sin path',
 'operation.verify.audit.interrupted': 'vuelve a ejecutar `{command_verify_audit_lint}` sin path cuando '
                                       'estés listo',
 'operation.verify.audit.inventory_changed': 'vuelve a ejecutar `{command_verify_audit_lint}` sin path '
                                             'para que los hallazgos y el inventario compartan una '
                                             'revisión',
 'operation.verify.audit.lease_lost': 'descarta esta ejecución incompleta e inicia una nueva revisión del '
                                      'código con `{command_verify_audit_lint}`',
 'operation.verify.audit.limits_declaration': 'corrige la declaración en {FILENAME}; un valor objetivo se '
                                              'informa sin causar un fallo, por lo que debe ser menor que '
                                              'el límite cuyo incumplimiento sí lo causa',
 'operation.verify.audit.reviewer_declaration': 'corrige la sección [code_audit.filename_review] de '
                                                'configuration.toml',
 'operation.verify.audit.run_unknown': 'vuelve a enviar un ID de ejecución indicado por `kaizen.py '
                                       '{command_verify_audit_search}` o por una respuesta de '
                                       '`{command_verify_audit_lint}`',
 'operation.verify.audit.served_runtime': 'selecciona uno de los entornos con servidor {runtimes} como '
                                          'runtime de [code_audit.filename_review]',
 'operation.verify.audit.tokenizer_optional': 'restaura los bytes exactos del tokenizador fijo o quita '
                                              '`{flag_tokens}` para comprobar todos los límites que no lo '
                                              'necesitan',
 'operation.verify.audit.tokenizer_required': 'vuelve a ejecutar `{command_verify_audit_lint}` con el '
                                              'tokenizador fijo disponible',
 'operation.verify.audit.tokenizer_restore': 'restaura los bytes exactos del tokenizador fijo y vuelve a '
                                             'ejecutar `{command_verify_audit_lint}` sin path'
}
