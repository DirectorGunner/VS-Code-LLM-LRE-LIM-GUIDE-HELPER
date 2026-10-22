# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/fleet."""

PACK = {
    'runtime.fleet.required_action.active_lease_holder_may': 'only the active lease holder may merge on the '
                                                             'integration branch',
    'runtime.fleet.required_action.active_lease_scope_release': 'there is no active lease on this scope to '
                                                                'release',
    'runtime.fleet.required_action.active_lease_scope_revoke': 'there is no active lease on this scope to '
                                                               'revoke',
    'runtime.fleet.required_action.apply_active_worktree_needs': 'apply into the active worktree needs an '
                                                                 "approval in state 'approved'",
    'runtime.fleet.required_action.bind_local_control_tailnet': 'bind 127.0.0.1 for local control, or a '
                                                                'tailnet address',
    'runtime.fleet.required_action.bind_tailnet_interface_join': 'bind a tailnet interface (join the '
                                                                 'tailnet) or use loopback',
    'runtime.fleet.required_action.body_carry_events_coord': 'body must carry events: [coord_event rows]',
    'runtime.fleet.required_action.body_carry_scope_key': 'body must carry scope_key',
    'runtime.fleet.required_action.body_carry_scope_key_target': 'body must carry scope_key, target_node, task',
    'runtime.fleet.required_action.call_digest_readonly_existing': 'call digest_readonly on an existing-only '
                                                                   'fleet store',
    'runtime.fleet.required_action.check_dispatch_id_list': 'check the dispatch id with list',
    'runtime.fleet.required_action.check_hub_daemon_control': 'check the hub daemon and KAIZEN_CONTROL_BIND '
                                                              'on main',
    'runtime.fleet.required_action.chunks_may_target_paths': 'chunks may only target paths declared in the '
                                                             'manifest',
    'runtime.fleet.required_action.commit_stash_dirty_tree': 'commit/stash the dirty tree or acquire as the '
                                                             'prior holder',
    'runtime.fleet.required_action.content_length_non_negative': 'Content-Length must be a non-negative integer',
    'runtime.fleet.required_action.coordinator_sole_grantor_may': 'only the coordinator (sole grantor) may '
                                                                  'grant/renew/revoke/transfer; claim the '
                                                                  'role first',
    'runtime.fleet.required_action.data_b64_valid_base64': 'data_b64 must be valid base64',
    'runtime.fleet.required_action.declare_assumed_epoch_every': 'declare assumed_epoch on every grantor '
                                                                 'mutation: read the current coordinator '
                                                                 'epoch (fleet digest) and pass it',
    'runtime.fleet.required_action.dispatchs_target_node_may': "only the dispatch's target node may accept it",
    'runtime.fleet.required_action.dispatchs_target_node_may_advance': "only the dispatch's target node may "
                                                                       'advance this transition',
    'runtime.fleet.required_action.every_submitted_path_exist': 'every submitted path must exist',
    'runtime.fleet.required_action.every_submitted_path_repo': 'every submitted path must be repo-relative '
                                                               "with no '..' segments, leading slash, or "
                                                               'drive letter',
    'runtime.fleet.required_action.every_submitted_path_stay': 'every submitted path must stay inside the '
                                                               "submission's files/ directory",
    'runtime.fleet.required_action.exchange_never_writes_working': 'the exchange never writes into the '
                                                                   'working tree; approve the submission and '
                                                                   'implement from work/ as a SAVMI process '
                                                                   'on main',
    'runtime.fleet.required_action.git_apply_failed_clean': 'git apply failed after a clean check; inspect '
                                                            'the tree state',
    'runtime.fleet.required_action.grant_lease_renewing': 'grant the lease before renewing it',
    'runtime.fleet.required_action.hold_lease_scope_key': 'hold the lease on scope_key before dispatching',
    'runtime.fleet.required_action.hub_reachable_claim_without': 'the hub is reachable; claim without '
                                                                 'isolated=True (contested rules apply) or '
                                                                 'transfer the role',
    'runtime.fleet.required_action.hub_restore_suspected_verify': 'hub-restore suspected: verify the hub, '
                                                                  'then re-bootstrap per '
                                                                  'vscode_ext/runbooks/hub.md; set '
                                                                  'KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1 '
                                                                  'for ONE deliberate acceptance',
    'runtime.fleet.required_action.implement_staged_folder_savmi': 'implement from the staged folder as a '
                                                                   'SAVMI process on main; the exchange '
                                                                   'itself writes nothing outside work/',
    'runtime.fleet.required_action.lease_holder_may_release': 'only the lease holder may release it',
    'runtime.fleet.required_action.merge_failed_without_conflict': 'merge failed without conflict markers '
                                                                   '(unknown branch / unrelated history); '
                                                                   'fix the ref and retry',
    'runtime.fleet.required_action.mutating_control_posts_carry': 'mutating control posts must carry '
                                                                  'origin_node',
    'runtime.fleet.required_action.node_id_single_non': 'node_id must be a single non-empty ref-safe token',
    'runtime.fleet.required_action.open_fleet_store_through': 'open the fleet store through an explicit '
                                                              'write/start operation',
    'runtime.fleet.required_action.open_submission_v1_manifest': 'open the submission with '
                                                                 '/v1/submission/manifest first',
    'runtime.fleet.required_action.pass_git_runner_repo': 'pass a git_runner or a repo_root',
    'runtime.fleet.required_action.process_supervisor_relay_configured': 'no in-process supervisor relay is '
                                                                         'configured for live steer/cancel',
    'runtime.fleet.required_action.provide_node_identity_dict': 'provide a node identity dict with a '
                                                                'non-empty node_id',
    'runtime.fleet.required_action.pull_coord_ledger_manage': 'pull the coord ledger (`manage fleet '
                                                              'reconcile`) before acquiring this scope',
    'runtime.fleet.required_action.read_current_coordinator_epoch': 're-read the current coordinator epoch '
                                                                    '(fleet digest) and retry; a stale '
                                                                    'controller epoch is split-brain',
    'runtime.fleet.required_action.recompute_manifest_sha256_over': 'recompute manifest_sha256 over the '
                                                                    'canonical manifest JSON',
    'runtime.fleet.required_action.reconnect_hub_retry_use': 'reconnect to the hub and retry, or use '
                                                             'advisory mode (AP) for local-only coordination',
    'runtime.fleet.required_action.release_revoke_held_authoritative': 'release or revoke the held '
                                                                       'authoritative lease before granting '
                                                                       'it to another holder',
    'runtime.fleet.required_action.resend_chunk_bytes_did': 'resend the chunk; its bytes did not match '
                                                            'chunk_sha256',
    'runtime.fleet.required_action.resend_failed_files_nothing': 'resend the failed files; nothing was applied',
    'runtime.fleet.required_action.resolve_conflict_off_band': 'resolve the conflict off-band then '
                                                               'resolve_conflict(); the tree was restored clean',
    'runtime.fleet.required_action.resolve_fork_recommend': 'resolve the fork: {options} (recommend '
                                                            '{recommendation})',
    'runtime.fleet.required_action.returned_patch_apply_cleanly': 'the returned patch does not apply cleanly '
                                                                  'onto the local tree; the tree was NOT '
                                                                  'modified',
    'runtime.fleet.required_action.route_fleet_operations_through': 'route fleet operations through the '
                                                                    'existing holder',
    'runtime.fleet.required_action.send_json_body': 'send a JSON body',
    'runtime.fleet.required_action.send_manifest': 'send {manifest: {name, machine, files[], deletes[], '
                                                   'manifest_sha256}}',
    'runtime.fleet.required_action.submit_repo_relative_paths': 'submit repo-relative paths only',
    'runtime.fleet.required_action.submit_repo_relative_paths_parent': 'submit repo-relative paths with no '
                                                                       'parent segment, absolute root, drive '
                                                                       'letter, or .git component',
    'runtime.fleet.required_action.task_single_non_empty': 'task must be a single non-empty token with no '
                                                           "spaces, slashes, or '..'",
    'runtime.fleet.required_action.transfer_role_pinned_holder': 'transfer the role from the pinned holder, '
                                                                 'or have it unpin (claim roaming) first',
    'runtime.fleet.required_action.ttl_integer': 'ttl_s must be an integer',
    'runtime.fleet.required_action.use_allowed_event_kind': 'use an allowed (event_kind x marker) pair',
}
