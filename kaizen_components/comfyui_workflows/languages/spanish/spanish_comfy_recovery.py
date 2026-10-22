# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish comfy recovery instructions for kaizen_components/comfyui_workflows."""

PACK = {'core.manage.comfy.backend_unreachable': 'inicia ComfyUI (consulta setup/COMFYUI.md) o establece el campo '
                                          '{field_endpoint}. El valor predeterminado es '
                                          'http://127.0.0.1:8188',
 'core.manage.comfy.endpoint_loopback': 'usa un punto de conexión de ComfyUI http://localhost, '
                                        'http://127.0.0.0/8 o http://[::1]',
 'core.manage.comfy.model_approval': 'se requiere la aprobación del propietario antes de descargar '
                                     'cualquier modelo. Consulta el registro de modelos candidatos para '
                                     'obtener la URL de origen y la licencia, coloca el archivo aprobado y '
                                     'reinicia el entorno',
 'core.manage.comfy.nodes_missing': 'instala los nodos personalizados faltantes en el entorno administrado '
                                    'o corrige el grafo del flujo de trabajo',
 'core.manage.comfy.positive_timeout': 'indica un tiempo de espera positivo en segundos',
 'core.manage.comfy.workflow_json': 'proporciona JSON válido de instrucciones de ComfyUI',
 'core.manage.comfy.workflow_object': 'el JSON de instrucciones de ComfyUI debe ser un objeto JSON no '
                                      "vacío (el grafo 'prompt' de la API)",
 'core.manage.comfy.workflow_path': 'indica el archivo JSON de instrucciones de ComfyUI en el campo '
                                    '{field_path}'}
