# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English answer texts owned by kaizen_components/orchestration."""

PACK = {
    'runtime.orchestration.answer.assistant_message_id_uuid': 'assistant.message.id or assistant.uuid is '
                                                              'required',
    'runtime.orchestration.answer.assistant_message_model_required': 'assistant.message.model is required',
    'runtime.orchestration.answer.assistant_message_object': 'assistant.message must be an object',
    'runtime.orchestration.answer.assistant_message_usage_object': 'assistant.message.usage must be an '
                                                                   'object when present',
    'runtime.orchestration.answer.bounded_runtime_probe_proven': 'the bounded runtime probe has not proven '
                                                                 'this route',
    'runtime.orchestration.answer.control_token_daemon_running': 'no control token (daemon not running)',
    'runtime.orchestration.answer.daemon_reachable': 'daemon not reachable: {error}',
    'runtime.orchestration.answer.detected_last_provider_discovery': '{label} was detected by the last '
                                                                     'provider discovery; live window '
                                                                     'registration is pending.',
    'runtime.orchestration.answer.detected_path': '{label} was not detected on PATH.',
    'runtime.orchestration.answer.detected_previously_but_visible': '{label} was detected previously, but '
                                                                    'visible capture requires a live window '
                                                                    'registration.',
    'runtime.orchestration.answer.detected_start_agent_drive': '{label} is detected; start Agent Kaizen to '
                                                               'drive it.',
    'runtime.orchestration.answer.devroot_managed_runtime_selected': 'No DEVROOT-managed {label} runtime is '
                                                                     'selected.',
    'runtime.orchestration.answer.invalid_base64': 'invalid base64',
    'runtime.orchestration.answer.local_runtimes_use_governed': 'Local runtimes use governed direct transport.',
    'runtime.orchestration.answer.model_exists_known_turn': 'no model exists at a known turn_context JSON path',
    'runtime.orchestration.answer.non_empty_text_present': '{field} must be non-empty text when present',
    'runtime.orchestration.answer.path_match_alone_prove': 'A PATH match alone does not prove a live '
                                                           'provider-visible capture channel.',
    'runtime.orchestration.answer.payload_model_collaboration_settings': 'payload.model and collaboration '
                                                                         'settings.model differ',
    'runtime.orchestration.answer.persisted_transformers_model_catalog': 'No persisted Transformers model '
                                                                         'catalog is available.',
    'runtime.orchestration.answer.process_local_runtimes_use': 'In-process local runtimes use governed '
                                                               'direct transport.',
    'runtime.orchestration.answer.requires_live_window_registration': '{label} requires a live window '
                                                                      'registration.',
    'runtime.orchestration.answer.selected_start_runtime_needed': '{label} is selected; start the runtime if '
                                                                  'needed, then Discover providers.',
    'runtime.orchestration.answer.turn_context_payload_collaboration': 'turn_context.payload.collaboration_mod'
                                                                       'e must be an object when present',
    'runtime.orchestration.answer.turn_context_payload_collaboration_mode': 'turn_context.payload.collaboratio'
                                                                            'n_mode.settings must be an '
                                                                            'object when present',
    'runtime.orchestration.answer.turn_context_payload_id': 'turn_context.payload.turn_id is required',
    'runtime.orchestration.answer.turn_context_payload_object': 'turn_context.payload must be an object',
    'runtime.orchestration.answer.visible_capture_requires_live': '{label} visible capture requires a live '
                                                                  'window registration.',
}
