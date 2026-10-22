# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish adapter diagnostics and recovery messages for kaizen_components/skill_management."""

PACK = {'runtime.manage.adapters.skills.confirm_plan': 'ejecuta `kaizen.py {command_manage_skills_reconcile}` '
                                                'indicando {field_action} {value_plan} en los datos de '
                                                '{flag_input_json}, revisa el resultado y vuelve a '
                                                'ejecutar la acción de modificación indicando '
                                                '{field_confirm_plan} con el sha256 de ese plan',
 'runtime.manage.adapters.skills.names_missing': 'no se encontraron las habilidades solicitadas en el '
                                                 'almacén: {names}',
 'runtime.manage.adapters.skills.rebuild_action': 'para {verb_rebuild}, la acción debe ser {value_status}, '
                                                  '{value_plan} o {value_apply}',
 'runtime.manage.adapters.skills.recovery': 'inspecciona el estado de solo lectura o el resultado del '
                                            'plan, corrige el estado indicado y vuelve a intentar',
 'runtime.manage.adapters.skills.register_action': 'para {verb_register}, la acción debe ser '
                                                   '{value_status}, {value_plan} o {value_apply}',
 'runtime.manage.adapters.skills.store_roots': 'indica un almacén de habilidades dentro de $DEVSKILLS, '
                                               '$DEVROOT o $KAIZEN y vuelve a ejecutar',
 'runtime.manage.adapters.skills.store_setting': 'declara DEVROOT o DEVSKILLS, o indica {field_store_root} '
                                                 'en los datos de {flag_input_json}, y vuelve a ejecutar',
 'runtime.manage.adapters.skills.usage_action': 'ejecuta {flag_help} y vuelve a enviar la solicitud'}
