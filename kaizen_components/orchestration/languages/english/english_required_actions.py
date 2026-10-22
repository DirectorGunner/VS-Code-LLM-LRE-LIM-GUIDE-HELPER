# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/orchestration."""

PACK = {
    'runtime.orchestration.required_action.active_broker_managed_approval': 'only the active broker-managed '
                                                                            'approval can be accepted',
    'runtime.orchestration.required_action.agent_run_id_required': 'agent_run_id is required',
    'runtime.orchestration.required_action.apply_existing_file_proposals': 'apply existing-file proposals on '
                                                                           'the supported Windows workspace '
                                                                           'plane',
    'runtime.orchestration.required_action.attach_exact_current_revision': 'attach the exact current '
                                                                           'revision of a plan-owned task',
    'runtime.orchestration.required_action.attach_tasks_current_revision': "attach the task's current "
                                                                           'revision while the task is ready',
    'runtime.orchestration.required_action.bind_authoritative_daemon_diff': 'bind the authoritative daemon '
                                                                            'diff executor before proposing '
                                                                            'changes',
    'runtime.orchestration.required_action.bind_exact_current_writer': 'bind the exact current writer claim '
                                                                       'before workspace apply',
    'runtime.orchestration.required_action.bounded_nonempty_text': '{field} must be bounded nonempty text',
    'runtime.orchestration.required_action.broker_managed_driven_approval': 'only a broker-managed driven '
                                                                            'approval can be resolved here',
    'runtime.orchestration.required_action.broker_managed_driven_approval_time': 'only a broker-managed '
                                                                                 'driven approval can time '
                                                                                 'out here',
    'runtime.orchestration.required_action.check_approval_id': 'check the approval id',
    'runtime.orchestration.required_action.choose_action_permitted_frozen': 'choose an action permitted by '
                                                                            'the frozen session policy',
    'runtime.orchestration.required_action.client_request_id_already': 'this client request id already '
                                                                       'recorded a different request; submit '
                                                                       'the changed message under a new '
                                                                       'client_request_id',
    'runtime.orchestration.required_action.compare_candidates_read_write': 'compare candidates must be '
                                                                           'read-only; a write-capable lane '
                                                                           'is refused (compare is read-only '
                                                                           'aggregation)',
    'runtime.orchestration.required_action.complete_abandon_task_through': 'complete or abandon the task '
                                                                           'through `adapt task complete` or '
                                                                           '`adapt task abandon` before '
                                                                           'closing the session',
    'runtime.orchestration.required_action.confirm_metadata': 'confirm_metadata',
    'runtime.orchestration.required_action.conversation_already_governed_task': 'this conversation already '
                                                                                'has a governed task attachment',
    'runtime.orchestration.required_action.conversation_governing_task': 'this conversation has no governing '
                                                                         'task',
    'runtime.orchestration.required_action.create_exactly_active_implementation': 'create exactly one active '
                                                                                  'implementation model '
                                                                                  'execution before each '
                                                                                  'governed turn',
    'runtime.orchestration.required_action.decision_approve_deny': 'decision must be approve|deny',
    'runtime.orchestration.required_action.delegate_planner_read_executor': 'the delegate planner must be '
                                                                            'read-only; only the executor '
                                                                            'gets write scope',
    'runtime.orchestration.required_action.display_text_utf_larger': 'display_text must be UTF-8 text no '
                                                                     'larger than 1 MiB',
    'runtime.orchestration.required_action.event_contain_provider_v1': 'event must contain only the '
                                                                       'provider-event-v1 fields',
    'runtime.orchestration.required_action.gap_events_use_capture': 'gap events use capture_gap; every other '
                                                                    'event uses displayed_to_user',
    'runtime.orchestration.required_action.git_worktree_add_failed': 'git worktree add failed; inspect stderr',
    'runtime.orchestration.required_action.govern_close_needs_live': 'govern close needs a live conversation',
    'runtime.orchestration.required_action.govern_live_driven_conversation': 'govern a live driven conversation',
    'runtime.orchestration.required_action.govern_status_needs_live': 'govern status needs a live conversation',
    'runtime.orchestration.required_action.link_execution_through_owning': 'link an execution through its '
                                                                           'owning turn and link a turn '
                                                                           'through its session',
    'runtime.orchestration.required_action.name_tasks_current_revision': "name the task's current revision, "
                                                                         'create its implementation model '
                                                                         'execution, then provide all three '
                                                                         'exact ids',
    'runtime.orchestration.required_action.name_workspace_root_bounded': 'name workspace_root as a bounded '
                                                                         'nonempty absolute path',
    'runtime.orchestration.required_action.omit_denial_code_approving': 'omit denial_code when approving',
    'runtime.orchestration.required_action.open_session_daemon_start': 'open the session with `kaizen.py '
                                                                       'daemon session start` first',
    'runtime.orchestration.required_action.policy_snapshot_bounded_canonical': 'policy_snapshot must be one '
                                                                               'bounded canonical JSON object',
    'runtime.orchestration.required_action.policy_snapshot_client_features': 'policy_snapshot '
                                                                             'client_features must contain '
                                                                             'only boolean flags',
    'runtime.orchestration.required_action.policy_snapshot_match_run': 'policy_snapshot must match the run '
                                                                       'profile hash and supported metadata',
    'runtime.orchestration.required_action.policy_snapshot_valid_immutable': 'policy_snapshot must be one '
                                                                             'valid immutable policy capture',
    'runtime.orchestration.required_action.provide_action_agent_run': 'provide only action, agent_run_id, '
                                                                      'task_revision_id, and model_execution_id',
    'runtime.orchestration.required_action.provide_action_agent_run_id': 'provide only action and '
                                                                         'agent_run_id; task evidence and '
                                                                         'transitions belong to the adapt '
                                                                         'task verbs',
    'runtime.orchestration.required_action.read_lanes_adapter_carry': "a read-only lane's adapter must carry "
                                                                      'no file_write/exec/spawn/git/net '
                                                                      'tool; build the adapter with a '
                                                                      'read-only tool set',
    'runtime.orchestration.required_action.receipts_cover_session_start': 'receipts cover session/start and '
                                                                          'session/turn only',
    'runtime.orchestration.required_action.refresh_preview': 'refresh_preview',
    'runtime.orchestration.required_action.reject_boundary_without_provider': 'reject the boundary without '
                                                                              'provider delivery',
    'runtime.orchestration.required_action.reject_transfer': 'reject the transfer',
    'runtime.orchestration.required_action.reject_workflow_projection_rebuild': 'reject the workflow '
                                                                                'projection and rebuild it '
                                                                                'from committed model-I/O '
                                                                                'metadata',
    'runtime.orchestration.required_action.remove_secrets_policy_path': 'remove secrets; policy path fields '
                                                                        'may remain exact',
    'runtime.orchestration.required_action.repair_governed_attachment_name': 'repair the governed attachment '
                                                                             'to name one exact task revision',
    'runtime.orchestration.required_action.request_already_durable_progress': 'this request is already '
                                                                              'durable and in progress; '
                                                                              'resume the returned session '
                                                                              'and turn rather than '
                                                                              'resubmitting',
    'runtime.orchestration.required_action.request_already_opened_provider': 'this request has already '
                                                                             'opened a provider child and '
                                                                             'has not settled; wait for it '
                                                                             'rather than resubmitting',
    'runtime.orchestration.required_action.request_opened_external_effect': 'this request opened an external '
                                                                            'effect that never committed a '
                                                                            'record and has been reconciled; '
                                                                            'submit it again under a new '
                                                                            'client_request_id',
    'runtime.orchestration.required_action.rerun_turn': 'rerun_turn',
    'runtime.orchestration.required_action.resend_daemons_control_token': "resend with the daemon's control "
                                                                          'token',
    'runtime.orchestration.required_action.respect_rejection_choose_another': 'respect the rejection and '
                                                                              'choose another action',
    'runtime.orchestration.required_action.retry_current_workspace_writer': 'retry after the current '
                                                                            'workspace writer releases',
    'runtime.orchestration.required_action.return_session_turn_optional': 'return session, turn, and '
                                                                          'optional exact model-execution '
                                                                          'identity',
    'runtime.orchestration.required_action.run_verify_database_check': 'run `verify database check` with '
                                                                       'integrity before relying on the '
                                                                       'persisted capability snapshot',
    'runtime.orchestration.required_action.set_to_one_of': 'set {field} to one of: {allowed}',
    'runtime.orchestration.required_action.settle_receipt_accepted_terminal': 'settle a receipt as accepted '
                                                                              'or terminal',
    'runtime.orchestration.required_action.shorten_group_writer_names': 'shorten the group/writer names or '
                                                                        'repo path; the worktree path '
                                                                        'exceeds the MAX_PATH budget '
                                                                        '(checked before any git call)',
    'runtime.orchestration.required_action.source_sequence_nonnegative_integer': 'source_sequence must be a '
                                                                                 'nonnegative integer when '
                                                                                 'present',
    'runtime.orchestration.required_action.stop_finish_running_turn': 'stop or finish the running turn '
                                                                      'before closing the task',
    'runtime.orchestration.required_action.stop_turn_because_approved': 'stop this turn because approved '
                                                                        'bases changed before apply',
    'runtime.orchestration.required_action.stop_turn_governed_process': 'stop this turn; governed process '
                                                                        'cancellation was requested',
    'runtime.orchestration.required_action.stop_turn_inspect_exact': 'stop this turn; inspect exact '
                                                                     'partial-apply mismatches and rerun',
    'runtime.orchestration.required_action.stop_turn_inspect_isolated': 'stop this turn and inspect isolated '
                                                                        'regex execution',
    'runtime.orchestration.required_action.stop_turn_inspect_process': 'stop this turn and inspect process '
                                                                       'ownership',
    'runtime.orchestration.required_action.stop_turn_inspect_process_output': 'stop this turn and inspect '
                                                                              'process output handling',
    'runtime.orchestration.required_action.stop_turn_inspect_tool': 'stop this turn and inspect the Kaizen '
                                                                    'tool gateway',
    'runtime.orchestration.required_action.stop_turn_isolated_regex': 'stop this turn; isolated regex '
                                                                      'termination was not proven',
    'runtime.orchestration.required_action.stop_turn_process_timed': 'stop this turn; the process timed out '
                                                                     'or termination was not proven',
    'runtime.orchestration.required_action.stop_turn_rebuild_approval': 'stop this turn and rebuild the '
                                                                        'approval preview',
    'runtime.orchestration.required_action.stop_turn_refresh_approval': 'stop this turn and refresh the '
                                                                        'approval state',
    'runtime.orchestration.required_action.stop_turn_repair_negotiated': 'stop this turn and repair the '
                                                                         'negotiated proposal executor',
    'runtime.orchestration.required_action.stop_turn_repair_policy': 'stop this turn and repair the policy '
                                                                     'decision seam',
    'runtime.orchestration.required_action.stop_turn_tool_cancellation': 'stop this turn; tool cancellation '
                                                                         'was requested',
    'runtime.orchestration.required_action.supply_finite_json_compatible': 'supply a finite JSON-compatible '
                                                                           'SDK envelope',
    'runtime.orchestration.required_action.transport_id_provider_match': 'transport_id and provider must '
                                                                         'match one supported provider surface',
    'runtime.orchestration.required_action.type_provider_event_v1': 'type must be provider-event-v1',
    'runtime.orchestration.required_action.use_adapt_task_complete': 'use `adapt task complete` or `adapt '
                                                                     'task abandon` for this task, then '
                                                                     'close the session',
    'runtime.orchestration.required_action.use_advertised_tool': 'use an advertised Kaizen tool',
    'runtime.orchestration.required_action.use_literal_mode_simpler': 'use literal mode or a simpler bounded '
                                                                      'regular expression',
    'runtime.orchestration.required_action.use_supported_capture_kind': 'use one supported capture_kind',
    'runtime.orchestration.required_action.workflow_revision_recording_retired': 'workflow revision '
                                                                                 'recording is retired with '
                                                                                 'the model-I/O plane',
}
