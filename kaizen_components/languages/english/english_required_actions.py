# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components."""

PACK = {
    'runtime.core.required_action.append_normalized_text_closing': 'append normalized text before closing',
    'runtime.core.required_action.attach_existing_session': 'attach to an existing session',
    'runtime.core.required_action.basis_carries_rate_card': 'a {cost_basis} basis carries no rate card',
    'runtime.core.required_action.bind_active_implementation_model': 'bind one active implementation model '
                                                                     'execution for this exact session',
    'runtime.core.required_action.bind_currently_active_model': 'bind the currently active model execution',
    'runtime.core.required_action.bind_exactly_active_implementation': 'bind exactly one active '
                                                                       'implementation model execution to '
                                                                       'the exact session',
    'runtime.core.required_action.bind_existing_nonblank_model': 'bind one existing nonblank model_execution id',
    'runtime.core.required_action.bind_modelexecutionoperation_trusted_tool': 'bind a '
                                                                              'ModelExecutionOperation at '
                                                                              'the trusted tool call site; '
                                                                              'do not deserialize '
                                                                              'execution_role from caller data',
    'runtime.core.required_action.choose_exactly_imported_workspace': 'choose exactly one imported or '
                                                                      'workspace record for every conflict',
    'runtime.core.required_action.choose_exactly_imported_workspace_record': 'choose exactly one imported or '
                                                                             'workspace record for every '
                                                                             'conflict, or cancel import',
    'runtime.core.required_action.choose_explicit_import_conflict': 'choose an explicit import conflict policy',
    'runtime.core.required_action.commit_destination_effect_reconcile': 'commit the destination effect, or '
                                                                        'reconcile the interrupted operation',
    'runtime.core.required_action.complete_abandon_task_through': 'complete or abandon the task through '
                                                                  '`adapt task complete` or `adapt task '
                                                                  'abandon`, then close the session',
    'runtime.core.required_action.confirm_overwrite_host_choose': 'confirm overwrite in the host or choose a '
                                                                  'new destination',
    'runtime.core.required_action.confirm_winners_list_tools': "confirm the winner's list_tools and pin its "
                                                               'tool map in comfy_mcp._ADAPTERS',
    'runtime.core.required_action.create_bind_current_model': 'create and bind the current model invocation',
    'runtime.core.required_action.create_governed_bindings_through': 'create governed bindings only through '
                                                                     'session/govern start',
    'runtime.core.required_action.create_least_named_profile': 'create at least one named Profile before '
                                                               'exporting',
    'runtime.core.required_action.enabled_endpoint_lane_currently': 'no enabled endpoint on this lane is '
                                                                    'currently reachable (all '
                                                                    'tripped/failed); run `manage model '
                                                                    'probe`, register another endpoint, or '
                                                                    'rely on the env-var backend',
    'runtime.core.required_action.enter_exact_transfer_passphrase': 'enter the exact transfer passphrase or '
                                                                    'select an untampered Agent Kaizen '
                                                                    'Profile bundle',
    'runtime.core.required_action.enter_time_transfer_passphrase': 'enter a one-time transfer passphrase of '
                                                                   'at least 12 characters',
    'runtime.core.required_action.funnel_retiring_retry_operation': 'this funnel is retiring; retry the '
                                                                    'operation, which starts a successor '
                                                                    'that opens the shard',
    'runtime.core.required_action.inspect_existing_session': 'inspect an existing session',
    'runtime.core.required_action.inspect_invocation_retry_safely': 'inspect the invocation and retry safely',
    'runtime.core.required_action.inspect_named_record_directly': 'inspect the named record directly; no '
                                                                  'record was silently truncated',
    'runtime.core.required_action.inspect_profile_storage_configuration': 'inspect the Profile storage '
                                                                          'configuration and retry',
    'runtime.core.required_action.inspect_recorded_turn_replay': 'inspect the recorded turn; do not replay '
                                                                 'the request implicitly',
    'runtime.core.required_action.live_shard_rolled_back': 'the live shard was rolled back and is serving; '
                                                           'retry the swap once whatever held the '
                                                           'replacement has released it',
    'runtime.core.required_action.move_corpus_path_without': 'move the corpus to a path without an '
                                                             'apostrophe: pyturso 0.6.1 cannot express one '
                                                             'in VACUUM INTO',
    'runtime.core.required_action.name_absolute_workspace_root': 'name one absolute workspace_root in the '
                                                                 '--input_json payload',
    'runtime.core.required_action.name_action_check_relink': 'name action check, relink or delete in the '
                                                             '--input_json payload',
    'runtime.core.required_action.name_action_field': 'name one action in the action field',
    'runtime.core.required_action.name_candidate_field': 'name one candidate in the candidate field',
    'runtime.core.required_action.name_known_candidate': 'name a known candidate',
    'runtime.core.required_action.name_local_target_id': 'name one local target_id and the exact model_id in '
                                                         'the --input_json payload',
    'runtime.core.required_action.number_never_invented_metered': 'a number is never invented: metered cost '
                                                                  'requires provider-reported prompt and '
                                                                  'completion counts',
    'runtime.core.required_action.omit_model_execution_id': 'omit model_execution_id for the accepted user '
                                                            'message',
    'runtime.core.required_action.omit_terminal_code_summary': 'omit terminal_code and terminal_summary for '
                                                               'a complete message',
    'runtime.core.required_action.pass_kind_gotcha_learned': 'pass --kind gotcha|learned|learning',
    'runtime.core.required_action.pass_threshold_between': 'pass --threshold between 0 and 1',
    'runtime.core.required_action.pin_embedding_model_failover': 'pin the embedding model so failover cannot '
                                                                 'cross model spaces',
    'runtime.core.required_action.pip_install_mcp_venv': 'pip install "mcp>=1.0,<2" into the kaizen venv '
                                                         '(optional dependency; pinned below the beta major '
                                                         'line)',
    'runtime.core.required_action.rates_non_negative_numbers': 'rates are non-negative numbers; currency is '
                                                               'a short code',
    'runtime.core.required_action.record_exact_committed_delivery': 'record exact committed delivery before '
                                                                    'successful finalization',
    'runtime.core.required_action.repair_exact_revision_current': 'repair the exact revision-to-current-head '
                                                                  'relationship',
    'runtime.core.required_action.repair_immutable_execution_machine': 'repair the immutable execution '
                                                                       'machine provenance before binding',
    'runtime.core.required_action.repair_purge_row': 'repair or purge the row',
    'runtime.core.required_action.repair_remove_corrupted_attachment': 'repair or remove the corrupted '
                                                                       'attachment before using it as authority',
    'runtime.core.required_action.resolve_duplicate_workspace_profile': 'resolve duplicate workspace Profile '
                                                                        'identities before importing this '
                                                                        'bundle',
    'runtime.core.required_action.resolve_known_lane': 'resolve a known lane',
    'runtime.core.required_action.restart_pagination_first_page': 'restart pagination from the first page '
                                                                  'and pass back an exact cursor a prior '
                                                                  'page returned',
    'runtime.core.required_action.restore_workspace_database_trusted': 'restore the workspace database from '
                                                                       'a trusted backup or explicitly reset '
                                                                       'Profile state',
    'runtime.core.required_action.resubmit_action_allowed_list': 'resubmit with an action from the allowed list',
    'runtime.core.required_action.resubmit_exact_continuation_cursor': 'resubmit the exact '
                                                                       'continuation_cursor returned by the '
                                                                       'prior page',
    'runtime.core.required_action.resubmit_valid_action': 'resubmit with a valid action',
    'runtime.core.required_action.revise_gotcha_resolved_closed': 'revise the GOTCHA to resolved when the '
                                                                  'closed plan fixed it, or name the plan '
                                                                  'that will',
    'runtime.core.required_action.run_mcp_bakeoff_first': 'run an mcp bakeoff first, or name a candidate to '
                                                          'force one',
    'runtime.core.required_action.run_verify_database_check': 'run `verify database check` with integrity '
                                                              'before relying on the snapshot',
    'runtime.core.required_action.run_verify_database_check_integrity': 'run `verify database check` with '
                                                                        'integrity, verify the selected '
                                                                        'physical model location, and retry',
    'runtime.core.required_action.select_absolute_filesystem_path': 'select one absolute filesystem path',
    'runtime.core.required_action.select_bounded_agent_profile': 'select a bounded Agent Kaizen Profile bundle',
    'runtime.core.required_action.select_destination_existing_directory': 'select a destination in an '
                                                                          'existing directory',
    'runtime.core.required_action.select_readable_profile_bundle': 'select a readable Profile bundle',
    'runtime.core.required_action.select_writable_destination_retry': 'select a writable destination and retry',
    'runtime.core.required_action.send_bounded_stdin_json': 'send bounded stdin JSON with selection_id, '
                                                            'base_url and executable_sha256',
    'runtime.core.required_action.send_json_object_stdin': 'send one JSON object on stdin',
    'runtime.core.required_action.send_supported_action': 'send one supported action',
    'runtime.core.required_action.send_utf_json_object': 'send one UTF-8 JSON object naming workspace_root '
                                                         'on stdin',
    'runtime.core.required_action.send_valid_utf_json': 'send one valid UTF-8 JSON object on stdin',
    'runtime.core.required_action.set_embed_model_backend': 'set KAIZEN_EMBED_MODEL (or '
                                                            'KAIZEN_EMBED_BACKEND=sentence-transformers) for '
                                                            'duplicate detection',
    'runtime.core.required_action.split_text_ordered_bounded': 'split the text into ordered bounded segments',
    'runtime.core.required_action.supply_accepted_user_message': 'supply one accepted user message',
    'runtime.core.required_action.supply_exact_hex': 'supply the exact 64-hex {field}',
    'runtime.core.required_action.supply_exact_metered_rate': 'supply the exact metered rate card',
    'runtime.core.required_action.supply_nonblank': 'supply nonblank {field}',
    'runtime.core.required_action.supply_nonempty_text_segment': 'supply one nonempty text segment',
    'runtime.core.required_action.telemetry_write_once_rate': 'telemetry is write-once; a rate change never '
                                                              'alters a historical row',
    'runtime.core.required_action.terminalize_invocation_create_distinct': 'terminalize this invocation and '
                                                                           'create a distinct child '
                                                                           'execution after recovery',
    'runtime.core.required_action.trusted_binding_never_points': 'a trusted binding never points to '
                                                                 'mismatched content; reconcile the '
                                                                 'interrupted operation',
    'runtime.core.required_action.use_shorter_time_transfer': 'use a shorter one-time transfer passphrase',
}
