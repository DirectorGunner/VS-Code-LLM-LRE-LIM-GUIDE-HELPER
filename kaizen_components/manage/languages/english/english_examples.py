# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English command examples for kaizen_components/manage."""

PACK = {'example.engine': 'kaizen.py {family} {area} {verb} {flag_campaign} "work/<campaign ID>"',
 'example.graph.rebuild': 'kaizen.py {family} {area} {verb} {flag_output_json}',
 'example.graph.reconcile': 'kaizen.py {family} {area} {verb} {flag_output_json}',
 'example.graph.return': 'kaizen.py {family} {area} {verb} {flag_id} '
                         'kaizen_components/manage/schema_doc.py::write {flag_revision} 1 '
                         '{flag_output_json}',
 'example.graph.search': 'kaizen.py {family} {area} {verb} {flag_query} "schema_doc.py" {flag_mode} impact '
                         '{flag_output_json}',
 'example.graph.select': 'kaizen.py {family} {area} {verb} {flag_repository} ../other-project '
                         '{flag_output_json}',
 'example.graph.wiki': 'kaizen.py {family} {area} {verb} {flag_check} {flag_output_json}',
 'example.gui.explorer': 'kaizen.py {family} {area} {verb} {flag_database}',
 'example.gui.monitor': 'kaizen.py {family} {area} {verb} {flag_reprose} {flag_campaign_root} <path>',
 'example.kaizen_session.check': 'kaizen.py {family} {area} {verb} {flag_list_recent} 10 {flag_in_state} '
                                 'open {flag_output_json}',
 'example.kaizen_session.mutate': 'kaizen.py {family} {area} {verb} {flag_input_json} mutate.json '
                                  '{flag_output_json}',
 'example.kaizen_session.search': 'kaizen.py {family} {area} {verb} {flag_query} "schema drift" '
                                  '{flag_status} open {flag_limit} 20 {flag_output_json}',
 'example.provider_session.check': 'kaizen.py {family} {area} {verb} {flag_drift} {flag_provider} codex '
                                   '{flag_output_json}',
 'example.provider_session.group': 'kaizen.py {family} {area} {verb} {flag_input_json} group.json '
                                   '{flag_output_json}',
 'example.provider_session.reconcile': 'kaizen.py {family} {area} {verb} {flag_input_json} reconcile.json '
                                       '{flag_output_json}',
 'example.provider_session.register': 'kaizen.py {family} {area} {verb} {flag_input_json} register.json '
                                      '{flag_output_json}',
 'example.provider_session.search': 'kaizen.py {family} {area} {verb} {flag_query} "vector funnel" '
                                    '{flag_status} sealed {flag_limit} 20 {flag_output_json}',
 'example.provider_session.separate': 'kaizen.py {family} {area} {verb} {flag_input_json} separation.json '
                                      '{flag_output_json}',
 'example.reference': 'kaizen.py {family} {area} {verb} {flag_check} {flag_output_json}',
    'example.language_map': 'kaizen.py {family} {area} {verb} {flag_generate}',
}
