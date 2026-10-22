# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/orchestration/adapters."""

PACK = {
    'runtime.orchestration.adapters.required_action.another_live_controller_owns': 'another live controller '
                                                                                   'owns this thread',
    'runtime.orchestration.adapters.required_action.another_live_controller_owns_thread': 'another live '
                                                                                          'controller owns '
                                                                                          'this thread; do '
                                                                                          'not resume it',
    'runtime.orchestration.adapters.required_action.bind_daemon_writer_lease': 'bind the daemon writer lease '
                                                                               'before mutation',
    'runtime.orchestration.adapters.required_action.bind_exact_local_provider': 'bind the exact local '
                                                                                'provider target before capture',
    'runtime.orchestration.adapters.required_action.bind_exact_ollama_llama': 'bind one exact Ollama or '
                                                                              'llama.cpp target and transport',
    'runtime.orchestration.adapters.required_action.bind_valid_session_id': 'bind a valid Kaizen session id',
    'runtime.orchestration.adapters.required_action.capture_supported_exact_local': 'capture one supported '
                                                                                    'exact local wire '
                                                                                    'occurrence',
    'runtime.orchestration.adapters.required_action.choose_model_advertised_list': 'choose a model '
                                                                                   'advertised by model/list',
    'runtime.orchestration.adapters.required_action.choose_permission_mode_admitted': 'choose a permission '
                                                                                      'mode admitted by the '
                                                                                      'live containment gate',
    'runtime.orchestration.adapters.required_action.choose_permission_mode_admitted_measured': 'choose a '
                                                                                               'permission '
                                                                                               'mode '
                                                                                               'admitted by '
                                                                                               'the measured '
                                                                                               'Codex controls',
    'runtime.orchestration.adapters.required_action.choose_reasoning_effort_advertised': 'choose a reasoning '
                                                                                         'effort advertised '
                                                                                         'by model/list',
    'runtime.orchestration.adapters.required_action.clear_reasoning_effort_claude': 'clear reasoning effort '
                                                                                    'for this Claude CLI '
                                                                                    'transport',
    'runtime.orchestration.adapters.required_action.closed_adapter_starts_turns': 'a closed adapter starts '
                                                                                  'no turns; build a fresh '
                                                                                  'adapter',
    'runtime.orchestration.adapters.required_action.closed_local_llm_adapter': 'a closed local-LLM adapter '
                                                                               'cannot be reopened; build a '
                                                                               'fresh adapter',
    'runtime.orchestration.adapters.required_action.codex_auth_mode_subscription': 'Codex auth_mode must be '
                                                                                   'subscription or api-key',
    'runtime.orchestration.adapters.required_action.codex_full_unavailable_because': 'Codex Full is '
                                                                                     'unavailable because '
                                                                                     'danger-full-access '
                                                                                     'cannot preserve the '
                                                                                     'invariant floor; '
                                                                                     'choose plan, ask, or '
                                                                                     'agent',
    'runtime.orchestration.adapters.required_action.codex_harness_driven_runtime': 'the Codex harness-driven '
                                                                                   'runtime must be inside '
                                                                                   'an off-system-drive data '
                                                                                   'root',
    'runtime.orchestration.adapters.required_action.codex_home_runtime_base': 'CODEX_HOME runtime base must '
                                                                              "remain inside the data root's "
                                                                              'runtime folder',
    'runtime.orchestration.adapters.required_action.command_exec_refused_policy': 'command/exec refused by '
                                                                                  'the policy chokepoint',
    'runtime.orchestration.adapters.required_action.configure_text_backend_llm': 'configure a text backend '
                                                                                 '(KAIZEN_LLM_MODEL or '
                                                                                 'KAIZEN_TEXT_BACKEND=transfor'
                                                                                 'mers) to run the local-LLM '
                                                                                 'orchestration loop, or '
                                                                                 'inject an explicit '
                                                                                 'chat_provider',
    'runtime.orchestration.adapters.required_action.configure_update_codex_sandbox': 'configure/update the '
                                                                                     'Codex sandbox before '
                                                                                     'driving a session',
    'runtime.orchestration.adapters.required_action.construct_adapter_exact_ollama': 'construct the adapter '
                                                                                     'with one exact Ollama '
                                                                                     'or llama.cpp '
                                                                                     'target/transport pair',
    'runtime.orchestration.adapters.required_action.construct_local_provider_complete': 'construct the local '
                                                                                        'provider from one '
                                                                                        'complete '
                                                                                        'daemon-owned binding',
    'runtime.orchestration.adapters.required_action.contain_exactly_non_empty': '{variable} must contain '
                                                                                'exactly one non-empty token '
                                                                                'line',
    'runtime.orchestration.adapters.required_action.create_private_codex_runtime': 'create the private Codex '
                                                                                   'runtime before spawning '
                                                                                   'app-server',
    'runtime.orchestration.adapters.required_action.drive_codex_plan_ask': 'drive Codex in plan or ask; a '
                                                                           'mutation-capable turn requires a '
                                                                           'measured ready sandbox',
    'runtime.orchestration.adapters.required_action.interrupt_kill_active_codex': 'interrupt or kill the '
                                                                                  'active Codex turn before '
                                                                                  'close',
    'runtime.orchestration.adapters.required_action.interrupt_kill_active_turn': 'interrupt or kill the '
                                                                                 'active turn before closing '
                                                                                 'the session',
    'runtime.orchestration.adapters.required_action.interrupt_turn_active': 'interrupt while a turn is active',
    'runtime.orchestration.adapters.required_action.killed_adapter_starts_turns': 'a killed adapter starts '
                                                                                  'no turns; build a fresh '
                                                                                  'adapter',
    'runtime.orchestration.adapters.required_action.local_llm_sessions_resumable': 'local-LLM sessions are '
                                                                                   'not resumable; start a '
                                                                                   'fresh session',
    'runtime.orchestration.adapters.required_action.local_llm_turn_flight': 'no local-llm turn is in flight '
                                                                            'to steer',
    'runtime.orchestration.adapters.required_action.model_cwd_sandbox_changes': 'model/cwd/sandbox changes '
                                                                                'need a new turn/start, not '
                                                                                'steer',
    'runtime.orchestration.adapters.required_action.open_codex_app_server': 'open the Codex app-server '
                                                                            'channel before resuming a thread',
    'runtime.orchestration.adapters.required_action.open_codex_immutable_policysnapshot': 'open Codex with '
                                                                                          'its immutable '
                                                                                          'codex PolicySnapshot',
    'runtime.orchestration.adapters.required_action.pass_explicit_restrictive_sandboxpolicy': 'pass an '
                                                                                              'explicit '
                                                                                              'restrictive '
                                                                                              'sandboxPolicy '
                                                                                              '(read-only|work'
                                                                                              'space-write); '
                                                                                              'danger-full-acc'
                                                                                              'ess is refused',
    'runtime.orchestration.adapters.required_action.profile_object': 'profile must be an object',
    'runtime.orchestration.adapters.required_action.provide_immutable_workspace_policy': 'provide the '
                                                                                         'immutable '
                                                                                         'workspace policy root',
    'runtime.orchestration.adapters.required_action.provide_readable_regular_utf': 'provide a readable '
                                                                                   'regular UTF-8 token file '
                                                                                   'at {variable} (max 16 KiB)',
    'runtime.orchestration.adapters.required_action.reconcile_workspace_writer_state': 'reconcile the '
                                                                                       'workspace writer '
                                                                                       'state before '
                                                                                       'retrying the mutation',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_stderr': 'reduce Claude CLI stderr '
                                                                               'event size',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_stderr_output': 'reduce Claude CLI '
                                                                                      'stderr output size',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_stream': 'reduce Claude CLI '
                                                                               'stream-json event size',
    'runtime.orchestration.adapters.required_action.reduce_claude_cli_turn': 'reduce Claude CLI turn output '
                                                                             'size',
    'runtime.orchestration.adapters.required_action.refresh_model_capabilities_select': 'refresh model '
                                                                                        'capabilities and '
                                                                                        'select the exact '
                                                                                        'model again',
    'runtime.orchestration.adapters.required_action.repair_canonical_tool_schema': 'repair the canonical '
                                                                                   'Kaizen tool schema '
                                                                                   'contract before retrying',
    'runtime.orchestration.adapters.required_action.repair_claude_cli_stderr': 'repair Claude CLI stderr '
                                                                               'capture',
    'runtime.orchestration.adapters.required_action.repair_claude_cli_stderr_termination': 'repair Claude '
                                                                                           'CLI stderr '
                                                                                           'termination',
    'runtime.orchestration.adapters.required_action.repair_claude_cli_stdio': 'repair Claude CLI stdio '
                                                                              'ownership',
    'runtime.orchestration.adapters.required_action.repair_codex_app_server': 'repair the Codex app-server '
                                                                              'capability/safety handshake '
                                                                              'before retrying',
    'runtime.orchestration.adapters.required_action.repair_codex_owned_child': 'repair Codex owned-child '
                                                                               'cleanup before discovery',
    'runtime.orchestration.adapters.required_action.repair_duplicate_claude_terminal': 'repair duplicate '
                                                                                       'Claude terminal '
                                                                                       'result output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_content': 'repair malformed '
                                                                                      'Claude content block '
                                                                                      'output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_content_delta': 'repair '
                                                                                            'malformed '
                                                                                            'Claude content '
                                                                                            'delta output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_effective': 'repair malformed '
                                                                                        'Claude effective '
                                                                                        'model metadata',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_reasoning': 'repair malformed '
                                                                                        'Claude reasoning '
                                                                                        'delta output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_stream': 'repair malformed '
                                                                                     'Claude stream-json output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_stream_event': 'repair malformed '
                                                                                           'Claude '
                                                                                           'stream_event output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_terminal': 'repair malformed '
                                                                                       'Claude terminal '
                                                                                       'result output',
    'runtime.orchestration.adapters.required_action.repair_malformed_claude_text': 'repair malformed Claude '
                                                                                   'text delta output',
    'runtime.orchestration.adapters.required_action.repair_malformed_codex_app': 'repair malformed Codex '
                                                                                 'app-server output',
    'runtime.orchestration.adapters.required_action.repair_malformed_thread_resume': 'repair the malformed '
                                                                                     'thread/resume response',
    'runtime.orchestration.adapters.required_action.repair_provider_neutral_tool': 'repair the '
                                                                                   'provider-neutral tool '
                                                                                   'gateway before opening '
                                                                                   'this conversation',
    'runtime.orchestration.adapters.required_action.repair_turso_provider_capture': 'repair the Turso '
                                                                                    'provider capture '
                                                                                    'recorder before retrying',
    'runtime.orchestration.adapters.required_action.restart_claude_conversation_matching': 'restart the '
                                                                                           'Claude '
                                                                                           'conversation '
                                                                                           'with matching '
                                                                                           'session identity',
    'runtime.orchestration.adapters.required_action.sandboxpolicy_type_read_workspace': 'sandboxPolicy.type '
                                                                                        'must be read-only '
                                                                                        'or workspace-write',
    'runtime.orchestration.adapters.required_action.seed_history_seeds_fresh': 'seed_history only seeds a '
                                                                               'fresh adapter before its '
                                                                               'first turn',
    'runtime.orchestration.adapters.required_action.select_exact_provider_advertised': 'select an exact '
                                                                                       'provider-advertised '
                                                                                       'Claude model',
    'runtime.orchestration.adapters.required_action.select_installed_claude_subscription': 'select the '
                                                                                           'installed Claude '
                                                                                           'subscription login',
    'runtime.orchestration.adapters.required_action.select_model_exact_backend': 'select a model whose exact '
                                                                                 'backend flags include '
                                                                                 'completion',
    'runtime.orchestration.adapters.required_action.select_model_exact_backend_flags': 'select a model whose '
                                                                                       'exact backend flags '
                                                                                       'include vision',
    'runtime.orchestration.adapters.required_action.select_plan_ask_agent': 'select plan, ask, or agent '
                                                                            'permission mode',
    'runtime.orchestration.adapters.required_action.select_thinking_capable_model': 'select a '
                                                                                    'thinking-capable model '
                                                                                    'or omit reasoning effort',
    'runtime.orchestration.adapters.required_action.set_owner_protected_utf': 'set {variable} to an '
                                                                              'owner-protected UTF-8 token file',
    'runtime.orchestration.adapters.required_action.start_new_conversation_local': 'start a new conversation '
                                                                                   'after the local provider '
                                                                                   'target changes',
    'runtime.orchestration.adapters.required_action.start_new_conversation_selected': 'start a new '
                                                                                      'conversation after '
                                                                                      'the selected model '
                                                                                      'capabilities change',
    'runtime.orchestration.adapters.required_action.start_new_conversation_selecting': 'start a new '
                                                                                       'conversation after '
                                                                                       'selecting the '
                                                                                       "provider's exact "
                                                                                       'model id',
    'runtime.orchestration.adapters.required_action.start_new_conversation_vendor': 'start a new '
                                                                                    'conversation with the '
                                                                                    'vendor-effective model',
    'runtime.orchestration.adapters.required_action.start_new_conversation_vendor_effective': 'start a new '
                                                                                              'conversation '
                                                                                              'with the '
                                                                                              'vendor-effectiv'
                                                                                              'e reasoning '
                                                                                              'effort',
    'runtime.orchestration.adapters.required_action.start_thread_turn': 'start_thread before start_turn',
    'runtime.orchestration.adapters.required_action.steer_turn_active': 'steer while a turn is active',
    'runtime.orchestration.adapters.required_action.stop_unproven_simulated_subagent': 'stop after unproven '
                                                                                       'simulated-subagent '
                                                                                       'teardown',
    'runtime.orchestration.adapters.required_action.supply_absolute_supervisor_validated': 'supply the '
                                                                                           'absolute '
                                                                                           'supervisor-validat'
                                                                                           'ed Claude '
                                                                                           'executable',
    'runtime.orchestration.adapters.required_action.supply_supervisor_validated_claude': 'supply a '
                                                                                         'supervisor-validated'
                                                                                         ' Claude executable',
    'runtime.orchestration.adapters.required_action.thread_interrupt': 'no thread to interrupt',
    'runtime.orchestration.adapters.required_action.thread_shellcommand_unsandboxed_full': 'thread/shellComman'
                                                                                           'd is unsandboxed '
                                                                                           'full-access and '
                                                                                           'is never exposed',
    'runtime.orchestration.adapters.required_action.upgrade_codex_app_server': 'upgrade Codex to an '
                                                                               'app-server build exposing '
                                                                               'the complete drive method '
                                                                               'surface',
    'runtime.orchestration.adapters.required_action.upgrade_codex_build_sandboxpolicy': 'upgrade Codex to a '
                                                                                        'build whose '
                                                                                        'SandboxPolicy '
                                                                                        'supports bounded '
                                                                                        'outside-workspace '
                                                                                        'reads '
                                                                                        '(readOnly.access + '
                                                                                        'workspaceWrite.readOn'
                                                                                        'lyAccess)',
    'runtime.orchestration.adapters.required_action.upgrade_codex_cli_adapter': 'upgrade codex-cli to >= '
                                                                                '0.130.0; adapter is '
                                                                                'observe-only',
    'runtime.orchestration.adapters.required_action.upgrade_codex_supported_app': 'upgrade Codex to the '
                                                                                  'supported app-server '
                                                                                  'version floor',
    'runtime.orchestration.adapters.required_action.use_fresh_claude_cli': 'use a fresh Claude CLI adapter',
    'runtime.orchestration.adapters.required_action.use_observe_mode_governed': 'use Observe mode or a '
                                                                                'governed provider transport '
                                                                                'for tool and approval control',
    'runtime.orchestration.adapters.required_action.use_png_jpeg_webp': 'use a PNG, JPEG, WebP, or GIF image '
                                                                        'no larger than 4 MiB',
}
