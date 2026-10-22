# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish core runtime sentences for kaizen_components: allocation, containment, and the other core. keys."""

PACK = {
'core.savmi.allocation_errors.allocation.duplicate': 'varias asignaciones retenidas identifican la misma '
                                                      'ejecución y el mismo asunto',
 'core.savmi.allocation_errors.allocation.exhausted': 'no quedó ningún nombre de directorio de trabajo '
                                                      'disponible dentro del intervalo acotado de '
                                                      'asignación por minuto',
 'core.savmi.allocation_errors.allocation.reconciliation': 'la asignación ordinaria de trabajo requiere '
                                                           'conciliación: {state}',
 'core.savmi.allocation_errors.containment.absolute': 'la ubicación de escritura debe ser una ruta '
                                                      'absoluta: {path}',
 'core.savmi.allocation_errors.containment.outside': 'la ubicación de escritura está fuera de todas las '
                                                     'carpetas asignadas de {root}: {path}',
 'core.savmi.allocation_errors.containment.redirect': 'la ubicación de escritura atraviesa un enlace o una '
                                                      'unión: {path}',
 'core.savmi.allocation_errors.directory.physical': '{label} debe ser un directorio físico: {path}',
 'core.savmi.allocation_errors.directory.redirect': '{label} no debe atravesar un enlace ni una unión: '
                                                    '{path}',
 'core.savmi.allocation_errors.label.allocated': 'el directorio de trabajo asignado',
 'core.savmi.allocation_errors.label.root': 'la raíz de trabajo',
 'core.savmi.allocation_errors.root.missing': 'la raíz de trabajo activa ya debe existir',
 'core.savmi.allocation_errors.root.physical': 'work_root debe ser un directorio físico existente',
 'core.savmi.allocation_errors.subject.device': 'el nombre de trabajo no debe ser ni contener un nombre de '
                                                'dispositivo de Windows',
 'core.savmi.allocation_errors.subject.grammar': 'el nombre de trabajo debe contener 3-4 sustantivos ASCII '
                                                 'en minúscula unidos por guiones bajos simples',
 'core.savmi.allocation_errors.subject.length': 'el nombre de trabajo debe tener como máximo {maximum} '
                                                'caracteres',
'core.manage.capability_store.invalid': 'el JSON persistido de la instantánea de capacidades no es válido '
                                         'para el motor {engine}',
 'core.manage.capability_store.object': 'el JSON persistido de la instantánea de capacidades no es un '
                                        'objeto para el motor {engine}',
 'core.manage.capability_store.occupied': 'una instantánea de prueba heredada y retenida ocupa esta '
                                          'identidad',
 'core.manage.capability_store.schema': 'la identidad del esquema de la instantánea de capacidades no '
                                        'coincide',
'core.manage.comfy.devroot_required': 'declara DEVROOT, la carpeta que contiene ComfyUI, o establece '
                                       'KAIZEN_COMFYUI_HOME en una carpeta dentro de $KAIZEN y vuelve a '
                                       'ejecutar',
 'core.manage.comfy.home_inside': 'establece KAIZEN_COMFYUI_HOME en una carpeta dentro de $DEVROOT o '
                                  '$KAIZEN, o elimina esa variable, y vuelve a ejecutar',
 'core.manage.comfy.install_required': 'el propietario debe ejecutar: setup\\install-comfyui.ps1 -Gpu (o '
                                       'bash setup/install-comfyui.sh --gpu); RTX 5080 (Blackwell) '
                                       'necesita un paquete wheel de torch cu128+; verifica el índice CUDA '
                                       'del instalador',
 'core.manage.comfy.stop_first': 'ejecuta primero `{command_stop}`',
 'core.manage.comfy.stop_timeout': 'inspecciona el proceso y vuelve a intentar detenerlo. Se conservó el '
                                   'archivo PID',
 'core.manage.comfy.timeout_or_log': 'aumenta el campo {field_timeout} o inspecciona el registro del '
                                     'servidor',
'core.verify.evidence.category': 'usa una de las categorías exactas documentadas de {record_kind}',
 'core.verify.evidence.cite': 'cita cada archivo de evidencia por su ruta en el repositorio',
 'core.verify.evidence.cite_once': 'cita cada archivo una sola vez',
 'core.verify.evidence.cite_required': '{action}; al menos uno',
 'core.verify.evidence.count': 'cita como máximo {maximum} archivos en una lista',
 'core.verify.evidence.excerpt': 'guarda el registro completo en un archivo, cita su ruta en rutas_de_evidencia '
                                 'y proporciona un extracto del error de no más de {maximum} caracteres',
 'core.verify.evidence.expected': 'arreglo de rutas del repositorio',
 'core.verify.evidence.expected_path': 'una ruta del repositorio',
 'core.verify.evidence.file_missing': 'restaura el archivo citado o cita un archivo que exista',
 'core.verify.evidence.hash_changed': 'cita el sha256 que el archivo tiene ahora o restaura los bytes que '
                                      'nombra el sha256 citado',
 'core.verify.evidence.immutable': 'crea un nuevo {record_kind} para corregir la evidencia; un '
                                   '{record_kind} registrado por error se elimina mediante '
                                   '`{command_purge}`',
 'core.verify.evidence.priority': 'usa uno de los valores exactos de prioridad documentados',
 'core.verify.evidence.receipt_invalid': 'cita evidencia no vacía y nombra cada archivo por su ruta en el '
                                         'repositorio, nunca por un ID de artefacto',
 'core.verify.evidence.receipt_required': 'proporciona la evidencia requerida por el escritor de '
                                          'comprobantes seleccionado',
 'core.verify.evidence.source_conformance': 'indica el ID exacto del candidato, el SHA-256 en minúsculas, '
                                            'el almacén de destino y la clave del objeto',
 'core.verify.evidence.status': 'establece uno de los estados admitidos por una revisión de {record_kind}, '
                                'u omite {field_status}',
'core.manage.catalog.action.action': 'indica {action_field} {check}, {relink} o {delete} en los datos de '
                                      '{input_flag}',
 'core.manage.catalog.action.retry': 'ejecuta `{family} {area} {verb}` con integridad, verifica la '
                                     'ubicación física seleccionada del modelo y vuelve a intentar',
 'core.manage.catalog.action.target': 'indica un {target_field} local y el {model_field} exacto en los '
                                      'datos de {input_flag}',
 'core.manage.catalog.action.workspace': 'indica una {workspace_field} absoluta en los datos de '
                                         '{input_flag}',
 'core.manage.catalog.error.bounded': '{error:.512}',
 'core.manage.catalog.error.devroot_absolute': 'DEVROOT debe ser una ruta absoluta',
 'core.manage.catalog.error.directory_changed': 'cambió la identidad del directorio: {path}',
 'core.manage.catalog.error.empty_shard': 'el fragmento de Safetensors está vacío',
 'core.manage.catalog.error.escaped_root': 'el archivo quedó fuera de la raíz del catálogo: {path}',
 'core.manage.catalog.error.file_count': 'el catálogo supera los {maximum} archivos: {root}',
 'core.manage.catalog.error.gguf_identity': 'el GGUF seleccionado no coincide con el id del modelo '
                                            'guardado',
 'core.manage.catalog.error.invalid_envelope': 'el sobre conciliado de destinos de proveedor no es válido',
 'core.manage.catalog.error.json_object': 'la raíz del JSON no es un objeto: {path}',
 'core.manage.catalog.error.json_size': 'el tamaño del archivo JSON está fuera de los límites: {path}',
 'core.manage.catalog.error.location_identity': 'la ubicación seleccionada no se valida como el mismo '
                                                'modelo',
 'core.manage.catalog.error.manifest_tree': 'el manifiesto de Ollama guardado está fuera de un árbol '
                                            'models/manifests',
 'core.manage.catalog.error.ollama_identity': 'el manifiesto de Ollama seleccionado no coincide con el id '
                                              'del modelo guardado',
 'core.manage.catalog.error.physical_directory': 'no es un directorio físico: {path}',
 'core.manage.catalog.error.physical_file': 'no es un archivo físico: {path}',
 'core.manage.catalog.error.relink_absolute': 'la ruta para volver a vincular debe ser absoluta',
 'core.manage.catalog.error.relink_payload': 'volver a vincular requiere el campo {path_field} en los '
                                             'datos de {input_flag}',
 'core.manage.catalog.error.shard_names': 'el índice de Safetensors no contiene nombres de fragmentos',
 'core.manage.catalog.error.snapshot_weights': 'la instantánea de Hugging Face no contiene pesos de '
                                               'Safetensors',
 'core.manage.catalog.error.tokenizer_metadata': 'la instantánea de Hugging Face no contiene metadatos del '
                                                 'tokenizador',
 'core.manage.catalog.error.weight_map': 'el índice de Safetensors no contiene un mapa de pesos',
'core.savmi.retained_errors.conflict': 'el fragmento de reemplazo ya contiene filas de prueba retenidas '
                                        'diferentes',
 'core.savmi.retained_errors.mismatch': 'el fragmento de reemplazo no conservó exactamente las filas de '
                                        'prueba retenidas',
'core.manage.skills.binding.address': 'los vínculos contienen solo direcciones; elimina el contenido '
                                       'incluido',
 'core.manage.skills.binding.bytes': 'reduce la entrada a un máximo de {maximum} bytes JSON',
 'core.manage.skills.binding.hash': '{field} debe contener 64 caracteres hexadecimales en minúscula',
 'core.manage.skills.binding.list': '{field} debe ser una lista de referencias por dirección',
 'core.manage.skills.binding.maximum': 'vincula como máximo {maximum} habilidades',
 'core.manage.skills.binding.object': 'cada vínculo debe ser un objeto',
 'core.manage.skills.binding.path': '{field} debe ser relativo al almacén, nunca absoluto ni salir de él',
 'core.manage.skills.binding.required': 'se requieren {skill}, {path}, {content_sha256} y {reason}',
 'core.manage.skills.binding.span_ends': 'un intervalo de líneas debe indicar ambos extremos o ninguno',
 'core.manage.skills.binding.span_order': 'el intervalo de líneas comienza en 1 y debe estar ordenado',
'core.manage.storage.corpus_unknown': 'registra primero el corpus en vector_corpora',
 'core.manage.storage.funnel_unavailable': 'el canal del corpus no se inició; revisa '
                                           'runtime/orchestration/vector/<corpus>/ en la raíz de datos del '
                                           'proyecto ($KAIZEN para Kaizen mismo, o '
                                           '$DEVROOT/PROJECTS/Kaizen_<project folder name> para los demás '
                                           'proyectos)',
 'core.manage.storage.retry_exhausted': 'espera la intervención del usuario o vuelve a intentar el mismo '
                                        'comando más tarde; no reescribas el esquema',
'core.manage.vector_funnel.mutation_schema': 'actualice el cliente al esquema tipado de modificación de vectores de este motor',
    'core.manage.vector_funnel.precondition': 'el estado del fragmento cambió después de leerlo; vuelva a ejecutar la operación',
    'core.manage.vector_funnel.prune_active': 'promueva primero otro par de perfiles; un perfil se puede depurar cuando deja de estar activo',
    'core.manage.vector_funnel.read_schema': 'actualice el cliente al esquema tipado de lectura de vectores de este motor',
}
