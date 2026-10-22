# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/session_record_store."""

PACK = {
    'runtime.session_record_store.required_action.attach_session_exact_task': 'attach the session to the '
                                                                              'exact task revision through '
                                                                              'the typed session_task '
                                                                              'relationship',
    'runtime.session_record_store.required_action.check_id_against_manage': 'check the id against `manage '
                                                                            'kaizen_session check '
                                                                            '--list_recent`',
    'runtime.session_record_store.required_action.decision_approve_deny': 'decision must be approve|deny',
    'runtime.session_record_store.required_action.input_json_payload_object': 'the --input_json payload must '
                                                                              'be a JSON object',
    'runtime.session_record_store.required_action.name_instruction_input_json': 'name instruction in the '
                                                                                '--input_json payload',
    'runtime.session_record_store.required_action.name_session_approval_belongs': 'name the session the '
                                                                                  'approval belongs to',
    'runtime.session_record_store.required_action.omit_record_state_ownership': 'omit record state, '
                                                                                'ownership, vendor, '
                                                                                'workspace, policy snapshot, '
                                                                                'and unknown fields',
    'runtime.session_record_store.required_action.omit_unsafe_title_content': 'omit unsafe title content and '
                                                                              'let the daemon derive a safe '
                                                                              'title',
    'runtime.session_record_store.required_action.open_session_daemon_start': 'open the session with '
                                                                              '`kaizen.py daemon session '
                                                                              'start` first',
    'runtime.session_record_store.required_action.resubmit_session_id': 'resubmit with --session-id',
    'runtime.session_record_store.required_action.title_nonempty_canonical_first': 'title must be the '
                                                                                   'nonempty canonical '
                                                                                   'first-prompt title (80 '
                                                                                   'code points maximum)',
    'runtime.session_record_store.required_action.use_allowed_approval_state': 'use an allowed approval state',
    'runtime.session_record_store.required_action.use_none_subscription_api': 'use none|subscription|api-key',
    'runtime.session_record_store.required_action.use_plan_ask_agent': 'use plan|ask|agent|full',
    'runtime.session_record_store.required_action.use_tool_approval_clarifying': 'use '
                                                                                 'tool_approval|clarifying_que'
                                                                                 'stion|plan_exit|requestUserI'
                                                                                 'nput',
}
