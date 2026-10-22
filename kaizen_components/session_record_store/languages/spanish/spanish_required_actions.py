# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/session_record_store."""

PACK = {
    'runtime.session_record_store.required_action.attach_session_exact_task': 'adjunta la sesión a la revisión '
                                                                              'de tarea exacta mediante la '
                                                                              'relación tipada session_task',
    'runtime.session_record_store.required_action.check_id_against_manage': 'comprueba el id con `manage '
                                                                            'kaizen_session check '
                                                                            '--list_recent`',
    'runtime.session_record_store.required_action.decision_approve_deny': 'decision debe ser approve|deny',
    'runtime.session_record_store.required_action.input_json_payload_object': 'la carga --input_json debe ser un '
                                                                              'objeto JSON',
    'runtime.session_record_store.required_action.name_instruction_input_json': 'indica instruction en la carga '
                                                                                '--input_json',
    'runtime.session_record_store.required_action.name_session_approval_belongs': 'indica la sesión a la que '
                                                                                  'pertenece la aprobación',
    'runtime.session_record_store.required_action.omit_record_state_ownership': 'omite el estado del registro, '
                                                                                'la propiedad, el fabricante, '
                                                                                'el espacio de trabajo, la '
                                                                                'instantánea de política y los '
                                                                                'campos desconocidos',
    'runtime.session_record_store.required_action.omit_unsafe_title_content': 'omite el contenido inseguro del '
                                                                              'título y deja que el demonio '
                                                                              'derive un título seguro',
    'runtime.session_record_store.required_action.open_session_daemon_start': 'abre primero la sesión con '
                                                                              '`kaizen.py daemon session start`',
    'runtime.session_record_store.required_action.resubmit_session_id': 'vuelve a enviar con --session-id',
    'runtime.session_record_store.required_action.title_nonempty_canonical_first': 'title debe ser el título '
                                                                                   'canónico no vacío del primer '
                                                                                   'prompt (80 puntos de código '
                                                                                   'como máximo)',
    'runtime.session_record_store.required_action.use_allowed_approval_state': 'usa un estado de aprobación '
                                                                               'permitido',
    'runtime.session_record_store.required_action.use_none_subscription_api': 'usa none|subscription|api-key',
    'runtime.session_record_store.required_action.use_plan_ask_agent': 'usa plan|ask|agent|full',
    'runtime.session_record_store.required_action.use_tool_approval_clarifying': 'usa tool_approval|'
                                                                                 'clarifying_question|plan_exit|'
                                                                                 'requestUserInput',
}
