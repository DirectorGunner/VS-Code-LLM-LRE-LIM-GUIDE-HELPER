# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/session_record_store."""

PACK = {
'runtime.manage.session.choice_or': ' o ',
 'runtime.manage.session.durable_missing': 'indica una sesión duradera existente',
 'runtime.manage.session.mutation_empty': 'indica qué cambiar en change_state o change_rating',
 'runtime.manage.session.mutation_target': 'indica en by_session_id la sesión que se modificará',
 'runtime.manage.session.rating_invalid': 'indica uno de {value}, o {CLEAR_RATING} para quitar la '
                                          'calificación',
 'runtime.manage.session.state_not_settable': 'solo el ciclo de vida abre una sesión y solo un fallo de '
                                              'ejecución la marca como fallida; establece {value}',
'runtime.manage.session_intake.approval.identity': 'comprueba el identificador de aprobación',
 'runtime.manage.session_intake.approval.once': 'una aprobación se decide una sola vez, y current_state '
                                                'contiene la decisión que se registró',
 'runtime.manage.session_intake.lifecycle.attach': 'la vinculación requiere una sesión existente; '
                                                   'comprueba su identificador con `{family} {area} {verb} '
                                                   '{flag} <identificador de sesión>`',
 'runtime.manage.session_intake.lifecycle.harness': 'indica un identificador de harness registrado '
                                                    '(consulta `kaizen.py {family} {area} {verb}`), u '
                                                    'omítelo cuando no se conozca el harness',
 'runtime.manage.session_intake.lifecycle.open': 'primero abre la sesión con `kaizen.py {daemon} {session} '
                                                 '{start}`',
 'runtime.manage.session_intake.lifecycle.profile': 'indica el identificador inmutable de un perfil '
                                                    'existente, u omítelo para registrar la sesión con el '
                                                    'perfil predeterminado incorporado',
'runtime.manage.profile.action': 'indica action list, show o set en {flag_input_json}',
 'runtime.manage.profile.name_required': 'indica el perfil en el campo name de {flag_input_json}; por '
                                         'ejemplo, plan',
 'runtime.manage.profile.permission_mode': 'permission_mode de los datos de entrada debe ser '
                                           'plan|ask|agent|full',
 'runtime.manage.profile.profile_missing': 'créalo indicando action set en {flag_input_json}, o enumera '
                                           'los perfiles existentes',
 'runtime.manage.profile.root_database': 'la carpeta db nunca puede ser un directorio raíz designado para '
                                         'escritura',
 'runtime.manage.profile.root_empty': 'cada directorio raíz designado debe ser una ruta no vacía y '
                                      'relativa al directorio raíz de datos',
 'runtime.manage.profile.root_escape': 'cada directorio raíz designado debe resolverse como un directorio '
                                       'estrictamente dentro del directorio raíz de datos, sin salir '
                                       'mediante rutas ascendentes ni uniones de directorios',
 'runtime.manage.profile.root_missing': 'cada directorio raíz designado debe existir dentro del directorio '
                                        'raíz de datos',
 'runtime.manage.profile.roots_shape': 'designated_write_roots debe ser una lista JSON de rutas relativas '
                                       'al directorio raíz de datos'
}
