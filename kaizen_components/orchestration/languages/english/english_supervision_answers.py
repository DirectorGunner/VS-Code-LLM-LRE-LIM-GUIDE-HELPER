# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English answer texts owned by kaizen_components/orchestration/supervision."""

PACK = {
    'runtime.orchestration.supervision.answer.claude_code_detected_path': 'Claude Code was not detected on '
                                                                          'PATH for this daemon window.',
    'runtime.orchestration.supervision.answer.detected_but_attributable_model': '{label} is detected, but no '
                                                                                'attributable model catalog '
                                                                                'is available.',
    'runtime.orchestration.supervision.answer.detected_daemon_window': '{label} was not detected for this '
                                                                       'daemon window.',
    'runtime.orchestration.supervision.answer.devroot_managed_local_runtime': 'No DEVROOT-managed local '
                                                                              'runtime is selected.',
    'runtime.orchestration.supervision.answer.exact_model_discovery_failed': '{label} exact model discovery '
                                                                             'failed.',
    'runtime.orchestration.supervision.answer.independent_provider_ui_capture': '{label} has no independent '
                                                                                'provider-UI capture channel.',
    'runtime.orchestration.supervision.answer.launch_status_stop_proof': 'launch, status, and Stop proof '
                                                                         'must precede relaunch authority',
    'runtime.orchestration.supervision.answer.legacy_generic_session_lifecycle': 'legacy generic '
                                                                                 'session/lifecycle event '
                                                                                 'streams and raw '
                                                                                 'model/provider payload '
                                                                                 'history or capture are '
                                                                                 'retired without replacement',
    'runtime.orchestration.supervision.answer.local_model': 'Local Model',
    'runtime.orchestration.supervision.answer.local_runtimes_use_governed': 'Local runtimes use governed '
                                                                            'direct transport.',
    'runtime.orchestration.supervision.answer.model_catalog_unavailable_check': 'Model catalog is '
                                                                                'unavailable; check the '
                                                                                'daemon-owned platform '
                                                                                'configuration and refresh '
                                                                                'capabilities.',
    'runtime.orchestration.supervision.answer.model_discovery_pending_refresh': 'Model discovery is pending; '
                                                                                'refresh capabilities after '
                                                                                'the daemon connects.',
    'runtime.orchestration.supervision.answer.platform_configuration_invalid_repair': 'Platform '
                                                                                      'configuration is '
                                                                                      'invalid; repair the '
                                                                                      'daemon-owned endpoint '
                                                                                      'and refresh '
                                                                                      'capabilities.',
    'runtime.orchestration.supervision.answer.process_local_runtimes_use': 'In-process local runtimes use '
                                                                           'governed direct transport.',
    'runtime.orchestration.supervision.answer.runner_configured': 'no runner configured',
    'runtime.orchestration.supervision.answer.runner_error': 'runner error: {name}',
    'runtime.orchestration.supervision.answer.runtime_selected': 'No {label} runtime is selected.',
    'runtime.orchestration.supervision.answer.selected_model_discovery_pending': '{label} is selected; model '
                                                                                 'discovery is pending.',
    'runtime.orchestration.supervision.answer.transport_detected_prompt_preflight': '{label} transport is '
                                                                                    'detected; no-prompt '
                                                                                    'preflight resolves its '
                                                                                    'effective model.',
    'runtime.orchestration.supervision.answer.transport_exact_model_catalog': '{label} transport and exact '
                                                                              'model catalog are detected.',
    'runtime.orchestration.supervision.answer.validated_local_transformers_catalog': 'No validated local '
                                                                                     'Transformers catalog '
                                                                                     'is available.',
}
