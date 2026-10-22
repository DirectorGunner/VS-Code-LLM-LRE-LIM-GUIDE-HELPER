# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/comfyui_workflows."""

PACK = {
    'runtime.comfyui_workflows.required_action.comfyui_did_return_prompt': 'ComfyUI did not return a prompt_id',
    'runtime.comfyui_workflows.required_action.comfyui_rejected_graph_fix': 'ComfyUI rejected the graph. Fix '
                                                                            'the workflow',
    'runtime.comfyui_workflows.required_action.name_generative_run_id': 'name the generative run id in the '
                                                                        'id field',
    'runtime.comfyui_workflows.required_action.name_run_replay_id': 'name the run to replay in the id field',
    'runtime.comfyui_workflows.required_action.put_string_input_workflow': 'put {{PROMPT}} in a string input '
                                                                           'of the workflow, or drop the '
                                                                           'prompt field',
    'runtime.comfyui_workflows.required_action.raise_timeout_field_check': 'raise the timeout field or check '
                                                                           'the ComfyUI queue',
    'runtime.comfyui_workflows.required_action.run_mcp_bakeoff_first': 'run an mcp bakeoff first, or name a '
                                                                       'candidate to force one',
    'runtime.comfyui_workflows.required_action.set_seed_field_put': 'set the seed field or put a fixed seed '
                                                                    'in the workflow. The comparison needs '
                                                                    'identical seeds',
    'runtime.comfyui_workflows.required_action.stored_workflow_artifact_missing': 'the stored workflow '
                                                                                  'artifact is missing',
    'runtime.comfyui_workflows.required_action.validate_needs_live_server': 'validate needs a live server, '
                                                                            'so drop dry_run',
}
