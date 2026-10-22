# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/orchestration/supervision."""

PACK = {
'daemon.availability.pending': 'Capability discovery is pending; run Refresh capabilities after the daemon connects.',
    'daemon.availability.discovery_failed': '{label} capability discovery failed; inspect the daemon stage log and retry Refresh capabilities.',
'daemon.request.attach_fields': '{command} needs session_id, expected_owning_node, expected_node_epoch',
 'daemon.request.attach_fleet': '{command} needs distribution on (a fleet node id)',
 'daemon.request.client_request_id_invalid': 'client_request_id must be 1..128 ASCII id characters',
 'daemon.request.close_run_required': 'session/close needs an agent_run_id',
 'daemon.request.fleet_unavailable': 'distribution is off or fleet.db failed to open on this daemon',
 'daemon.request.list_controller_invalid': 'controller must be {kaizen} or {external} when present',
 'daemon.request.list_limit_invalid': 'limit must be an integer 1..1000 when present',
 'daemon.request.orchestrate_fields': '{command} needs {scope} and {task}',
 'daemon.request.references_invalid': 'correct or remove the invalid reference before retrying',
 'daemon.request.title_invalid': 'omit title or send the daemon-canonical first-prompt title',
 'daemon.request.turn_prompt_required': 'session/turn needs a non-empty prompt',
 'daemon.request.turn_run_required': 'session/turn needs an agent_run_id',
'daemon.session_remedy.adapter_start': 'adapter failed to start',
 'daemon.session_remedy.broker_repair': 'repair the production adapter approval broker before retrying',
 'daemon.session_remedy.claude_turn_limit': 'Claude max_turns must be an integer from 1 through {limit}',
 'daemon.session_remedy.close_busy': '{interrupt} or {kill} the active turn before closing',
 'daemon.session_remedy.close_failed': 'adapter close failed; start a new conversation',
 'daemon.session_remedy.codex_turn_limit': 'Codex conversations do not accept the Claude/local max_turns '
                                           'option',
 'daemon.session_remedy.context_reduce': 'reduce the prompt or current governed context before retrying',
 'daemon.session_remedy.context_retry': 'retry without invalid attachment or context references',
 'daemon.session_remedy.engine_required': 'session/start needs an engine',
 'daemon.session_remedy.interception_repair': 'repair the production adapter mutation interception before '
                                              'retrying',
 'daemon.session_remedy.latest_run': 'refresh conversation history and select its latest driven run',
 'daemon.session_remedy.model_capabilities': 'start a new conversation after refreshing exact model '
                                             'capabilities',
 'daemon.session_remedy.not_live': 'start or resume the conversation with session/start on this daemon',
 'daemon.session_remedy.profile_object': 'profile must be a JSON object',
 'daemon.session_remedy.prompt_required': 'session/start needs a prompt',
 'daemon.session_remedy.record_repair': 'repair the session record plane before retrying',
 'daemon.session_remedy.resume_failed': 'the conversation failed to resume; start a new conversation',
 'daemon.session_remedy.run_record_repair': 'repair the agent-run record plane before retrying',
 'daemon.session_remedy.snapshot_repair': 'repair or restore the session policy snapshot before continuing',
 'daemon.session_remedy.snapshot_required': 'restart the conversation with a valid frozen policy snapshot',
 'daemon.session_remedy.start_failed': 'the driven session failed to start; the run was finalized failed',
 'daemon.session_remedy.target_model': 'refresh capabilities and start a new conversation with an exact '
                                       'model from this target',
 'daemon.session_remedy.target_platform': 'the selected local target and profile.platform must identify '
                                          'the same runtime',
 'daemon.session_remedy.target_profile': 'start a new conversation with a profile supported by this exact '
                                         'target',
 'daemon.session_remedy.transport_changed': 'start a new conversation after the provider transport changes',
 'daemon.session_remedy.turn_failed': 'the accepted turn failed to launch; start a new conversation',
 'daemon.session_remedy.vendor_resume_failed': 'the conversation could not re-attach its vendor session; '
                                               'start a new conversation',
 'daemon.session_remedy.workspace_unattested': 'restart this pre-snapshot conversation only from its '
                                               'original seeded workspace daemon',
'daemon.profile.binding_restart': 'start a new conversation to establish an immutable endpoint binding',
 'daemon.profile.catalog_reconcile': 'start a new conversation after reconciling the local model catalog',
 'daemon.profile.claude_auth_identity': 'Claude uses only the existing vendor-managed subscription '
                                        'identity',
 'daemon.profile.claude_auth_required': 'complete the external vendor-owned subscription authentication '
                                        'flow',
 'daemon.profile.claude_target': 'select a drivable Claude Code provider target from session/capabilities',
 'daemon.profile.completion_required': 'refresh exact model capabilities or select a completion-capable '
                                       'model',
 'daemon.profile.effort_advertised': 'select a reasoning effort advertised for the selected model',
 'daemon.profile.effort_string': 'reasoning_effort must be an advertised string value',
 'daemon.profile.endpoint_restore': 'restore the accepted daemon-owned endpoint or start a new '
                                    'conversation',
 'daemon.profile.engine_availability': 'resolve the engine availability issue reported by '
                                       'session/capabilities',
 'daemon.profile.engine_refresh': 'refresh session/capabilities and select an available engine',
 'daemon.profile.engine_registered': 'select a registered engine from session/capabilities',
 'daemon.profile.engine_unsafe': 'engine is not safely drivable',
 'daemon.profile.full_confirmation': '{full} mode needs a fresh, never-persisted confirmation: resend with '
                                     'full_opt_in true',
 'daemon.profile.local_auth_invalid': 'local_llm auth_mode must be {none}',
 'daemon.profile.local_model_refresh': 'refresh the selected platform catalog and select one exact '
                                       'returned id',
 'daemon.profile.local_model_required': 'select one exact model returned for the selected local platform',
 'daemon.profile.local_model_restart': 'start a new conversation with one exact advertised model',
 'daemon.profile.local_platform_restart': 'start a new conversation with one advertised local platform',
 'daemon.profile.model_conflict': 'pass model via profile.model OR the legacy top-level model, not both '
                                  'with different values',
 'daemon.profile.model_invalid': 'model must be one non-empty exact model id without surrounding '
                                 'whitespace',
 'daemon.profile.model_location': 'find a valid location, re-download the model, or delete its persisted '
                                  'catalog record',
 'daemon.profile.model_restore': 'restore the exact model on the accepted endpoint or start a new '
                                 'conversation',
 'daemon.profile.permission_advertised': 'select only a permission mode advertised by session/capabilities',
 'daemon.profile.permission_invalid': 'permission_mode must be {plan}|{ask}|{agent}|{full}',
 'daemon.profile.platform_exact': 'select one exact platform id returned by session/capabilities',
 'daemon.profile.platform_refresh': 'refresh capabilities and select one exact advertised local platform',
 'daemon.profile.platform_repair': 'repair the daemon-owned platform configuration and retry',
 'daemon.profile.platform_repair_refresh': 'repair the daemon-owned platform configuration, refresh '
                                           'capabilities, and retry',
 'daemon.profile.platform_unsupported': 'profile.platform is supported only for local_llm',
 'daemon.profile.profile_fields': 'profile accepts only '
                                  'model|platform|reasoning_effort|permission_mode|auth_mode',
 'daemon.profile.profile_model_invalid': 'profile.model must be one non-empty exact model id without '
                                         'surrounding whitespace',
 'daemon.profile.profile_object': 'profile must be a JSON object {model?, platform?, reasoning_effort?, '
                                  'permission_mode?, auth_mode?}',
 'daemon.profile.prompt_invalid': 'prompt must be a non-empty string',
 'daemon.profile.timeout_invalid': 'approval_timeout must be a finite number > 0 when present',
 'daemon.profile.transformers_repair': 'repair the installed Transformers runtime and retry',
 'daemon.profile.turns_invalid': 'max_turns must be an integer >= 1 when present',
 'daemon.profile.vendor_auth_invalid': 'vendor auth_mode must be {subscription}|{api_key} and advertised '
                                       'by session/capabilities',
 'daemon.profile.vendor_model_refresh': 'refresh the provider model catalog and select one exact returned '
                                        'id',
 'daemon.profile.vendor_model_required': 'select one model returned by session/capabilities',
 'daemon.profile.workspace_invalid': 'workspace_root must be one canonical absolute existing directory',
 'daemon.profile.workspace_mismatch': 'use the workspace_root attested by this daemon or launch a daemon '
                                      'bound to the requested workspace',
 'daemon.profile.workspace_required': 'refresh session/capabilities and resend its attested workspace_root'
}
