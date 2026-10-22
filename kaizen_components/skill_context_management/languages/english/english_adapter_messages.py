# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English adapter diagnostics and recovery messages for kaizen_components/skill_context_management."""

PACK = {'runtime.manage.adapters.skills.sync_action': 'name {field_action} {value_plan} or {value_apply} in the '
                                               '{flag_input_json} payload',
 'runtime.manage.adapters.skills.sync_confirm': 'rerun {value_apply} naming {field_confirm_plan} with this '
                                                'plan_sha256 in the {flag_input_json} payload',
 'runtime.manage.adapters.skills.sync_mismatch': 'inspect the recomputed plan and confirm its current hash'}
