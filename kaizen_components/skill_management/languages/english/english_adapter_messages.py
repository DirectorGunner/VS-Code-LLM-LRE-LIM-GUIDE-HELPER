# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English adapter diagnostics and recovery messages for kaizen_components/skill_management."""

PACK = {'runtime.manage.adapters.skills.confirm_plan': 'run `kaizen.py {command_manage_skills_reconcile}` naming '
                                                '{field_action} {value_plan} in the {flag_input_json} '
                                                'payload, review the result, then rerun the mutating '
                                                'action naming {field_confirm_plan} with that plan sha256',
 'runtime.manage.adapters.skills.names_missing': 'requested skill(s) not found in store: {names}',
 'runtime.manage.adapters.skills.rebuild_action': '{verb_rebuild} action must be {value_status}, '
                                                  '{value_plan}, or {value_apply}',
 'runtime.manage.adapters.skills.recovery': 'inspect the read-only status or plan result, correct the '
                                            'reported state, and retry',
 'runtime.manage.adapters.skills.register_action': '{verb_register} action must be {value_status}, '
                                                   '{value_plan}, or {value_apply}',
 'runtime.manage.adapters.skills.store_roots': 'name a skill store inside $DEVSKILLS, $DEVROOT or $KAIZEN, '
                                               'then rerun',
 'runtime.manage.adapters.skills.store_setting': 'declare DEVROOT or DEVSKILLS, or name {field_store_root} '
                                                 'in the {flag_input_json} payload, then rerun',
 'runtime.manage.adapters.skills.usage_action': 'run {flag_help} and resubmit'}
