# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/orchestration/supervision."""

PACK = {
    'runtime.orchestration.supervision.required_action.action_claim_transfer_release': 'action must be '
                                                                                       'claim|transfer|release',
    'runtime.orchestration.supervision.required_action.action_push_pull_apply': 'action must be '
                                                                                'push|pull|apply on the '
                                                                                'daemon leg',
    'runtime.orchestration.supervision.required_action.action_reconcile_sweep_status': 'action must be '
                                                                                       'reconcile|sweep|status',
    'runtime.orchestration.supervision.required_action.action_request_accept_start': 'action must be '
                                                                                     'request|accept|start|com'
                                                                                     'plete|fail|cancel|apply|'
                                                                                     'list',
    'runtime.orchestration.supervision.required_action.action_request_grant_renew': 'action must be '
                                                                                    'request|grant|renew|relea'
                                                                                    'se|handoff',
    'runtime.orchestration.supervision.required_action.adapter_could_prove_governed': 'the adapter could not '
                                                                                      'prove a governed Plan '
                                                                                      'designated-root write',
    'runtime.orchestration.supervision.required_action.adapter_rejected_steer_inspect': 'the adapter '
                                                                                        'rejected the steer; '
                                                                                        'inspect session/events',
    'runtime.orchestration.supervision.required_action.approval_session_correlation_id': 'no approval for '
                                                                                         'this '
                                                                                         'session+correlation_'
                                                                                         'id (it may not be '
                                                                                         'persisted yet; retry)',
    'runtime.orchestration.supervision.required_action.approve_needs_approval_id': 'approve needs '
                                                                                   'approval_id, or '
                                                                                   'correlation_id+session_id',
    'runtime.orchestration.supervision.required_action.approve_needs_decision_deny': 'approve needs a '
                                                                                     'decision '
                                                                                     '(approve|deny) and '
                                                                                     'approval_id, or '
                                                                                     'correlation_id+session_id',
    'runtime.orchestration.supervision.required_action.arm_observe_surface_prompt': 'arm Observe for this '
                                                                                    'surface and prompt in '
                                                                                    'the provider UI',
    'runtime.orchestration.supervision.required_action.audit_output_revision_selection': 'audit-output '
                                                                                         'revision selection '
                                                                                         'is retired; '
                                                                                         'approve or deny '
                                                                                         'the pending card '
                                                                                         'as-is',
    'runtime.orchestration.supervision.required_action.cancel_needs_agent_run': 'cancel needs an agent_run_id',
    'runtime.orchestration.supervision.required_action.close_live_conversation_pruning': 'close the live '
                                                                                         'conversation '
                                                                                         'before pruning it',
    'runtime.orchestration.supervision.required_action.continuation_contain_exact_session': 'continuation '
                                                                                            'must contain '
                                                                                            'only exact '
                                                                                            'session_id and '
                                                                                            'agent_run_id '
                                                                                            'strings',
    'runtime.orchestration.supervision.required_action.continuation_identifiers_non_empty': 'continuation '
                                                                                            'identifiers '
                                                                                            'must be '
                                                                                            'non-empty exact '
                                                                                            'strings',
    'runtime.orchestration.supervision.required_action.distribution_off_fleet_db': 'distribution is off or '
                                                                                   'fleet.db failed to open '
                                                                                   'on this daemon',
    'runtime.orchestration.supervision.required_action.external_observations_read': 'external observations '
                                                                                    'are read-only',
    'runtime.orchestration.supervision.required_action.finish_close_current_turn': 'finish or close the '
                                                                                   'current turn before '
                                                                                   'changing its provider '
                                                                                   'profile',
    'runtime.orchestration.supervision.required_action.fleet_field': 'send the fleet operation again with '
                                                                     'its {field} text field',
    'runtime.orchestration.supervision.required_action.interrupt_accepted_turn_running': 'interrupt is '
                                                                                         'accepted only '
                                                                                         'while a turn is '
                                                                                         'running',
    'runtime.orchestration.supervision.required_action.launch_through_model_mediated': 'launch through the '
                                                                                       'model-mediated '
                                                                                       'Workflow tool',
    'runtime.orchestration.supervision.required_action.live_probe_stop_capability': 'the live probe-stop '
                                                                                    'capability is retired '
                                                                                    'with the model-I/O plane',
    'runtime.orchestration.supervision.required_action.name_scan_mode_explicitly': 'name the scan mode '
                                                                                   'explicitly: startup-safe '
                                                                                   'leaves the corpus shard '
                                                                                   'alone, operator-full '
                                                                                   'reaches it; the mode is '
                                                                                   'never defaulted',
    'runtime.orchestration.supervision.required_action.open_turn_recording_messages': 'open a turn before '
                                                                                      'recording its messages',
    'runtime.orchestration.supervision.required_action.plan_writes_require_canonical': 'Plan writes require '
                                                                                       'canonical targets '
                                                                                       'inside designated roots',
    'runtime.orchestration.supervision.required_action.provide_action_start_status': 'provide action '
                                                                                     'start|status|close',
    'runtime.orchestration.supervision.required_action.provide_active_agent_run': 'provide the active '
                                                                                  'agent_run_id',
    'runtime.orchestration.supervision.required_action.provide_agent_run_id': 'provide agent_run_id and action',
    'runtime.orchestration.supervision.required_action.provide_exact_historical_session': 'provide the exact '
                                                                                          'historical '
                                                                                          'session_id',
    'runtime.orchestration.supervision.required_action.provide_exact_nonempty_recorded': 'provide the exact '
                                                                                         'nonempty recorded '
                                                                                         'revision id',
    'runtime.orchestration.supervision.required_action.provide_exactly_session_id': 'provide exactly session_id',
    'runtime.orchestration.supervision.required_action.provide_exactly_session_id_rating': 'provide exactly '
                                                                                           'session_id and '
                                                                                           'rating',
    'runtime.orchestration.supervision.required_action.provide_window_id_optional': 'provide window_id and '
                                                                                    'optional '
                                                                                    'runtime_registrations only',
    'runtime.orchestration.supervision.required_action.provider_target_id_exact': 'provider_target_id must '
                                                                                  'be one exact id from '
                                                                                  'session/capabilities',
    'runtime.orchestration.supervision.required_action.rating_poor_acceptable_excellent': 'rating must be '
                                                                                          'poor|acceptable|exc'
                                                                                          'ellent|null',
    'runtime.orchestration.supervision.required_action.raw_provider_model_payload': 'the raw provider/model '
                                                                                    'payload planes are '
                                                                                    'retired; use typed '
                                                                                    'session turns, '
                                                                                    'messages, and model '
                                                                                    'executions, or the '
                                                                                    'normalized session import',
    'runtime.orchestration.supervision.required_action.record_messages_live_explicitly': 'record messages '
                                                                                         'for a live or '
                                                                                         'explicitly named '
                                                                                         'session',
    'runtime.orchestration.supervision.required_action.refresh_active_workflow_conversation': 'refresh the '
                                                                                              'active '
                                                                                              'workflow '
                                                                                              'conversation',
    'runtime.orchestration.supervision.required_action.refresh_approval_retry_exact': 'refresh the approval '
                                                                                      'and retry with its '
                                                                                      'exact session and run',
    'runtime.orchestration.supervision.required_action.refresh_boolean': 'refresh must be a boolean',
    'runtime.orchestration.supervision.required_action.refresh_capabilities_select_available': 'refresh '
                                                                                               'capabilities '
                                                                                               'and select '
                                                                                               'one '
                                                                                               'available '
                                                                                               'provider target',
    'runtime.orchestration.supervision.required_action.refresh_capabilities_use_engine': 'refresh '
                                                                                         'capabilities and '
                                                                                         'use an engine with '
                                                                                         'image support',
    'runtime.orchestration.supervision.required_action.refresh_committed_audit_request': 'refresh the '
                                                                                         'committed audit '
                                                                                         'request',
    'runtime.orchestration.supervision.required_action.refresh_conversation_history_select': 'refresh '
                                                                                             'conversation '
                                                                                             'history and '
                                                                                             'select its '
                                                                                             'latest driven run',
    'runtime.orchestration.supervision.required_action.refresh_owned_workflow_list': 'refresh the owned '
                                                                                     'workflow list',
    'runtime.orchestration.supervision.required_action.refresh_preview': 'refresh_preview',
    'runtime.orchestration.supervision.required_action.register_each_extension_transport': 'register each '
                                                                                           'extension '
                                                                                           'transport at '
                                                                                           'most once per '
                                                                                           'window',
    'runtime.orchestration.supervision.required_action.remove_invalid_image_retry': 'remove the invalid '
                                                                                    'image and retry the turn',
    'runtime.orchestration.supervision.required_action.repair_bounded_discovery_proof': 'repair the bounded '
                                                                                        'discovery proof '
                                                                                        'recorder',
    'runtime.orchestration.supervision.required_action.repair_invalid_permission_mode': 'repair the invalid '
                                                                                        'permission mode '
                                                                                        'before acquiring a '
                                                                                        'writer lease',
    'runtime.orchestration.supervision.required_action.repair_proven_provider_control': 'repair the proven '
                                                                                        'provider control route',
    'runtime.orchestration.supervision.required_action.request_already_produced_durable': 'this request '
                                                                                          'already produced '
                                                                                          'its durable '
                                                                                          'effect; resume '
                                                                                          'the returned turn',
    'runtime.orchestration.supervision.required_action.rerun_action_live_conversation': 'rerun the action in '
                                                                                        'the live conversation',
    'runtime.orchestration.supervision.required_action.rerun_turn': 'rerun_turn',
    'runtime.orchestration.supervision.required_action.restart_daemon_retrying_turn': 'restart the daemon '
                                                                                      'before retrying the turn',
    'runtime.orchestration.supervision.required_action.restart_provider_runtime_retrying': 'restart the '
                                                                                           'provider runtime '
                                                                                           'before retrying '
                                                                                           'the turn',
    'runtime.orchestration.supervision.required_action.restore_database_health_retrying': 'restore database '
                                                                                          'health before '
                                                                                          'retrying '
                                                                                          'conversation pruning',
    'runtime.orchestration.supervision.required_action.restore_database_health_retrying_rating': 'restore '
                                                                                                 'database '
                                                                                                 'health '
                                                                                                 'before '
                                                                                                 'retrying '
                                                                                                 'the rating '
                                                                                                 'change',
    'runtime.orchestration.supervision.required_action.retry_approval_id': 'retry with approval_id',
    'runtime.orchestration.supervision.required_action.retry_approval_id_agent': 'retry with approval_id or '
                                                                                 'agent_run_id',
    'runtime.orchestration.supervision.required_action.runtime_registrations_contain_most': 'runtime_registrat'
                                                                                            'ions must '
                                                                                            'contain at most '
                                                                                            'four exact '
                                                                                            'registration '
                                                                                            'objects',
    'runtime.orchestration.supervision.required_action.select_active_claude_conversation': 'select an active '
                                                                                           'Claude conversation',
    'runtime.orchestration.supervision.required_action.select_advertised_workflow_route': 'select an '
                                                                                          'advertised '
                                                                                          'workflow route',
    'runtime.orchestration.supervision.required_action.select_bounded_pinned_version': 'select a bounded '
                                                                                       'pinned-version '
                                                                                       'transcript root',
    'runtime.orchestration.supervision.required_action.select_existing_durable_thread': 'select an existing '
                                                                                        'durable thread',
    'runtime.orchestration.supervision.required_action.select_explicit_read_transcript': 'select an explicit '
                                                                                         'read-only '
                                                                                         'transcript root',
    'runtime.orchestration.supervision.required_action.select_provider_target_engine': 'select a provider '
                                                                                       'target whose '
                                                                                       'engine_id matches '
                                                                                       'the requested engine',
    'runtime.orchestration.supervision.required_action.select_revision_approving_pending': 'select a '
                                                                                           'revision only '
                                                                                           'while approving '
                                                                                           'its pending '
                                                                                           'Audit Output card',
    'runtime.orchestration.supervision.required_action.session_id_non_empty': 'session_id must be a '
                                                                              'non-empty string at most '
                                                                              '{max_bytes} UTF-8 bytes',
    'runtime.orchestration.supervision.required_action.session_id_trimmed_non': 'session_id must be a '
                                                                                'trimmed non-empty string at '
                                                                                'most {max_bytes} UTF-8 bytes',
    'runtime.orchestration.supervision.required_action.session_interrupt_needs_agent': 'session/interrupt '
                                                                                       'needs an agent_run_id',
    'runtime.orchestration.supervision.required_action.session_kill_needs_agent': 'session/kill needs an '
                                                                                  'agent_run_id',
    'runtime.orchestration.supervision.required_action.session_steer_needs_agent': 'session/steer needs an '
                                                                                   'agent_run_id and '
                                                                                   'instruction',
    'runtime.orchestration.supervision.required_action.start_new_conversation': 'start a new conversation',
    'runtime.orchestration.supervision.required_action.start_new_conversation_relaunch': 'start a new '
                                                                                         'conversation after '
                                                                                         'the relaunch turn '
                                                                                         'failed before '
                                                                                         'provider use',
    'runtime.orchestration.supervision.required_action.start_new_conversation_staged': 'start a new '
                                                                                       'conversation after '
                                                                                       'the staged relaunch '
                                                                                       'failed before '
                                                                                       'provider use',
    'runtime.orchestration.supervision.required_action.start_new_conversation_vendor': 'start a new '
                                                                                       'conversation with '
                                                                                       'the vendor-effective '
                                                                                       'profile',
    'runtime.orchestration.supervision.required_action.steer_accepted_turn_running': 'steer is accepted only '
                                                                                     'while a turn is running',
    'runtime.orchestration.supervision.required_action.steer_needs_instruction': 'steer needs an instruction',
    'runtime.orchestration.supervision.required_action.steer_needs_session_id': 'steer needs a session_id or '
                                                                                'agent_run_id',
    'runtime.orchestration.supervision.required_action.submit_exact_non_empty': 'submit exact non-empty '
                                                                                'answers for every free-text '
                                                                                'question',
    'runtime.orchestration.supervision.required_action.such_live_run_node': 'no such live run on this node',
    'runtime.orchestration.supervision.required_action.use_advertised_discovery_fields': 'use only the '
                                                                                         'advertised '
                                                                                         'discovery fields',
    'runtime.orchestration.supervision.required_action.use_exact_fields_selected': 'use only the exact '
                                                                                   'fields for the selected '
                                                                                   'workflow control',
    'runtime.orchestration.supervision.required_action.use_normalized_session_import': 'use the normalized '
                                                                                       'session import; the '
                                                                                       'capture plane is '
                                                                                       'retired',
    'runtime.orchestration.supervision.required_action.use_status_ping_shutdown': 'use '
                                                                                  'status|ping|shutdown|engine'
                                                                                  '/keepalive|fleet/*|steer|ca'
                                                                                  'ncel|approve|attach|dispatc'
                                                                                  'h/poll|orchestrate|session/'
                                                                                  '*|workflow/*|integrity/rech'
                                                                                  'eck',
    'runtime.orchestration.supervision.required_action.use_typed_session_turns': 'use typed session '
                                                                                 'turns/messages, model '
                                                                                 'executions, approvals, or '
                                                                                 'program checkpoints for '
                                                                                 'supported retained facts',
    'runtime.orchestration.supervision.required_action.use_workflow_discover_explicit': 'use '
                                                                                        'workflow/discover '
                                                                                        'with an explicit root',
    'runtime.orchestration.supervision.required_action.use_workflow_revise_immutable': 'use workflow/revise '
                                                                                       'with immutable '
                                                                                       'source lineage',
    'runtime.orchestration.supervision.required_action.wait_active_turn_become': 'wait for the active turn '
                                                                                 'to become idle',
    'runtime.orchestration.supervision.required_action.workflow_relaunch_recorded_source': 'workflow '
                                                                                           'relaunch from '
                                                                                           'recorded source '
                                                                                           'is retired with '
                                                                                           'the model-I/O plane',
    'runtime.orchestration.supervision.required_action.workflow_revision_recording_retired': 'workflow '
                                                                                             'revision '
                                                                                             'recording is '
                                                                                             'retired with '
                                                                                             'the model-I/O '
                                                                                             'plane; the '
                                                                                             'SAVMI refactor '
                                                                                             'owns its typed '
                                                                                             'replacement',
}
