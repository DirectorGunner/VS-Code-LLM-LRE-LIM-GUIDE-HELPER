# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/code_vectors."""

PACK = {
'runtime.manage.adapters.vector.action': 'la acción de vectores de código {action!r} no está implementada',
 'runtime.manage.adapters.vector.devroot_bound': 'indica un {field_dev_root} dentro de $DEVROOT, u omítelo '
                                                 'para usar DEVROOT, y vuelve a ejecutar',
 'runtime.manage.adapters.vector.devroot_payload': 'indica {field_dev_root} en los datos de '
                                                   '{flag_input_json}, la carpeta que contiene el entorno '
                                                   'compartido de Python',
 'runtime.manage.adapters.vector.devroot_required': 'declara DEVROOT, la carpeta que contiene el entorno '
                                                    'compartido de Python, y vuelve a ejecutar',
 'runtime.manage.adapters.vector.directory': 'indica un directorio normalizado relativo al espacio de '
                                             'trabajo',
 'runtime.manage.adapters.vector.help': 'ejecuta `kaizen.py {command_manage_vector} {flag_help}` para '
                                        'consultar el contrato acotado de los verbos',
 'runtime.manage.adapters.vector.workspace_directory': 'restaura como directorio la carpeta del proyecto '
                                                       'que seleccionó kaizen.py y vuelve a ejecutar el '
                                                       'comando',
 'runtime.manage.adapters.vector.workspace_missing': 'restaura la carpeta del proyecto que seleccionó '
                                                     'kaizen.py y vuelve a ejecutar el comando',
'runtime.manage.vector.limit_conflict': 'indica el límite de archivos una sola vez: con {flag_limit} o '
                                         'con el campo max_files, nunca con ambos',
'runtime.manage.vector_runtime.attention.build': 'la compilación instalada de PyTorch/Transformers no '
                                                  'incluye cuDNN SDPA',
 'runtime.manage.vector_runtime.attention.cuda': 'cuDNN SDPA no está disponible en la instalación de CUDA '
                                                 'seleccionada',
 'runtime.manage.vector_runtime.attention.heads': 'la cantidad de cabezas de consulta debe ser divisible '
                                                  'por la cantidad de cabezas de clave/valor',
 'runtime.manage.vector_runtime.attention.weights': '{implementation} no devuelve pesos de atención',
 'runtime.manage.vector_runtime.batch.context': 'acorte la consulta o refactorice la línea de destino que '
                                                'excede el tamaño permitido',
 'runtime.manage.vector_runtime.batch.positive': 'los controles de lote del reordenador deben ser '
                                                 'positivos',
 'runtime.manage.vector_runtime.benchmark.capacity': 'la envoltura del reordenador no deja capacidad para '
                                                     'tokens del documento',
 'runtime.manage.vector_runtime.benchmark.exact_context': 'la construcción de contexto exacto produjo '
                                                          '{count} tokens; se esperaban {limit}',
 'runtime.manage.vector_runtime.benchmark.quality': 'falló uno o más de los controles de calidad del '
                                                    'reordenador',
 'runtime.manage.vector_runtime.benchmark.scores': 'el reordenador devolvió puntuaciones ausentes o no '
                                                   'finitas',
 'runtime.manage.vector_runtime.checkpoint.dtype': 'dtype del checkpoint no compatible o ausente: {dtype}',
 'runtime.manage.vector_runtime.checkpoint.quantized': 'el checkpoint seleccionado declara cuantización',
 'runtime.manage.vector_runtime.checkpoint.restore': 'restaure la instantánea exacta del modelo sin '
                                                     'cuantizar',
 'runtime.manage.vector_runtime.checkpoint.restore_dtype': 'restaure un checkpoint con un dtype nativo de '
                                                           'punto flotante explícito',
 'runtime.manage.vector_runtime.embedding.batch': 'reduzca el tamaño explícito del lote o repare los '
                                                  'recursos del modelo y entorno de ejecución '
                                                  'seleccionados',
 'runtime.manage.vector_runtime.embedding.context': 'acorte la consulta o refactorice la unidad de código '
                                                    'que excede el tamaño permitido antes de generar '
                                                    'embeddings; las entradas deben caber sin truncarse',
 'runtime.manage.vector_runtime.embedding.cuda': 'seleccione un perfil local de embeddings configurado y '
                                                 'compatible con esta instalación; {model} requiere la '
                                                 'configuración base aprobada de CUDA',
 'runtime.manage.vector_runtime.embedding.directory': 'indique el directorio local exacto de la '
                                                      'instantánea del modelo',
 'runtime.manage.vector_runtime.embedding.install': 'instale el complemento aprobado de '
                                                    'PyTorch/Transformers en el entorno virtual de Kaizen '
                                                    'bajo DEVROOT',
 'runtime.manage.vector_runtime.embedding.native_model': 'sentence-transformer no expuso su modelo nativo',
 'runtime.manage.vector_runtime.embedding.profile': 'restaure el perfil exacto de embeddings aprobado',
 'runtime.manage.vector_runtime.embedding.restore_resources': 'restaure la instantánea exacta sin '
                                                              'cuantizar y verifique el perfil de VRAM de '
                                                              'la instalación seleccionada',
 'runtime.manage.vector_runtime.embedding.revision_directory': 'seleccione el directorio de instantánea '
                                                               'cuyo nombre sea la revisión exacta '
                                                               'aprobada',
 'runtime.manage.vector_runtime.embedding.snapshot': 'restaure la instantánea exacta de {model} dentro de '
                                                     'una raíz de modelos declarada o indique su ruta '
                                                     'administrada',
 'runtime.manage.vector_runtime.embedding.source': 'vuelva a ejecutar la comprobación de código `{audit}` '
                                                   'antes de generar vectores',
 'runtime.manage.vector_runtime.model.revision': 'establezca code_vectors.{lane}_revision de '
                                                 'configuration.toml en la revisión exacta de la '
                                                 'instantánea del modelo, con 40 o 64 caracteres '
                                                 'hexadecimales en minúsculas',
 'runtime.manage.vector_runtime.native.attention': 'la implementación de atención difiere del perfil '
                                                   'seleccionado',
 'runtime.manage.vector_runtime.native.cache': 'caché de inferencia habilitada',
 'runtime.manage.vector_runtime.native.dtype': 'el dtype de los parámetros difiere del dtype del '
                                               'checkpoint',
 'runtime.manage.vector_runtime.native.join': '{left}; {right}',
 'runtime.manage.vector_runtime.native.no_parameters': 'no hay parámetros de punto flotante',
 'runtime.manage.vector_runtime.native.offload': 'se detectó descarga a CPU, disco o dispositivo meta',
 'runtime.manage.vector_runtime.native.quantized': 'entorno de ejecución cuantizado',
 'runtime.manage.vector_runtime.native.restore': 'restaure el checkpoint exacto sin cuantizar y el perfil '
                                                 'de instalación de CUDA seleccionado',
 'runtime.manage.vector_runtime.reranker.candidates': 'reduzca la cantidad de candidatos o repare los '
                                                      'recursos del reordenador',
 'runtime.manage.vector_runtime.reranker.cuda': 'ejecute una búsqueda semántica o use un equipo que '
                                                'coincida con el perfil de instalación del reordenador '
                                                'seleccionado',
 'runtime.manage.vector_runtime.reranker.directory': 'indique un directorio local de instantánea del '
                                                     'reordenador',
 'runtime.manage.vector_runtime.reranker.identity': 'use un identificador de perfil nuevo cuando cambie la '
                                                    'configuración',
 'runtime.manage.vector_runtime.reranker.inspect': 'inspeccione la instantánea local exacta del '
                                                   'reordenador y su entorno de ejecución',
 'runtime.manage.vector_runtime.reranker.install': 'instale el complemento aprobado de '
                                                   'PyTorch/Transformers',
 'runtime.manage.vector_runtime.reranker.profile': 'restaure el perfil exacto del reordenador aprobado',
 'runtime.manage.vector_runtime.reranker.restore': 'restaure la instantánea exacta del reordenador sin '
                                                   'cuantizar y los recursos de instalación',
 'runtime.manage.vector_runtime.reranker.revision_directory': 'seleccione el directorio de instantánea del '
                                                              'reordenador cuyo nombre sea la revisión '
                                                              'exacta',
 'runtime.manage.vector_runtime.reranker.score_tokens': 'los tokens yes/no para calcular puntuaciones no '
                                                        'están disponibles',
 'runtime.manage.vector_runtime.reranker.snapshot': 'restaure la instantánea exacta del reordenador '
                                                    '{model} dentro de una raíz de modelos declarada',
'runtime.manage.vector_selection.boolean': 'configuration.toml {field} debe ser true o false',
 'runtime.manage.vector_selection.empty_configuration': 'configuration.toml no declara ninguna opción que '
                                                        'el canal de vectores de código pueda seleccionar',
 'runtime.manage.vector_selection.exact_keys': '[code_vectors] de configuration.toml debe contener '
                                               'exactamente las claves admitidas',
 'runtime.manage.vector_selection.missing_section': 'configuration.toml debe contener [code_vectors]',
 'runtime.manage.vector_selection.nonempty_string': 'configuration.toml {field} debe ser una cadena no '
                                                    'vacía',
 'runtime.manage.vector_selection.positive_integer': 'configuration.toml {field} debe ser un entero '
                                                     'positivo',
 'runtime.manage.vector_selection.relative_model': 'configuration.toml {field} debe ser una ruta '
                                                   'normalizada relativa a la raíz de modelos',
 'runtime.manage.vector_selection.repair_configuration': 'corrija la selección [code_vectors] del archivo '
                                                         'raíz configuration.toml',
 'runtime.manage.vector_selection.restore_snapshot': 'restaure la instantánea exacta de {model} dentro de '
                                                     'una raíz de modelos declarada',
 'runtime.manage.vector_selection.runtime_selection': 'configuration.toml {field} debe seleccionar uno de '
                                                      'los entornos de ejecución {runtimes}',
 'runtime.manage.vector_selection.schema_version': 'schema_version de configuration.toml debe ser '
                                                   'exactamente 1',
 'runtime.manage.vector_selection.select_runtime': 'seleccione {runtime} como {lane}_runtime en '
                                                   '[code_vectors] de configuration.toml',
 'runtime.manage.vector_selection.served_runtime': 'el entorno de ejecución {selected_runtime} configurado '
                                                   'para {lane} sirve un modelo por HTTP, y el canal '
                                                   '{lane_again} genera dentro del proceso',
 'runtime.manage.vector_selection.snapshot_revision': 'configuration.toml {field} debe ser una revisión '
                                                      'exacta de instantánea con 40 o 64 caracteres '
                                                      'hexadecimales en minúsculas',
 'runtime.manage.vector_selection.unavailable_runtime': 'el entorno de ejecución configurado para {lane} '
                                                        'no está disponible',
 'runtime.manage.vector_selection.unsupported_runtime': 'el entorno de ejecución configurado para {lane} '
                                                        'no es compatible',
 'runtime.manage.vector_selection.wrong_interpreter': 'el canal de vectores de código no se está '
                                                      'ejecutando en el entorno configurado para {lane}',
'core.manage.vector_build.batch.size': 'indique {batch_size} como un entero entre 1 y 64 en los datos de '
                                        'entrada de {input_json}',
 'core.manage.vector_build.capacity.approval': 'revise la proyección exacta y vuelva a ejecutar `kaizen.py '
                                               '{rebuild}` indicando {confirm_projection} y {lease_token} '
                                               'en los datos de entrada de {input_json}',
 'core.manage.vector_build.capacity.space': 'libere suficiente espacio en el volumen DEVROOT y luego '
                                            'reanude con la proyección y el arrendamiento devueltos',
 'core.manage.vector_build.chunk.context': 'refactorice la unidad de código fuente demasiado grande, '
                                           'vuelva a ejecutar la revisión del código `{audit}` y reanude '
                                           '`{rebuild}`',
 'core.manage.vector_build.command': '{family} {area} {verb}',
 'core.manage.vector_build.commit.action': 'vuelva a ejecutar la revisión del código `{audit}` y reanude '
                                           '`{rebuild}`',
 'core.manage.vector_build.coverage.action': 'vuelva a ejecutar la revisión del código `{audit}` y reanude '
                                             '`{rebuild}` sin límites de selección antes de activar',
 'core.manage.vector_build.coverage.changed': 'el archivo fuente difiere del inventario capturado',
 'core.manage.vector_build.coverage.chunks': 'los datos de los fragmentos no abarcan las unidades exactas '
                                             'actuales del código fuente',
 'core.manage.vector_build.coverage.membership': 'los datos no corresponden al conjunto actual de '
                                                 'elementos elegibles del corpus',
 'core.manage.vector_build.coverage.provenance': 'los datos del archivo completo no tienen procedencia '
                                                 'vigente y lista del archivo fuente',
 'core.manage.vector_build.coverage.unreadable': 'no se puede leer el archivo fuente',
 'core.manage.vector_build.file.context': 'refactorice cada archivo para quedar por debajo del límite de '
                                          'contexto seleccionado de 32,768 tokens, vuelva a ejecutar la '
                                          'revisión del código `{audit}` y luego actualice los vectores',
 'core.manage.vector_build.files.limit': 'indique el límite de archivos como un entero positivo mediante '
                                         '{limit} o el campo {max_files}',
 'core.manage.vector_build.inventory.action': 'vuelva a ejecutar la revisión del código `{audit}` y luego '
                                              'reanude `{rebuild}`',
 'core.manage.vector_build.profile.changed': 'otra operación de vectores cambió el estado de la '
                                             'generación; vuelva a ejecutar {rebuild}',
 'core.manage.vector_build.profile.coverage': 'revise la cobertura faltante, vuelva a ejecutar la revisión '
                                              'del código `{audit}` y reanude `{rebuild}`',
 'core.manage.vector_build.profile.identity': 'use un perfil con otro nombre para una revisión o '
                                              'configuración diferente del modelo',
 'core.manage.vector_build.profile.inventory': 'reanude {rebuild} con el inventario actual',
 'core.manage.vector_build.profile.lease': 'continúe la misma generación con su campo {lease_token} '
                                           'exacto. Después del vencimiento, vuelva a ejecutar el mismo '
                                           'perfil para obtener un arrendamiento nuevo',
 'core.manage.vector_build.profile.missing': 'reanude `{rebuild}` con sus perfiles',
 'core.manage.vector_build.profile.pair': 'genere un par candidato separado; mantenga activos ambos '
                                          'perfiles en servicio',
 'core.manage.vector_build.profile.resume': 'reanude {rebuild}',
 'core.manage.vector_build.prune.unknown': 'indique uno de los identificadores de perfil conocidos en el '
                                           'campo {profile_id} de los datos de entrada',
 'core.manage.vector_build.revision.exact': 'indique la revisión exacta de la instantánea del modelo en 40 '
                                            'o 64 caracteres hexadecimales en minúscula',
 'core.manage.vector_build.scope.empty': 'indique una ruta que corresponda a un directorio o archivo '
                                         'auditado, o vuelva a ejecutar primero la revisión del código '
                                         '`{audit}`',
 'core.manage.vector_build.scope.path': 'indique una ruta dentro del espacio de trabajo auditado en los '
                                        'datos de entrada de {input_json}',
 'core.manage.vector_build.source.blocked': 'refactorice o vuelva a codificar el archivo fuente bloqueado, '
                                            'vuelva a ejecutar la revisión del código `{audit}` y luego '
                                            'reanude `{rebuild}`',
 'core.manage.vector_build.source.changed': 'vuelva a ejecutar la revisión del código `{audit}` antes de '
                                            'generar vectores',
 'core.manage.vector_build.update.failed': 'revise el estado local del código fuente y del modelo, vuelva '
                                           'a ejecutar la revisión del código `{audit}` y reanude'
}
