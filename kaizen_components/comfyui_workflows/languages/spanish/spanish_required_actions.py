# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/comfyui_workflows."""

PACK = {
    'runtime.comfyui_workflows.required_action.comfyui_did_return_prompt': 'ComfyUI no devolvió un prompt_id',
    'runtime.comfyui_workflows.required_action.comfyui_rejected_graph_fix': 'ComfyUI rechazó el grafo. Corrige '
                                                                            'el flujo de trabajo',
    'runtime.comfyui_workflows.required_action.name_generative_run_id': 'indica el id de la ejecución generativa '
                                                                        'en el campo id',
    'runtime.comfyui_workflows.required_action.name_run_replay_id': 'indica la ejecución que se va a repetir en '
                                                                    'el campo id',
    'runtime.comfyui_workflows.required_action.put_string_input_workflow': 'coloca {{PROMPT}} en una entrada de '
                                                                           'texto del flujo de trabajo, o quita '
                                                                           'el campo prompt',
    'runtime.comfyui_workflows.required_action.raise_timeout_field_check': 'aumenta el campo timeout o comprueba '
                                                                           'la cola de ComfyUI',
    'runtime.comfyui_workflows.required_action.run_mcp_bakeoff_first': 'ejecuta primero un bakeoff de mcp, o '
                                                                       'indica un candidato para forzarlo',
    'runtime.comfyui_workflows.required_action.set_seed_field_put': 'establece el campo seed o coloca una semilla '
                                                                    'fija en el flujo de trabajo. La comparación '
                                                                    'necesita semillas idénticas',
    'runtime.comfyui_workflows.required_action.stored_workflow_artifact_missing': 'falta el artefacto del flujo '
                                                                                  'de trabajo almacenado',
    'runtime.comfyui_workflows.required_action.validate_needs_live_server': 'validate necesita un servidor '
                                                                            'activo, así que quita dry_run',
}
