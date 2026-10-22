# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish adapter diagnostics and recovery messages for kaizen_components/skill_context_management."""

PACK = {'runtime.manage.adapters.skills.sync_action': 'indica {field_action} {value_plan} o {value_apply} en los '
                                               'datos de {flag_input_json}',
 'runtime.manage.adapters.skills.sync_confirm': 'vuelve a ejecutar {value_apply} indicando '
                                                '{field_confirm_plan} con este plan_sha256 en los datos de '
                                                '{flag_input_json}',
 'runtime.manage.adapters.skills.sync_mismatch': 'inspecciona el plan recalculado y confirma su hash '
                                                 'actual'}
