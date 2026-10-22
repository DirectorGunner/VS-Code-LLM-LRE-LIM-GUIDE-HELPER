# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English comfy recovery instructions for kaizen_components/comfyui_workflows."""

PACK = {'core.manage.comfy.backend_unreachable': 'start ComfyUI (see setup/COMFYUI.md) or set the '
                                          '{field_endpoint} field. The default is http://127.0.0.1:8188',
 'core.manage.comfy.endpoint_loopback': 'use an http://localhost, http://127.0.0.0/8, or http://[::1] '
                                        'ComfyUI endpoint',
 'core.manage.comfy.model_approval': 'owner approval is required before any model download. Consult the '
                                     'model-candidate registry for the source URL and license, place the '
                                     'approved file, then restart the runtime',
 'core.manage.comfy.nodes_missing': 'install the missing custom nodes in the managed runtime or fix the '
                                    'workflow graph',
 'core.manage.comfy.positive_timeout': 'pass a positive timeout in seconds',
 'core.manage.comfy.workflow_json': 'supply valid ComfyUI prompt JSON',
 'core.manage.comfy.workflow_object': 'ComfyUI prompt JSON must be a non-empty JSON object (the API '
                                      "'prompt' graph)",
 'core.manage.comfy.workflow_path': 'name the ComfyUI prompt JSON file in the {field_path} field'}
